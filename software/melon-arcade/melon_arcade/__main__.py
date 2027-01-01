"""Melon Arcade: launcher + emulator for NES, SNES, Genesis and Doom games on the Melon Pedal.

Started and stopped by melon-pedald (browser -> Games -> Melon Arcade; knob 1 press quits). Runs as its own
process on the UI cores (0-1), never on the audio cores. Its picture goes to melon-display through shared
memory, its sound to JACK (mixed with the guitar at the outputs), its controls come from the game controller.

    python3 -m melon_arcade --playback system:playback_1,system:playback_2 --theme watermelon

Launcher:  D-pad up/down = game · left/right or L/R = Recent / NES / SNES / Genesis / Doom · A = play (picks up
           where you left) · X = start over · B = quit the arcade
In a game: Home (or Select + Start) = menu: resume, save / load state, reset, volume, quit to the games.
           Leaving a game saves where you were; the cartridge save (SRAM) is kept too.
Without a controller, the pedal's knobs work the launcher and the menu: turn 1 = up / down, turn 2 = left / right,
press 4 = A, press 2 = B, press 3 = menu. Doom can be played with them too (controls.py).
"""
import argparse
import os
import signal
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _display_path(arg):
    """melon-display's package (fonts, themes, slices): --display-dir, $MELON_DISPLAY_DIR, /opt, or the repo."""
    for d in (arg, os.environ.get("MELON_DISPLAY_DIR"), "/opt/melon-display", os.path.join(HERE, "..", "melon-display")):
        if d and os.path.isdir(os.path.join(d, "melon_display")):
            return os.path.abspath(d)
    raise SystemExit("melon-arcade: melon-display not found (--display-dir)")


REPEAT_AFTER, REPEAT_EVERY = 0.4, 0.08
AUDIO_AHEAD = 0.05                      # seconds of sound kept ready (the emulator follows the sound clock)


