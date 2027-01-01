"""Presets of one plugin (one block), like the preset row of Melon Plugins on the computer.

Two kinds, per plugin:
- Factory presets: "Default" + the plugin's own list, read-only. They come from melon_plugins'
  FactoryPresets.h files, extracted into factory_presets.json by software/tools/factory_presets/extract.py.
- User presets: .melonpreset files, the same XML format and folder layout as the desktop plugins
  (shared/MelonPresets.h):
      <presets root>/<Plugin name>/<Preset name>.melonpreset
      <MelonPreset plugin="Melon Chorus" name="Wide" version="1"><PARAM id="rate" value="0.8"/>...</MelonPreset>
  so a preset saved on the computer can be copied to the pedal and back. Root: $MELON_PRESETS_DIR,
  else ~/Documents/Melon Plugins/Presets (where JUCE's Linux builds look too).

A preset holds every parameter except Bypass, in real units, by parameter id; parameters it doesn't
list take their default. Melon NAM / Melon Cab keep their file as an attribute ("model" / "ir", an
absolute path on the computer). On the pedal it is matched to the library by its path inside the
library folder, else by file name. Factory presets never change the file (like on the computer).

Chain presets (presets.py) are a different thing: they store a whole chain in 24 slots.
"""
import json
import os
import re
import xml.etree.ElementTree as ET

FACTORY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "factory_presets.json")
DEFAULT_ROOT = os.path.expanduser("~/Documents/Melon Plugins/Presets")
EXT = ".melonpreset"
MAX_USER = 64                      # same limit as the desktop plugins
EXTRA_ATTR = {"model_index": "model", "ir_index": "ir"}   # library control -> attribute in the preset file


def _attr(c):
    """Attribute that keeps the file of a library control ("" = not saved: Melon Player's take)."""
    return EXTRA_ATTR.get(c.short_id) or (f"file_{c.short_id}" if c.kind == "path" else "")


_ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def legal_name(name):
    """Like juce::File::createLegalFileName: drop characters files can't have, trim, at most 128."""
    return _ILLEGAL.sub("", str(name)).strip()[:128].strip()


