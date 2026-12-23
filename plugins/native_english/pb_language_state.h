#ifndef PB_LANGUAGE_STATE_H
#define PB_LANGUAGE_STATE_H

/* ILCE-6700 2.00, setting_language. Offline policy only.
 * The caller must obtain two successful independent Backup reads between
 * fresh, verified snapshots of the live selection and camera idle state.
 * Never infer saved language from the adjacent model word. No setter. */
struct pb_language_observation {
    unsigned verified, idle_before, idle_after;
    unsigned current_before, saved_first, saved_second, current_after;
};

static int pb_language_can_remove(const struct pb_language_observation *s) {
    const unsigned simplified_chinese = 25u;
    return s && s->verified == 1u &&
           s->idle_before == 1u && s->idle_after == 1u &&
           s->current_before == simplified_chinese &&
           s->saved_first == simplified_chinese &&
           s->saved_second == simplified_chinese &&
           s->current_after == simplified_chinese;
}
#endif
