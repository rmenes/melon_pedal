// Waveshare ESP32-S3-Touch-LCD-3.5B: display (AXS15231B on QSPI), backlight, BOOT button.
// Pins are the same on board revisions V1 and V2 (Waveshare's schematics and examples).
#pragma once
#include <stdbool.h>
#include <stdint.h>

void board_init(void);
void board_light(int percent);
void board_flip(bool on);                 // takes effect with the next picture
void board_show(const uint16_t *fb);      // a whole 480x320 picture, RGB565
bool board_button(void);                  // BOOT held
