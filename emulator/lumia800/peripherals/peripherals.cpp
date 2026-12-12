/* Based on CE Runtime Foundation - https://cerf.cx */
#include "protocol.h"

#include <cerfcore/core/cerf_emulator.h>
#include <cerfcore/core/fatal.h>
#include <cerfcore/core/log.h>
#include <cerfcore/cpu/emulated_memory.h>
#include <cerfcore/execution/jit_runner.h>
#include <cerfcore/host/calibration_host.h>
#include <cerfcore/host/device_selection.h>
#include <cerfcore/host/frame_renderer.h>
#include <cerfcore/host/host_displays.h>
#include <cerfcore/host/host_presentation.h>
#include <cerfcore/host/keyboard_router.h>
#include <cerfcore/host/machine_indicators.h>
#include <cerfcore/host/machine_object_tree.h>
#include <cerfcore/host/pointer_router.h>
#include "socs/irq_controller.h"
#include <cerfengine/host_request_channel.h>
#include <cerfengine/mmio_bus_host.h>
#include "execution/engine_bridge.h"
#include "execution/guest_cycle_clock.h"
#include "peripherals/atmel_mxt224e/atmel_mxt224e.h"
#include "peripherals/peripheral_dispatcher.h"
#include "socs/msm8255/msm8255_dem_master.h"
#include "socs/msm8255/msm8255_modem_peer.h"
#include "socs/msm8255/msm8255_saw.h"
#include "socs/msm8255/msm8255_vic.h"

#include <algorithm>
#include <bit>
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <memory>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

using namespace cerfcore;

namespace {

static_assert(std::endian::native == std::endian::little);
static_assert(sizeof(Wp7Request) == 32 && sizeof(Wp7Reply) == 24);

class BridgeDevice : public DeviceSelection {
public:
    using DeviceSelection::DeviceSelection;
    std::string SelectedDevice() override { return emu_.Config().device_override; }
};

class BridgeDisplays : public HostDisplays {
public:
    using HostDisplays::HostDisplays;
    int HighestRefreshRate() override { return 60; }
};

class BridgePresentation : public HostPresentation {
public:
    using HostPresentation::HostPresentation;
    void PanelEnabled() override {}
    void GuestRemoded(uint32_t, uint32_t) override {}
    void FrameTurned() override {}
    void HostModeSet(uint32_t, uint32_t) override {}
    void CustomizationsReset() override {}
    uint32_t SurfaceWidth() const override { return WP7_FRAME_WIDTH; }
    uint32_t SurfaceHeight() const override { return WP7_FRAME_HEIGHT; }
    void RestoreSurfaceSize(uint32_t, uint32_t) override {}
};

class BridgeCalibration : public CalibrationHost {
public:
    using CalibrationHost::CalibrationHost;
    CalibrationAnswer ApprovesCalibration() override { return {}; }
    CalibrationAnswer ApprovesPanelResolution(uint32_t, uint32_t) override { return {}; }
    void CalibrationFinished() override {}
    void CalibrationFailed() override {}
    void GuestCalibrationUnhandled() override {}
    void GuestCalibrationEnded(bool) override {}
};

REGISTER_SERVICE_AS(BridgeCalibration, CalibrationHost);
REGISTER_SERVICE_AS(BridgeDevice, DeviceSelection);
REGISTER_SERVICE_AS(BridgeDisplays, HostDisplays);
REGISTER_SERVICE_AS(BridgePresentation, HostPresentation);

bool Transfer(int fd, void* buffer, size_t length, bool writing) {
    auto* data = static_cast<uint8_t*>(buffer);
    while (length) {
        const ssize_t count = writing ? write(fd, data, length) : read(fd, data, length);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) return false;
        data += count;
        length -= static_cast<size_t>(count);
    }
    return true;
}

