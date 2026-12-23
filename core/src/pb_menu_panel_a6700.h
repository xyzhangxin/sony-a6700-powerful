#ifndef PB_MENU_PANEL_A6700_H
#define PB_MENU_PANEL_A6700_H

/* ILCE-6700 2.00 libObj. PowerBox creates its own widget layer and uses the
 * normal Sprite and MultiLineTextSprite drawing paths. Called on the AppFw
 * GUI thread, including layer retirement from the picker destructor. */
#define PB_LCD_RECT_CAP 16u
#define PB_LCD_TEXT_CAP 24u

static struct {
    u64 base;
    void *system;
    void *layer;
    void *graphics;
    u32 layer_id;
    u32 rect_count;
    u32 text_count;
    u32 text_capacity;
    u8 failed;
    _Alignas(16) u8 rectangles[0x100];
    _Alignas(16) u8 labels[PB_LCD_TEXT_CAP][0x1e0];
} g_pb_lcd;

#ifdef PB_NATIVE_A6700_RESULT
static void pb_lcd_retire_scene(void);
#endif

#define PB_LCD_METHOD(rva, signature) ((signature)(g_pb_lcd.base + (rva)))

/* Coordinates are small nonnegative integers. Encode them without enabling
 * floating-point code generation in the freestanding core. */
static u32 pb_lcd_coordinate(u32 value) {
    if (!value) return 0;
    u32 bit = 31u - (u32)__builtin_clz(value);
    return ((127u + bit) << 23) | ((value << (23u - bit)) & 0x7fffffu);
}

/* libObj setters use the AAPCS64 FP argument registers for width and height.
 * The text setter has no rectangle index and ignores w1. */
__attribute__((naked, noinline))
static void pb_lcd_set_size(u64 fn __attribute__((unused)), void *object __attribute__((unused)),
                            u32 index __attribute__((unused)), u32 width __attribute__((unused)),
                            u32 height __attribute__((unused))) {
    __asm__ volatile("mov x16, x0\n mov x0, x1\n mov w1, w2\n"
                     ".inst 0x1e270060\n" /* fmov s0, w3 */
                     ".inst 0x1e270081\n" /* fmov s1, w4 */
                     "br x16");
}

static int pb_lcd_resolve(void) {
    static const struct { u32 slot, rva; } imports[] = {
        {0x4f1f338u, 0x194248u}, /* WidgetSystem::sys_getInstance */
        {0x4f1f4c8u, 0x194a44u}, /* WidgetSystem::createLayer */
        {0x4f1fe98u, 0x18ab40u}, /* TextSprite::setString(resource) */
        {0x4f206a0u, 0x182290u}, /* MultiLineTextSprite constructor */
    };
    static const struct { u32 rva, words[4]; } code[] = {
        {0x194248u, {0x90000960u, 0xf9402000u, 0xf9400000u, 0xd65f03c0u}},
        {0x194a44u, {0xa9be7bfdu, 0xd2800f00u, 0x910003fdu, 0xa90153f3u}},
        {0x194b2cu, {0xa9be7bfdu, 0x910003fdu, 0xf9000bf3u, 0x97ffffd1u}},
        {0x187ff8u, {0xa9bd7bfdu, 0x910003fdu, 0xa90153f3u, 0x53003c34u}},
        {0x182290u, {0xa9be7bfdu, 0x910003fdu, 0xf9000bf3u, 0xaa0003f3u}},
        {0x183bc8u, {0xa9be7bfdu, 0x910003fdu, 0xf9000bf3u, 0xaa0003f3u}},
        {0x18e46cu, {0xaa0103e2u, 0xaa0003e1u, 0xd0000d00u, 0xf941c800u}},
        {0x18adfcu, {0xa9bc7bfdu, 0x910003fdu, 0xa90153f3u, 0xaa0103f4u}},
        {0x183014u, {0xa9be7bfdu, 0x910003fdu, 0xa90153f3u, 0xaa0003f3u}},
    };
    u64 base = 0;
    u32 resolved = 0;
    for (u32 i = 0; i < sizeof(imports) / sizeof(imports[0]); ++i) {
        u64 fn;
        if (pb_mem_read_safe(g_req.app_bias + imports[i].slot, &fn, sizeof(fn)) != 0 ||
            fn <= imports[i].rva) return -1;
        /* AppFw may have left this import pointing to its PLT resolver.
         * Derive the library base only from already resolved imports. */
        if (fn == g_req.app_bias + 0x1769df0u) continue;
        u64 image = fn - imports[i].rva;
        if ((image & 4095u) || (base && image != base)) return -1;
        base = image;
        ++resolved;
    }
    if (resolved < 2u) return -1;
    for (u32 i = 0; i < sizeof(code) / sizeof(code[0]); ++i) {
        u32 words[4];
        if (pb_mem_read_safe(base + code[i].rva, words, sizeof(words)) != 0 ||
            !pb_memeq((const u8 *)words, (const u8 *)code[i].words, sizeof(words))) return -1;
    }
    g_pb_lcd.base = base;
    return 0;
}

