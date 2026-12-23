#ifndef PB_CONNECTION_PAGES_H
#define PB_CONNECTION_PAGES_H

#include "pb_pin_editor.h"

/* A PowerBox-owned page model. The native adapter presents these pages and
 * supplies the rendered generation with each event. IP and port are read-only. */
typedef enum pb_connection_page {
    PB_CONNECTION_CLOSED = 0,
    PB_CONNECTION_MANAGEMENT,
    PB_CONNECTION_INFO,
    PB_CONNECTION_PIN,
    PB_CONNECTION_AUTO
} pb_connection_page;

typedef enum pb_connection_action {
    PB_CONNECTION_READ_ONLY = 0,
    PB_CONNECTION_OPEN_INFO,
    PB_CONNECTION_OPEN_AUTO,
    PB_CONNECTION_OPEN_PIN,
    PB_CONNECTION_AUTO_OFF,
    PB_CONNECTION_AUTO_ALWAYS,
    PB_CONNECTION_AUTO_IDLE
} pb_connection_action;

typedef enum pb_connection_pin_event {
    PB_CONNECTION_PIN_MOVE,
    PB_CONNECTION_PIN_STEP,
    PB_CONNECTION_PIN_DIGIT,
    PB_CONNECTION_PIN_ACCEPT,
    PB_CONNECTION_PIN_CANCEL
} pb_connection_pin_event;

typedef struct pb_connection_status {
    char ip[16];
    char pin[5];
    uint16_t port;
    uint8_t policy;
} pb_connection_status;

typedef int (*pb_connection_read_fn)(void *owner, pb_connection_page page,
                                     pb_connection_status *status);
typedef int (*pb_connection_policy_fn)(void *owner, uint8_t policy);

typedef struct pb_connection_pages {
    uint64_t generation;
    pb_connection_page page;
    pb_pin_editor pin;
    pb_connection_read_fn read;
    pb_connection_policy_fn set_policy;
    pb_pin_commit_fn set_pin;
    void *owner;
} pb_connection_pages;

typedef struct pb_connection_entry {
    const char *label;
    const char *text;
    uint16_t number;
    pb_connection_action action;
    uint8_t selected;
} pb_connection_entry;

typedef struct pb_connection_view {
    uint64_t generation;
    const char *title;
    pb_connection_page page;
    uint8_t count;
    pb_connection_entry entries[3];
    pb_connection_status status;
    char digits[5];
    uint8_t cursor;
    uint8_t closing;
} pb_connection_view;

static inline const char *pb_connection_policy_label(uint8_t policy)
{
    static const char *const names[] = {"关闭", "始终连接", "10分钟后断开"};
    return policy < sizeof(names) / sizeof(names[0]) ? names[policy] : 0;
}

static inline void pb_connection_change_page(pb_connection_pages *s, pb_connection_page page)
{
    ++s->generation;
    s->page = page;
}

static inline void pb_connection_wipe_pin(char pin[5])
{
    for (uint32_t i = 0; i < 5; ++i) ((volatile char *)pin)[i] = 0;
}

static inline int pb_connection_open(pb_connection_pages *s, pb_connection_read_fn read,
                                      pb_connection_policy_fn set_policy, pb_pin_commit_fn set_pin,
                                      void *owner)
{
    if (!s || !read || !set_policy || !set_pin) return PB_PIN_INVALID;
    if (s->page != PB_CONNECTION_CLOSED) return PB_PIN_BUSY;
    if (s->generation > UINT64_MAX - 2) return PB_PIN_EXHAUSTED;
    s->read = read;
    s->set_policy = set_policy;
    s->set_pin = set_pin;
    s->owner = owner;
    pb_connection_change_page(s, PB_CONNECTION_MANAGEMENT);
    return PB_PIN_OK;
}

