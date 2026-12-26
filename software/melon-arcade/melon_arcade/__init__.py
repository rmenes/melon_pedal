"""Melon Arcade: NES, SNES, Genesis and Doom games on the Melon Pedal (libretro cores), in the Melon design."""


def sound_or_none(playback, volume):
    """The JACK sound output, or None when it can't start (the games then play silently)."""
    try:
        from .audio import Sound
        s = Sound(playback, volume)
        return s if s.ok else None
    except Exception as e:
        print(f"arcade: no sound ({e!r})", flush=True)
        return None
