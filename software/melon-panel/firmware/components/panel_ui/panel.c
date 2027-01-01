#include "panel.h"

#include <stdio.h>
#include <string.h>

#include "cJSON.h"
#include "lvgl.h"

LV_FONT_DECLARE(fredoka_38)
LV_FONT_DECLARE(fredoka_28)
LV_FONT_DECLARE(barlow_38)
LV_FONT_DECLARE(barlow_24)
LV_FONT_DECLARE(barlow_19)

#define LINE_MAX_BYTES 4096
#define LINK_LOST_MS 4000       // nothing from the Pi for this long: "waiting for the pedal"
#define HELLO_MS 1000
#define HIGHLIGHT_MS 1000
#define HEAD_ITEMS 8

// ---------------------------------------------------------------- colours (design tokens of melon-display)
// The Pi sends them with {"t":"theme"}; these are Watermelon, for the time before that.
enum { GROUND, SURFACE, LINE, RULE, IDLE, CREAM, SAGE, LIME, OK_, AMBER, BYPASS, ON_BYPASS, N_TOKENS };
static const char *const token_name[N_TOKENS] = {
    "GROUND", "SURFACE", "LINE", "RULE", "IDLE", "CREAM", "SAGE", "LIME", "OK", "AMBER", "BYPASS", "ON_BYPASS"};
static uint32_t token[N_TOKENS] = {
    0x0D1610, 0x172A1F, 0x2E4A39, 0x21392B, 0x3E5C49, 0xF3ECD6, 0x93AC9A, 0xA6E07A, 0xA6E07A, 0xFFB547, 0xC8262B,
    0xFFFFFF};
#define COL(t) lv_color_hex(token[t])

static panel_hooks_t hook;
static char line[LINE_MAX_BYTES];
static size_t line_len;
static bool line_bad;
static uint32_t last_rx, last_hello;
static bool linked, demo;

static lv_obj_t *scr, *play, *card, *wait;
static lv_obj_t *head, *head_bank, *head_scene, *head_mid, *head_right[HEAD_ITEMS], *head_dots;
static lv_obj_t *badge, *badge_num, *name, *sub, *edited, *bypass_bar;
static lv_obj_t *card_title, *card_right, *card_text, *card_sub;
static lv_obj_t *wait_title, *wait_sub;

typedef struct {
    lv_obj_t *box, *num, *label, *value, *unit, *track, *fill;
    bool used, popped;
    uint32_t pop_until;
} tile_t;
static tile_t tile[4];
static bool bypassed;

// ---------------------------------------------------------------- small helpers
static lv_obj_t *box(lv_obj_t *parent, int x, int y, int w, int h, int radius)
{
    lv_obj_t *o = lv_obj_create(parent);
    lv_obj_remove_style_all(o);
    lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, h);
    lv_obj_set_style_radius(o, radius, 0);
    return o;
}

static lv_obj_t *text(lv_obj_t *parent, const lv_font_t *font, int x, int y)
{
    lv_obj_t *o = lv_label_create(parent);
    lv_obj_set_style_text_font(o, font, 0);
    lv_obj_set_pos(o, x, y);
    lv_label_set_text(o, "");
    return o;
}

static void fill(lv_obj_t *o, int t)
{
    lv_obj_set_style_bg_color(o, COL(t), 0);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
}

static void ink(lv_obj_t *o, int t) { lv_obj_set_style_text_color(o, COL(t), 0); }

static void show(lv_obj_t *o, bool on)
{
    if (on) lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
}

static int width(const char *s, const lv_font_t *font)
{
    lv_point_t p;
    lv_text_get_size(&p, s, font, 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
    return p.x;
}

// One line of text no wider than max; longer texts end in "...". Returns the width in pixels.
static int fit(lv_obj_t *o, const char *s, const lv_font_t *font, int max)
{
    int w = width(s, font);
    lv_obj_set_style_text_font(o, font, 0);
    lv_label_set_long_mode(o, LV_LABEL_LONG_DOT);
    lv_obj_set_size(o, w > max ? max : w + 1, lv_font_get_line_height(font));
    lv_label_set_text(o, s);
    return w > max ? max : w;
}

static const char *str(const cJSON *m, const char *key)
{
    const cJSON *v = cJSON_GetObjectItemCaseSensitive(m, key);
    return cJSON_IsString(v) ? v->valuestring : "";
}

static double number(const cJSON *m, const char *key, double other)
{
    const cJSON *v = cJSON_GetObjectItemCaseSensitive(m, key);
    return cJSON_IsNumber(v) ? v->valuedouble : other;
}

static bool flag(const cJSON *m, const char *key) { return cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(m, key)); }

