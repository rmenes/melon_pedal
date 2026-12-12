/* melon-mix - the Melon Pedal's output stage: a small JACK client between the chain and the outputs.
 *
 *   capture ----------------------------> in_1, in_2   (meter only: input clip indicator, input level)
 *   chain A (the sound that plays) -----> a_1, a_2  \
 *   chain B (the next preset, building) -> b_1, b_2  -> crossfade -> master gain -> out_1, out_2 -> playback
 *
 * - Seamless preset changes: melon-pedald builds the new chain beside the old one, feeds it into the
 *   other side and asks for a short crossfade (~20 ms), then removes the old chain.
 * - Scenes: the master gain is the scene's level trim, moved smoothly.
 * - Clip indicator: peaks of the input and of the output.
 * - Level meter / level match: mean square (loudness) of the input and of the output.
 * No latency (same JACK cycle), no allocation in the audio thread, a few multiply-adds per sample.
 *
 * Control: UDP text datagrams on 127.0.0.1:5603 (MELON_MIX_PORT), the answer goes back to the sender:
 *   ping                -> "pong melon-mix 2 <a|b>"     (b = side B plays; 2 = has "levels")
 *   fade <a|b> <ms>     -> "ok"     crossfade to that side over ms (0 = at once)
 *   gain <dB> <ms>      -> "ok"     master gain (scene level trim), -120 = silent
 *   peaks               -> "peaks <in1> <in2> <out1> <out2> <a|b>"  largest absolute samples since the
 *                                     last "peaks" (1.0 = full scale), then reset
 *   levels              -> "levels <in1> <in2> <out1> <out2> <frames>"  mean square of each channel since the
 *                                     last "levels" (RMS = sqrt; 1.0 = full-scale square wave), then reset
 *
 * Build:  gcc -O2 -Wall -o melon-mix melon-mix.c -ljack -lm -lpthread
 * Run:    melon-mix     (JACK must be running; exits when JACK stops, systemd starts it again)
 */
#include "mix_core.h"

#include <arpa/inet.h>
#include <errno.h>
#include <jack/jack.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

#define DEFAULT_UDP_PORT 5603

static jack_client_t* client;
static jack_port_t *in_port[MIX_CHANNELS], *a_port[MIX_CHANNELS], *b_port[MIX_CHANNELS], *out_port[MIX_CHANNELS];
static mix_state mix;
static volatile sig_atomic_t quit;

/* --- control thread -> audio thread: a sequence-locked command -------------------------------- */
static atomic_uint cmd_seq;          /* odd while being written */
static float       cmd_side_target;  /* 0 = A, 1 = B */
static int         cmd_side_samples;
static float       cmd_gain_target;
static int         cmd_gain_samples;
static atomic_int  cmd_has_side, cmd_has_gain;
static unsigned    applied_seq;

/* --- audio thread -> control thread: peaks as float bits (positive floats order like integers) ---- */
static atomic_uint peak_bits[2 * MIX_CHANNELS]; /* in_1, in_2, out_1, out_2 */
static atomic_int  side_now;

/* --- audio thread -> control thread: sums of squares in fixed point (1e-9 steps, so a 64-bit sum holds
 * hours of full-scale audio and still resolves -90 dBFS) and the number of frames they cover ---------- */
#define SUMSQ_SCALE 1e9
static atomic_ullong sumsq_fx[2 * MIX_CHANNELS]; /* in_1, in_2, out_1, out_2 */
static atomic_ullong sumsq_frames;

static void sumsq_add (int i, double s)
{
    atomic_fetch_add_explicit (&sumsq_fx[i], (unsigned long long) (s * SUMSQ_SCALE + 0.5), memory_order_relaxed);
}

static void peak_max (int i, float v)
{
    unsigned bits;
    memcpy (&bits, &v, sizeof bits);
    unsigned old = atomic_load_explicit (&peak_bits[i], memory_order_relaxed);
    while (bits > old && ! atomic_compare_exchange_weak_explicit (&peak_bits[i], &old, bits, memory_order_relaxed,
                                                                  memory_order_relaxed))
        ;
}

static float peak_take (int i)
{
    unsigned bits = atomic_exchange (&peak_bits[i], 0u);
    float    v;
    memcpy (&v, &bits, sizeof v);
    return v;
}

