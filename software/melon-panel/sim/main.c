// Melon Panel on a PC: reads what the Pi would send on stdin, answers on stdout like the board does.
// Signal USR1 writes the picture to the file in $PANEL_SHOT. Lines that start with "!" are for the simulator:
//   !shot file.ppm    write the picture        !demo    the BOOT button        !wait 500    let 500 ms pass
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <time.h>
#include <unistd.h>

#include "lvgl.h"
#include "panel.h"

static uint16_t fb[PANEL_W * PANEL_H];

static uint32_t now_ms(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint32_t)(t.tv_sec * 1000 + t.tv_nsec / 1000000);
}

static void flush(lv_display_t *d, const lv_area_t *a, uint8_t *px)
{
    (void)a; (void)px;
    lv_display_flush_ready(d);
}

static void send_line(const char *s) { printf("%s\n", s); fflush(stdout); }
static void light(int p) { fprintf(stderr, "light %d\n", p); }
static void flip(bool on) { fprintf(stderr, "flip %d\n", on); }

static void run(uint32_t ms)
{
    uint32_t end = now_ms() + ms;
    do {
        panel_tick(now_ms());
        lv_timer_handler();
        usleep(2000);
    } while ((int32_t)(end - now_ms()) > 0);
}

static void shot(const char *path)
{
    run(50);
    lv_refr_now(NULL);
    FILE *f = fopen(path, "wb");
    if (!f) { perror(path); exit(1); }
    fprintf(f, "P6\n%d %d\n255\n", PANEL_W, PANEL_H);
    for (int i = 0; i < PANEL_W * PANEL_H; i++) {
        uint16_t c = fb[i];
        unsigned char rgb[3] = {(c >> 11) * 255 / 31, ((c >> 5) & 63) * 255 / 63, (c & 31) * 255 / 31};
        fwrite(rgb, 1, 3, f);
    }
    fclose(f);
}

static volatile sig_atomic_t want_shot;
static void on_usr1(int s) { (void)s; want_shot = 1; }

int main(void)
{
    signal(SIGUSR1, on_usr1);
    lv_init();
    lv_tick_set_cb(now_ms);
    lv_display_t *d = lv_display_create(PANEL_W, PANEL_H);
    lv_display_set_buffers(d, fb, NULL, sizeof fb, LV_DISPLAY_RENDER_MODE_DIRECT);
    lv_display_set_flush_cb(d, flush);
    panel_init(&(panel_hooks_t){send_line, light, flip});

    static char in[8192];
    size_t n = 0;
    for (;;) {
        struct pollfd p = {0, POLLIN, 0};
        if (poll(&p, 1, 5) > 0) {
            ssize_t r = read(0, in + n, sizeof in - 1 - n);
            if (r < 0 && (errno == EINTR || errno == EAGAIN)) continue;
            if (r <= 0) return 0;
            n += (size_t)r;
            in[n] = 0;
            char *s = in, *e;
            while ((e = strchr(s, '\n'))) {
                if (*s == '!') {
                    *e = 0;
                    if (!strncmp(s, "!shot ", 6)) shot(s + 6);
                    else if (!strcmp(s, "!demo")) panel_demo();
                    else if (!strncmp(s, "!wait ", 6)) run((uint32_t)atoi(s + 6));
                } else {
                    panel_feed(s, (size_t)(e - s) + 1, now_ms());
                }
                s = e + 1;
            }
            n -= (size_t)(s - in);
            memmove(in, s, n + 1);
            if (n == sizeof in - 1) { panel_feed(in, n, now_ms()); n = 0; }   // longer than the buffer: pass on
        }
        if (want_shot && getenv("PANEL_SHOT")) {
            want_shot = 0;
            shot(getenv("PANEL_SHOT"));
            fprintf(stderr, "shot\n");
        }
        panel_tick(now_ms());
        lv_timer_handler();
    }
}