static int token_of(const char *s, int other)
{
    for (int i = 0; i < N_TOKENS; i++)
        if (!strcmp(s, token_name[i])) return i;
    return other;
}

static void screen(lv_obj_t *which)
{
    show(play, which == play);
    show(card, which == card);
    show(wait, which == wait);
    show(head, which == play && !bypassed);
}

// ---------------------------------------------------------------- building the screens
static void build_tile(tile_t *t, int i)
{
    int x = 8 + (i % 2) * 236, y = 118 + (i / 2) * 100;
    t->box = box(play, x, y, 228, 94, 12);
    t->num = text(t->box, &barlow_19, 12, 7);
    lv_label_set_text_fmt(t->num, "%d", i + 1);
    t->label = text(t->box, &barlow_19, 30, 7);
    t->value = text(t->box, &barlow_38, 12, 28);
    t->unit = text(t->box, &barlow_19, 12, 48);
    t->track = box(t->box, 12, 78, 204, 8, 4);
    t->fill = box(t->track, 0, 0, 0, 8, 4);
}

static void build(void)
{
    scr = lv_screen_active();
    lv_obj_remove_flag(scr, LV_OBJ_FLAG_SCROLLABLE);

    play = box(scr, 0, 0, PANEL_W, PANEL_H, 0);
    bypass_bar = box(play, 0, 0, PANEL_W, 34, 0);
    lv_obj_t *b = text(bypass_bar, &barlow_24, 0, 0);
    lv_label_set_text(b, "BYPASS");
    lv_obj_set_style_text_letter_space(b, 4, 0);
    lv_obj_center(b);
    badge = box(play, 8, 42, 68, 68, 12);
    badge_num = text(badge, &fredoka_38, 0, 0);
    lv_obj_center(badge_num);
    name = text(play, &fredoka_38, 88, 38);
    sub = text(play, &barlow_19, 88, 85);
    edited = box(play, PANEL_W - 8 - 74, 50, 74, 24, 6);
    lv_obj_t *e = text(edited, &barlow_19, 0, 0);
    lv_label_set_text(e, "EDITED");
    lv_obj_center(e);
    for (int i = 0; i < 4; i++) build_tile(&tile[i], i);

    head = box(scr, 0, 0, PANEL_W, 34, 0);
    head_bank = text(head, &barlow_19, 10, 5);
    head_scene = box(head, 0, 6, 22, 22, 5);
    lv_obj_center(text(head_scene, &barlow_19, 0, 0));
    head_mid = text(head, &barlow_19, 0, 5);
    head_dots = box(head, 0, 13, 1, 8, 0);
    for (int i = 0; i < HEAD_ITEMS; i++) head_right[i] = text(head, &barlow_19, 0, 5);

    card = box(scr, 0, 0, PANEL_W, PANEL_H, 0);
    card_title = text(card, &barlow_24, 14, 10);
    card_right = text(card, &barlow_19, 0, 14);
    card_text = text(card, &fredoka_38, 20, 120);
    card_sub = text(card, &barlow_24, 20, 172);

    wait = box(scr, 0, 0, PANEL_W, PANEL_H, 0);
    wait_title = text(wait, &fredoka_38, 0, 0);
    lv_label_set_text(wait_title, "Melon Pedal");
    lv_obj_align(wait_title, LV_ALIGN_CENTER, 0, -20);
    wait_sub = text(wait, &barlow_24, 0, 0);
    lv_label_set_text(wait_sub, "Waiting for the pedal");
    lv_obj_align(wait_sub, LV_ALIGN_CENTER, 0, 24);
}