static void apply_commands (void)
{
    const unsigned seq = atomic_load_explicit (&cmd_seq, memory_order_acquire);
    if (seq == applied_seq || (seq & 1u))
        return; /* nothing new, or being written right now: next cycle */
    const float side = cmd_side_target, gain = cmd_gain_target;
    const int   side_n = cmd_side_samples, gain_n = cmd_gain_samples;
    const int   has_side = atomic_exchange (&cmd_has_side, 0), has_gain = atomic_exchange (&cmd_has_gain, 0);
    if (atomic_load_explicit (&cmd_seq, memory_order_acquire) != seq)
    {
        /* changed while reading: put the flags back, take it next cycle */
        if (has_side) atomic_store (&cmd_has_side, 1);
        if (has_gain) atomic_store (&cmd_has_gain, 1);
        return;
    }
    applied_seq = seq;
    if (has_side)
    {
        mix_fade_to (&mix, side > 0.5f ? 1 : 0, side_n);
        atomic_store (&side_now, side > 0.5f ? 1 : 0);
    }
    if (has_gain)
        mix_ramp_set (&mix.master, gain, gain_n);
}

static int process (jack_nframes_t nframes, void* arg)
{
    (void) arg;
    apply_commands();
    const float *a[MIX_CHANNELS], *b[MIX_CHANNELS];
    float*       out[MIX_CHANNELS];
    float        out_peak[MIX_CHANNELS] = { 0.0f, 0.0f };
    for (int ch = 0; ch < MIX_CHANNELS; ++ch)
    {
        a[ch]   = (const float*) jack_port_get_buffer (a_port[ch], nframes);
        b[ch]   = (const float*) jack_port_get_buffer (b_port[ch], nframes);
        out[ch] = (float*) jack_port_get_buffer (out_port[ch], nframes);
        const float* in = (const float*) jack_port_get_buffer (in_port[ch], nframes);
        peak_max (ch, mix_peak (in, (int) nframes, 0.0f));
        sumsq_add (ch, mix_sumsq (in, (int) nframes));
    }
    mix_process (&mix, a, b, out, (int) nframes, out_peak);
    for (int ch = 0; ch < MIX_CHANNELS; ++ch)
    {
        peak_max (MIX_CHANNELS + ch, out_peak[ch]);
        sumsq_add (MIX_CHANNELS + ch, mix_sumsq (out[ch], (int) nframes));
    }
    atomic_fetch_add_explicit (&sumsq_frames, nframes, memory_order_relaxed);
    return 0;
}

static void on_shutdown (void* arg)
{
    (void) arg;
    quit = 1; /* JACK went away: exit, systemd restarts us with the next JACK */
}

static void on_signal (int sig)
{
    (void) sig;
    quit = 1;
}

static int ms_to_samples (double ms)
{
    if (ms <= 0.0)
        return 0;
    const double sr = (double) jack_get_sample_rate (client);
    const double n  = ms * 0.001 * sr;
    return n > 10.0 * 60.0 * sr ? (int) (10.0 * 60.0 * sr) : (int) n;
}

static void send_command (int has_side, float side, int side_n, int has_gain, float gain, int gain_n)
{
    atomic_fetch_add_explicit (&cmd_seq, 1u, memory_order_acq_rel); /* odd: writing */
    if (has_side)
    {
        cmd_side_target  = side;
        cmd_side_samples = side_n;
        atomic_store (&cmd_has_side, 1);
    }
    if (has_gain)
    {
        cmd_gain_target  = gain;
        cmd_gain_samples = gain_n;
        atomic_store (&cmd_has_gain, 1);
    }
    atomic_fetch_add_explicit (&cmd_seq, 1u, memory_order_acq_rel); /* even: done */
}

static void handle (const char* msg, char* reply, size_t size)
{
    char   word[16] = "", arg[16] = "";
    double v = 0.0, ms = 0.0;
    const int n = sscanf (msg, "%15s %15s %lf", word, arg, &ms);
    if (n >= 1 && strcmp (word, "ping") == 0)
        snprintf (reply, size, "pong melon-mix 2 %s", atomic_load (&side_now) ? "b" : "a");
    else if (n >= 2 && strcmp (word, "fade") == 0 && (arg[0] == 'a' || arg[0] == 'b'))
    {
        send_command (1, arg[0] == 'b' ? 1.0f : 0.0f, ms_to_samples (n >= 3 ? ms : 0.0), 0, 0.0f, 0);
        atomic_store (&side_now, arg[0] == 'b');
        snprintf (reply, size, "ok");
    }
    else if (n >= 2 && strcmp (word, "gain") == 0 && sscanf (arg, "%lf", &v) == 1)
    {
        if (v > 12.0) v = 12.0; /* never more than +12 dB */
        send_command (0, 0.0f, 0, 1, mix_db_to_gain ((float) v), ms_to_samples (n >= 3 ? ms : 0.0));
        snprintf (reply, size, "ok");
    }
    else if (n >= 1 && strcmp (word, "peaks") == 0)
        snprintf (reply, size, "peaks %.4f %.4f %.4f %.4f %s", peak_take (0), peak_take (1), peak_take (2), peak_take (3),
                  atomic_load (&side_now) ? "b" : "a");
    else if (n >= 1 && strcmp (word, "levels") == 0)
    {
        /* frames first: a cycle that lands in between is counted next time (tiny error, never a negative) */
        const unsigned long long frames = atomic_exchange (&sumsq_frames, 0ull);
        double ms[2 * MIX_CHANNELS];
        for (int i = 0; i < 2 * MIX_CHANNELS; ++i)
        {
            const unsigned long long fx = atomic_exchange (&sumsq_fx[i], 0ull);
            ms[i] = frames ? (double) fx / SUMSQ_SCALE / (double) frames : 0.0;
        }
        snprintf (reply, size, "levels %.9f %.9f %.9f %.9f %llu", ms[0], ms[1], ms[2], ms[3], frames);
    }
    else
        snprintf (reply, size, "error unknown command");
}

