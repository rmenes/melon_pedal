/* A tiny libretro core for the arcade's tests: a 256x224 RGB565 picture whose colour follows a frame
 * counter, a 32 kHz stereo tone, the RetroPad bits in the save state, 8 KB of cartridge RAM.
 * Build: cc -shared -fPIC -O2 -o nestopia_libretro.so fakecore.c */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

typedef bool (*env_t)(unsigned, void *);
typedef void (*video_t)(const void *, unsigned, unsigned, size_t);
typedef void (*sample_t)(int16_t, int16_t);
typedef size_t (*batch_t)(const int16_t *, size_t);
typedef void (*poll_t)(void);
typedef int16_t (*state_t)(unsigned, unsigned, unsigned, unsigned);

struct sysinfo { const char *name, *version, *exts; bool need_fullpath, block_extract; };
struct geometry { unsigned bw, bh, mw, mh; float aspect; };
struct timing { double fps, rate; };
struct avinfo { struct geometry g; struct timing t; };
struct gameinfo { const char *path; const void *data; size_t size; const char *meta; };
struct variable { const char *key, *value; };

static env_t env; static video_t video; static batch_t batch; static poll_t poll; static state_t input;
static uint16_t fb[256 * 224];
static int16_t snd[534 * 2];
static uint32_t frame, buttons, loaded_size;
static uint8_t sram[8192];
static int inits;

unsigned retro_api_version(void) { return 1; }
void retro_set_environment(env_t e) { env = e; }
void retro_set_video_refresh(video_t v) { video = v; }
void retro_set_audio_sample(sample_t s) { (void)s; }
void retro_set_audio_sample_batch(batch_t b) { batch = b; }
void retro_set_input_poll(poll_t p) { poll = p; }
void retro_set_input_state(state_t s) { input = s; }
void retro_init(void) { inits++; frame = 0; }
void retro_deinit(void) {}
void retro_get_system_info(struct sysinfo *i) { i->name = "FakeCore"; i->version = "1"; i->exts = "nes"; i->need_fullpath = false; i->block_extract = false; }
void retro_get_system_av_info(struct avinfo *a) { a->g.bw = 256; a->g.bh = 224; a->g.mw = 256; a->g.mh = 224; a->g.aspect = 0; a->t.fps = 60.0; a->t.rate = 32040.0; }
void retro_set_controller_port_device(unsigned p, unsigned d) { (void)p; (void)d; }
void retro_reset(void) { frame = 0; }
bool retro_load_game(const struct gameinfo *g) {
    int fmt = 2;                                   /* RGB565 */
    if (!env(10, &fmt)) return false;
    struct variable vars[] = {{"fake_speed", "Speed; normal|fast"}, {0, 0}};
    env(16, vars);
    struct variable v = {"fake_speed", 0};
    env(15, &v);
    if (!v.value || strcmp(v.value, "normal")) return false;   /* default must come back */
    if (!g || !g->data || g->size < 4 || memcmp(g->data, "NES", 3)) return false;
    loaded_size = (uint32_t)g->size;
    return true;
}
void retro_unload_game(void) {}
void retro_run(void) {
    poll();
    buttons = (uint16_t)input(0, 1, 0, 256);        /* bitmask */
    uint16_t c = (uint16_t)(((frame & 31) << 11) | (buttons & 0x7FF));
    for (int i = 0; i < 256 * 224; i++) fb[i] = c;
    fb[0] = 0xF800;                                 /* top-left pixel: pure red */
    video(fb, 256, 224, 256 * 2);
    for (int i = 0; i < 534; i++) { snd[2 * i] = (int16_t)((i % 64) * 256); snd[2 * i + 1] = -snd[2 * i]; }
    batch(snd, 534);
    sram[0] = (uint8_t)frame;
    frame++;
}
size_t retro_serialize_size(void) { return 8; }
bool retro_serialize(void *d, size_t n) { if (n < 8) return false; memcpy(d, &frame, 4); memcpy((char *)d + 4, &buttons, 4); return true; }
bool retro_unserialize(const void *d, size_t n) { if (n < 8) return false; memcpy(&frame, d, 4); return true; }
void *retro_get_memory_data(unsigned id) { return id == 0 ? sram : 0; }
size_t retro_get_memory_size(unsigned id) { return id == 0 ? sizeof sram : 0; }
unsigned retro_get_region(void) { return 0; }
void retro_cheat_reset(void) {}
void retro_cheat_set(unsigned i, bool e, const char *c) { (void)i; (void)e; (void)c; }
bool retro_load_game_special(unsigned t, const void *i, size_t n) { (void)t; (void)i; (void)n; return false; }
uint32_t fake_frame(void) { return frame; }
int fake_inits(void) { return inits; }
