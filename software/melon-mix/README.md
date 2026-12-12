# melon-mix

The Melon Pedal's output stage: a tiny JACK client (C, no allocation in the audio thread) between the
chain and the outputs.

```
capture -----------------------------> in_1, in_2   (meter only: input clip indicator)
chain A (the sound that plays) ------> a_1, a_2  \
chain B (the next preset, building) -> b_1, b_2  -> crossfade -> master gain -> out_1, out_2 -> playback
```

- **Seamless preset changes:** melon-pedald builds the new chain beside the old one, feeds it into the
  other side, crossfades (20 ms) and then removes the old chain. No gap, no click.
- **Scenes:** the master gain is the scene's level trim, moved smoothly over the scene's ramp time.
- **Clip indicator:** peaks of the input and of the output (≥ 0.98 of full scale = clip).
- **Level meter / level match:** mean square (loudness) of the input and of the output (protocol 2, `levels`).

No added latency (same JACK cycle). melon-pedald works without it (outputs connected directly, preset
changes with a short gap, no level trim, no clip indicator) and picks it up when it starts.

## Build and install

`software/system/install.sh` builds and installs it when `libjack-jackd2-dev` is there:

```
sudo apt install libjack-jackd2-dev
gcc -O2 -Wall -o melon-mix melon-mix.c -ljack -lm -lpthread
```

Test the DSP without JACK: `gcc -O2 -Wall -I. tests/test_mix.c -o test_mix -lm && ./test_mix`

## Control

UDP text datagrams on `127.0.0.1:5603` (`MELON_MIX_PORT`); the answer goes back to the sender:

| Command | Answer | |
|---|---|---|
| `ping` | `pong melon-mix 1 a` | `a` / `b` = the side that plays |
| `fade a 20` / `fade b 20` | `ok` | crossfade to that side over 20 ms (0 = at once) |
| `gain -3 200` | `ok` | master gain in dB over 200 ms (−120 = silent, at most +12) |
| `peaks` | `peaks 0.4210 0.0000 0.8800 0.8800 a` | largest absolute samples of in_1, in_2, out_1, out_2 since the last `peaks`, then reset |
| `levels` | `levels 0.003100000 0.000000000 0.010200000 0.010200000 4800` | mean square of in_1, in_2, out_1, out_2 since the last `levels` (RMS = √), and the frames it covers, then reset. `ping` answers `pong melon-mix 2 …` when this exists |
