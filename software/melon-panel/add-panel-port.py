"""Makes an installed melon-pedald send its display messages to the ESP32 screen too (UDP port 5601).

Changes one line of display.py and leaves everything else as it is, so the pedal keeps the version it runs.
Newer versions of melon-pedald do this by themselves: then nothing is changed.

    python3 add-panel-port.py ~/melon-pedald        prints "changed" or "already there"
"""
import os
import shutil
import sys

LINE = "            self.sock.sendto(json.dumps(msg).encode(), self.addr)\n"
MORE = '            self.sock.sendto(json.dumps(msg).encode(), ("127.0.0.1", 5601))     # ESP32 screen (melon-panel)\n'


def main(folder):
    path = os.path.join(folder, "melon_pedald", "display.py")
    with open(path, encoding="utf-8", newline="") as f:
        src = f.read()
    if "5601" in src:
        print("already there")
        return 0
    eol = "\r\n" if "\r\n" in src else "\n"
    line, more = LINE.replace("\n", eol), MORE.replace("\n", eol)
    if src.count(line) != 1:
        print(f"{path} looks different from what this script knows: nothing changed", file=sys.stderr)
        return 1
    new = src.replace(line, line + more)
    compile(new, path, "exec")
    shutil.copy2(path, path + ".before-panel")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    print("changed")
    return 0


if __name__ == "__main__":
    sys.exit(main(os.path.expanduser(sys.argv[1])))
