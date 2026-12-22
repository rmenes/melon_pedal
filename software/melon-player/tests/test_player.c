/* Test host for melon-player.so: loads the plugin like mod-host would (worker run at once, in line),
 * plays a take from a temporary Recordings folder and checks the output.
 *
 *     make test        (or: cc -o tests/test_player tests/test_player.c -ldl -lm && tests/test_player <.so>)
 */
#include <dlfcn.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include <lv2/core/lv2.h>
#include <lv2/worker/worker.h>

enum { P_IN_L, P_IN_R, P_OUT_L, P_OUT_R, P_PLAY, P_MODE, P_TAKE, P_LEVEL, P_PLAYING, P_COUNT };
#define N 256
#define RATE 48000.0

static int fails = 0;
#define CHECK(cond, ...) do { if (!(cond)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); \
    printf(__VA_ARGS__); printf("\n"); } else { printf("ok   " __VA_ARGS__); printf("\n"); } } while (0)

/* the worker: requests queue up, run() returns, then the host runs them (like a worker thread would) */
static const LV2_Worker_Interface *wi;
static LV2_Handle inst;
static unsigned char queue[16][64];
static uint32_t qsize[16];
static int qn;
static unsigned char resp[16][64];
static uint32_t rsize[16];
static int rn;

static LV2_Worker_Status schedule(LV2_Worker_Schedule_Handle h, uint32_t size, const void *data)
{
    (void)h;
    memcpy(queue[qn], data, size);
    qsize[qn++] = size;
    return LV2_WORKER_SUCCESS;
}

static LV2_Worker_Status respond(LV2_Worker_Respond_Handle h, uint32_t size, const void *data)
{
    (void)h;
    memcpy(resp[rn], data, size);
    rsize[rn++] = size;
    return LV2_WORKER_SUCCESS;
}

static void pump(void)
{
    while (qn || rn) {
        int n = qn;
        qn = 0;
        unsigned char q[16][64];
        uint32_t qs[16];
        memcpy(q, queue, sizeof q);
        memcpy(qs, qsize, sizeof qs);
        for (int i = 0; i < n; i++)
            wi->work(inst, respond, NULL, qs[i], q[i]);
        int m = rn;
        rn = 0;
        for (int i = 0; i < m; i++)
            wi->work_response(inst, rsize[i], resp[i]);
    }
}

static void write_wav(const char *path, int frames, int channels, int rate, float value)
{
    FILE *f = fopen(path, "wb");
    uint32_t data = frames * channels * 2, riff = 36 + data, fmtsz = 16, sr = rate, br = rate * channels * 2;
    uint16_t pcm = 1, ch = channels, ba = channels * 2, bits = 16;
    fwrite("RIFF", 1, 4, f); fwrite(&riff, 4, 1, f); fwrite("WAVEfmt ", 1, 8, f); fwrite(&fmtsz, 4, 1, f);
    fwrite(&pcm, 2, 1, f); fwrite(&ch, 2, 1, f); fwrite(&sr, 4, 1, f); fwrite(&br, 4, 1, f);
    fwrite(&ba, 2, 1, f); fwrite(&bits, 2, 1, f); fwrite("data", 1, 4, f); fwrite(&data, 4, 1, f);
    int16_t v = (int16_t)(value * 32767);
    for (int i = 0; i < frames * channels; i++)
        fwrite(&v, 2, 1, f);
    fclose(f);
}

