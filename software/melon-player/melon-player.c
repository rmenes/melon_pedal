/*
 * Melon Player: an LV2 block for the Melon Pedal's chain that plays one of the recorder's takes
 * (a WAV file in the Recordings folder) once or in a loop, on top of the guitar going through it.
 *
 * Controls:  Play (on = play from the top, off = stop), Mode (Once / Loop), Take (position in the
 *            Recordings list, -1 = none; melon-pedald shows the file name), Level (dB).
 * Output:    playing (1 while the take sounds; a one-shot sets it back to 0 at its end, so the host can
 *            turn Play off: the next press plays again).
 *
 * The guitar passes through at unity, always. The take is read whole into memory (5 minutes at most) by
 * the LV2 worker (never in the audio thread), resampled to the host rate, its edges faded a few ms so the
 * loop point never clicks. Start / stop / level changes are ramped.
 *
 * The Take list MUST match melon-pedald's library.py: every .wav (any case) under the folder and its
 * sub-folders, nothing whose name or a parent folder's name starts with ".", relative paths with "/",
 * sorted by their bytes. The folder: $MELON_MEDIA_DIR/Recordings, else /data/media/Recordings when
 * /data/media exists, else ~/Recordings (as the recorder).
 */
#include <dirent.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>

#include <lv2/core/lv2.h>
#include <lv2/urid/urid.h>
#include <lv2/worker/worker.h>

#define PLAYER_URI "https://github.com/rmenes/melon_pedal/melon-player"

#define MAX_SECONDS 300.0
#define EDGE_MS 3.0
#define RAMP_MS 8.0
#define MAX_INDEX 65535

enum { P_IN_L, P_IN_R, P_OUT_L, P_OUT_R, P_PLAY, P_MODE, P_TAKE, P_LEVEL, P_PLAYING, P_COUNT };

typedef struct {
    float *data;          /* interleaved stereo at the host rate */
    uint32_t frames;
} Take;

typedef struct {
    int kind;             /* MSG_LOAD / MSG_FREE / MSG_LOADED */
    int index;
    Take *take;
} Msg;

enum { MSG_LOAD, MSG_FREE, MSG_LOADED };

typedef struct {
    const float *port[P_COUNT];
    float *out_playing;
    double rate;
    LV2_Worker_Schedule *sched;

    Take *take;            /* audio thread owns it */
    int want_index;        /* last Take value asked for */
    int pending;           /* a load is on its way */
    float last_play;
    int playing;
    int loop;
    uint32_t pos;
    float gain, target, step;
} Player;

/* ------------------------------------------------------------------ the Recordings list */

static void rec_root(char *out, size_t n)
{
    const char *media = getenv("MELON_MEDIA_DIR");
    struct stat st;
    if (media && *media) {
        snprintf(out, n, "%s/Recordings", media);
        return;
    }
    if (stat("/data/media", &st) == 0 && S_ISDIR(st.st_mode)) {
        snprintf(out, n, "/data/media/Recordings");
        return;
    }
    const char *home = getenv("HOME");
    snprintf(out, n, "%s/Recordings", home ? home : ".");
}

typedef struct {
    char **items;
    size_t n, cap;
} List;

static void list_add(List *l, const char *s)
{
    if (l->n == l->cap) {
        size_t cap = l->cap ? l->cap * 2 : 64;
        char **it = realloc(l->items, cap * sizeof(char *));
        if (!it)
            return;
        l->items = it;
        l->cap = cap;
    }
    char *d = strdup(s);
    if (d)
        l->items[l->n++] = d;
}

static void list_free(List *l)
{
    for (size_t i = 0; i < l->n; i++)
        free(l->items[i]);
    free(l->items);
}

static int is_wav(const char *name)
{
    const char *dot = strrchr(name, '.');
    return dot && strcasecmp(dot + 1, "wav") == 0;
}

