"""The arcade's games: ROM folders, cores, save files, recently played and settings.

ROMs live in /data/media/ROMs (USB stick folder put_ROMs_here, or the network share "Melon" -> ROMs):
    ROMs/NES/...      .nes .fds .unf .unif
    ROMs/SNES/...     .sfc .smc .fig .swc .bs
    ROMs/Genesis/...  .md .gen .smd .bin (+ .sms .gg .sg: Master System / Game Gear, same core)
    ROMs/Doom/...     .wad (doom/install-doom.sh puts Meloom, the Melon version of Freedoom, there)
Sub-folders are fine; .zip files too (one game per zip). Files right in ROMs/ go by their extension.
Saves, save states and settings: /data/arcade (deleting it forgets them; the ROMs stay).
"""
import json
import os
import re
import zipfile
from dataclasses import dataclass, field

ROMS_DIR = "/data/media/ROMs"
DATA_DIR = "/data/arcade"
CORE_DIRS = ["/usr/lib/aarch64-linux-gnu/libretro", "/usr/lib/x86_64-linux-gnu/libretro", "/usr/lib/libretro",
             "/usr/local/lib/libretro", os.path.expanduser("~/.config/retroarch/cores")]
RECENT_MAX = 20


@dataclass
class System:
    id: str
    label: str
    full: str
    core: str                 # core file name
    exts: tuple
    folders: tuple
    options: dict = field(default_factory=dict)
    device: int = None        # libretro controller type (None = the core's default pad)
    controls: bool = False    # played with both sticks, or the pedal's knobs and footswitch (controls.py)
    mute: bool = False        # the guitar is muted while it plays
    tall: bool = False        # a 320x200 picture made for a 4:3 screen: stretched to all 240 lines


SYSTEMS = [
    System("nes", "NES", "Nintendo Entertainment System", "nestopia_libretro.so",
           ("nes", "fds", "unf", "unif"), ("nes", "famicom", "fc", "nintendo")),
    System("snes", "SNES", "Super Nintendo", "snes9x_libretro.so",
           ("sfc", "smc", "fig", "swc", "bs"), ("snes", "sfc", "superfamicom", "super nintendo", "super famicom")),
    System("genesis", "Genesis", "Sega Genesis / Mega Drive", "genesis_plus_gx_libretro.so",
           ("md", "gen", "smd", "bin", "sms", "gg", "sg"),
           ("genesis", "megadrive", "mega drive", "md", "mastersystem", "master system", "sms", "gg", "gamegear")),
    System("doom", "DOOM", "Doom (Freedoom)", "prboom_libretro.so", ("wad",), ("doom", "freedoom"),
           options={"prboom-resolution": "320x200"}, device=0x305,       # "Gamepad Modern": two sticks
           controls=True, mute=True, tall=True),
]
BY_ID = {s.id: s for s in SYSTEMS}


def pretty(stem):
    """'Super Mario World (USA) [!]' -> 'Super Mario World'."""
    s = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", stem).replace("_", " ").strip()
    return re.sub(r"\s+", " ", s) or stem


@dataclass
class Game:
    system: str
    path: str                 # absolute
    rel: str                  # relative to the ROMs folder (the key for saves and "recent")

    @property
    def name(self):
        return pretty(os.path.splitext(os.path.basename(self.rel))[0])

    @property
    def save_stem(self):
        s = os.path.splitext(self.rel)[0]
        return re.sub(r"[/\\:]+", " - ", s)

    def rom_bytes(self):
        """(name inside, bytes) of the game: the zip's ROM, or the file."""
        if self.path.lower().endswith(".zip"):
            sysm = BY_ID[self.system]
            with zipfile.ZipFile(self.path) as z:
                for n in z.namelist():
                    if os.path.splitext(n)[1].lower().lstrip(".") in sysm.exts:
                        return n, z.read(n)
            raise ValueError("no game file inside this zip")
        with open(self.path, "rb") as f:
            return os.path.basename(self.path), f.read()