int OpenListener(const char* path) {
    sockaddr_un address{};
    address.sun_family = AF_UNIX;
    if (strlen(path) >= sizeof(address.sun_path)) {
        errno = ENAMETOOLONG;
        return -1;
    }
    strcpy(address.sun_path, path);
    const int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    if (bind(fd, reinterpret_cast<sockaddr*>(&address), sizeof(address)) || listen(fd, 1)) {
        close(fd);
        return -1;
    }
    return fd;
}

class PeripheralServer {
public:
    PeripheralServer(CerfEmulator& emu, uint32_t* frame)
        : clock_(emu.Get<GuestCycleClock>()),
          bus_(emu.Get<PeripheralDispatcher>()),
          vic_(static_cast<Msm8255Vic&>(emu.Get<IrqController>())),
          saw_(emu.Get<Msm8255Saw>()),
          dem_(emu.Get<Msm8255DemMaster>()),
          touch_(emu.Get<AtmelMxt224e>()),
          modem_(emu.Get<Msm8255ModemPeer>()),
          requests_(emu.Get<EngineBridge>().Engine().Get<cerfengine::HostRequestChannel>()),
          frame_renderer_(emu.Get<FrameRenderer>()),
          pointer_(emu.Get<PointerRouter>()),
          keyboard_(emu.Get<KeyboardRouter>()),
          frame_(frame) {
        auto& objects = emu.Get<MachineObjectTree>();
        buttons_[WP7_BACK] = dynamic_cast<MachineButton*>(objects.Find({"back"}));
        buttons_[WP7_START] = dynamic_cast<MachineButton*>(objects.Find({"start"}));
        buttons_[WP7_SEARCH] = dynamic_cast<MachineButton*>(objects.Find({"search"}));
        release_wake_ = clock_.Add([this] {
            wake_pulse_ = false;
            if (!power_down_) keyboard_.OnStockKey(0xdf, true);
        });
        clock_.BeginExternalClock();
    }