static void scan(const char *root, const char *rel, List *out, int depth)
{
    char path[4096];
    snprintf(path, sizeof path, "%s%s%s", root, *rel ? "/" : "", rel);
    DIR *d = opendir(path);
    if (!d || depth > 16) {
        if (d)
            closedir(d);
        return;
    }
    struct dirent *e;
    while ((e = readdir(d))) {
        if (e->d_name[0] == '.')
            continue;                                  /* hidden, "." and ".." */
        char sub[4096], full[4096];
        snprintf(sub, sizeof sub, "%s%s%s", rel, *rel ? "/" : "", e->d_name);
        snprintf(full, sizeof full, "%s/%s", root, sub);
        struct stat st, lst;
        if (stat(full, &st) != 0)
            continue;
        if (S_ISDIR(st.st_mode)) {
            if (lstat(full, &lst) == 0 && !S_ISLNK(lst.st_mode))    /* like os.walk(followlinks=False) */
                scan(root, sub, out, depth + 1);
        } else if (S_ISREG(st.st_mode) && is_wav(e->d_name)) {
            list_add(out, sub);
        }
    }
    closedir(d);
}

static int cmp_bytes(const void *a, const void *b)
{
    return strcmp(*(char *const *)a, *(char *const *)b);     /* bytes: same order as Python's sort */
}

/* Path of take `index`, or 0. */
static int take_path(int index, char *out, size_t n)
{
    char root[3800];
    List l = {0};
    int ok = 0;
    rec_root(root, sizeof root);
    scan(root, "", &l, 0);
    qsort(l.items, l.n, sizeof(char *), cmp_bytes);
    if (index >= 0 && (size_t)index < l.n) {
        snprintf(out, n, "%s/%s", root, l.items[index]);
        ok = 1;
    }
    list_free(&l);
    return ok;
}

/* ------------------------------------------------------------------ WAV reading (worker thread) */

