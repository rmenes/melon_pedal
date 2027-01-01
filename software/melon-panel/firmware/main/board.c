#include "board.h"

#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "driver/ledc.h"
#include "driver/spi_master.h"
#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_lcd_panel_io.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

#include "lcd_init.h"

static const char *TAG = "board";

enum { LCD_CS = 12, LCD_SCK = 5, LCD_D0 = 1, LCD_D1 = 2, LCD_D2 = 3, LCD_D3 = 4, LCD_BL = 6 };
enum { I2C_SDA = 8, I2C_SCL = 7, BOOT = 0 };
enum { TCA9554 = 0x20, AXP2101 = 0x34 };

// The panel itself is upright, 320 x 480; the picture is 480 x 320 and gets turned on its way out.
enum { LCD_W = 320, LCD_H = 480, ROWS = 40 };       // ROWS panel lines per transfer

static esp_lcd_panel_io_handle_t io;
static SemaphoreHandle_t free_bufs;                 // transfer buffers that are not being sent
static uint16_t *bufs[2];
// Normal = the board's pin header at the top of the picture, as it sits in V2's lid (header towards the knobs,
// USB-C on the left). Checked on a real board: without this turn the header is at the bottom.
static volatile bool turned = true;

// ---------------------------------------------------------------- I2C: reset line and power chip
static esp_err_t reg_write(i2c_master_dev_handle_t d, uint8_t reg, uint8_t v)
{
    return i2c_master_transmit(d, (uint8_t[]){reg, v}, 2, 100);
}

static esp_err_t reg_bits(i2c_master_dev_handle_t d, uint8_t reg, uint8_t clear, uint8_t set)
{
    uint8_t v;
    ESP_RETURN_ON_ERROR(i2c_master_transmit_receive(d, &reg, 1, &v, 1, 100), TAG, "read 0x%02x", reg);
    return reg_write(d, reg, (v & ~clear) | set);
}

static void i2c_parts(void)
{
    i2c_master_bus_handle_t bus;
    i2c_master_bus_config_t bc = {
        .i2c_port = 0, .sda_io_num = I2C_SDA, .scl_io_num = I2C_SCL, .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7, .flags.enable_internal_pullup = true};
    ESP_ERROR_CHECK(i2c_new_master_bus(&bc, &bus));
    i2c_device_config_t dc = {.dev_addr_length = I2C_ADDR_BIT_LEN_7, .scl_speed_hz = 400000};
    i2c_master_dev_handle_t d;

    // the display's reset is on pin 1 of the TCA9554
    dc.device_address = TCA9554;
    ESP_ERROR_CHECK(i2c_master_bus_add_device(bus, &dc, &d));
    esp_err_t e = reg_bits(d, 1, 1 << 1, 0);        // output register: low
    if (e == ESP_OK) e = reg_bits(d, 3, 1 << 1, 0); // direction register: output
    vTaskDelay(pdMS_TO_TICKS(100));
    if (e == ESP_OK) e = reg_bits(d, 1, 0, 1 << 1);
    vTaskDelay(pdMS_TO_TICKS(200));
    if (e != ESP_OK) ESP_LOGE(TAG, "display reset: %s", esp_err_to_name(e));

    // 3.3 V converter in steady PWM mode, as in Waveshare's software (they saw the backlight flicker without)
    dc.device_address = AXP2101;
    ESP_ERROR_CHECK(i2c_master_bus_add_device(bus, &dc, &d));
    e = reg_bits(d, 0x81, 0, 1 << 2);
    if (e != ESP_OK) ESP_LOGW(TAG, "power chip: %s", esp_err_to_name(e));
}

// ---------------------------------------------------------------- display
static bool IRAM_ATTR sent(esp_lcd_panel_io_handle_t h, esp_lcd_panel_io_event_data_t *ev, void *ctx)
{
    BaseType_t woken = pdFALSE;
    xSemaphoreGiveFromISR(free_bufs, &woken);
    return woken == pdTRUE;
}

static void cmd(uint8_t c, const void *data, size_t n)
{
    ESP_ERROR_CHECK(esp_lcd_panel_io_tx_param(io, 0x02 << 24 | c << 8, data, n));   // 0x02: one-wire write
}