static void paint_tile(tile_t *t)
{
    fill(t->box, SURFACE);
    lv_obj_set_style_border_color(t->box, COL(LIME), 0);
    lv_obj_set_style_border_width(t->box, t->popped ? 2 : 0, 0);
    // the border would push the contents in by its width: keep them where they are
    lv_obj_set_style_pad_all(t->box, t->popped ? -2 : 0, 0);
    ink(t->num, bypassed ? SAGE : LIME);
    ink(t->label, SAGE);
    ink(t->value, bypassed ? SAGE : CREAM);
    ink(t->unit, SAGE);
    fill(t->track, LINE);
    fill(t->fill, bypassed ? IDLE : LIME);
}

static void paint(void)            // colours of everything that doesn't get them with its message
{
    fill(scr, GROUND);
    fill(bypass_bar, BYPASS);
    ink(lv_obj_get_child(bypass_bar, 0), ON_BYPASS);
    fill(badge, bypassed ? LINE : LIME);
    ink(badge_num, bypassed ? CREAM : GROUND);
    ink(name, CREAM);
    ink(sub, SAGE);
    fill(edited, AMBER);
    ink(lv_obj_get_child(edited, 0), GROUND);
    for (int i = 0; i < 4; i++) paint_tile(&tile[i]);
    lv_obj_set_style_border_color(head, COL(RULE), 0);
    lv_obj_set_style_border_width(head, 1, 0);
    lv_obj_set_style_border_side(head, LV_BORDER_SIDE_BOTTOM, 0);
    ink(head_bank, SAGE);
    fill(head_scene, LIME);
    ink(lv_obj_get_child(head_scene, 0), GROUND);
    ink(card_title, LIME);
    ink(card_right, SAGE);
    ink(card_text, CREAM);
    ink(card_sub, SAGE);
    ink(wait_title, LIME);
    ink(wait_sub, SAGE);
}

// ---------------------------------------------------------------- messages
static void on_theme(const cJSON *m)
{
    for (int i = 0; i < N_TOKENS; i++) {
        unsigned v;
        if (sscanf(str(m, token_name[i]), "%6x", &v) == 1) token[i] = v;
    }
    paint();
}

// Value, unit and bar of a knob: from {"t":"play"} and from {"t":"knob"}
static void knob_value(tile_t *t, const cJSON *k)
{
    const char *v = str(k, "text"), *u = str(k, "unit");
    int uw = *u ? width(u, &barlow_19) + 5 : 0;
    const lv_font_t *f = width(v, &barlow_38) + uw > 204 ? &barlow_24 : &barlow_38;
    int w = fit(t->value, v, f, 204 - uw);
    lv_obj_set_y(t->value, f == &barlow_38 ? 28 : 37);
    lv_label_set_text(t->unit, u);
    lv_obj_set_pos(t->unit, 12 + w + 5, 45);
    int n = (int)number(k, "n", 0);
    if (n > 1) {                                       // choices: the one in use, among n places
        int i = (int)number(k, "i", 0);
        i = LV_CLAMP(0, i, n - 1);
        lv_obj_set_pos(t->fill, 204 * i / n, 0);
        lv_obj_set_width(t->fill, LV_MAX(8, 204 / n));
    } else {
        double x = number(k, "f", 0);
        x = x < 0 ? 0 : x > 1 ? 1 : x;
        lv_obj_set_pos(t->fill, 0, 0);
        lv_obj_set_width(t->fill, x <= 0 ? 0 : 8 + (int)(196 * x + 0.5));
    }
}

static void on_play(const cJSON *m)
{
    bypassed = flag(m, "bypass");
    show(bypass_bar, bypassed);
    lv_label_set_text(badge_num, str(m, "num"));
    bool ed = flag(m, "edited") && !bypassed;
    int room = PANEL_W - 88 - 8 - (ed ? 82 : 0);
    const char *s = str(m, "name");
    const lv_font_t *f = width(s, &fredoka_38) > room ? &fredoka_28 : &fredoka_38;
    fit(name, s, f, room);
    lv_obj_set_y(name, f == &fredoka_38 ? 38 : 45);
    fit(sub, str(m, "sub"), &barlow_19, PANEL_W - 88 - 8);
    show(edited, ed);
    const cJSON *ks = cJSON_GetObjectItemCaseSensitive(m, "knobs");
    for (int i = 0; i < 4; i++) {
        tile_t *t = &tile[i];
        const cJSON *k = cJSON_GetArrayItem(ks, i);
        t->used = cJSON_IsObject(k);
        t->popped = false;
        show(t->label, t->used);
        show(t->value, t->used);
        show(t->unit, t->used);
        show(t->track, t->used);
        if (t->used) {
            fit(t->label, str(k, "label"), &barlow_19, 186);
            knob_value(t, k);
        }
    }
    paint();
    screen(play);
}