static uint32_t u32(const unsigned char *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static uint16_t u16(const unsigned char *p) { return p[0] | p[1] << 8; }

static float sample(const unsigned char *p, int tag, int bits)
{
    if (tag == 3 && bits == 32) {
        float f;
        memcpy(&f, p, 4);
        return f;
    }
    if (tag == 3 && bits == 64) {
        double f;
        memcpy(&f, p, 8);
        return (float)f;
    }
    switch (bits) {
    case 8: return (p[0] - 128) / 128.0f;
    case 16: return (int16_t)u16(p) / 32768.0f;
    case 24: {
        int32_t v = p[0] | p[1] << 8 | p[2] << 16;
        if (v & 0x800000)
            v -= 0x1000000;
        return v / 8388608.0f;
    }
    case 32: return (float)((int32_t)u32(p) / 2147483648.0);
    }
    return 0.0f;
}

/* Read a WAV file into interleaved stereo at `rate`, edges faded. NULL on any problem. */
Take *load_wav(const char *path, double rate)
{
    FILE *f = fopen(path, "rb");
    if (!f)
        return NULL;
    unsigned char h[12], ch[8], fmt[40];
    int tag = 0, nch = 0, bits = 0, have_fmt = 0;
    uint32_t srate = 0, size = 0;
    Take *t = NULL;
    unsigned char *raw = NULL;
    if (fread(h, 1, 12, f) != 12 || memcmp(h, "RIFF", 4) || memcmp(h + 8, "WAVE", 4))
        goto done;
    for (;;) {
        if (fread(ch, 1, 8, f) != 8)
            goto done;
        size = u32(ch + 4);
        if (!memcmp(ch, "fmt ", 4)) {
            uint32_t want = size < sizeof fmt ? size : sizeof fmt;
            if (size < 16 || fread(fmt, 1, want, f) != want)
                goto done;
            if (size > want && fseek(f, size - want, SEEK_CUR))
                goto done;
            if (size % 2)
                fseek(f, 1, SEEK_CUR);
            tag = u16(fmt);
            nch = u16(fmt + 2);
            srate = u32(fmt + 4);
            bits = u16(fmt + 14);
            if (tag == 0xFFFE && size >= 26)
                tag = u16(fmt + 24);
            have_fmt = 1;
        } else if (!memcmp(ch, "data", 4)) {
            break;
        } else if (fseek(f, size + (size % 2), SEEK_CUR)) {
            goto done;
        }
    }
    if (!have_fmt || nch < 1 || srate < 1000 || !(tag == 1 || tag == 3))
        goto done;
    if (!(tag == 1 && (bits == 8 || bits == 16 || bits == 24 || bits == 32)) &&
        !(tag == 3 && (bits == 32 || bits == 64)))
        goto done;
    int width = bits / 8, frame = width * nch;
    uint64_t max_in = (uint64_t)(MAX_SECONDS * srate);
    uint64_t frames = (size == 0 || size == 0xFFFFFFFFu) ? max_in : size / frame;  /* 0: cut by a power loss */
    if (frames > max_in)
        frames = max_in;
    raw = malloc(frames * frame);
    if (!raw)
        goto done;
    frames = fread(raw, frame, frames, f);
    if (frames < 2)
        goto done;

    double ratio = srate / rate;
    uint64_t out_frames = (uint64_t)floor((frames - 1) / ratio) + 1;
    t = calloc(1, sizeof *t);
    if (!t || !(t->data = malloc(out_frames * 2 * sizeof(float)))) {
        free(t);
        t = NULL;
        goto done;
    }
    t->frames = (uint32_t)out_frames;
    for (uint64_t i = 0; i < out_frames; i++) {
        double x = i * ratio;
        uint64_t a = (uint64_t)x;
        uint64_t b = a + 1 < frames ? a + 1 : a;
        float fr = (float)(x - a);
        for (int c = 0; c < 2; c++) {
            int sc = c < nch ? c : 0;                 /* mono: both sides */
            float va = sample(raw + a * frame + sc * width, tag, bits);
            float vb = sample(raw + b * frame + sc * width, tag, bits);
            t->data[i * 2 + c] = va + (vb - va) * fr;
        }
    }
    uint32_t e = (uint32_t)(rate * EDGE_MS / 1000.0);
    if (e > t->frames / 2)
        e = t->frames / 2;
    for (uint32_t i = 0; i < e; i++) {
        float g = (float)i / e;
        t->data[i * 2] *= g;
        t->data[i * 2 + 1] *= g;
        t->data[(t->frames - 1 - i) * 2] *= g;
        t->data[(t->frames - 1 - i) * 2 + 1] *= g;
    }
done:
    free(raw);
    fclose(f);
    return t;
}

static void take_free(Take *t)
{
    if (t) {
        free(t->data);
        free(t);
    }
}

/* ------------------------------------------------------------------ LV2 */

static LV2_Handle instantiate(const LV2_Descriptor *d, double rate, const char *bundle,
                              const LV2_Feature *const *features)
{
    (void)d;
    (void)bundle;
    Player *p = calloc(1, sizeof *p);
    if (!p)
        return NULL;
    for (int i = 0; features && features[i]; i++)
        if (!strcmp(features[i]->URI, LV2_WORKER__schedule))
            p->sched = features[i]->data;
    if (!p->sched) {
        fprintf(stderr, "melon-player: the host has no LV2 worker\n");
        free(p);
        return NULL;
    }
    p->rate = rate;
    p->want_index = -1;
    p->step = (float)(1.0 / (rate * RAMP_MS / 1000.0));
    return p;
}

static void connect_port(LV2_Handle h, uint32_t port, void *data)
{
    Player *p = h;
    if (port == P_PLAYING)
        p->out_playing = data;
    else if (port < P_COUNT)
        p->port[port] = data;
}

static void activate(LV2_Handle h)
{
    Player *p = h;
    p->playing = 0;
    p->gain = p->target = 0.0f;
    p->last_play = 0.0f;
}

static float val(const Player *p, int port, float def)
{
    return p->port[port] ? *p->port[port] : def;
}

static void run(LV2_Handle h, uint32_t n)
{
    Player *p = h;
    const float *il = p->port[P_IN_L], *ir = p->port[P_IN_R];
    float *ol = (float *)p->port[P_OUT_L], *or_ = (float *)p->port[P_OUT_R];
    if (!ir)
        ir = il;

    int index = (int)lrintf(val(p, P_TAKE, -1.0f));
    if (index < -1 || index > MAX_INDEX)
        index = -1;
    if (index != p->want_index) {                     /* another take: load it (worker) */
        p->want_index = index;
        Msg m = {MSG_LOAD, index, NULL};
        p->pending = 1;
        p->sched->schedule_work(p->sched->handle, sizeof m, &m);
    }

    float play = val(p, P_PLAY, 0.0f) >= 0.5f ? 1.0f : 0.0f;
    float level = powf(10.0f, fmaxf(-60.0f, fminf(12.0f, val(p, P_LEVEL, 0.0f))) / 20.0f);
    if (play != p->last_play) {
        p->last_play = play;
        if (play > 0.0f) {                            /* Play on: from the top */
            p->pos = 0;
            p->gain = 0.0f;
            p->playing = 1;
            p->loop = val(p, P_MODE, 1.0f) >= 0.5f;
        }
    }
    if (p->playing)
        p->target = play > 0.0f ? level : 0.0f;       /* Play off: fade out */
    p->loop = val(p, P_MODE, 1.0f) >= 0.5f;           /* Once / Loop can change while it plays */

    Take *t = p->take;
    for (uint32_t i = 0; i < n; i++) {
        float l = il ? il[i] : 0.0f, r = ir ? ir[i] : 0.0f;
        if (p->playing && t && !p->pending) {
            if (p->gain < p->target)
                p->gain = fminf(p->target, p->gain + p->step);
            else if (p->gain > p->target)
                p->gain = fmaxf(p->target, p->gain - p->step);
            if (p->pos >= t->frames) {
                if (p->loop)
                    p->pos = 0;
                else
                    p->playing = 0;
            }
            if (p->playing) {
                l += t->data[p->pos * 2] * p->gain;
                r += t->data[p->pos * 2 + 1] * p->gain;
                p->pos++;
            }
            if (p->target == 0.0f && p->gain == 0.0f)
                p->playing = 0;                       /* faded out */
        }
        ol[i] = l;
        if (or_)
            or_[i] = r;
    }
    if (p->out_playing)
        *p->out_playing = p->playing ? 1.0f : 0.0f;
}

static LV2_Worker_Status work(LV2_Handle h, LV2_Worker_Respond_Function respond, LV2_Worker_Respond_Handle rh,
                              uint32_t size, const void *data)
{
    Player *p = h;
    Msg m;
    if (size != sizeof m)
        return LV2_WORKER_ERR_UNKNOWN;
    memcpy(&m, data, sizeof m);
    if (m.kind == MSG_FREE) {
        take_free(m.take);
        return LV2_WORKER_SUCCESS;
    }
    char path[4096];
    Take *t = NULL;
    if (m.index >= 0 && take_path(m.index, path, sizeof path)) {
        t = load_wav(path, p->rate);
        if (!t)
            fprintf(stderr, "melon-player: could not read %s\n", path);
    }
    Msg r = {MSG_LOADED, m.index, t};
    respond(rh, sizeof r, &r);
    return LV2_WORKER_SUCCESS;
}

static LV2_Worker_Status work_response(LV2_Handle h, uint32_t size, const void *data)
{
    Player *p = h;
    Msg m;
    if (size != sizeof m)
        return LV2_WORKER_ERR_UNKNOWN;
    memcpy(&m, data, sizeof m);
    Take *old = p->take;
    if (m.index != p->want_index) {                   /* an older request: drop it */
        old = m.take;
    } else {
        p->take = m.take;
        p->pending = 0;
        p->playing = p->playing && m.take != NULL;
        p->pos = 0;
    }
    if (old) {
        Msg f = {MSG_FREE, 0, old};                   /* freed in the worker, not here */
        p->sched->schedule_work(p->sched->handle, sizeof f, &f);
    }
    return LV2_WORKER_SUCCESS;
}

static void cleanup(LV2_Handle h)
{
    Player *p = h;
    take_free(p->take);
    free(p);
}

static const void *extension_data(const char *uri)
{
    static const LV2_Worker_Interface worker = {work, work_response, NULL};
    if (!strcmp(uri, LV2_WORKER__interface))
        return &worker;
    return NULL;
}

static const LV2_Descriptor descriptor = {
    PLAYER_URI, instantiate, connect_port, activate, run, NULL, cleanup, extension_data,
};

LV2_SYMBOL_EXPORT const LV2_Descriptor *lv2_descriptor(uint32_t index)
{
    return index == 0 ? &descriptor : NULL;
}