static void display_init(void)
{
    spi_bus_config_t sb = {
        .sclk_io_num = LCD_SCK, .data0_io_num = LCD_D0, .data1_io_num = LCD_D1, .data2_io_num = LCD_D2,
        .data3_io_num = LCD_D3, .max_transfer_sz = LCD_W * ROWS * 2};
    ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &sb, SPI_DMA_CH_AUTO));
    esp_lcd_panel_io_spi_config_t ic = {
        .cs_gpio_num = LCD_CS, .dc_gpio_num = -1, .spi_mode = 3, .pclk_hz = 40 * 1000 * 1000,
        .trans_queue_depth = 4, .on_color_trans_done = sent, .lcd_cmd_bits = 32, .lcd_param_bits = 8,
        .flags.quad_mode = true};
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)SPI2_HOST, &ic, &io));
    free_bufs = xSemaphoreCreateCounting(2, 2);
    for (int i = 0; i < 2; i++) {
        bufs[i] = heap_caps_malloc(LCD_W * ROWS * 2, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
        ESP_ERROR_CHECK(bufs[i] ? ESP_OK : ESP_ERR_NO_MEM);
    }
    cmd(0x11, NULL, 0);                             // leave sleep
    vTaskDelay(pdMS_TO_TICKS(100));
    cmd(0x36, (uint8_t[]){0x00}, 1);                // upright, RGB
    cmd(0x3A, (uint8_t[]){0x55}, 1);                // 16 bits per pixel
    for (size_t i = 0; i < sizeof lcd_init / sizeof *lcd_init; i++) {
        cmd(lcd_init[i].cmd, lcd_init[i].data, lcd_init[i].len);
        if (lcd_init[i].pause_ms) vTaskDelay(pdMS_TO_TICKS(lcd_init[i].pause_ms));
    }
    cmd(0x29, NULL, 0);                             // display on
}

void board_show(const uint16_t *fb)
{
    // Over QSPI the controller only takes whole pictures from the top: "write" (2C), then "write on" (3C).
    static int b;
    const bool f = turned;
    cmd(0x2A, (uint8_t[]){0, 0, (LCD_W - 1) >> 8, (LCD_W - 1) & 255}, 4);
    for (int y0 = 0; y0 < LCD_H; y0 += ROWS) {
        xSemaphoreTake(free_bufs, portMAX_DELAY);
        uint16_t *out = bufs[b];
        // Panel line y is column y of the picture. Reading the picture in short runs along its own lines
        // keeps the PSRAM cache useful; the bytes are swapped because the display wants the high one first.
        for (int px = 0; px < LCD_W; px++) {
            const uint16_t *in = f ? fb + (size_t)px * LCD_H + (LCD_H - 1 - y0)
                                   : fb + (size_t)(LCD_W - 1 - px) * LCD_H + y0;
            uint16_t *o = out + px;
            const int step = f ? -1 : 1;
            for (int r = 0; r < ROWS; r++, in += step, o += LCD_W) *o = __builtin_bswap16(*in);
        }
        ESP_ERROR_CHECK(esp_lcd_panel_io_tx_color(io, 0x32 << 24 | (y0 ? 0x3C : 0x2C) << 8, out, LCD_W * ROWS * 2));
        b ^= 1;
    }
}

void board_flip(bool on) { turned = !on; }

// ---------------------------------------------------------------- backlight, button
static void light_init(void)
{
    // 40 kHz: far above hearing, so the backlight can't whistle into the guitar signal
    ledc_timer_config_t t = {.speed_mode = LEDC_LOW_SPEED_MODE, .timer_num = LEDC_TIMER_0,
                             .duty_resolution = LEDC_TIMER_10_BIT, .freq_hz = 40000, .clk_cfg = LEDC_AUTO_CLK};
    ESP_ERROR_CHECK(ledc_timer_config(&t));
    ledc_channel_config_t c = {.gpio_num = LCD_BL, .speed_mode = LEDC_LOW_SPEED_MODE, .channel = LEDC_CHANNEL_0,
                               .timer_sel = LEDC_TIMER_0, .duty = 0};
    ESP_ERROR_CHECK(ledc_channel_config(&c));
}

void board_light(int percent)
{
    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, 1024 * percent / 100);   // 100 % = always on, no PWM
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
}

bool board_button(void) { return gpio_get_level(BOOT) == 0; }

void board_init(void)
{
    light_init();                                   // dark until there is a picture
    gpio_config_t g = {.pin_bit_mask = 1ULL << BOOT, .mode = GPIO_MODE_INPUT, .pull_up_en = GPIO_PULLUP_ENABLE};
    ESP_ERROR_CHECK(gpio_config(&g));
    i2c_parts();
    display_init();
}