static void on_knob(const cJSON *m, uint32_t now)
{
    int i = (int)number(m, "k", -1);
    if (i < 0 || i > 3 || !tile[i].used) return;
    knob_value(&tile[i], m);
    if (flag(m, "pop")) {
        tile[i].popped = true;
        tile[i].pop_until = now + HIGHLIGHT_MS;
        paint_tile(&tile[i]);
    }
}

static void on_head(const cJSON *m)
{
    int x = 10 + fit(head_bank, str(m, "bank"), &barlow_19, 150) + 10;
    const char *sc = str(m, "scene");
    show(head_scene, *sc);
    lv_obj_set_x(head_scene, x);
    lv_label_set_text(lv_obj_get_child(head_scene, 0), sc);

    const cJSON *mid = cJSON_GetObjectItemCaseSensitive(m, "mid");       // [text, colour] in place of the dots
    const cJSON *mt = cJSON_GetArrayItem(mid, 0), *mc = cJSON_GetArrayItem(mid, 1);
    bool has_mid = cJSON_IsString(mt) && cJSON_IsString(mc);
    show(head_mid, has_mid);
    if (has_mid) {
        lv_label_set_text(head_mid, mt->valuestring);
        ink(head_mid, token_of(mc->valuestring, SAGE));
        lv_obj_set_x(head_mid, (PANEL_W - width(mt->valuestring, &barlow_19)) / 2);
    }
    int pages = LV_CLAMP(1, (int)number(m, "pages", 1), 12), page = (int)number(m, "page", 1);
    lv_obj_clean(head_dots);
    show(head_dots, pages > 1 && !has_mid);
    if (pages > 1 && !has_mid) {
        int w = pages * 8 + (pages - 1) * 6;
        lv_obj_set_width(head_dots, w);
        lv_obj_set_x(head_dots, (PANEL_W - w) / 2);
        for (int i = 0; i < pages; i++) fill(box(head_dots, i * 14, 0, 8, 8, 4), i + 1 == page ? CREAM : IDLE);
    }
    const cJSON *r = cJSON_GetObjectItemCaseSensitive(m, "right");       // [[text, colour], ...], left to right
    int n = LV_MIN(cJSON_GetArraySize(r), HEAD_ITEMS);
    x = PANEL_W - 10;
    for (int i = HEAD_ITEMS - 1; i >= 0; i--) {
        const cJSON *it = i < n ? cJSON_GetArrayItem(r, i) : NULL;
        const cJSON *tx = cJSON_GetArrayItem(it, 0), *c = cJSON_GetArrayItem(it, 1);
        bool on = cJSON_IsString(tx) && cJSON_IsString(c);
        show(head_right[i], on);
        if (!on) continue;
        x -= width(tx->valuestring, &barlow_19);
        lv_label_set_text(head_right[i], tx->valuestring);
        ink(head_right[i], token_of(c->valuestring, SAGE));
        lv_obj_set_x(head_right[i], x);
        x -= 10;
    }
}

static void on_card(const cJSON *m)
{
    const char *r = str(m, "right"), *s = str(m, "text");
    int w = fit(card_right, r, &barlow_19, 200);
    lv_obj_set_x(card_right, PANEL_W - 14 - w);
    fit(card_title, str(m, "title"), &barlow_24, PANEL_W - 14 - w - 30);
    const lv_font_t *f = width(s, &fredoka_38) > PANEL_W - 40 ? &fredoka_28 : &fredoka_38;
    fit(card_text, s, f, PANEL_W - 40);
    fit(card_sub, str(m, "sub"), &barlow_24, PANEL_W - 40);
    screen(card);
}

