// SPDX-License-Identifier: MIT
// Test the phone view and virtual-time queue from an applied QEMU build.
#import <AppKit/AppKit.h>
#include <assert.h>

#define CLAMP(v, lo, hi) MIN(MAX(v, lo), hi)
#define DIV_ROUND_UP(a, b) (((a) + (b) - 1) / (b))
#define SCALE_MS 1000000LL
typedef int QEMUTimer, QEMUBH, QemuMutex, InputButton;
enum { INPUT_BUTTON_LEFT, INPUT_BUTTON_RIGHT, INPUT_BUTTON_MIDDLE, INPUT_AXIS_X,
       INPUT_AXIS_Y, KEY_F12, QEMU_CLOCK_VIRTUAL, INPUT_EVENT_ABS_MAX = 32767 };
static struct { int con; } dcl = { 1 };
static bool phone_touchscreen = true, lumia800_touchscreen, qcdx_touchscreen;
static bool retail_phone_navigation;
static int64_t now = 1, deadline;
static int64_t qemu_clock_get_ns(int clock) { return now; }
static void timer_mod_ns(QEMUTimer *t, int64_t when) { deadline = when; }
static void qemu_bh_schedule(QEMUBH *bh) {}
static void qemu_mutex_lock(QemuMutex *m) { assert(!*m); *m = 1; }
static void qemu_mutex_unlock(QemuMutex *m) { assert(*m); *m = 0; }
static void qemu_input_queue_rel(int con, int axis, int value) { abort(); }
static void qemu_input_event_send_key_linux(void *con, int key, bool down) { abort(); }
static void qemu_input_event_send_key_delay(int delay) { abort(); }
static void qemu_input_queue_abs(int con, int axis, int value, int lo, int hi);
static void qemu_input_queue_btn(int con, int button, bool down);
static void qemu_input_event_sync(void);

#include "phone_queue.inc"

typedef struct {
    int x, y;
    bool edge, held;
    int64_t time;
} Sample;
static Sample sample, events[COCOA_INPUT_QUEUE_SIZE * 8];
static unsigned count;

static void qemu_input_queue_abs(int con, int axis, int value, int lo, int hi)
{
    assert(!lo && hi == INPUT_EVENT_ABS_MAX && value >= 0 && value <= hi);
    if (axis == INPUT_AXIS_X) {
        sample.x = value * 479 / hi;
    } else {
        assert(axis == INPUT_AXIS_Y);
        sample.y = value * 799 / hi;
    }
}

static void qemu_input_queue_btn(int con, int button, bool down)
{
    assert(button == INPUT_BUTTON_LEFT && down != sample.held);
    sample.edge = true;
    sample.held = down;
}

static void qemu_input_event_sync(void)
{
    assert(count < sizeof(events) / sizeof(*events));
    assert(sample.edge || sample.held);
    sample.time = now;
    events[count++] = sample;
    sample.edge = false;
}

// Advance only the guest clock. A busy host can deliver a complete sequence
// of events before the first guest timer runs.
static void drain(void)
{
    while (cocoa_input_count) {
        deadline = 0;
        cocoa_input_bh_cb(NULL);
        assert(!cocoa_input_lock);
        if (cocoa_input_count) {
            assert(deadline > now);
            now = deadline;
        }
    }
    assert(!sample.held);
    now += 500 * SCALE_MS;
}

@interface Pointer : NSObject
@property NSPoint locationInWindow;
@property CGFloat scrollingDeltaX, scrollingDeltaY;
@property NSEventPhase phase, momentumPhase;
@end
@implementation Pointer
- (BOOL)hasPreciseScrollingDeltas { return YES; }
- (id)window { return self; }
@end

