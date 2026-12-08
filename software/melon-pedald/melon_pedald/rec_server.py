"""Wi-Fi download of the recorder's takes, for the Android app.

A tiny read-only HTTP server on the pedal's network (port 5602) that only serves the WAV files of the
Recordings folder, at  http://<pedal ip>:5602/rec/<token>/<file>.wav
The token is random for every controller start and only reaches the app over Bluetooth (ev "rec_list"),
so other devices on the network can't list or fetch the takes. No listing, no upload, no delete, and
the take being recorded is not served. Deleting a take is a Bluetooth op (remote.py "rec_delete"). Bluetooth is far too slow for audio (~17 MB per minute of WAV).
Works only when the phone and the pedal are on the same Wi-Fi network.
"""
import os
import re
import secrets
import shutil
import subprocess
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 5602
NAME = re.compile(r"^[A-Za-z0-9._-]+\.wav$")


def take_info(path):
    """{name, bytes, seconds, mtime} of a WAV take (seconds None if the header can't be read)."""
    st = os.stat(path)
    secs = None
    try:
        with wave.open(path, "rb") as w:
            secs = round(w.getnframes() / float(w.getframerate()), 1)
    except (wave.Error, EOFError, OSError, ZeroDivisionError):
        pass
    return {"name": os.path.basename(path), "bytes": st.st_size, "seconds": secs, "mtime": int(st.st_mtime)}


def list_takes(folder, skip=None):
    """Newest first. skip = path being recorded."""
    if not folder or not os.path.isdir(folder):
        return []
    out = []
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if NAME.match(name) and os.path.isfile(path) and path != skip:
            try:
                out.append(take_info(path))
            except OSError:
                pass
    return sorted(out, key=lambda t: (t["mtime"], t["name"]), reverse=True)


def delete_take(folder, name, busy=None):
    """Delete one take of the Recordings folder. Raises ValueError for a bad name / the take being recorded."""
    if not NAME.match(str(name)):
        raise ValueError("not a recording")
    path = os.path.join(folder, name)
    if path == busy:
        raise ValueError("that take is being recorded")
    if not os.path.isfile(path):
        raise ValueError(f"{name} is not on the pedal")
    os.remove(path)
    return path


def local_ips():
    """IPv4 addresses of the pedal on its networks (Wi-Fi / Ethernet), loopback excluded."""
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [a for a in out.split() if re.match(r"^\d+\.\d+\.\d+\.\d+$", a) and not a.startswith("127.")]


class RecServer:
    def __init__(self, folder_fn, busy_fn=lambda: None, port=PORT, host="0.0.0.0"):
        self.folder_fn = folder_fn      # -> the Recordings folder now
        self.busy_fn = busy_fn          # -> path being recorded (not served) or None
        self.port = port
        self.host = host
        self.token = secrets.token_hex(8)
        self.httpd = None

    def base_urls(self):
        port = self.httpd.server_address[1] if self.httpd else self.port
        return [f"http://{ip}:{port}/rec/{self.token}/" for ip in local_ips()]

    def start(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):      # quiet: the journal shows the controller's own lines
                pass

            def _resolve(self):
                parts = self.path.split("?")[0].split("/")
                # "", "rec", token, file
                if len(parts) != 4 or parts[1] != "rec" or not secrets.compare_digest(parts[2], server.token):
                    return None
                name = parts[3]
                if not NAME.match(name):
                    return None
                folder = server.folder_fn()
                path = os.path.join(folder, name) if folder else None
                if not path or not os.path.isfile(path) or path == server.busy_fn():
                    return None
                return path

            def _head(self, path):
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(os.path.getsize(path)))
                self.send_header("Content-Disposition", f'attachment; filename="{os.path.basename(path)}"')
                self.end_headers()

            def do_HEAD(self):
                path = self._resolve()
                if path is None:
                    return self.send_error(404)
                self._head(path)

            def do_GET(self):
                path = self._resolve()
                if path is None:
                    return self.send_error(404)
                self._head(path)
                try:
                    with open(path, "rb") as f:
                        shutil.copyfileobj(f, self.wfile, 256 * 1024)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.httpd = ThreadingHTTPServer((self.host, self.port), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="rec-http").start()
        return self

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