def system_of(rel, exts_only=False):
    """System id of a ROM path relative to ROMs/ (by its top folder, else its extension), or None."""
    parts = rel.replace("\\", "/").split("/")
    ext = os.path.splitext(parts[-1])[1].lower().lstrip(".")
    if len(parts) > 1 and not exts_only:
        top = parts[0].lower().replace("_", " ").replace("-", " ")
        for s in SYSTEMS:
            if top in s.folders or top.replace(" ", "") in s.folders:
                return s.id if (ext in s.exts or ext == "zip") else None
    for s in SYSTEMS:
        if ext in s.exts:
            return s.id
    return None


def find_core(system, dirs=None):
    for d in dirs or CORE_DIRS:
        p = os.path.join(d, BY_ID[system].core)
        if os.path.exists(p):
            return p
    return None


class Library:
    def __init__(self, roms=ROMS_DIR, data=DATA_DIR, core_dirs=None):
        self.roms = roms
        self.data = data
        self.core_dirs = core_dirs
        self.games = {s.id: [] for s in SYSTEMS}
        for sub in ("saves", "states", "system"):
            os.makedirs(os.path.join(data, sub), exist_ok=True)
        self.recent = self._json("recent.json", [])
        self.settings = {"volume": 0.5}
        self.settings.update(self._json("settings.json", {}))

    # ---------------------------------------------------------------- files
    def _json(self, name, default):
        try:
            with open(os.path.join(self.data, name), encoding="utf-8") as f:
                v = json.load(f)
                return v if isinstance(v, type(default)) else default
        except (OSError, ValueError):
            return default

    def _write(self, name, value):
        p = os.path.join(self.data, name)
        try:
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                json.dump(value, f, indent=1)
            os.replace(p + ".tmp", p)
        except OSError as e:
            print(f"! arcade: could not save {name} ({e})", flush=True)

    def save_settings(self):
        self._write("settings.json", self.settings)

    # ---------------------------------------------------------------- games
    def scan(self):
        self.games = {s.id: [] for s in SYSTEMS}
        if os.path.isdir(self.roms):
            for root, dirs, files in os.walk(self.roms, followlinks=False):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                for f in files:
                    if f.startswith("."):
                        continue
                    full = os.path.join(root, f)
                    rel = os.path.relpath(full, self.roms).replace(os.sep, "/")
                    sid = system_of(rel)
                    if sid is None and f.lower().endswith(".zip"):
                        sid = self._zip_system(full)
                    if sid:
                        self.games[sid].append(Game(sid, full, rel))
        for lst in self.games.values():
            lst.sort(key=lambda g: g.name.lower())
        return self.games

    @staticmethod
    def _zip_system(path):
        try:
            with zipfile.ZipFile(path) as z:
                for n in z.namelist():
                    sid = system_of(n, exts_only=True)
                    if sid:
                        return sid
        except (OSError, zipfile.BadZipFile):
            pass
        return None

    def core(self, system):
        return find_core(system, self.core_dirs)

    def find(self, system, rel):
        return next((g for g in self.games.get(system, []) if g.rel == rel), None)

    def recent_games(self):
        out = []
        for sid, rel in self.recent:
            g = self.find(sid, rel)
            if g:
                out.append(g)
        return out

    def played(self, game):
        self.recent = [[game.system, game.rel]] + [r for r in self.recent if r != [game.system, game.rel]]
        self.recent = self.recent[:RECENT_MAX]
        self._write("recent.json", self.recent)

    # ---------------------------------------------------------------- saves
    def path(self, game, kind):
        """kind: srm (cartridge save), auto (state when leaving), state (the manual slot)."""
        folder = "saves" if kind == "srm" else "states"
        ext = {"srm": ".srm", "auto": ".auto.state", "state": ".state"}[kind]
        d = os.path.join(self.data, folder, game.system)
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, game.save_stem + ext)

    def has(self, game, kind):
        return os.path.exists(self.path(game, kind))

    def read(self, game, kind):
        try:
            with open(self.path(game, kind), "rb") as f:
                return f.read()
        except OSError:
            return None

    def write(self, game, kind, data):
        if not data:
            return
        p = self.path(game, kind)
        try:
            with open(p + ".tmp", "wb") as f:
                f.write(data)
            os.replace(p + ".tmp", p)
        except OSError as e:
            print(f"! arcade: could not write {os.path.basename(p)} ({e})", flush=True)

    def system_dir(self):
        return os.path.join(self.data, "system")

    def save_dir(self):
        return os.path.join(self.data, "saves")