int main(int argc, char **argv)
{
    const char *so = argc > 1 ? argv[1] : "melon-player.lv2/melon-player.so";
    char tmp[] = "/tmp/melon-player-XXXXXX", rec[256], path[300];
    if (!mkdtemp(tmp))
        return 2;
    snprintf(rec, sizeof rec, "%s/Recordings", tmp);
    mkdir(rec, 0755);
    snprintf(path, sizeof path, "%s/take-0001.wav", rec);
    write_wav(path, 1000, 1, 48000, 0.5f);            /* take 0: mono 0.5, 1000 frames */
    snprintf(path, sizeof path, "%s/take-0002.wav", rec);
    write_wav(path, 2400, 2, 24000, -0.25f);          /* take 1: stereo, half rate -> 4800 frames here */
    snprintf(path, sizeof path, "%s/.hidden.wav", rec);
    write_wav(path, 10, 1, 48000, 1.0f);              /* not in the list */
    setenv("MELON_MEDIA_DIR", tmp, 1);

    void *lib = dlopen(so, RTLD_NOW);
    if (!lib) {
        printf("cannot load %s: %s\n", so, dlerror());
        return 2;
    }
    const LV2_Descriptor *(*get)(uint32_t) = (const LV2_Descriptor *(*)(uint32_t))dlsym(lib, "lv2_descriptor");
    const LV2_Descriptor *d = get(0);
    CHECK(d && !strcmp(d->URI, "https://github.com/rmenes/melon_pedal/melon-player"), "descriptor");
    LV2_Worker_Schedule sched = {NULL, schedule};
    LV2_Feature fs = {LV2_WORKER__schedule, &sched};
    const LV2_Feature *features[] = {&fs, NULL};
    CHECK(d->instantiate(d, RATE, "", (const LV2_Feature *const[]){NULL}) == NULL, "refuses a host without worker");
    inst = d->instantiate(d, RATE, "", features);
    wi = d->extension_data(LV2_WORKER__interface);

    float in_l[N], in_r[N], out_l[N], out_r[N], play = 0, mode = 0, take = -1, level = 0, playing = 0;
    float *ports[P_COUNT] = {in_l, in_r, out_l, out_r, &play, &mode, &take, &level, &playing};
    for (int i = 0; i < P_COUNT; i++)
        d->connect_port(inst, i, ports[i]);
    d->activate(inst);
    for (int i = 0; i < N; i++)
        in_l[i] = in_r[i] = 0.1f;

    d->run(inst, N);
    CHECK(out_l[10] == 0.1f && out_r[10] == 0.1f && playing == 0, "guitar passes through at unity");

    take = 0;                                         /* choose take 0, load it */
    d->run(inst, N);
    pump();
    play = 1;                                         /* once */
    int sounded = 0, blocks = 0;
    float peak = 0;
    for (; blocks < 10; blocks++) {
        d->run(inst, N);
        for (int i = 0; i < N; i++) {
            float t = out_l[i] - 0.1f;
            if (fabsf(t) > 1e-6f)
                sounded++;
            if (t > peak)
                peak = t;
        }
        if (!playing)
            break;
    }
    CHECK(fabsf(peak - 0.5f) < 0.01f, "take plays on top of the guitar (peak %.3f)", peak);
    CHECK(sounded > 900 && sounded <= 1000, "one-shot plays its 1000 frames once (%d)", sounded);
    CHECK(playing == 0 && blocks < 6, "one-shot ends and reports playing = 0");
    d->run(inst, N);
    CHECK(out_l[100] == 0.1f, "silent after the end, Play still on");

    play = 0;
    d->run(inst, N);
    mode = 1;                                         /* loop */
    play = 1;
    float first = 0;
    for (int b = 0; b < 20; b++) {
        d->run(inst, N);
        if (b == 10)
            first = out_l[N / 2] - 0.1f;
    }
    CHECK(playing == 1 && fabsf(first - 0.5f) < 0.01f, "loop keeps going past the take's end (%.3f)", first);

    play = 0;                                         /* stop: fades out */
    d->run(inst, N);
    CHECK(out_l[N - 1] - 0.1f < out_l[0] - 0.1f + 1e-6f, "stop fades");
    d->run(inst, N);
    d->run(inst, N);
    CHECK(playing == 0 && fabsf(out_l[N - 1] - 0.1f) < 1e-6f, "stopped");

    take = 1;                                         /* the stereo half-rate take, loop */
    d->run(inst, N);
    pump();
    level = -6.0206f;
    play = 1;
    for (int b = 0; b < 10; b++)
        d->run(inst, N);
    CHECK(fabsf(out_l[N / 2] - 0.1f - (-0.125f)) < 0.005f && fabsf(out_r[N / 2] - 0.1f - (-0.125f)) < 0.005f,
          "level -6 dB on the stereo take (%.4f)", out_l[N / 2] - 0.1f);

    take = 5;                                         /* past the end of the list: no take, silence */
    d->run(inst, N);
    pump();
    d->run(inst, N);
    CHECK(out_l[10] == 0.1f && playing == 0, "a missing take plays nothing");

    d->cleanup(inst);
    printf(fails ? "%d FAILED\n" : "all passed\n", fails);
    return fails ? 1 : 0;
}