static inline int pb_connection_check(const pb_connection_pages *s, uint64_t generation)
{
    if (!s) return PB_PIN_INVALID;
    if (!generation || generation != s->generation) return PB_PIN_STALE;
    return s->page == PB_CONNECTION_CLOSED ? PB_PIN_REJECTED : PB_PIN_OK;
}

static inline int pb_connection_select(pb_connection_pages *s, uint64_t generation,
                                        pb_connection_action action, uint32_t pin_screen_id)
{
    int rc = pb_connection_check(s, generation);
    if (rc) return rc;
    switch (s->page) {
    case PB_CONNECTION_MANAGEMENT:
        /* Keep enough generations to return through management and exit. */
        if (s->generation > UINT64_MAX - 3) return PB_PIN_EXHAUSTED;
        if (action == PB_CONNECTION_OPEN_INFO) {
            pb_connection_change_page(s, PB_CONNECTION_INFO);
            return PB_PIN_OK;
        }
        if (action == PB_CONNECTION_OPEN_AUTO) {
            pb_connection_change_page(s, PB_CONNECTION_AUTO);
            return PB_PIN_OK;
        }
        break;
    case PB_CONNECTION_INFO:
        if (action == PB_CONNECTION_OPEN_PIN) {
            /* The PIN child also has to retire before its parent can return. */
            if (s->generation > UINT64_MAX - 4) return PB_PIN_EXHAUSTED;
            pb_connection_status status = {0};
            rc = s->read(s->owner, PB_CONNECTION_PIN, &status);
            if (!rc) rc = pb_pin_open(&s->pin, status.pin, sizeof(status.pin), pin_screen_id,
                                      s->set_pin, s->owner);
            pb_connection_wipe_pin(status.pin);
            if (!rc) pb_connection_change_page(s, PB_CONNECTION_PIN);
            return rc;
        }
        break;
    case PB_CONNECTION_AUTO:
        if (action >= PB_CONNECTION_AUTO_OFF && action <= PB_CONNECTION_AUTO_IDLE) {
            rc = s->set_policy(s->owner, (uint8_t)(action - PB_CONNECTION_AUTO_OFF));
            if (!rc) pb_connection_change_page(s, PB_CONNECTION_MANAGEMENT);
            return rc;
        }
        break;
    default:
        break;
    }
    return PB_PIN_REJECTED;
}

static inline int pb_connection_back(pb_connection_pages *s, uint64_t generation)
{
    int rc = pb_connection_check(s, generation);
    if (rc) return rc;
    if (s->page == PB_CONNECTION_PIN) return pb_pin_back(&s->pin, s->pin.generation);
    if (s->page == PB_CONNECTION_MANAGEMENT) {
        s->read = 0;
        s->set_policy = 0;
        s->set_pin = 0;
        s->owner = 0;
        pb_connection_change_page(s, PB_CONNECTION_CLOSED);
    } else {
        pb_connection_change_page(s, PB_CONNECTION_MANAGEMENT);
    }
    return PB_PIN_OK;
}

static inline int pb_connection_pin_check(const pb_connection_pages *s, uint64_t generation,
                                          uint32_t screen_id)
{
    int rc = pb_connection_check(s, generation);
    if (rc) return rc;
    return s->page == PB_CONNECTION_PIN && s->pin.own_screen_id == screen_id ?
           PB_PIN_OK : PB_PIN_REJECTED;
}

static inline int pb_connection_pin_input(pb_connection_pages *s, uint64_t generation,
                                          uint32_t screen_id, pb_connection_pin_event event,
                                          int value)
{
    int rc = pb_connection_pin_check(s, generation, screen_id);
    if (rc) return rc;
    uint64_t pin_generation = s->pin.generation;
    switch (event) {
    case PB_CONNECTION_PIN_MOVE: return pb_pin_move(&s->pin, pin_generation, value);
    case PB_CONNECTION_PIN_STEP: return pb_pin_step_digit(&s->pin, pin_generation, value);
    case PB_CONNECTION_PIN_DIGIT: return pb_pin_set_digit(&s->pin, pin_generation, value);
    case PB_CONNECTION_PIN_ACCEPT: return pb_pin_confirm(&s->pin, pin_generation);
    case PB_CONNECTION_PIN_CANCEL: return pb_pin_cancel(&s->pin, pin_generation);
    default: return PB_PIN_INVALID;
    }
}

