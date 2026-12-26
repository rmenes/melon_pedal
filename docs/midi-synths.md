# Melon Pedal: playing synths from the guitar (2026-12-22)

**Melon Monolithic Synthesis** follows the guitar note by note. With its **MIDI Out** on, it also plays a **synth block** that comes after it in the chain.

## Use it

1. Add **Monolithic Synthesis**. Set **MIDI Out** to *Notes + Bend* (bends and vibrato too) or *Notes* (semitones only).
2. Add a synth: plugins > maker **mda** or type **Synth** > **JX10**, **DX10 FM**, **ePiano** or **Piano**. They connect by themselves. Pick a preset of the synth to start from (JX10 has 52).
3. Choose what is heard, in Monolithic Synthesis:

| You want | Internal Synth | Cut Guitar |
|---|---|---|
| Only the synth block | Off | On |
| Guitar + the synth block | Off | Off |
| Both synths, no guitar | On | On |

The preset **MIDI Out Only** of Monolithic Synthesis is the first line. Its **Effect Level** knob also sets the level of the synth block.

One note at a time, like Monolithic Synthesis itself: chords don't work. MIDI Out needs a Melon Plugins build newer than 1.2.7; with an older one the pedal says that the synth needs MIDI Out.

## How it works

- **Order:** a synth gets the notes of the last block **before** it that sends MIDI. Several synths can follow the same one. "Add block" puts synths after the cab: amp and cab would distort them, modulation, delay and reverb still apply. Move the synth before the amp if you want it through the amp.
- **Audio:** a synth has no audio input. The signal goes past it and the synth's sound is added for the next block (`engine._path`), as with the tail of a delay that is switched off.
- **MIDI:** `catalog.py` reads the MIDI ports from the .ttl (`midi_in`, `midi_out`) and `engine._midi_path` connects them in JACK, like the audio.
- **No hanging notes:** before a MIDI connection goes away (block removed or moved, other preset) the engine bypasses the sender for 50 ms, which makes it end its note. Switching Monolithic Synthesis or the whole pedal off ends the note too.
- **Level:** Effect Level is sent as MIDI volume (CC 7), because the mda synths have no volume knob.

Install: `install-other-plugins.sh` installs Debian's `mda-lv2` (GPL). Tests: `software/melon-pedald/tests/test_synth.py`.

**Not checked on the Pi yet:** the feel and the real DSP cost (`tools/dsp_bench.py`).