class PluginPresets:
    def __init__(self, root=None, factory_path=FACTORY_PATH):
        self.root = root or os.environ.get("MELON_PRESETS_DIR") or DEFAULT_ROOT
        try:
            with open(factory_path, encoding="utf-8") as f:
                self.factory = json.load(f)
        except (OSError, ValueError) as e:
            print(f"! no factory presets ({e})")
            self.factory = {}

    # --- listing ---
    def folder(self, plugin):
        return os.path.join(self.root, legal_name(plugin.name) or "Plugin")

    def user_files(self, plugin):
        """User preset files of a plugin, sorted by name (case-insensitive, like the desktop)."""
        d = self.folder(plugin)
        try:
            names = [n for n in os.listdir(d) if n.lower().endswith(EXT) and not n.startswith(".")]
        except OSError:
            return []
        return [os.path.join(d, n) for n in sorted(names, key=str.lower)]

    def entries(self, plugin):
        """[{"name", "factory": bool, "file": path or None}] : Default, factory presets, then user presets."""
        out = [{"name": "Default", "factory": True, "file": None, "values": {}}]
        for p in self.factory.get(plugin.name, []):
            out.append({"name": p["name"], "factory": True, "file": None, "values": p.get("values", {})})
        for path in self.user_files(plugin):
            out.append({"name": os.path.basename(path)[:-len(EXT)], "factory": False, "file": path})
        return out

    # --- reading ---
    def read(self, plugin, entry, libs=None):
        """(values {control key: value} for every non-library control, files {control key: rel path or None}).

        `files` only lists library controls the preset sets (user presets with a model / IR attribute).
        libs: {short_id: library.Library} for the plugin's library controls."""
        libs = libs or {}
        raw, extras = dict(entry.get("values") or {}), {}
        if entry.get("file"):
            root = ET.parse(entry["file"]).getroot()
            if root.tag != "MelonPreset":
                raise ValueError(f"{os.path.basename(entry['file'])} is not a Melon preset")
            for e in root.iter("PARAM"):
                try:
                    raw[e.get("id")] = float(e.get("value"))
                except (TypeError, ValueError):
                    pass
            extras = dict(root.attrib)
        values, files = {}, {}
        for c in plugin.controls:
            lib = libs.get(c.short_id)
            if lib is not None:
                attr = _attr(c)
                if attr and attr in extras:            # no attribute: keep the current file
                    files[c.key] = match_file(lib, extras[attr])
                continue
            v = float(raw.get(c.short_id, c.default))
            values[c.key] = min(max(v, min(c.minimum, c.maximum)), max(c.minimum, c.maximum))
        return values, files

    # --- writing ---
    def save(self, plugin, name, values, files=None, libs=None):
        """Write a user preset (replaces one with the same name). Returns its path. Raises ValueError."""
        legal = legal_name(name)
        if not legal:
            raise ValueError("enter a name for the preset")
        if any(e["factory"] and e["name"].lower() == legal.lower() for e in self.entries(plugin)):
            raise ValueError(f'"{legal}" is a factory preset name')
        path = os.path.join(self.folder(plugin), legal + EXT)
        if not os.path.exists(path) and len(self.user_files(plugin)) >= MAX_USER:
            raise ValueError(f"{plugin.name} already has {MAX_USER} user presets")
        root = ET.Element("MelonPreset", {"plugin": plugin.name, "name": legal, "version": "1"})
        libs = libs or {}
        for c in plugin.controls:
            if c.short_id == "bypass":
                continue
            lib = libs.get(c.short_id)
            if lib is not None:
                attr = _attr(c)
                rel = (files or {}).get(c.key)
                if attr:
                    root.set(attr, os.path.join(str(lib.root), rel) if rel else "")
                continue
            ET.SubElement(root, "PARAM", {"id": c.short_id, "value": _num(values.get(c.key, c.default))})
        os.makedirs(self.folder(plugin), exist_ok=True)
        tmp = path + ".tmp"
        ET.ElementTree(root).write(tmp, encoding="UTF-8", xml_declaration=True)
        with open(tmp, "rb+") as f:
            os.fsync(f.fileno())
        os.replace(tmp, path)
        return path

    def delete(self, entry):
        if entry.get("factory") or not entry.get("file"):
            raise ValueError("factory presets can't be deleted")
        os.remove(entry["file"])

    # --- which preset is this? ---
    def matches(self, plugin, entry, values, files=None, libs=None):
        """True if the block's sound is exactly this preset (for the "*" edited mark)."""
        try:
            want, want_files = self.read(plugin, entry, libs)
        except (OSError, ValueError, ET.ParseError):
            return False
        if any(abs(values.get(k, v) - v) > 1e-4 * max(1.0, abs(v)) for k, v in want.items()):
            return False
        return all((files or {}).get(k) == v for k, v in want_files.items())


def match_file(lib, path):
    """A model / IR path saved on another machine -> the same file in the pedal's library, or None."""
    if not path:
        return None
    lib.refresh()
    p = str(path).replace("\\", "/")
    root = str(lib.root).replace("\\", "/").rstrip("/") + "/"
    if p.startswith(root) and p[len(root):] in lib.files:
        return p[len(root):]
    name = p.rsplit("/", 1)[-1].lower()
    hits = [f for f in lib.files if f.rsplit("/", 1)[-1].lower() == name]
    if not hits:
        return None
    # same file name in several folders: the one whose folders match the end of the saved path best
    return max(hits, key=lambda f: len(os.path.commonprefix([f.lower()[::-1], p.lower()[::-1]])))


def _num(v):
    v = float(v)
    return str(int(v)) if v == int(v) and abs(v) < 1e15 else repr(v)