int main (void)
{
    const char* env  = getenv ("MELON_MIX_PORT");
    const int   port = env && atoi (env) > 0 ? atoi (env) : DEFAULT_UDP_PORT;

    signal (SIGINT, on_signal);
    signal (SIGTERM, on_signal);
    mix_init (&mix);

    jack_status_t status;
    client = jack_client_open ("melon-mix", JackNoStartServer, &status);
    if (client == NULL)
    {
        fprintf (stderr, "melon-mix: JACK is not running (status 0x%x)\n", (unsigned) status);
        return 1;
    }
    char name[16];
    for (int ch = 0; ch < MIX_CHANNELS; ++ch)
    {
        snprintf (name, sizeof name, "in_%d", ch + 1);
        in_port[ch] = jack_port_register (client, name, JACK_DEFAULT_AUDIO_TYPE, JackPortIsInput, 0);
        snprintf (name, sizeof name, "a_%d", ch + 1);
        a_port[ch] = jack_port_register (client, name, JACK_DEFAULT_AUDIO_TYPE, JackPortIsInput, 0);
        snprintf (name, sizeof name, "b_%d", ch + 1);
        b_port[ch] = jack_port_register (client, name, JACK_DEFAULT_AUDIO_TYPE, JackPortIsInput, 0);
        snprintf (name, sizeof name, "out_%d", ch + 1);
        out_port[ch] = jack_port_register (client, name, JACK_DEFAULT_AUDIO_TYPE, JackPortIsOutput, 0);
        if (! in_port[ch] || ! a_port[ch] || ! b_port[ch] || ! out_port[ch])
        {
            fprintf (stderr, "melon-mix: could not register the JACK ports\n");
            jack_client_close (client);
            return 1;
        }
    }
    jack_set_process_callback (client, process, NULL);
    jack_on_shutdown (client, on_shutdown, NULL);
    if (jack_activate (client))
    {
        fprintf (stderr, "melon-mix: could not activate the JACK client\n");
        jack_client_close (client);
        return 1;
    }

    const int sock = socket (AF_INET, SOCK_DGRAM, 0);
    struct sockaddr_in addr;
    memset (&addr, 0, sizeof addr);
    addr.sin_family      = AF_INET;
    addr.sin_port        = htons ((unsigned short) port);
    addr.sin_addr.s_addr = htonl (INADDR_LOOPBACK); /* local only */
    if (sock < 0 || bind (sock, (struct sockaddr*) &addr, sizeof addr) < 0)
    {
        fprintf (stderr, "melon-mix: cannot listen on 127.0.0.1:%d (%s)\n", port, strerror (errno));
        jack_client_close (client);
        return 1;
    }
    struct timeval tv = { 0, 200000 }; /* wake up to notice quit */
    setsockopt (sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    printf ("melon-mix: %u Hz, control on 127.0.0.1:%d\n", (unsigned) jack_get_sample_rate (client), port);
    fflush (stdout);

    while (! quit)
    {
        char               msg[128], reply[160];
        struct sockaddr_in from;
        socklen_t          len = sizeof from;
        const ssize_t      n   = recvfrom (sock, msg, sizeof msg - 1, 0, (struct sockaddr*) &from, &len);
        if (n <= 0)
            continue;
        msg[n] = '\0';
        handle (msg, reply, sizeof reply);
        sendto (sock, reply, strlen (reply), 0, (struct sockaddr*) &from, len);
    }
    close (sock);
    jack_client_close (client);
    return quit ? 0 : 1;
}