    bool Run(int fd, bool restarted) {
        if (restarted) {
            // Reply to WP7_RESET only after the new devices and boot RAM are ready.
            Wp7Reply ready{};
            ready.next_ns = clock_.ExternalDeadline();
            ready.vector = vic_.ReadPendingVector();
            if (!Transfer(fd, &ready, sizeof(ready), true)) return false;
        }

        Wp7Request request;
        while (Transfer(fd, &request, sizeof(request), false)) {
            if (request.command == WP7_RESET) return true;
            Wp7Reply reply{};
            const bool waiting = (request.cpu_flags & WP7_CPU_WAITING) != 0;
            clock_.SetExternalIdle(waiting);
            clock_.AdvanceExternalClock(static_cast<int64_t>(request.time_ns));
            while (requests_.ServicePending()) {}
            if (!Process(request, reply)) return false;
            while (requests_.ServicePending()) {}
            // In power collapse the VIC is masked. The GPIO wake path
            // must resume the CPU before it can read the pending T9 report.
            // Leave screen-off input to the power-button path below.
            if (waiting && frame_visible_ && !power_down_ && !wake_contact_ &&
                touch_.TouchIrqPending() && frame_renderer_.HasFrame()) {
                dem_.WakeForGpio();
            }
            reply.next_ns = clock_.ExternalDeadline();
            reply.interrupts = vic_.ExternalInterruptFlags();
            if (waiting && (reply.interrupts || saw_.PowerUpRequested())) {
                reply.interrupts |= saw_.TakeCoreCollapse() ? WP7_CPU_WARM_RESUME : WP7_CPU_WAKE;
                clock_.SetExternalIdle(false);
            }
            if (modem_.TakeChipResetRequest()) {
                Log::Print(Log::Cat::SocModem, "Lumia 800 requested a chip reset\n");
                reply.interrupts |= WP7_CPU_RESET;
            }
            reply.vector = vic_.ReadPendingVector();
            if (!Transfer(fd, &reply, sizeof(reply), true)) return false;
        }
        return false;
    }

private:
    bool Process(const Wp7Request& request, Wp7Reply& reply) {
        switch (request.command) {
        case WP7_HELLO:
            reply.value = WP7_PROTOCOL_VERSION;
            break;
        case WP7_TICK:
            break;
        case WP7_READ:
        case WP7_WRITE:
            Access(request, reply);
            break;
        case WP7_FRAME:
            if (frame_renderer_.HasFrame()) {
                frame_renderer_.RenderInto(frame_, WP7_FRAME_WIDTH, WP7_FRAME_HEIGHT);
                reply.value = 1;
                frame_visible_ = true;
                panel_blanked_ = false;
            } else if (frame_visible_) {
                std::memset(frame_, 0, WP7_FRAME_BYTES);
                reply.value = 1;
                frame_visible_ = false;
                panel_blanked_ = true;
            }
            break;
        case WP7_BUTTON:
            if (request.address == WP7_POWER) {
                power_down_ = request.value != 0;
                if (!wake_pulse_) keyboard_.OnStockKey(0xdf, !power_down_);
            } else if (request.address < WP7_POWER && buttons_[request.address]) {
                if (request.value) buttons_[request.address]->Down();
                else buttons_[request.address]->Up();
            }
            break;
        case WP7_TOUCH: {
            const bool down = request.value != 0;
            // Use the panel's display/sleep state, never the pixel color.
            // Consume this contact through release even if the lock screen
            // has appeared. A long drag must not hold the power key down.
            if (wake_contact_ || (down && !pressed_ && panel_blanked_ && !frame_renderer_.HasFrame())) {
                if (down && !wake_contact_ && !power_down_ && request.time_ns >= next_wake_ns_) {
                    next_wake_ns_ = request.time_ns + 1'000'000'000;
                    wake_pulse_ = true;
                    keyboard_.OnStockKey(0xdf, false);
                    clock_.Arm(release_wake_, clock_.CycleAfterNs(180'000'000));
                }
                wake_contact_ = down;
                break;
            }
            HostPointerEvent event{};
            event.kind = down == pressed_ ? HostPointerEvent::Kind::kMove :
                         down ? HostPointerEvent::Kind::kDown : HostPointerEvent::Kind::kUp;
            event.button = HostButton::kLeft;
            event.x = static_cast<int>(request.address);
            event.y = static_cast<int>(request.size);
            event.inside = true;
            event.held = down ? kHeldLeft : 0;
            pressed_ = down;
            pointer_.Route(event);
            break;
        }
        case WP7_STOP:
            return false;
        default:
            reply.status = WP7_BAD_REQUEST;
            break;
        }
        return true;
    }

    void Access(const Wp7Request& request, Wp7Reply& reply) {
        if (!bus_.IsPeripheralAddress(request.address)) {
            if (!unmapped_++) {
                fprintf(stderr, "Unmapped MMIO first seen at %08x\n", request.address);
            }
            reply.status = WP7_UNMAPPED;
            return;
        }
        if (request.size != 1 && request.size != 2 && request.size != 4) {
            reply.status = WP7_BAD_REQUEST;
            return;
        }
        const auto width = static_cast<MmioWidth>(request.size);
        if (request.command == WP7_READ) {
            reply.value = bus_.Read(request.address, width);
            // The GPT counter is polled in tight loops. Its device model
            // knows the cycle of the next tick, including the clock phase.
            // Round both conversions down so the window never crosses it.
            constexpr uint32_t kGptCount = 0xc0100008;
            if ((request.features & WP7_READ_WINDOW) && request.address == kGptCount &&
                width == MmioWidth::kWord) {
                const uint64_t end = cerfengine::host::MmioReadStableUntil(&bus_, request.address, width);
                const uint64_t now = clock_.Cycles();
                if (end != UINT64_MAX && end > now) {
                    const uint64_t until = clock_.NowNs() + clock_.CyclesToNs(end - now);
                    if (until > request.time_ns) {
                        reply.stable_ns = static_cast<uint16_t>(
                            std::min<uint64_t>(until - request.time_ns, UINT16_MAX));
                    }
                }
            }
        } else {
            bus_.Write(request.address, request.value, width);
        }
    }

