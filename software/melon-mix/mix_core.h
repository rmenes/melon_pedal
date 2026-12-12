/* mix_core.h - the DSP of melon-mix, plain C (no JACK), so it can be tested on any machine.
 *
 * Two stereo inputs A and B (the chain that plays now, and the next one while a preset changes)
 * are crossfaded into one stereo output, then a master gain (scene level trim) is applied.
 * Every gain moves in a straight line over a given number of samples: no clicks.
 * Peaks (largest absolute sample) of the meter inputs (the guitar input) and of the output are kept
 * for the clip indicator; sums of squares (loudness, RMS) for the level meter and the level match.
 */
#ifndef MELON_MIX_CORE_H
#define MELON_MIX_CORE_H

#include <math.h>

#define MIX_CHANNELS 2

typedef struct
{
    float cur, target, step;
    int   left; /* samples until cur reaches target */
} mix_ramp;

typedef struct
{
    mix_ramp a, b, master;
} mix_state;

static inline void mix_ramp_snap (mix_ramp* r, float v)
{
    r->cur = r->target = v;
    r->step = 0.0f;
    r->left = 0;
}

/* Move to `target` over `samples` samples (0 = at once). */
static inline void mix_ramp_set (mix_ramp* r, float target, int samples)
{
    r->target = target;
    if (samples <= 0)
    {
        mix_ramp_snap (r, target);
        return;
    }
    r->left = samples;
    r->step = (target - r->cur) / (float) samples;
}

static inline float mix_ramp_next (mix_ramp* r)
{
    if (r->left > 0)
    {
        r->cur += r->step;
        if (--r->left == 0)
            r->cur = r->target; /* no rounding drift */
    }
    return r->cur;
}

static inline void mix_init (mix_state* m)
{
    mix_ramp_snap (&m->a, 1.0f);
    mix_ramp_snap (&m->b, 0.0f);
    mix_ramp_snap (&m->master, 1.0f);
}

/* side: 0 = A plays, 1 = B plays. Equal-gain linear crossfade: the two chains carry the same guitar,
 * so their sum stays at the same level through the fade. */
static inline void mix_fade_to (mix_state* m, int side, int samples)
{
    mix_ramp_set (&m->a, side == 0 ? 1.0f : 0.0f, samples);
    mix_ramp_set (&m->b, side == 0 ? 0.0f : 1.0f, samples);
}

static inline float mix_db_to_gain (float db)
{
    return db <= -120.0f ? 0.0f : powf (10.0f, db / 20.0f);
}

static inline float mix_peak (const float* x, int n, float peak)
{
    if (x == 0)
        return peak;
    for (int i = 0; i < n; ++i)
    {
        const float v = fabsf (x[i]);
        if (v > peak)
            peak = v;
    }
    return peak;
}

/* Sum of x[i]^2 over n samples (0 for a NULL buffer): RMS = sqrt(sum / n). */
static inline double mix_sumsq (const float* x, int n)
{
    if (x == 0)
        return 0.0;
    double s = 0.0;
    for (int i = 0; i < n; ++i)
        s += (double) x[i] * (double) x[i];
    return s;
}

/* a, b, out: MIX_CHANNELS buffers each (b may be NULL pointers); n samples.
 * Peaks of the output go into out_peak[ch] (the largest value seen is kept). */
static inline void mix_process (mix_state* m, const float* const* a, const float* const* b, float* const* out, int n,
                                float* out_peak)
{
    for (int i = 0; i < n; ++i)
    {
        const float ga = mix_ramp_next (&m->a), gb = mix_ramp_next (&m->b), gm = mix_ramp_next (&m->master);
        for (int ch = 0; ch < MIX_CHANNELS; ++ch)
        {
            const float va = a[ch] ? a[ch][i] : 0.0f;
            const float vb = b[ch] ? b[ch][i] : 0.0f;
            out[ch][i] = (ga * va + gb * vb) * gm;
        }
    }
    for (int ch = 0; ch < MIX_CHANNELS; ++ch)
        out_peak[ch] = mix_peak (out[ch], n, out_peak[ch]);
}

#endif
