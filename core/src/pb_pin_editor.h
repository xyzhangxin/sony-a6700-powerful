#ifndef PB_PIN_EDITOR_H
#define PB_PIN_EDITOR_H

#include <stdint.h>

/* PB-private, freestanding four-slot editor. No Sony model, allocator or I/O.
 *
 * OWNERSHIP / CONCURRENCY CONTRACT
 * The PB GUI domain owns exactly ONE zero-initialized pb_pin_editor slot in its
 * parent (not child) storage. All APIs and synchronous callbacks run serialized
 * on that GUI thread. This is NOT a general thread-safe API. Do not copy/reset
 * a live slot or use multiple slots to bypass single-session exclusion. The
 * parent/context must outlive child teardown and parent_resume. No child pointer
 * is retained or dereferenced here. Generation must accompany every event;
 * retain it in the adapter, never fetch a new generation for an old event.
 *
 * commit(owner, candidate) must synchronously persist AND activate all 4 ASCII
 * digits atomically: return 0 on success, nonzero with old config intact on
 * failure. It must not retain candidate (a stack snapshot), destroy the owner,
 * mutate this slot, pump GUI events or reenter callbacks. COMMITTING also rejects
 * accidental reentrant events. original is an immutable opening snapshot, not a
 * replacement for re-reading real config on parent resume.
 *
 * confirm/cancel/back only record outcome. The controller separately calls
 * request_close when its navigator can accept the request. Its synchronous void
 * callback must enqueue exactly one close for the supplied OWN screen ID, not an
 * accept/cancel code; it must not retain pointers into the child. No navigator,
 * factory, event IDs or screen registration are assumed by this header.
 *
 * Child teardown never saves/frees. The parent keeps the slot (even after a
 * close request) until matching parent_resume, which returns outcome and wipes
 * texts. A forced teardown while editing means cancellation, not acceptance.
 * Only then may the parent reuse the slot. Before freeing the parent itself,
 * the adapter must detach all event sources/child references on the GUI thread.
 * The core cannot validate a caller-provided pointer's lifetime.
 */

typedef enum pb_pin_state {
    PB_PIN_CLOSED = 0,
    PB_PIN_EDITING,
    PB_PIN_COMMITTING,
    PB_PIN_CLOSING_ACCEPTED,
    PB_PIN_CLOSING_CANCELLED
} pb_pin_state;

typedef enum pb_pin_status {
    PB_PIN_OK = 0,
    PB_PIN_REJECTED = -1,
    PB_PIN_INVALID = -2,
    PB_PIN_BUSY = -3,
    PB_PIN_SAVE_FAILED = -4,
    PB_PIN_STALE = -5,
    PB_PIN_EXHAUSTED = -6
} pb_pin_status;

#define PB_PIN_NO_SCREEN UINT32_MAX

typedef int (*pb_pin_commit_fn)(void *owner, const char candidate[5]);
typedef void (*pb_pin_close_fn)(void *controller, uint32_t own_screen_id);

typedef struct pb_pin_editor {
    uint64_t generation; /* Monotonic, including across CLOSED; never wraps. */
    char original[5];
    char draft[5];
    uint32_t own_screen_id;
    pb_pin_state state;
    uint8_t cursor; /* 0..3, left/right saturate at boundaries. */
    uint8_t committed;
    uint8_t close_requested;
    uint8_t child_alive;
    pb_pin_commit_fn commit;
    void *owner; /* PB configuration owner, never the child controller. */
} pb_pin_editor;

typedef struct pb_pin_result {
    uint64_t generation;
    uint32_t own_screen_id;
    pb_pin_state outcome; /* CLOSING_ACCEPTED or CLOSING_CANCELLED. */
    uint8_t committed;
} pb_pin_result;

