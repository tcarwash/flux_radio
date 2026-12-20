/* Capability-gated portable module UI/actions with NO loader ABI change.
 *
 * K6M ABI1 level 6+ offers six-line native monochrome module display.
 * UV-21 U2M ABI2 level 1 supports serial say() only; level 2 appends
 * real RGB565 module text/progress/key services after the original table.
 * A module compiled from common source checks level before accessing
 * optional fields, so old U2M1 firmware still runs it with serial fallback.
 * No target framebuffer/MMIO/PA or flash is exposed to shared app code.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_MODULE_VIEW_H
#define FLUX_MODULE_VIEW_H
#include "flux_module_port.h"

/* U2M's signed-loader ABI 2 and API level 1 stay unchanged. An API level
 * 2 host *appends* optional panel/key callbacks after the existing
 * um_api_t prefix. Old signed U2M modules remain valid; new source must
 * test level >= 2 before touching these addresses. The pinned toolchain
 * header still describes API level 1, so the extension is modeled here
 * without changing/misidentifying that header for module compilation. */
#if defined(FLUX_MODULE_TARGET_UV21)
typedef struct {
    um_api_t v1;
    void (*lcd_text)(unsigned line,const char *value);
    void (*lcd_bar)(unsigned line,uint32_t done,uint32_t total);
    int (*lcd_flush)(void);
    int (*key_poll)(void);
} flux_u2m_ui2_t;
#endif

static inline int flux_module_view_available(const radio_api_t *api)
{
#if defined(FLUX_MODULE_TARGET_K6)
    if (!api || api->abi != KM_ABI || api->level < 6)
        return 0;
    const k6_api_t *k6 = (const k6_api_t *)api;
    return k6->lcd_text && k6->lcd_bar && k6->lcd_flush;
#elif defined(FLUX_MODULE_TARGET_UV21)
    if(!api || api->abi!=2 || api->level<2)return 0;
    const flux_u2m_ui2_t *uv=(const flux_u2m_ui2_t *)api;
    return uv->lcd_text && uv->lcd_bar && uv->lcd_flush;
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
#elif defined(FLUX_MODULE_TARGET_UV21)
    if(flux_module_view_available(api))
        ((const flux_u2m_ui2_t *)api)->lcd_text(0,title);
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
#elif defined(FLUX_MODULE_TARGET_UV21)
    if(line>=1 && line<=5 && flux_module_view_available(api))
        ((const flux_u2m_ui2_t *)api)->lcd_text(line,value);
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
#elif defined(FLUX_MODULE_TARGET_UV21)
    if(total && done<=total && flux_module_view_available(api))
        ((const flux_u2m_ui2_t *)api)->lcd_bar(1,done,total);
#else
    (void)api; (void)done; (void)total;
#endif
}

static inline int flux_module_view_flush(const radio_api_t *api)
{
#if defined(FLUX_MODULE_TARGET_K6)
    if (flux_module_view_available(api))
        return ((const k6_api_t *)api)->lcd_flush();
#elif defined(FLUX_MODULE_TARGET_UV21)
    if(flux_module_view_available(api))
        return ((const flux_u2m_ui2_t *)api)->lcd_flush();
#else
    (void)api;
#endif
    return 0;
}

/* Cooperative key cancellation is optional, guarded by the native host
 * level. The U2M2 key callback is in the append-only adapter, not the
 * shared v1 prefix. An old U2M1 host still runs bounded receive loops. */
static inline int flux_module_action_cancel(void *context)
{
#if defined(FLUX_MODULE_TARGET_K6)
    const k6_api_t *k6 = (const k6_api_t *)context;
    return k6 && k6->level >= 2 && k6->key_down && k6->key_down();
#elif defined(FLUX_MODULE_TARGET_UV21)
    const radio_api_t *api=(const radio_api_t *)context;
    if(!api || api->abi!=2 || api->level<2)return 0;
    const flux_u2m_ui2_t *uv=(const flux_u2m_ui2_t *)api;
    return uv->key_poll ? uv->key_poll() : 0;
#else
    (void)context;
    return 0;
#endif
}
#endif