@interface PhoneView : NSView {
    BOOL isAbsoluteEnabled, isMouseGrabbed, phonePressed, phoneScrolling, phoneReleasePending;
    NSPoint phonePoint, phoneOrigin;
    NSTimeInterval phoneMoveTime;
    NSUInteger phoneAction;
    id phoneActivity;
    NSSize screen;
}
@end
@implementation PhoneView
- (instancetype)init
{
    if ((self = [super initWithFrame:NSMakeRect(0, 0, 240, 400)])) {
        isAbsoluteEnabled = YES;
        screen = NSMakeSize(480, 800);
        self.bounds = NSMakeRect(0, 0, 480, 800);
    }
    return self;
}
- (NSPoint)convertPoint:(NSPoint)p fromView:(NSView *)view { return p; }
- (void)grabMouse { abort(); }
- (void)ungrabMouse { abort(); }
#include "phone_view.inc"
@end

static void check_focus(PhoneView *view, Pointer *p)
{
    NSEvent *event = (id)p;
    count = 0;
    p.locationInWindow = NSMakePoint(390, 380);
    [view mouseDown:event];
    p.locationInWindow = NSMakePoint(366, 380);
    [view mouseDragged:event];
    [view phoneFocusLost];
    // A genuine drag continues past the first missing-up deadline.
    for (int i = 0; i < 3; i++) {
        [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.05]];
        p.locationInWindow = NSMakePoint(320 - i * 100, 380);
        [view mouseDragged:event];
    }
    p.locationInWindow = NSMakePoint(55, 380);
    [view mouseUp:event];
    drain();
    assert(count >= 4 && events[0].held && events[0].x == 390);
    assert(events[count - 2].x == 55 && events[count - 1].x == 55);
    for (unsigned i = 1; i < count; i++) {
        assert(events[i].edge == (i == count - 1));
    }

    // Missing mouseUp must still release the contact.
    count = 0;
    [view mouseDown:event];
    [view phoneFocusLost];
    [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.20]];
    drain();
    assert(count == 2 && events[0].held && !events[1].held);

    // A pending release must not interrupt the next press.
    count = 0;
    [view mouseDown:event];
    [view phoneFocusLost];
    [view mouseUp:event];
    [view mouseDown:event];
    [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.20]];
    p.locationInWindow = NSMakePoint(390, 380);
    [view mouseUp:event];
    drain();
    assert(count >= 6 && events[count - 1].x == 390);
}

static void check_clicks(PhoneView *view, Pointer *p)
{
    NSEvent *event = (id)p;
    assert([view acceptsFirstMouse:event]);
    p.locationInWindow = NSMakePoint(56, 235);
    count = 0;
    for (int i = 0; i < 32; i++) {
        [view mouseDown:event];
        [view mouseUp:event];
    }
    drain();
    assert(count == 64);
    for (unsigned i = 0; i < count; i++) {
        Sample s = events[i];
        assert(s.edge && s.held == !(i & 1) && s.x == 56 && s.y == 565);
        int press = lumia800_touchscreen ? 18 : 24;
        int gap = s.held ? (lumia800_touchscreen ? 12 : 8) : press;
        assert(!i || s.time - events[i - 1].time == gap * SCALE_MS);
    }

    // AppKit may omit every mouseDragged between a down and a distant up.
    count = 0;
    [view mouseDown:event];
    [view mouseExited:event];
    p.locationInWindow = NSMakePoint(490, 235);
    [view mouseUp:event];
    drain();
    assert(count >= 4 && events[1].x == (lumia800_touchscreen ? 80 : 112));
    assert(events[count - 2].x == 479);
    assert(!events[count - 1].held && events[count - 1].x == 479);

    // Fill the queue behind a down that has already reached the guest.
    count = 0;
    for (int i = 1; i <= 80; i++) {
        p.locationInWindow = NSMakePoint(i, 100);
        [view mouseDown:event];
        if (i == 1) {
            cocoa_input_bh_cb(NULL);
        }
        p.locationInWindow = NSMakePoint(i, 260);
        [view mouseDragged:event];
        [view mouseUp:event];
    }
    drain();
    assert(events[0].x == 1 && events[count - 1].x == 80);
    int contact = 0;
    for (unsigned i = 0; i < count; i++) {
        Sample s = events[i];
        if (s.held && s.edge) {
            assert(s.x > contact && s.y == 700);
            contact = s.x;
        }
        assert(s.x == contact && (s.held || s.y == 540));
    }
}

