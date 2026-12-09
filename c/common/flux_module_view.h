/* Capability-gated portable module UI/actions with NO loader ABI change.
 *
 * K6M ABI1 level 6+ offers a six-line native monochrome module display.
 * UV-21 U2M ABI2 level 1 has only serial say() in its API; there is no
 * native UI callback and no key callback yet. Never index fields that
 * don't exist on a target, invent a framebuffer, or touch display GPIO.
 * Caller always uses the shared say() prefix for portable telemetry.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_MODULE_VIEW_H
#define FLUX_MODULE_VIEW_H
#include "flux_module_port.h"

static inline int flux_module_view_available(const radio_api_t *api)
{
#if defined(FLUX_MODULE_TARGET_K6)
    if (!api || api->abi != KM_ABI || api->level < 6)
        return 0;
    const k6_api_t *k6 = (const k6_api_t *)api;
    return k6->lcd_text && k6->lcd_bar && k6->lcd_flush;
#else
    (void)api;
    return 0;
#endif
}

static inline void flux_module_view_title(const radio_api_t *api,
                                           const char *title)
{
#if defined(FLUX_MODULE_TARGET_K6)
    if (flux_module_view_available(api))
        ((const k6_api_t *)api)->lcd_text(0, title);
#else
    (void)api; (void)title;
#endif
}

static inline void flux_module_view_line(const radio_api_t *api,
                                          unsigned line, const char *value)
{
#if defined(FLUX_MODULE_TARGET_K6)
    if (line >= 1 && line <= 5 && flux_module_view_available(api))
        ((const k6_api_t *)api)->lcd_text((int)line, value);
#else
    (void)api; (void)line; (void)value;
#endif
}

static inline void flux_module_view_progress(const radio_api_t *api,
                                              unsigned done, unsigned total)
{
#if defined(FLUX_MODULE_TARGET_K6)
    if (total && done <= total && flux_module_view_available(api))
        ((const k6_api_t *)api)->lcd_bar(1, done, total);
#else
    (void)api; (void)done; (void)total;
#endif
}

static inline int flux_module_view_flush(const radio_api_t *api)
{
#if defined(FLUX_MODULE_TARGET_K6)
    if (flux_module_view_available(api))
        return ((const k6_api_t *)api)->lcd_flush();
#else
    (void)api;
#endif
    return 0;
}

/* Key cancellation is optional. Keep it out of the shared prefix until
 * both target ABIs expose a common input service. On UV-21, the native
 * module host controls exit, while loops must remain bounded. */
static inline int flux_module_action_cancel(void *context)
{
#if defined(FLUX_MODULE_TARGET_K6)
    const k6_api_t *k6 = (const k6_api_t *)context;
    return k6 && k6->level >= 2 && k6->key_down && k6->key_down();
#else
    (void)context;
    return 0;
#endif
}
#endif
