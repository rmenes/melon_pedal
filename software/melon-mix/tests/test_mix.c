/* Test of melon-mix's DSP (no JACK needed):  gcc -O2 -Wall -I.. test_mix.c -o test_mix -lm && ./test_mix */
#include "../mix_core.h"
#include <stdio.h>

static int failures;
static void check (int ok, const char* what)
{
    printf ("  [%s] %s\n", ok ? " ok " : "FAIL", what);
    failures += ok ? 0 : 1;
}

#define N 480

int main (void)
{
    printf ("melon-mix DSP test\n");
    static float a0[N], a1[N], b0[N], b1[N], o0[N], o1[N];
    for (int i = 0; i < N; ++i)
    {
        a0[i] = a1[i] = 0.5f;  /* chain A: a constant 0.5 */
        b0[i] = b1[i] = -0.25f; /* chain B: -0.25 */
    }
    const float* a[2] = { a0, a1 };
    const float* b[2] = { b0, b1 };
    float*       o[2] = { o0, o1 };
    float        peak[2] = { 0, 0 };

    mix_state m;
    mix_init (&m);
    mix_process (&m, a, b, o, N, peak);
    check (o0[0] == 0.5f && o1[N - 1] == 0.5f, "Starts on side A only");
    check (peak[0] == 0.5f && peak[1] == 0.5f, "Output peak follows the signal");

    mix_fade_to (&m, 1, N); /* crossfade to B over one block */
    mix_process (&m, a, b, o, N, peak);
    check (o0[0] > 0.49f && o0[N / 2] < 0.2f && o0[N / 2] > 0.0f && fabsf (o0[N - 1] + 0.25f) < 1e-6f,
           "Crossfade A -> B is a straight line, ends exactly on B");
    int monotonic = 1;
    for (int i = 1; i < N; ++i)
        monotonic &= o0[i] <= o0[i - 1] + 1e-7f;
    check (monotonic, "No step during the crossfade");

    mix_process (&m, a, b, o, N, peak);
    check (fabsf (o0[0] + 0.25f) < 1e-6f, "After the fade only B plays");

    mix_ramp_set (&m.master, mix_db_to_gain (-6.0206f), 0);
    mix_process (&m, a, b, o, N, peak);
    check (fabsf (o1[3] + 0.125f) < 1e-4f, "Master gain -6 dB halves the output");
    check (mix_db_to_gain (-120.0f) == 0.0f && fabsf (mix_db_to_gain (0.0f) - 1.0f) < 1e-6f, "dB -> gain");

    const float* none[2] = { 0, 0 };
    mix_fade_to (&m, 0, 0);
    mix_process (&m, a, none, o, N, peak);
    check (fabsf (o0[0] - 0.25f) < 1e-4f, "A missing B input is silence, not a crash");

    static float sq[N];
    for (int i = 0; i < N; ++i)
        sq[i] = (i & 1) ? -0.5f : 0.5f; /* a square wave at 0.5: mean square 0.25 (-6 dBFS RMS) */
    check (fabs (mix_sumsq (sq, N) / N - 0.25) < 1e-9, "Sum of squares: RMS of a square wave");
    check (mix_sumsq (0, N) == 0.0, "Sum of squares of a missing buffer is 0");

    printf (failures ? "%d test(s) failed\n" : "All tests passed\n", failures);
    return failures ? 1 : 0;
}