// Reverse while the guest is slower than AppKit. A later sample should
// replace a queued move, without replaying the old route after mouseUp.
static void check_reversal(PhoneView *view, Pointer *p)
{
    NSEvent *event = (id)p;
    count = 0;
    p.locationInWindow = NSMakePoint(380, 380);
    [view mouseDown:event];
    cocoa_input_bh_cb(NULL);
    assert(count == 1 && events[0].held);
    for (int i = 1; i <= 248; i++) {
        now += SCALE_MS;
        p.locationInWindow = NSMakePoint(132 + 2 * abs(i - 124), 380);
        [view mouseDragged:event];
        cocoa_input_bh_cb(NULL);
        assert(cocoa_input_count <= 1);
    }
    int64_t lifted = now;
    [view mouseUp:event];
    drain();
    int left = 380;
    for (unsigned i = 1; i + 1 < count; i++) {
        assert(!events[i].edge && events[i].held && events[i].y == 420);
        left = MIN(left, events[i].x);
    }
    assert(left >= 132 && left <= 164);
    assert(events[count - 2].x == 380 && events[count - 1].x == 380);
    assert(events[count - 1].time - lifted <= 24 * SCALE_MS);
}

// Positions and distances are in guest pixels. The test window is half size.
static void check_pan(PhoneView *view, Pointer *p, int x, int y,
                      int dx, int dy, int packets)
{
    NSEvent *event = (id)p;
    count = 0;
    p.locationInWindow = NSMakePoint(x, 800 - y);
    p.scrollingDeltaX = dx * .5 / packets;
    p.scrollingDeltaY = dy * .5 / packets;
    for (int i = 0; i < packets; i++) {
        p.phase = i ? NSEventPhaseChanged : NSEventPhaseBegan;
        [view scrollWheel:event];
    }
    p.phase = NSEventPhaseEnded;
    [view scrollWheel:event];
    drain();
    assert(count >= 4);
    assert(events[count - 1].x - events[0].x == dx);
    assert(events[count - 1].y - events[0].y == dy);
}

// A change of direction must not send the pointer back toward mouseDown.
static void check_turn(void)
{
    CocoaPointerEvent start = { .x = 200, .y = 250, .has_btn = true };
    CocoaPointerEvent early = { .x = 218, .y = 266 };
    CocoaPointerEvent target = { .x = 224, .y = 390 };
    assert(!cocoa_phone_sample(&start));
    assert(!cocoa_phone_sample(&early));
    assert(cocoa_phone_sample(&target));
    assert(target.x >= early.x && target.x <= 224 && target.y == 274);
}

