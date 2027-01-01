// Melon Panel: the pedal's screen on a Waveshare ESP32-S3-Touch-LCD-3.5B.
// The Pi sends short JSON lines over USB (the chip's own USB serial port, GPIO 19 / 20); panel_ui draws them.
#include <string.h>

#include "driver/usb_serial_jtag.h"
#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lvgl.h"

#include "board.h"
#include "panel.h"

static uint16_t *fb;

static uint32_t now_ms(void) { return (uint32_t)(esp_timer_get_time() / 1000); }

static void flush(lv_display_t *d, const lv_area_t *area, uint8_t *px)
{
    if (lv_display_flush_is_last(d)) board_show(fb);
    lv_display_flush_ready(d);
}

static void send_line(const char *s)
{
    // one write per line, and never wait for long: with no computer on the cable nobody reads
    char b[128];
    size_t n = strlen(s);
    if (n > sizeof b - 1) return;
    memcpy(b, s, n);
    b[n++] = '\n';
    usb_serial_jtag_write_bytes(b, n, pdMS_TO_TICKS(5));
}

static void flip(bool on)
{
    board_flip(on);
    lv_obj_invalidate(lv_screen_active());
}

void app_main(void)
{
    board_init();
    usb_serial_jtag_driver_config_t uc = {.rx_buffer_size = 16384, .tx_buffer_size = 1024};
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&uc));

    const size_t size = PANEL_W * PANEL_H * 2;
    fb = heap_caps_aligned_alloc(64, size, MALLOC_CAP_SPIRAM);
    ESP_ERROR_CHECK(fb ? ESP_OK : ESP_ERR_NO_MEM);
    lv_init();
    lv_tick_set_cb(now_ms);
    lv_display_t *d = lv_display_create(PANEL_W, PANEL_H);
    lv_display_set_buffers(d, fb, NULL, size, LV_DISPLAY_RENDER_MODE_DIRECT);
    lv_display_set_flush_cb(d, flush);
    panel_init(&(panel_hooks_t){send_line, board_light, flip});
    lv_refr_now(d);
    board_light(100);

    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));
    bool held = false;
    uint32_t held_since = 0;
    for (;;) {
        static char buf[1024];
        int n = usb_serial_jtag_read_bytes(buf, sizeof buf, pdMS_TO_TICKS(5));
        uint32_t now = now_ms();
        if (n > 0) panel_feed(buf, n, now);
        panel_tick(now);
        if (board_button() != held) {               // BOOT: sample screen, only while no pedal is connected
            if (now - held_since > 50) {
                held = !held;
                held_since = now;
                if (held) panel_demo();
            }
        }
        lv_timer_handler();
        esp_task_wdt_reset();
    }
}