    GuestCycleClock& clock_;
    PeripheralDispatcher& bus_;
    Msm8255Vic& vic_;
    Msm8255Saw& saw_;
    Msm8255DemMaster& dem_;
    AtmelMxt224e& touch_;
    Msm8255ModemPeer& modem_;
    cerfengine::HostRequestChannel& requests_;
    FrameRenderer& frame_renderer_;
    PointerRouter& pointer_;
    KeyboardRouter& keyboard_;
    MachineButton* buttons_[WP7_POWER]{};
    uint32_t* frame_;
    unsigned unmapped_ = 0;
    bool pressed_ = false;
    bool frame_visible_ = false;
    bool panel_blanked_ = false;
    bool power_down_ = false;
    bool wake_pulse_ = false;
    bool wake_contact_ = false;
    uint64_t next_wake_ns_ = 0;
    GuestCycleClock::Event* release_wake_;
};

}  // namespace

int main(int argc, char** argv) {
    if (argc != 5) {
        fprintf(stderr, "Usage: %s SOCKET SHARED_FILE DEVICE LOG\n", argv[0]);
        return EXIT_FAILURE;
    }
    signal(SIGPIPE, SIG_IGN);
    const int shared = open(argv[2], O_RDWR);
    if (shared < 0) {
        perror("open shared memory");
        return EXIT_FAILURE;
    }
    auto* mapping = static_cast<uint8_t*>(
        mmap(nullptr, WP7_SHARED_BYTES, PROT_READ | PROT_WRITE, MAP_SHARED, shared, 0));
    close(shared);
    if (mapping == MAP_FAILED) {
        perror("map shared memory");
        return EXIT_FAILURE;
    }
    EmulatedMemory::SetExternalLumia800Memory(mapping);

    const int listener = OpenListener(argv[1]);
    if (listener < 0) {
        perror("listen for QEMU");
        return EXIT_FAILURE;
    }

    CerfConfig config{};
    config.device_override = argv[3];
    const std::string crash_log = std::string(argv[4]) + ".crash";
    config.crash_log_file = crash_log.c_str();
    char disable_network[] = "--disable-network";
    char cold_boot[] = "--boot=cold";
    char* options[] = {argv[0], disable_network, cold_boot, nullptr};
    Log::SetFile(argv[4]);
    Log::SetFlush(true);
    const uint64_t detailed = Log::CatBit(Log::Cat::SocModem) | Log::CatBit(Log::Cat::SocGpu);
    Log::SetEnabled(Log::MASK_PRODUCTION_DEFAULT | detailed);
    int client = -1;
    bool ok;
    bool restarted = false;
    for (;;) {
        if (restarted) {
            // QEMU has stopped its vCPU while it waits for the reset reply.
            std::memset(mapping, 0, WP7_SHARED_BYTES);
        }
        const auto emu = std::make_unique<CerfEmulator>(config, 3, options);
        emu->CreateAllServices();
        bool reset = false;
        ok = emu->Get<Fatal>().Guard([&] {
            emu->ResolveAllSlots();
            emu->ReadyAllServices();
            emu->Get<JitRunner>().PreparePeripherals();
            if (restarted) {
                // The slot stayed empty across the reset, so there is no new card fault.
                emu->Get<Msm8255ModemPeer>().PreserveEmptySimSlot();
            }
            PeripheralServer server(*emu, reinterpret_cast<uint32_t*>(mapping + WP7_FRAME_OFFSET));
            if (client < 0) {
                fprintf(stderr, "Lumia 800 peripherals ready. QEMU supplies the guest CPU.\n");
                client = accept(listener, nullptr, nullptr);
                if (client < 0) {
                    perror("accept QEMU");
                    return;
                }
            } else {
                Log::Print(Log::Cat::Boot, "Lumia 800 peripherals cold booted after reset\n");
            }
            reset = server.Run(client, restarted);
        });
        if (!ok || !reset) break;
        restarted = true;
    }
    if (client >= 0) close(client);
    close(listener);
    unlink(argv[1]);
    return ok && client >= 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