static void check_page_pan(PhoneView *view, Pointer *p)
{
    NSEvent *event = (id)p;
    for (int sign = -1; sign <= 1; sign += 2) {
        int x = sign < 0 ? 390 : 65;
        check_pan(view, p, x, 420, sign * 336, 0, 1);
        assert(events[0].x == x);
        if (lumia800_touchscreen) {
            assert(count == 7 && events[1].x == x + sign * 24);
            assert(events[2].x == x + sign * 68);
            assert(events[2].time - events[1].time == 16 * SCALE_MS);
            check_pan(view, p, 235, 400, 0, sign * 336, 1);
            assert(events[1].y == 400 + sign * 24);
            assert(events[2].time - events[1].time == 20 * SCALE_MS);
            assert(events[3].time - events[2].time == 16 * SCALE_MS);
            continue;
        }
        assert(count == 4 && events[1].x == x + sign * 56);
        assert(events[2].time - events[1].time == 16 * SCALE_MS);

        // A slow start can reach the phone before AppKit coalesces the rest.
        count = 0;
        p.locationInWindow = NSMakePoint(x, 380);
        [view mouseDown:event];
        cocoa_input_bh_cb(NULL);
        now += 20 * SCALE_MS;
        p.locationInWindow = NSMakePoint(x + sign * 52, 380);
        [view mouseDragged:event];
        cocoa_input_bh_cb(NULL);
        assert(count == 2 && events[1].x == x + sign * 52);
        p.locationInWindow = NSMakePoint(x + sign * 336, 380);
        [view mouseUp:event];
        drain();
        assert(count == 5 && events[2].x == x + sign * 56);
        assert(events[3].x == x + sign * 336 && !events[4].held);
        check_pan(view, p, 235, 400, 0, sign * 336, 1);
        assert(count == 4 && events[1].y == 400 + sign * 24);
    }
}

// At half size a short scroll over the keypad must not create a press.
// When the next packet crosses the threshold the full delta still applies.
static void check_small_scroll(PhoneView *view, Pointer *p)
{
    NSEvent *event = (id)p;
    p.locationInWindow = NSMakePoint(230, 400);
    for (int h = 0; h < 2; h++) {
        int span = h ? 60 : 48;
        for (int sign = -1; sign <= 1; sign += 2) {
            for (int phased = 0; phased <= 1; phased++) {
                int single = h ? 112 : 96;
                count = 0;
                p.phase = phased ? NSEventPhaseBegan : NSEventPhaseNone;
                p.scrollingDeltaX = h ? sign * (single / 2 - 1) : 0;
                p.scrollingDeltaY = h ? 0 : sign * (single / 2 - 1);
                [view scrollWheel:event];
                p.phase = phased ? NSEventPhaseChanged : NSEventPhaseNone;
                p.scrollingDeltaX = p.scrollingDeltaY = 0;
                [view scrollWheel:event];
                [view endPhoneTouch];
                assert(!cocoa_input_count);

                p.phase = phased ? NSEventPhaseBegan : NSEventPhaseNone;
                p.scrollingDeltaX = h ? sign * (span / 2 - 1) : 0;
                p.scrollingDeltaY = h ? 0 : sign * (span / 2 - 1);
                [view scrollWheel:event];
                assert(!cocoa_input_count);
                p.phase = phased ? NSEventPhaseChanged : NSEventPhaseNone;
                p.scrollingDeltaX = h ? sign : 0;
                p.scrollingDeltaY = h ? 0 : sign;
                [view scrollWheel:event];
                assert(cocoa_input_count == 2);
                [view endPhoneTouch];
                drain();
                assert(count >= 4 && !events[count - 1].held);
                assert(events[count - 1].x - events[0].x == (h ? sign * span : 0));
                assert(events[count - 1].y - events[0].y == (h ? 0 : sign * span));
            }
        }
    }

    // A click-and-drag is independent of the wheel thresholds.
    count = 0;
    [view mouseDown:event];
    p.locationInWindow = NSMakePoint(247, 400);
    [view mouseDragged:event];
    [view mouseUp:event];
    drain();
    assert(count == 3 && events[0].x == 230);
    assert(events[1].x == 247 && events[1].held && !events[2].held);
}

// With the host and guest clocks apart, the guest can still be playing
// the last samples of a drag when the user has already paused and lifted.
static void check_list_pause(PhoneView *view, Pointer *p)
{
    NSEvent *event = (id)p;
    for (int paused = 0; paused < 2; paused++) {
        count = 0;
        p.locationInWindow = NSMakePoint(235, 156);
        [view mouseDown:event];
        p.locationInWindow = NSMakePoint(235, 270);
        [view mouseDragged:event];
        if (paused) {
            [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.15]];
        }
        [view mouseUp:event];
        drain();
        assert(count >= 4 && !events[count - 1].held);
        assert(events[0].y == 644 && events[count - 2].y == 530);
        int first = lumia800_touchscreen ? 20 : 16;
        assert(events[2].time - events[1].time == first * SCALE_MS);
        int gap = lumia800_touchscreen ? (paused ? 112 : 6) : 4;
        assert(events[count - 1].time - events[count - 2].time == gap * SCALE_MS);
    }
}

