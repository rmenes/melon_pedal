// Melon Panel: the pedal's screen, drawn with LVGL from short JSON lines (see ../../../README.md, "Messages").
// Nothing here knows the ESP32, so the same code runs in the simulator (../../../sim).
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define PANEL_W 480
#define PANEL_H 320
#define PANEL_PROTO 1
#define PANEL_VERSION "0.1.0"

typedef struct {
    void (*send)(const char *line);      // one JSON line for the Pi, without the newline
    void (*light)(int percent);          // backlight, 0 = off
    void (*flip)(bool on);               // picture turned by 180 degrees
} panel_hooks_t;

void panel_init(const panel_hooks_t *hooks);              // after lv_init and the display
void panel_feed(const char *data, size_t n, uint32_t now_ms);  // bytes from USB, in any cut
void panel_tick(uint32_t now_ms);                         // call often: link watch, highlight time
void panel_demo(void);                                    // sample screen, to check the board without a Pi