class Arcade:
    def __init__(self, args):
        from . import controls, frame, library, pad, sound_or_none
        self.args = args
        self.theme = args.theme
        self.lib = library.Library(args.roms, args.data)
        self.lib.scan()
        self.out = frame.FrameOut(args.fb)
        self.pad = pad.Pad()
        self.pad.start()
        self.sound = sound_or_none(args.playback.split(",") if args.playback else [], self.lib.settings["volume"])
        self.knobs = controls.Knobs()
        self.playing = None                              # the System being played (None: launcher or a menu)
        self.link = controls.Link(getattr(args, "link", None), self.pedal_message)
        self.link.start()
        self.stop = False
        self.tab, self.sel = 0, {}
        self.last_scan = time.monotonic()
        tabs = self.tabs()
        if not tabs[0][2]:                               # nothing recent: the first system with games
            self.tab = next((i for i, t in enumerate(tabs) if t[2]), 0)

    # ---------------------------------------------------------------- the pedal's knobs and footswitch
    def pedal_message(self, m):
        """From melon-pedald (link thread): the game's controls, or button presses for the launcher and the menus."""
        put = self.pad.events.put
        s = self.playing
        if "turn" in m:
            k, d = int(m["turn"]), int(m["d"])
            if s is not None:
                if s.controls:
                    self.knobs.turn(k, d, int(m.get("a", 1)))
            elif k in (0, 1):
                for _ in range(min(abs(d), 8)):
                    put(("press", (("up", "down"), ("left", "right"))[k][d > 0]))
        elif "press" in m:
            k, down = int(m["press"]), bool(m["down"])
            if k == 2 and down:
                put(("menu",))
            elif s is not None:
                if s.controls:
                    self.knobs.press(k, down)
            elif down and k in (1, 3):
                put(("press", "a" if k == 3 else "b"))
            if not down:
                self.knobs.press(k, False)
        elif "foot" in m:
            if s is not None and s.controls or not m["down"]:
                self.knobs.foot(int(m["foot"]), bool(m["down"]))

    # ---------------------------------------------------------------- launcher
    def tabs(self):
        from .library import SYSTEMS
        return [("recent", "RECENT", self.lib.recent_games())] + [(s.id, s.label, self.lib.games[s.id]) for s in SYSTEMS]

    def draw_launcher(self):
        from . import screens
        from .library import BY_ID
        tabs = self.tabs()
        tid, label, games = tabs[self.tab]
        sel = min(self.sel.get(tid, 0), max(0, len(games) - 1))
        self.sel[tid] = sel
        rows = [(g.name, BY_ID[g.system].label if tid == "recent" else "", self.lib.has(g, "auto")) for g in games]
        empty = None
        if not games:
            if tid == "recent":
                empty = ("Nothing played yet", "Games you play show up here.", "L / R: NES · SNES · Genesis")
            elif not self.lib.core(tid):
                empty = (f"{label} core not installed", "Run melon-arcade/install.sh on the pedal.", "")
            else:
                folder = {"nes": "NES", "snes": "SNES", "genesis": "Genesis", "doom": "Doom"}[tid]
                empty = (f"No {label} games yet", f"USB stick: put_ROMs_here/{folder}/",
                         f"or the network share: Melon/ROMs/{folder}/")
        counts = [(t[1], len(t[2]) if t[0] != "recent" else None) for t in tabs]
        img = screens.launcher(self.theme, self.pad.name, counts, self.tab, rows, sel, empty, recent=tid == "recent")
        self.show_image(img)

    def show_image(self, img):
        from . import frame
        self.out.show(frame.from_image(img))

    def launcher(self):
        import queue
        self.draw_launcher()
        held_since = held_next = None
        while not self.stop:
            try:
                ev = self.pad.events.get(timeout=0.05)
            except queue.Empty:
                ev = None
            now = time.monotonic()
            tid, _, games = self.tabs()[self.tab]
            from . import libretro as lr
            ud = self.pad.bits & ((1 << lr.UP) | (1 << lr.DOWN))     # D-pad held: repeat
            if ud and held_since is None:
                held_since, held_next = now, now + REPEAT_AFTER
            elif not ud:
                held_since = None
            if ud and held_since is not None and now >= held_next and ev is None:
                ev = ("press", "up" if ud >> lr.UP & 1 else "down")
                held_next = now + REPEAT_EVERY
            if ev is None:
                if now - self.last_scan > 8:                         # ROMs added by a USB import or the share
                    self.last_scan = now
                    before = {k: len(v) for k, v in self.lib.games.items()}
                    self.lib.scan()
                    if before != {k: len(v) for k, v in self.lib.games.items()}:
                        self.draw_launcher()
                continue
            if ev[0] == "pad":
                self.draw_launcher()
                continue
            if ev[0] != "press":
                continue
            b = ev[1]
            n = len(games)
            if b in ("up", "down") and n:
                self.sel[tid] = (self.sel.get(tid, 0) + (-1 if b == "up" else 1)) % n
            elif b in ("left", "right", "l", "r"):
                self.tab = (self.tab + (-1 if b in ("left", "l") else 1)) % len(self.tabs())
            elif b in ("a", "start", "x") and n:
                self.play(games[self.sel.get(tid, 0)], fresh=(b == "x"))
                if tid == "recent":
                    self.sel[tid] = 0
            elif b == "b":
                return
            else:
                continue
            self.draw_launcher()

    # ---------------------------------------------------------------- playing
    def play(self, game, fresh=False):
        from . import libretro as lr
        from . import screens
        from .library import BY_ID
        self.show_image(screens.message(self.theme, game.name, f"Loading {BY_ID[game.system].label} game…"))
        path = self.lib.core(game.system)
        if not path:
            return self.notice(f"{BY_ID[game.system].label} core not installed", "Run melon-arcade/install.sh")
        core = None
        system = BY_ID[game.system]
        if system.mute or system.controls:
            self.link.send(mute=system.mute, foot=system.controls)
        try:
            pad, knobs = self.pad, self.knobs
            core = lr.Core(path, self.lib.system_dir(), self.lib.save_dir(), system.options,
                           on_video=self.out.show_tall if system.tall else self.out.show_game, on_audio=self._audio,
                           input_bits=(lambda: pad.buttons | knobs.bits()) if system.controls else (lambda: pad.bits),
                           analog=lambda stick, axis: knobs.analog(stick, axis) or pad.analog(stick, axis),
                           device=system.device)
            if core.info.need_fullpath and not game.path.lower().endswith(".zip"):
                inner, data = None, None                 # the core opens the file itself
            else:
                inner, data = game.rom_bytes()
            rom_path = game.path
            if core.info.need_fullpath and game.path.lower().endswith(".zip"):
                tmp = os.path.join(tempfile.gettempdir(), "melon-arcade")
                os.makedirs(tmp, exist_ok=True)
                rom_path = os.path.join(tmp, os.path.basename(inner))
                with open(rom_path, "wb") as f:
                    f.write(data)
            elif game.path.lower().endswith(".zip"):     # from memory: the inner name tells the core the type
                rom_path = os.path.join(os.path.dirname(game.path), os.path.basename(inner))
            core.load(rom_path, data)
            core.set_sram(self.lib.read(game, "srm"))
            if not fresh:
                state = self.lib.read(game, "auto")
                if state:
                    core.run()
                    core.load_state(state)
            self.lib.played(game)
            print(f"arcade: {game.name} ({core.name}, {core.fps:.2f} fps, {core.sample_rate:.0f} Hz)", flush=True)
            self.loop(game, core)
        except Exception as e:
            print(f"! arcade: {game.rel}: {e!r}", flush=True)
            self.notice("This game would not start", str(e)[:60])
        finally:
            if core is not None:
                try:
                    if core.loaded:
                        self.lib.write(game, "auto", core.save_state())
                        self.lib.write(game, "srm", core.sram())
                finally:
                    core.close()
            if self.sound:
                self.sound.clear()
            if system.mute or system.controls:
                self.link.send(mute=False, foot=False)

    def _audio(self, samples, rate):
        if self.sound:
            self.sound.push(samples, rate)

    def loop(self, game, core):
        from .library import BY_ID
        self.knobs.release()
        self.playing = BY_ID[game.system]
        try:
            self._loop(game, core)
        finally:
            self.playing = None

    def _run(self, core):
        core.run()
        self.knobs.frame()

    def _loop(self, game, core):
        import queue
        period = 1.0 / core.fps
        next_t = time.monotonic()
        while not self.stop and not core.done:
            try:
                while True:
                    ev = self.pad.events.get_nowait()
                    if ev[0] == "menu" or ev == ("pad", False):
                        system, self.playing = self.playing, None      # the knobs work the menu meanwhile
                        self.knobs.release()
                        if self.menu(game, core) == "quit":
                            return
                        self.playing = system
                        next_t = time.monotonic()
            except queue.Empty:
                pass
            now = time.monotonic()
            if self.sound and self.sound.ok:
                if self.sound.buffered() < AUDIO_AHEAD:
                    self._run(core)
                else:
                    time.sleep(0.002)
            elif now >= next_t:
                self._run(core)
                next_t += period
                if now - next_t > 0.25:
                    next_t = now
            else:
                time.sleep(min(0.004, next_t - now))

    def menu(self, game, core):
        """The in-game menu. Returns "quit" to go back to the games."""
        import queue
        from . import frame, screens
        if self.sound:
            self.sound.clear()
        base = frame.to_image(getattr(self.out, "last", self.out.canvas))
        sel, note = 0, ""
        while not self.stop:
            has = self.lib.has(game, "state")
            vol = self.lib.settings["volume"]
            self.show_image(screens.game_menu(self.theme, base, game.name, sel, vol, has, note))
            try:
                ev = self.pad.events.get(timeout=0.25)
            except queue.Empty:
                continue
            if ev[0] == "menu":
                return None
            if ev[0] != "press":
                continue
            b, note = ev[1], ""
            item = screens.MENU[sel]
            if b in ("up", "down"):
                sel = (sel + (-1 if b == "up" else 1)) % len(screens.MENU)
            elif b in ("left", "right") and item == "Volume":
                v = round(min(1.0, max(0.0, vol + (0.1 if b == "right" else -0.1))), 2)
                self.lib.settings["volume"] = v
                self.lib.save_settings()
                if self.sound:
                    self.sound.volume = v
            elif b == "b":
                return None
            elif b in ("a", "start"):
                if item == "Resume":
                    return None
                if item == "Save state":
                    self.lib.write(game, "state", core.save_state())
                    note = "Saved"
                elif item == "Load state" and has:
                    core.load_state(self.lib.read(game, "state"))
                    return None
                elif item == "Reset game":
                    core.reset()
                    return None
                elif item == "Quit to games":
                    return "quit"
        return "quit"

    def notice(self, title, line=""):
        from . import screens
        self.show_image(screens.message(self.theme, title, line))
        time.sleep(2.5)

    def run(self):
        try:
            self.launcher()
        finally:
            if self.sound:
                self.sound.close()
            self.out.close()


def main():
    ap = argparse.ArgumentParser(prog="melon-arcade", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--playback", default="", help="JACK playback ports for the game sound (comma separated)")
    ap.add_argument("--theme", default="watermelon", help="melon theme of the pedal's screen")
    ap.add_argument("--roms", default=os.environ.get("MELON_ROMS_DIR", "/data/media/ROMs"))
    ap.add_argument("--data", default=os.environ.get("MELON_ARCADE_DATA", "/data/arcade"))
    ap.add_argument("--fb", default="/dev/shm/melon-arcade.fb", help="shared-memory frame for melon-display")
    ap.add_argument("--display-dir", default=None, help="folder holding melon_display (fonts, themes)")
    ap.add_argument("--link", type=int, default=None, help="socket to melon-pedald (a file descriptor it passes on)")
    args = ap.parse_args()
    sys.path.insert(0, _display_path(args.display_dir))
    try:
        os.sched_setaffinity(0, {0, 1})          # the UI cores: never the audio cores 2-3
    except (AttributeError, OSError):
        pass
    app = Arcade(args)

    def stop(*_):
        app.stop = True
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    app.run()


if __name__ == "__main__":
    main()