static void check_scroll_focus(PhoneView *view, Pointer *p)
{
    NSEvent *event = (id)p;

    // AppKit can send a full 336-pixel scroll to the same view even
    // though the window resigns key after the first 96 pixels.
    for (int leaving = 0; leaving <= 1; leaving++) {
        count = 0;
        p.locationInWindow = NSMakePoint(235, 156);
        p.scrollingDeltaX = 0;
        p.scrollingDeltaY = -12;
        for (int i = 0; i < 14; i++) {
            p.phase = i ? NSEventPhaseChanged : NSEventPhaseBegan;
            [view scrollWheel:event];
            if (i == 3) {
                if (leaving) {
                    [view mouseExited:event];
                } else {
                    [view phoneFocusLost];
                }
            }
            now += 18 * SCALE_MS;
            cocoa_input_bh_cb(NULL);
        }
        p.phase = NSEventPhaseEnded;
        [view scrollWheel:event];
        drain();
        assert(count >= 4 && events[0].y == 644 && events[0].held);
        assert(events[count - 1].y == 308 && !events[count - 1].held);
        for (unsigned i = 1; i + 1 < count; i++) {
            assert(!events[i].edge && events[i].held);
            assert(events[i].y <= events[i - 1].y);
        }
        // A real end packet must retain a fast flick's normal release gap.
        assert(events[count - 1].time - events[count - 2].time <= 18 * SCALE_MS);
    }

    // A missing end must still time out after the last continuation.
    count = 0;
    p.phase = NSEventPhaseBegan;
    p.scrollingDeltaY = -57;
    [view scrollWheel:event];
    [view phoneFocusLost];
    [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.09]];
    p.phase = NSEventPhaseChanged;
    p.scrollingDeltaY = -10;
    [view scrollWheel:event];
    [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.09]];
    assert(cocoa_input_count == 2);
    [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.15]];
    drain();
    assert(events[count - 1].y == 510 && !events[count - 1].held);
    assert(events[count - 1].time - events[count - 2].time >= 112 * SCALE_MS);
}

static void check_scroll(PhoneView *view, Pointer *p)
{
    NSEvent *event = (id)p;
    const int insets[] = { 3, 80 };
    for (int j = 0; j < 2; j++) {
        int inset = insets[j];
        for (int n = 1; n <= 19; n += 18) {
            check_pan(view, p, inset, 410, -114, 0, n);
            check_pan(view, p, 480 - inset, 410, 114, 0, n);
            check_pan(view, p, 235, inset, 0, -114, n);
            check_pan(view, p, 235, 800 - inset, 0, 114, n);
        }
    }
    count = 0;
    p.phase = NSEventPhaseNone;
    p.locationInWindow = NSMakePoint(235, 390);
    p.scrollingDeltaY = 3;
    [view scrollWheel:event];
    [view phoneFocusLost];
    assert(!cocoa_input_count);
    p.scrollingDeltaY = 57;
    p.phase = NSEventPhaseBegan;
    [view scrollWheel:event];
    [view phoneFocusLost];
    [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.22]];
    drain();
    assert(count >= 4 && !events[count - 1].held);

    count = 0;
    p.phase = NSEventPhaseNone;
    [view scrollWheel:event];
    [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.25]];
    drain();
    assert(count >= 4 && events[count - 1].time - events[count - 2].time >= 112 * SCALE_MS);
    p.momentumPhase = NSEventPhaseChanged;
    [view scrollWheel:event];
    p.momentumPhase = NSEventPhaseNone;
    assert(!cocoa_input_count);
}