static inline int pb_pin_valid(const char *pin, uint32_t bytes)
{
    uint32_t i;
    if (!pin || bytes != 5 || pin[4] != '\0') return 0;
    for (i = 0; i != 4; ++i)
        if (pin[i] < '0' || pin[i] > '9') return 0;
    return 1;
}

/* pin must point to bytes accessible bytes; exactly 5 (four digits plus NUL).
 * The caller must pass its registered private screen ID, not a result code.
 * PB_PIN_NO_SCREEN is reserved by this API; native registration legality is
 * the adapter's responsibility. A failed open leaves the complete slot intact.
 */
static inline int pb_pin_open(pb_pin_editor *s, const char *pin, uint32_t bytes,
                              uint32_t own_screen_id,
                              pb_pin_commit_fn commit, void *owner)
{
    uint32_t i;
    if (!s) return PB_PIN_INVALID;
    if (s->state != PB_PIN_CLOSED) return PB_PIN_BUSY;
    if (!pb_pin_valid(pin, bytes) || !commit || own_screen_id == PB_PIN_NO_SCREEN)
        return PB_PIN_INVALID;
    if (s->generation == UINT64_MAX) return PB_PIN_EXHAUSTED;
    ++s->generation;
    for (i = 0; i != 5; ++i) s->original[i] = s->draft[i] = pin[i];
    s->own_screen_id = own_screen_id;
    s->cursor = s->committed = s->close_requested = 0;
    s->child_alive = 1;
    s->commit = commit;
    s->owner = owner;
    s->state = PB_PIN_EDITING;
    return PB_PIN_OK;
}

static inline int pb_pin_check(const pb_pin_editor *s, uint64_t generation)
{
    if (!s) return PB_PIN_INVALID;
    if (!generation || generation != s->generation) return PB_PIN_STALE;
    return PB_PIN_OK;
}

static inline int pb_pin_editable(const pb_pin_editor *s, uint64_t generation)
{
    int r = pb_pin_check(s, generation);
    if (r) return r;
    return s->state == PB_PIN_EDITING && s->child_alive ? PB_PIN_OK : PB_PIN_REJECTED;
}

/* direction is exactly -1 (left) or +1 (right). */
static inline int pb_pin_move(pb_pin_editor *s, uint64_t generation, int direction)
{
    int r = pb_pin_editable(s, generation);
    if (r) return r;
    if (direction != -1 && direction != 1) return PB_PIN_INVALID;
    if (direction < 0 && s->cursor) --s->cursor;
    if (direction > 0 && s->cursor < 3) ++s->cursor;
    return PB_PIN_OK;
}

/* ASCII character, NOT a numeric 0..9; setter does not advance the cursor. */
static inline int pb_pin_set_digit(pb_pin_editor *s, uint64_t generation, int digit)
{
    int r = pb_pin_editable(s, generation);
    if (r) return r;
    if (digit < '0' || digit > '9') return PB_PIN_INVALID;
    s->draft[s->cursor] = (char)digit;
    return PB_PIN_OK;
}

/* direction +/-1, decimal wrap 9->0 / 0->9 within the selected slot. */
static inline int pb_pin_step_digit(pb_pin_editor *s, uint64_t generation, int direction)
{
    int r = pb_pin_editable(s, generation);
    char c;
    if (r) return r;
    if (direction != -1 && direction != 1) return PB_PIN_INVALID;
    c = s->draft[s->cursor];
    if (direction > 0) c = c == '9' ? '0' : (char)(c + 1);
    else c = c == '0' ? '9' : (char)(c - 1);
    s->draft[s->cursor] = c;
    return PB_PIN_OK;
}

