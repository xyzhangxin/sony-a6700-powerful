#ifndef PB_CONNECTION_CONTROLS_H
#define PB_CONNECTION_CONTROLS_H

#include "pb_connection_pages.h"

typedef enum pb_connection_key {
    PB_CONNECTION_KEY_UP,
    PB_CONNECTION_KEY_DOWN,
    PB_CONNECTION_KEY_LEFT,
    PB_CONNECTION_KEY_RIGHT,
    PB_CONNECTION_KEY_ENTER,
    PB_CONNECTION_KEY_MENU
} pb_connection_key;

typedef enum pb_connection_update {
    PB_CONNECTION_UNHANDLED = 0,
    PB_CONNECTION_HANDLED,
    PB_CONNECTION_REDRAW,
    PB_CONNECTION_RETIRE_PIN,
    PB_CONNECTION_EXIT
} pb_connection_update;

/* One native host contains both the information page and its PIN child. The
 * host owns these controls on the GUI thread. Each event source must retain
 * the generation of the frame it serves, including any queued callbacks. */
typedef struct pb_connection_controls {
    pb_connection_pages pages;
    const void *host;
    uint64_t presented_generation;
    uint32_t pin_screen_id;
    uint8_t focus;
    uint8_t count;
    uint8_t retiring_pin;
    pb_connection_action actions[3];
} pb_connection_controls;

/* Call after publishing the frame, when the host has installed its handlers.
 * Every model transition disables the previous frame's handlers immediately. */
static inline int pb_connection_presented(pb_connection_controls *c, const void *host,
                                           const pb_connection_view *view)
{
    if (!host || c->host != host || !view || c->retiring_pin ||
        view->count > sizeof(c->actions) / sizeof(c->actions[0])) return PB_PIN_REJECTED;
    int rc = pb_connection_check(&c->pages, view->generation);
    if (rc) return rc;
    if (c->pages.page != view->page) return PB_PIN_REJECTED;

    if (view->generation != c->presented_generation && view->page == PB_CONNECTION_AUTO) {
        for (uint8_t i = 0; i < view->count; ++i) {
            if (view->entries[i].selected) c->focus = i;
        }
    }
    c->count = view->count;
    if (c->focus >= c->count) c->focus = 0;
    for (uint8_t i = 0; i < c->count; ++i) c->actions[i] = view->entries[i].action;
    c->presented_generation = view->generation;
    return 0;
}

static inline void pb_connection_retire_pin_request(void *context, uint32_t screen_id)
{
    pb_connection_controls *c = context;
    if (c->pin_screen_id == screen_id) c->retiring_pin = 1;
}

static inline int pb_connection_pin_key(pb_connection_controls *c, uint64_t generation,
                                         pb_connection_key key)
{
    pb_connection_pin_event event;
    int value = 0;
    switch (key) {
    case PB_CONNECTION_KEY_UP:    event = PB_CONNECTION_PIN_STEP; value = 1; break;
    case PB_CONNECTION_KEY_DOWN:  event = PB_CONNECTION_PIN_STEP; value = -1; break;
    case PB_CONNECTION_KEY_LEFT:  event = PB_CONNECTION_PIN_MOVE; value = -1; break;
    case PB_CONNECTION_KEY_RIGHT: event = PB_CONNECTION_PIN_MOVE; value = 1; break;
    case PB_CONNECTION_KEY_ENTER: event = PB_CONNECTION_PIN_ACCEPT; break;
    case PB_CONNECTION_KEY_MENU:  event = PB_CONNECTION_PIN_CANCEL; break;
    default: return PB_PIN_INVALID;
    }
    int rc = pb_connection_pin_input(&c->pages, generation, c->pin_screen_id, event, value);
    if (rc) return rc;
    if (key != PB_CONNECTION_KEY_ENTER && key != PB_CONNECTION_KEY_MENU) return PB_CONNECTION_REDRAW;
    rc = pb_connection_request_pin_close(&c->pages, generation, c->pin_screen_id,
                                         pb_connection_retire_pin_request, c);
    return rc ? rc : PB_CONNECTION_RETIRE_PIN;
}