static void say_hello(uint32_t now)
{
    last_hello = now;
    if (hook.send)
        hook.send("{\"t\":\"hello\",\"panel\":\"melon\",\"proto\":1,\"fw\":\"" PANEL_VERSION "\",\"w\":480,\"h\":320}");
}

static void on_line(const char *s, uint32_t now)
{
    cJSON *m = cJSON_Parse(s);
    if (!cJSON_IsObject(m)) {           // a broken line: ask for the whole screen again
        cJSON_Delete(m);
        say_hello(now);
        return;
    }
    last_rx = now;
    linked = true;
    demo = false;
    const char *t = str(m, "t");
    if (!strcmp(t, "ping")) {
        char b[48];
        snprintf(b, sizeof b, "{\"t\":\"pong\",\"n\":%ld}", (long)number(m, "n", 0));
        if (hook.send) hook.send(b);
    } else if (!strcmp(t, "hello")) {
        say_hello(now);
    } else if (!strcmp(t, "setup")) {
        if (hook.flip && cJSON_HasObjectItem(m, "flip")) hook.flip(flag(m, "flip"));
        if (hook.light && cJSON_HasObjectItem(m, "light"))
            hook.light(LV_CLAMP(0, (int)number(m, "light", 100), 100));
    } else if (!strcmp(t, "theme")) {
        on_theme(m);
    } else if (!strcmp(t, "play")) {
        on_play(m);
    } else if (!strcmp(t, "head")) {
        on_head(m);
    } else if (!strcmp(t, "knob")) {
        on_knob(m, now);
    } else if (!strcmp(t, "card")) {
        on_card(m);
    }                                    // unknown types are for newer versions: ignored
    cJSON_Delete(m);
}

void panel_feed(const char *data, size_t n, uint32_t now)
{
    for (size_t i = 0; i < n; i++) {
        char c = data[i];
        if (c == '\n') {
            if (line_bad) say_hello(now);
            else if (line_len) {
                line[line_len] = 0;
                on_line(line, now);
            }
            line_len = 0;
            line_bad = false;
        } else if (line_len < sizeof line - 1) {
            if (c != '\r') line[line_len++] = c;
        } else {
            line_bad = true;
        }
    }
}

void panel_tick(uint32_t now)
{
    if (linked && now - last_rx > LINK_LOST_MS) {
        linked = false;
        if (hook.light) hook.light(100);
        screen(wait);
    }
    if (!linked && now - last_hello >= HELLO_MS) say_hello(now);
    for (int i = 0; i < 4; i++)
        if (tile[i].popped && (int32_t)(now - tile[i].pop_until) >= 0) {
            tile[i].popped = false;
            paint_tile(&tile[i]);
        }
}

static void local(const char *json)
{
    cJSON *m = cJSON_Parse(json);
    if (!strcmp(str(m, "t"), "head")) on_head(m);
    else on_play(m);
    cJSON_Delete(m);
}

void panel_demo(void)
{
    if (linked) return;
    demo = !demo;
    if (!demo) {
        screen(wait);
        return;
    }
    local("{\"t\":\"head\",\"bank\":\"DEMO\",\"page\":1,\"pages\":2,"
          "\"right\":[[\"\u2022\",\"OK\"],[\"MIDI\",\"SAGE\"],[\"DSP 18%\",\"SAGE\"]]}");
    local("{\"t\":\"play\",\"num\":\"03\",\"name\":\"Crunch Lead\",\"sub\":\"Sample screen, no pedal connected\",\"knobs\":["
          "{\"label\":\"DRIVE\",\"text\":\"62\",\"unit\":\"%\",\"f\":0.62},"
          "{\"label\":\"TONE\",\"text\":\"4.8\",\"unit\":\"kHz\",\"f\":0.81},"
          "{\"label\":\"LEVEL\",\"text\":\"\u22123.0\",\"unit\":\"dB\",\"f\":0.58},"
          "{\"label\":\"MODE\",\"text\":\"Asym\",\"unit\":\"2/3\",\"n\":3,\"i\":1}]}");
}

void panel_init(const panel_hooks_t *hooks)
{
    hook = *hooks;
    build();
    paint();
    screen(wait);
}