static inline int pb_pin_confirm(pb_pin_editor *s, uint64_t generation)
{
    char candidate[5];
    uint32_t i;
    int saved, r = pb_pin_editable(s, generation);
    if (r) return r;
    if (!s->commit || !pb_pin_valid(s->draft, 5)) return PB_PIN_INVALID;
    for (i = 0; i != 5; ++i) candidate[i] = s->draft[i];
    s->state = PB_PIN_COMMITTING;
    saved = s->commit(s->owner, candidate);
    /* Volatile wipe so the transient stack PIN is not retained by optimization. */
    for (i = 0; i != 5; ++i) ((volatile char *)candidate)[i] = 0;
    if (saved) {
        s->state = PB_PIN_EDITING;
        return PB_PIN_SAVE_FAILED;
    }
    s->committed = 1;
    s->state = PB_PIN_CLOSING_ACCEPTED;
    return PB_PIN_OK;
}

static inline int pb_pin_cancel(pb_pin_editor *s, uint64_t generation)
{
    int r = pb_pin_editable(s, generation);
    if (r) return r;
    s->state = PB_PIN_CLOSING_CANCELLED;
    return PB_PIN_OK;
}

static inline int pb_pin_back(pb_pin_editor *s, uint64_t generation)
{
    return pb_pin_cancel(s, generation);
}

static inline int pb_pin_closing(const pb_pin_editor *s)
{
    return s->state == PB_PIN_CLOSING_ACCEPTED || s->state == PB_PIN_CLOSING_CANCELLED;
}

/* Call only when the controller can actually enqueue its navigator close.
 * Mark BEFORE the callback; duplicate/reentrant calls cannot close twice.
 * No stored callback/child reference. A failed-to-enqueue navigator is NOT an
 * acknowledged close: the adapter must not call this until ready (void ABI).
 */
static inline int pb_pin_request_close(pb_pin_editor *s, uint64_t generation,
                                       pb_pin_close_fn close, void *controller)
{
    int r = pb_pin_check(s, generation);
    if (r) return r;
    if (!pb_pin_closing(s) || s->close_requested || !s->child_alive)
        return PB_PIN_REJECTED;
    if (!close) return PB_PIN_INVALID;
    s->close_requested = 1;
    close(controller, s->own_screen_id);
    return PB_PIN_OK;
}

static inline int pb_pin_child_teardown(pb_pin_editor *s, uint64_t generation)
{
    int r = pb_pin_check(s, generation);
    if (r) return r;
    if (s->state == PB_PIN_CLOSED || s->state == PB_PIN_COMMITTING || !s->child_alive)
        return PB_PIN_REJECTED;
    s->child_alive = 0;
    if (s->state == PB_PIN_EDITING) s->state = PB_PIN_CLOSING_CANCELLED;
    return PB_PIN_OK;
}

/* Called by restored PARENT, with lifecycle's closed-screen ID (not accept/
 * cancel) and the generation retained by the parent. No child dereference.
 * A spontaneous/forced teardown also permits ack without request_close.
 * result is optional and must not alias s. Wrong/premature ack changes nothing.
 */
static inline int pb_pin_parent_resume(pb_pin_editor *s, uint64_t generation,
                                       uint32_t closed_screen_id, pb_pin_result *result)
{
    uint32_t i;
    int r = pb_pin_check(s, generation);
    if (r) return r;
    if (closed_screen_id != s->own_screen_id) return PB_PIN_INVALID;
    if (!pb_pin_closing(s) || (!s->close_requested && s->child_alive))
        return PB_PIN_REJECTED;
    if (result) {
        result->generation = s->generation;
        result->own_screen_id = s->own_screen_id;
        result->outcome = s->state;
        result->committed = s->committed;
    }
    for (i = 0; i != 5; ++i) {
        ((volatile char *)s->original)[i] = 0;
        ((volatile char *)s->draft)[i] = 0;
    }
    s->cursor = s->committed = s->close_requested = s->child_alive = 0;
    s->commit = (pb_pin_commit_fn)0;
    s->owner = (void *)0;
    s->own_screen_id = PB_PIN_NO_SCREEN;
    s->state = PB_PIN_CLOSED;
    return PB_PIN_OK;
}

#endif /* PB_PIN_EDITOR_H */