static inline int pb_connection_request_pin_close(pb_connection_pages *s, uint64_t generation,
                                                  uint32_t screen_id, pb_pin_close_fn close,
                                                  void *controller)
{
    int rc = pb_connection_pin_check(s, generation, screen_id);
    if (rc) return rc;
    return pb_pin_request_close(&s->pin, s->pin.generation, close, controller);
}

/* Only call on verified child retirement and parent restoration. A native
 * close request by itself is not proof that either lifecycle step happened. */
static inline int pb_connection_pin_closed(pb_connection_pages *s, uint64_t generation,
                                             uint32_t screen_id, pb_pin_result *result)
{
    int rc = pb_connection_pin_check(s, generation, screen_id);
    if (rc) return rc;
    if (s->pin.child_alive) {
        rc = pb_pin_child_teardown(&s->pin, s->pin.generation);
        if (rc) return rc;
    }
    rc = pb_pin_parent_resume(&s->pin, s->pin.generation, screen_id, result);
    if (!rc) pb_connection_change_page(s, PB_CONNECTION_INFO);
    return rc;
}

/* The view and all borrowed pointers into it stay together until rendering
 * ends. Clearing the view between frames prevents a closed PIN page leaving
 * old digits in the next rendered snapshot. */
static inline int pb_connection_view_read(const pb_connection_pages *s, pb_connection_view *v)
{
    if (!s || !v) return PB_PIN_INVALID;
    *v = (pb_connection_view){0};
    v->generation = s->generation;
    v->page = s->page;
    if (s->page == PB_CONNECTION_PIN) {
        v->title = "查看或修改 PIN";
        for (uint32_t i = 0; i < sizeof(v->digits); ++i) v->digits[i] = s->pin.draft[i];
        v->cursor = s->pin.cursor;
        v->closing = pb_pin_closing(&s->pin);
        return PB_PIN_OK;
    }
    if (s->page == PB_CONNECTION_CLOSED) return PB_PIN_REJECTED;
    int rc = s->read(s->owner, s->page, &v->status);
    pb_connection_wipe_pin(v->status.pin);
    if (rc) return rc;
    const char *policy = pb_connection_policy_label(v->status.policy);
    if (!policy) return PB_PIN_INVALID;
    switch (s->page) {
    case PB_CONNECTION_MANAGEMENT:
        v->title = "连接管理";
        v->entries[0] = (pb_connection_entry){.label = "连接信息", .action = PB_CONNECTION_OPEN_INFO};
        v->entries[1] = (pb_connection_entry){.label = "自动连接", .text = policy,
                                               .action = PB_CONNECTION_OPEN_AUTO};
        v->count = 2;
        break;
    case PB_CONNECTION_INFO:
        v->title = "连接信息";
        v->entries[0] = (pb_connection_entry){.label = "IP 地址", .text = v->status.ip};
        v->entries[1] = (pb_connection_entry){.label = "端口", .number = v->status.port};
        v->entries[2] = (pb_connection_entry){.label = "查看 PIN", .action = PB_CONNECTION_OPEN_PIN};
        v->count = 3;
        break;
    case PB_CONNECTION_AUTO:
        v->title = "自动连接";
        for (uint8_t i = 0; i < 3; ++i) {
            v->entries[i] = (pb_connection_entry){.label = pb_connection_policy_label(i),
                                                   .action = (pb_connection_action)(PB_CONNECTION_AUTO_OFF + i),
                                                   .selected = v->status.policy == i};
        }
        v->count = 3;
        break;
    default:
        return PB_PIN_INVALID;
    }
    return PB_PIN_OK;
}

#endif