static inline int pb_connection_control_key(pb_connection_controls *c, const void *host,
                                             uint64_t generation, pb_connection_key key)
{
    if (!host || c->host != host) return PB_CONNECTION_UNHANDLED;
    int rc = pb_connection_check(&c->pages, generation);
    if (rc) return rc;
    if (generation != c->presented_generation || c->retiring_pin) return PB_PIN_REJECTED;
    if (c->pages.page == PB_CONNECTION_PIN) return pb_connection_pin_key(c, generation, key);

    pb_connection_page previous = c->pages.page;
    switch (key) {
    case PB_CONNECTION_KEY_UP:
    case PB_CONNECTION_KEY_DOWN: {
        int step = key == PB_CONNECTION_KEY_UP ? -1 : 1;
        for (int next = c->focus + step; next >= 0 && next < c->count; next += step) {
            if (c->actions[next] == PB_CONNECTION_READ_ONLY) continue;
            c->focus = (uint8_t)next;
            return PB_CONNECTION_REDRAW;
        }
        return PB_CONNECTION_HANDLED;
    }
    case PB_CONNECTION_KEY_ENTER:
        if (c->focus >= c->count || c->actions[c->focus] == PB_CONNECTION_READ_ONLY)
            return PB_CONNECTION_HANDLED;
        rc = pb_connection_select(&c->pages, generation, c->actions[c->focus], c->pin_screen_id);
        break;
    case PB_CONNECTION_KEY_LEFT:
    case PB_CONNECTION_KEY_MENU:
        rc = pb_connection_back(&c->pages, generation);
        break;
    default:
        return PB_CONNECTION_HANDLED;
    }
    if (rc) return rc;
    c->presented_generation = 0;
    c->focus = previous == PB_CONNECTION_AUTO ? 1 : 0;
    if (c->pages.page == PB_CONNECTION_INFO) c->focus = 2;
    return c->pages.page == PB_CONNECTION_CLOSED ? PB_CONNECTION_EXIT : PB_CONNECTION_REDRAW;
}

/* A6700 2.00 ds_event IDs, after InfraInput conversion. Directional repeat
 * is intentional. Release and repeated ENTER never reach the editor. */
static inline int pb_connection_control_a6700_event(pb_connection_controls *c, const void *host,
                                                    uint64_t generation, uint32_t event_id)
{
    if (!host || c->host != host) return PB_CONNECTION_UNHANDLED;
    pb_connection_key key;
    switch (event_id) {
    case 0x02010000u: case 0x02010002u: key = PB_CONNECTION_KEY_UP; break;
    case 0x02010003u: case 0x02010005u: key = PB_CONNECTION_KEY_DOWN; break;
    case 0x02010008u:
        /* A held back key should only close one page. The PIN cursor
         * still accepts directional repeat while editing. */
        if (c->pages.page != PB_CONNECTION_PIN) return PB_CONNECTION_HANDLED;
        key = PB_CONNECTION_KEY_LEFT;
        break;
    case 0x02010006u: key = PB_CONNECTION_KEY_LEFT; break;
    case 0x02010009u: case 0x0201000bu: key = PB_CONNECTION_KEY_RIGHT; break;
    case 0x0201000cu: key = PB_CONNECTION_KEY_ENTER; break;
    case 0x0201000fu: key = PB_CONNECTION_KEY_MENU; break;
    case 0x02010001u: case 0x02010004u: case 0x02010007u: case 0x0201000au:
    case 0x0201000du: case 0x0201000eu: case 0x02010010u:
        return PB_CONNECTION_HANDLED;
    default:
        return PB_CONNECTION_UNHANDLED;
    }
    return pb_connection_control_key(c, host, generation, key);
}

/* The presenter calls this only after retiring the PIN frame and its input.
 * An unrelated native close, or the original request, cannot acknowledge it. */
static inline int pb_connection_control_pin_retired(pb_connection_controls *c, const void *host,
                                                    uint64_t generation, uint32_t screen_id)
{
    if (!host || c->host != host || !c->retiring_pin) return PB_PIN_REJECTED;
    int rc = pb_connection_pin_closed(&c->pages, generation, screen_id, 0);
    if (rc) return rc;
    c->retiring_pin = 0;
    c->presented_generation = 0;
    c->focus = 2;
    return PB_CONNECTION_REDRAW;
}

/* A native host can disappear even while editing. Retire the editor before
 * releasing ownership. Only the explicit ENTER path ever persists a draft. */
static inline int pb_connection_control_detach(pb_connection_controls *c, const void *host,
                                               uint64_t generation)
{
    if (!host || c->host != host || c->pages.generation != generation) return PB_PIN_STALE;
    if (c->pages.page == PB_CONNECTION_PIN) {
        int rc = pb_connection_pin_closed(&c->pages, generation, c->pin_screen_id, 0);
        if (rc) return rc;
    }
    while (c->pages.page != PB_CONNECTION_CLOSED) {
        int rc = pb_connection_back(&c->pages, c->pages.generation);
        if (rc) return rc;
    }
    c->presented_generation = 0;
    c->retiring_pin = c->focus = c->count = 0;
    c->host = 0;
    return 0;
}

#endif