static void pb_lcd_hide(void *context) {
    (void)context;
    if (!g_pb_lcd.layer) return;
    PB_LCD_METHOD(0x19125c, void (*)(void *,int))(g_pb_lcd.layer, 0); /* Layer::setActive */
#ifdef PB_NATIVE_A6700_RESULT
    pb_lcd_retire_scene();
#endif
    for (u32 i = 0; i < g_pb_lcd.text_capacity; ++i)
        PB_LCD_METHOD(0x183014, void (*)(void *))(g_pb_lcd.labels[i]);
    PB_LCD_METHOD(0x1872e8, void (*)(void *))(g_pb_lcd.rectangles);
    PB_LCD_METHOD(0x194b2c, void (*)(void *,const u32 *))(g_pb_lcd.system, &g_pb_lcd.layer_id);
    g_pb_lcd.text_capacity = 0;
    g_pb_lcd.graphics = g_pb_lcd.layer = 0;
}

static int pb_lcd_begin(void *context) {
    (void)context;
    if (!g_pb_lcd.base && pb_lcd_resolve() != 0) return -1;
    if (!g_pb_lcd.layer) {
        void *engine = PB_LCD_METHOD(0x18cb0c, void *(*)(void))();
        if (!engine || PB_LCD_METHOD(0x18cb1c, u32 (*)(void *))(engine) != 640u ||
            PB_LCD_METHOD(0x18cb20, u32 (*)(void *))(engine) != 480u) return -1;
        g_pb_lcd.system = PB_LCD_METHOD(0x194248, void *(*)(void))();
        g_pb_lcd.layer_id = PB_LCD_METHOD(0x17cc5c, u32 (*)(const char *))("PBMenuCanvas");
        if (!g_pb_lcd.system || !g_pb_lcd.layer_id ||
            PB_LCD_METHOD(0x194a7c, void *(*)(void *,const u32 *))(g_pb_lcd.system, &g_pb_lcd.layer_id)) return -1;
        void *layer = PB_LCD_METHOD(0x194a44, void *(*)(void *,const u32 *))(
            g_pb_lcd.system, &g_pb_lcd.layer_id);
        if (!layer) return -1;
        void *graphics = 0;
        if (pb_mem_read_safe((u64)layer + 0x68u, &graphics, sizeof(graphics)) != 0 || !graphics) {
            PB_LCD_METHOD(0x194b2c, void (*)(void *,const u32 *))(g_pb_lcd.system, &g_pb_lcd.layer_id);
            return -1;
        }
        PB_LCD_METHOD(0x19125c, void (*)(void *,int))(layer, 0);
        PB_LCD_METHOD(0x191274, void (*)(void *,int))(layer, 0); /* Layer::setClear */
        PB_LCD_METHOD(0x18737c, void (*)(void *))(g_pb_lcd.rectangles);
        PB_LCD_METHOD(0x187ff8, void (*)(void *,u32,void *))(
            g_pb_lcd.rectangles, PB_LCD_RECT_CAP, graphics);
        PB_LCD_METHOD(0x1812e4, void (*)(void *,int))(g_pb_lcd.rectangles, 1); /* Element::setVisible */
        g_pb_lcd.layer = layer;
        g_pb_lcd.graphics = graphics;
    }
    g_pb_lcd.rect_count = g_pb_lcd.text_count = 0;
    g_pb_lcd.failed = 0;
    return 0;
}

static void pb_lcd_fill(void *context, int x, int y, int width, int height, u32 color) {
    (void)context;
    if (g_pb_lcd.rect_count == PB_LCD_RECT_CAP) {
        g_pb_lcd.failed = 1;
        return;
    }
    u32 index = g_pb_lcd.rect_count++;
    u32 position[2] = {pb_lcd_coordinate((u32)x), pb_lcd_coordinate((u32)y)};
    u8 rgba[4] = {(u8)(color >> 16), (u8)(color >> 8), (u8)color, 255u};
    PB_LCD_METHOD(0x187540, void (*)(void *,u32,const u32 *))(g_pb_lcd.rectangles, index, position);
    pb_lcd_set_size(g_pb_lcd.base + 0x1878d4u, g_pb_lcd.rectangles, index,
                    pb_lcd_coordinate((u32)width), pb_lcd_coordinate((u32)height));
    PB_LCD_METHOD(0x187b50, void (*)(void *,u32,const u8 *))(g_pb_lcd.rectangles, index, rgba);
}

