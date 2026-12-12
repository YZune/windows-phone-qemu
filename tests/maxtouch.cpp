/* Based on CE Runtime Foundation - https://cerf.cx */
// Check the Lumia 800 touch controller over its I2C interface, without a ROM.
#include <cerfcore/core/cerf_emulator.h>
#include "peripherals/atmel_mxt224e/atmel_mxt224e.h"

#include <cstdio>
#include <cstdlib>

using namespace cerfcore;

namespace {
constexpr uint8_t press = 0xc0, move = 0x90, release = 0x20;

void check(bool ok, const char* reason) {
    if (!ok) {
        std::fprintf(stderr, "maXTouch failure: %s\n", reason);
        std::exit(EXIT_FAILURE);
    }
}

class Controller final : public AtmelMxt224e {
public:
    using AtmelMxt224e::AtmelMxt224e;
    uint8_t DeviceAddress() const override { return 0x4b; }
    bool XLinesFollowSurfaceY() const override { return true; }

    void select(uint16_t addr) {
        BusStart();
        TxnStart(DeviceAddress());
        TxnWriteByte(DeviceAddress(), addr & 0xff);
        TxnWriteByte(DeviceAddress(), addr >> 8);
        TxnStart(DeviceAddress());
    }

    uint8_t read() { return TxnReadByte(DeviceAddress()); }

    Message report(uint8_t finger = 0) {
        check(read() == kMxtReportIdT9First + finger, "wrong touch ID");
        Message data{};
        for (auto& byte : data) byte = read();
        return data;
    }
};

void delayedDrag(Controller& chip) {
    chip.PostTouch(0, {press, 5});
    check(chip.TouchIrqPending(), "pending press cannot wake the CPU");
    chip.select(kMxtT5Start);
    check(chip.read() == kMxtReportIdT9First, "missing press ID");
    chip.BusStop(); // Reading only the ID must not consume a contact.
    check(chip.TouchIrqPending(), "ID-only read lost wake event");
    for (uint8_t x = 6; x <= 40; ++x) chip.PostTouch(0, {move, x});
    chip.PostTouch(0, {release, 40});

    chip.select(kMxtT44Start);
    check(chip.read() == 1, "T44 counted one finger more than once");
    check(chip.report() == Controller::Message{press, 5}, "drag lost its origin");
    uint8_t last = 5;
    for (;;) {
        const auto m = chip.report();
        if (m[0] == release) {
            check(last == 40 && m[1] == 40, "incomplete drag before release");
            break;
        }
        check(m[0] == move && m[1] > last && m[1] <= 40, "out of order motion");
        last = m[1];
    }
    check(chip.read() == kMxtReportIdInvalid, "stale report after release");
    chip.BusStop();
}

void repeatedTaps(Controller& chip) {
    for (uint8_t x = 1; x <= 16; ++x) {
        chip.PostTouch(0, {press, x});
        chip.PostTouch(0, {release, x});
    }
    for (uint8_t x = 1; x <= 16; ++x) {
        chip.select(kMxtT5Start);
        check(chip.report() == Controller::Message{press, x}, "lost tap");
        chip.BusStop();
        chip.select(kMxtT5Start);
        check(chip.report() == Controller::Message{release, x}, "lost lift");
        chip.BusStop();
    }
}

void interleaved(Controller& chip) {
    chip.PostTouch(0, {press, 1});
    chip.PostTouch(1, {press, 2});
    chip.PostTouch(0, {release, 1});
    chip.PostTouch(1, {release, 2});
    chip.select(kMxtT44Start);
    check(chip.read() == 2, "wrong number of active report IDs");
    for (auto status : {press, release}) {
        check(chip.report(0) == Controller::Message{status, 1}, "first finger changed");
        check(chip.report(1) == Controller::Message{status, 2}, "second finger changed");
    }
    chip.BusStop();
}

void saturated(Controller& chip) {
    for (uint8_t x = 1; x <= 200; ++x) {
        chip.PostTouch(0, {press, x});
        chip.PostTouch(0, {release, x});
    }
    uint8_t previous = 0;
    for (unsigned n = 0; n < 200; ++n) {
        chip.select(kMxtT44Start);
        if (!chip.read()) {
            chip.BusStop();
            break;
        }
        const auto down = chip.report();
        check(down[0] == press && down[1] > previous, "saturated queue reordered taps");
        check(chip.report() == Controller::Message{release, down[1]}, "unpaired tap on overflow");
        previous = down[1];
        chip.BusStop();
    }
    check(previous == 200, "lost newest contact on overflow");
}

void saturatedDrags(Controller& chip) {
    for (uint8_t x = 1; x <= 120; ++x) {
        chip.PostTouch(0, {press, x});
        for (uint8_t y = 1; y <= 30; ++y) chip.PostTouch(0, {move, x, y});
        chip.PostTouch(0, {release, x, 30});
    }
    uint8_t previous = 0;
    chip.select(kMxtT5Start);
    while (previous != 120) {
        auto m = chip.report();
        check(m[0] == press && m[1] > previous, "overflow lost a drag origin");
        previous = m[1];
        uint8_t y = 0;
        for (;;) {
            m = chip.report();
            check(m[1] == previous, "overflow crossed contacts");
            if (m[0] == release) break;
            check(m[0] == move && m[2] > y, "unordered drag after overflow");
            y = m[2];
        }
        check(y == 30 && m[2] == 30, "overflow converted a drag to a tap");
    }
    check(chip.read() == kMxtReportIdInvalid, "extra reports after overflow");
    chip.BusStop();
}
}  // namespace

int main(int argc, char** argv) {
    CerfEmulator emu({}, argc, argv);
    emu.CreateAllServices();
    Controller chip(emu);
    bool high = true;
    chip.AddChgListener([&](bool level) { high = level; });
    delayedDrag(chip);
    repeatedTaps(chip);
    interleaved(chip);
    saturated(chip);
    saturatedDrags(chip);
    check(high && !chip.TouchIrqPending(), "CHG asserted on an empty queue");
    chip.PostTouch(0, {});
    check(!chip.TouchIrqPending(), "idle REPORTALL woke the CPU");
    chip.select(kMxtT5Start);
    check(chip.report() == Controller::Message{}, "idle status report missing");
    chip.BusStop();
    std::puts("maXTouch delayed drag, repeated taps, interleaved contacts and overflow passed");
}