static void check_scroll_handoff(PhoneView *view, Pointer *p)
{
    NSEvent *event = (id)p;
    p.locationInWindow = NSMakePoint(235, 390);
    p.phase = NSEventPhaseNone;
    p.scrollingDeltaX = 0;
    p.scrollingDeltaY = 13;
    // Each gesture is below the pan threshold. Joining them would tap or pan.
    [view scrollWheel:event];
    [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.22]];
    [view scrollWheel:event];
    assert(!cocoa_input_count);
    [view endPhoneTouch];

    count = 0;
    p.scrollingDeltaY = 57;
    [view scrollWheel:event];
    // A real press supersedes the pending lift. Neither inertia nor the old
    // timeout may end the physical contact, even if it is held motionless.
    p.locationInWindow = NSMakePoint(75, 380);
    [view mouseDown:event];
    p.momentumPhase = NSEventPhaseChanged;
    [view scrollWheel:event];
    p.momentumPhase = NSEventPhaseNone;
    [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.22]];
    p.locationInWindow = NSMakePoint(390, 380);
    [view mouseUp:event];
    drain();
    unsigned transitions = 0;
    for (unsigned i = 0; i < count; i++) {
        Sample s = events[i];
        if (!s.edge) continue;
        const int x[] = {235, 235, 75, 390};
        const int y[] = {410, 524, 420, 420};
        assert(transitions < 4 && s.x == x[transitions] && s.y == y[transitions]);
        transitions++;
    }
    assert(transitions == 4);
}

static void check_left_margin(PhoneView *view, Pointer *p)
{
    NSEvent *event = (id)p;
    p.locationInWindow = NSMakePoint(8, 390);
    count = 0;
    [view mouseDown:event];
    [view mouseUp:event];
    drain();
    assert(count == 2 && events[0].x == 8 && events[1].x == 8);

    p.locationInWindow = NSMakePoint(8, 390);
    count = 0;
    [view mouseDown:event];
    p.locationInWindow = NSMakePoint(344, 390);
    [view mouseDragged:event];
    [view mouseUp:event];
    drain();
    assert(events[0].x == 8 && events[count - 1].x == 344);

    int origin = retail_phone_navigation ? 8 : 24;
    check_pan(view, p, 8, 410, 0, 114, 1);
    assert(events[0].x == origin);
    check_pan(view, p, 8, 410, 336, 0, 1);
    assert(events[0].x == origin);
    check_pan(view, p, 26, 410, 0, 114, 19);
    assert(events[0].x == 26);
}

int main(void)
{
    @autoreleasepool {
        cocoa_locks_initialized = true;
        PhoneView *view = [PhoneView new];
        Pointer *p = [Pointer new];
        for (int device = 0; device < 3; device++) {
            lumia800_touchscreen = device == 0;
            qcdx_touchscreen = !lumia800_touchscreen;
            retail_phone_navigation = device != 2;
            check_focus(view, p);
            check_clicks(view, p);
            check_reversal(view, p);
            check_turn();
            check_page_pan(view, p);
            check_small_scroll(view, p);
            check_list_pause(view, p);
            check_scroll_focus(view, p);
            check_scroll(view, p);
            check_scroll_handoff(view, p);
            check_left_margin(view, p);
        }
        [NSObject cancelPreviousPerformRequestsWithTarget:view];
        [view endPhoneActivity];
        [view release];
        [p release];
        puts("Cocoa preserves scroll origin across focus loss and pointer exit");
        puts("Cocoa preserves a continuing drag on focus loss and releases abandoned contacts");
        puts("Cocoa clicks, coalesced drags, queue overflow and precise scrolling passed");
        puts("Cocoa reversals, independent small gestures and scroll-to-drag handoff passed");
    }
}