static void pb_lcd_text(void *context, int x, int y, int width, int size, u32 color,
                       enum pb_panel_align align, const char *text) {
    (void)context;
    if (g_pb_lcd.failed || g_pb_lcd.text_count == PB_LCD_TEXT_CAP) {
        g_pb_lcd.failed = 1;
        return;
    }
    u32 index = g_pb_lcd.text_count++;
    void *sprite = g_pb_lcd.labels[index];
    if (index == g_pb_lcd.text_capacity) {
        PB_LCD_METHOD(0x182290, void (*)(void *))(sprite);
        PB_LCD_METHOD(0x183bc8, void (*)(void *,void *))(sprite, g_pb_lcd.graphics);
        ++g_pb_lcd.text_capacity;
    }
    _Alignas(16) u8 font[0x50];
    _Alignas(16) u8 layout[0x10];
    void *font_record[2] = {0, 0};
    u8 rgba[4] = {(u8)(color >> 16), (u8)(color >> 8), (u8)color, 255u};
    u16 bounds[2] = {(u16)width, (u16)(size + 10)};
    u32 position[2] = {pb_lcd_coordinate((u32)x), pb_lcd_coordinate((u32)y)};
    PB_LCD_METHOD(0x1242e4, void (*)(void *))(font);
    PB_LCD_METHOD(0x1243d0, void (*)(void *,u32))(font, (u32)size);
    PB_LCD_METHOD(0x124448, void (*)(void *,const u8 *))(font, rgba);
    PB_LCD_METHOD(0x124670, void (*)(void *,int))(font, align);
    PB_LCD_METHOD(0x1245c0, void (*)(void *,int))(font, 1);
    void *attribute;
    memcpy(&attribute, font, sizeof(attribute));
    int created = PB_LCD_METHOD(0x18e46c, int (*)(const void *,void *))(attribute, &font_record);
    PB_LCD_METHOD(0x12432c, void (*)(void *))(font);
    if (!created || !font_record[0]) {
        PB_LCD_METHOD(0x1362e0, void (*)(void *))(&font_record);
        g_pb_lcd.failed = 1;
        return;
    }
    /* The stock menu combines five localized font resources with a
     * dynamically generated style. This retains the camera's CJK fallback. */
    u32 font_ids[6] = {0x02076000u, 0x02086002u, 0x0207a023u, 0x02066025u, 0x02076002u,
                       PB_LCD_METHOD(0x136324, u32 (*)(const void *))(&font_record)};
    PB_LCD_METHOD(0x18adfc, void (*)(void *,const u32 *,u32))(sprite, font_ids, 6u);
    PB_LCD_METHOD(0x1362e0, void (*)(void *))(&font_record);
    PB_LCD_METHOD(0x126398, void (*)(void *))(layout);
    PB_LCD_METHOD(0x1263d4, void (*)(void *,const void *))(layout, bounds);
    memcpy(&attribute, layout, sizeof(attribute));
    PB_LCD_METHOD(0x18ae7c, void (*)(void *,const void *))(sprite, attribute);
    PB_LCD_METHOD(0x1263c0, void (*)(void *))(layout);
    PB_LCD_METHOD(0x1814b0, void (*)(void *,const u32 *))(sprite, position);
    pb_lcd_set_size(g_pb_lcd.base + 0x189928u, sprite, 0, pb_lcd_coordinate((u32)width),
                    pb_lcd_coordinate((u32)size + 10u));
    PB_LCD_METHOD(0x18a94c, void (*)(void *,const char *))(sprite, text);
    PB_LCD_METHOD(0x1812e4, void (*)(void *,int))(sprite, 1);
    PB_LCD_METHOD(0x18a8ac, int (*)(void *))(sprite);
}

static int pb_lcd_end(void *context) {
    (void)context;
    if (g_pb_lcd.failed) return -1;
    for (u32 i = g_pb_lcd.text_count; i < g_pb_lcd.text_capacity; ++i)
        PB_LCD_METHOD(0x1812e4, void (*)(void *,int))(g_pb_lcd.labels[i], 0);
    PB_LCD_METHOD(0x1873e0, void (*)(void *,u32))(g_pb_lcd.rectangles, g_pb_lcd.rect_count);
    PB_LCD_METHOD(0x19125c, void (*)(void *,int))(g_pb_lcd.layer, 1);
    return 0;
}

#ifdef PB_NATIVE_A6700_RESULT
#include "pb_menu_panel_a6700_result.h"
#endif

static void pb_lcd_bind(void) {
    const pb_panel_adapter adapter = {{0, pb_lcd_fill, pb_lcd_text}, pb_lcd_begin, pb_lcd_end, pb_lcd_hide};
    (void)pb_menu_panel_bind(&adapter);
}

#undef PB_LCD_METHOD
#endif
