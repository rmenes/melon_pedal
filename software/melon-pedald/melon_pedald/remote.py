"""Remote-control API for apps: the Bluetooth bridge (melon-ble) and the web interface (web_server.py).

JSON lines over TCP, local only (127.0.0.1:5601). One JSON object per line.

  app -> pedal   {"op": ...}
    hello        {"op":"hello","app":"android","proto":1}   -> hello, plugins, presets, plugin, state
    get          {"op":"get","what":"all"|"state"|"plugin"|"plugins"|"presets"|"audio"}
    set          {"op":"set","gen":3,"i":5,"v":-2.5}        parameter i of the selected block's plugin
    bypass       {"op":"bypass","on":true}                   ("on" missing = toggle)
    page         {"op":"page","n":2}                         knob page on the pedal (0-based)
    load_plugin  {"op":"load_plugin","i":4}                  put plugin i into the selected block
    add_block    {"op":"add_block","i":4,"pos":2}            add plugin i as a new block (pos missing =
                                                             its category's place in the chain)
    remove_block {"op":"remove_block","b":3}                 blocks are 0-based positions in the chain
    move_block   {"op":"move_block","b":3,"to":1}
    block_on     {"op":"block_on","b":3,"on":false}          ("on" missing = toggle)
    select_block {"op":"select_block","b":3}                 the block on the knobs / Sound screen
    load_preset  {"op":"load_preset","slot":0}               0-23
    save_preset  {"op":"save_preset","slot":0,"name":"Crunch"}
    pp_load      {"op":"pp_load","gen":3,"i":2}              plugin preset i (index into ev "pp" list) into the
                                                             selected block
    pp_save      {"op":"pp_save","gen":3,"name":"My Lead"}   save the selected block as a user preset of its plugin
                                                             (same name = replace; factory names are refused)
    pp_delete    {"op":"pp_delete","gen":3,"i":12}           delete a user preset (factory ones can't be)
    lib_list     {"op":"lib_list","gen":3,"i":8,"folder":"Marshall"}  folder of a library control ("" = top)
    set_file     {"op":"set_file","gen":3,"i":8,"path":"Marshall/JCM800.nam"}   path null = no file
    audio_set    {"op":"audio_set","in":"1+2","out":"3+4"}   inputs / outputs of the interface (either may be
                                                             missing); ids from ev "audio". Instant, remembered
                                                             per interface
    split_set    {"op":"split_set","on":true}                split output on/off (Left = chain, Right = chain +
                 {"op":"split_set","i":1,"v":6000}           Melon Cab); i/v = a Melon Cab control (index into
                 {"op":"split_set","i":3,"path":"A/B.wav"}   ev "split" controls); path = its IR (null = none)
    split_lib    {"op":"split_lib","i":3,"folder":""}        IR library folder for the split cab -> ev "split_lib"
    hw_set       {"op":"hw_set","flip":true}                 pedal hardware (hardware.py): LCD turned 180°
                 {"op":"hw_set","midi_ch":1,"midi_out":"usb:USB MIDI Interface"}   the pedal's MIDI channel (0 = any),
                  where the other channels go ("" = nowhere; choices: "outs" in ev "midi")
                 {"op":"hw_set","pc":"chain"|"plugin"|"scene"|"off","trails":true}   MIDI Program Change, trails
                 {"op":"hw_set","knob":0,"turn":2,"reverse":true,"press":2}   knob 0-3 <- encoder 0-3
                 {"op":"hw_set","fs1":"bypass"|"player","fs2":"scenes"|"player"}   what the footswitches do
                 {"op":"hw_set","theme":"gothic-melon"}      screen colours + boot animation (ev "hw" lists them)
                 {"op":"hw_set","boot_anim":true}            play the boot animation once on the LCD (preview)
                 {"op":"hw_set","game":"tempest"}            start a game on the LCD: breakout, tempest, kaboom, snake
                                                             (true = breakout, false = quit the game)
                 {"op":"hw_set","saver":5,"screen_off":30,"shift":true}   screen protection: minutes to the screen
                                                             saver (0/2/5/10/30) and panel off (0/15/30/60), pixel shift
                 {"op":"hw_set","reset":true}                (any field may be missing); saved on the pedal
    hw_watch     {"op":"hw_watch","on":true,"learn":false}   send ev "hw_input" for every encoder turn / press
                                                             for 2 minutes (on false = stop). learn true: the
                                                             encoders only report, they don't act on the pedal
    rec          {"op":"rec","on":true}                      record the outputs (as heard) to a WAV take
    rec_list     {"op":"rec_list"}                           -> ev "rec_list" (the takes + Wi-Fi download URLs)
    rec_delete   {"op":"rec_delete","name":"take-0003.wav"}  delete a take (not the one being recorded) -> ev "rec_list"
    player       {"op":"player","on":true,"mode":"loop"}     play / stop the Melon Player block's take (player.py; "on"
                                                             missing = toggle; mode missing = its Mode knob) -> ev "player"
    player_set   {"op":"player_set","file":"take-0003.wav","mode":"once","level":-6}   the Player block's Take (null =
                                                             none), Mode, Level (any may be missing)
    scene_recall {"op":"scene_recall","n":1}                 scene A-D = 0-3 of the live sound (ramped over scene_ramp)
    scene_save   {"op":"scene_save","n":1,"name":"Lead","store":true}   the live values as scene n; store true =
                                                             also save the chain preset it came from (if any)
    scene_clear  {"op":"scene_clear","n":1,"store":true}
    scene_ramp   {"op":"scene_ramp","s":0.5}                 scene change ramp (0 = at once, up to 10 s)
    scene_trim   {"op":"scene_trim","db":-1.5}               level trim of the scene in use (melon-mix)
    dsp_reset    {"op":"dsp_reset"}                          start the timing stats again
    audio_buffer {"op":"audio_buffer","period":128,"nperiods":2}   JACK buffer for this interface; restarts the
                                                             audio (a few seconds), the sound comes back
    t3k_download {"op":"t3k_download","url":"https://...","token":"...","format":"nam","tone":"JCM800",
                  "name":"Crunch","tone_id":123,"model_id":456}   the pedal downloads a TONE3000 model / IR into its
                                                             library (tone3000.py); the token is used once, not kept
    wifi_status  {"op":"wifi_status"}                        -> ev "wifi" (status, saved)
    wifi_scan    {"op":"wifi_scan"}                          -> ev "wifi" (busy, then networks)
    wifi_connect {"op":"wifi_connect","ssid":"Studio","password":"...","hidden":false}
    wifi_forget  {"op":"wifi_forget","ssid":"Studio"}
    midi_status  {"op":"midi_status"}                        -> ev "midi" (ports, rules, saved controllers, bt)
    midi_scan    {"op":"midi_scan"}                          -> ev "midi" (busy, then found): Bluetooth MIDI
                                                             controllers nearby (bt_midi.py, own thread)
    midi_add     {"op":"midi_add","mac":"AA:BB:..","name":"CHOCOLATE"}   connect + remember a controller
    midi_forget  {"op":"midi_forget","mac":"AA:BB:.."}
    midi_map_set {"op":"midi_map_set","rules":[{"type":"cc","ch":0,"num":20,"when":"press",
                  "action":"preset_next","slot":0,"src":""},...]}   replace the MIDI map (midi_map.py)
                  more fields for some actions: "plugin", "param", "lo", "hi" (midi_map.py)
    midi_rule_set {"op":"midi_rule_set","i":2,"rule":{...},"rev":7}   replace one rule (i null / missing = add it);
                                                             rev (optional) = the "rev" of the map the app shows:
                                                             refused when the map changed since
    midi_rule_delete {"op":"midi_rule_delete","i":2,"rev":7}
    midi_params  {"op":"midi_params","plugin":"https://..."} -> ev "midi_params": what a rule can move in a plugin
    midi_map_reset {"op":"midi_map_reset"}                   remove all rules (PCs follow the hw "pc" setting)
    midi_watch   {"op":"midi_watch","on":true}               send ev "midi_in" for every PC / CC for 2 minutes
                 {"op":"midi_watch","on":true,"learn":true}   and for 20 s (send again to go on) the messages only
                                                             report, they don't act: learning a button
    level_watch  {"op":"level_watch","on":true}              send ev "levels" (live meter) for 2 minutes
    level_check  {"op":"level_check","seconds":10}           measure while the guitarist plays hard -> ev "level_check"
    level_cancel {"op":"level_cancel"}
    level_set    {"op":"level_set","db":-3.5}                the preset's level (save the preset to keep it)
    level_lcd    {"op":"level_lcd","on":true}                IN / OUT meter in the LCD header (until the pedal restarts)
    web_password {"op":"web_password","password":"..."}      new password of the web interface (web_auth.py); not from
                                                             the web itself, which asks for the current one -> ev "web"

  pedal -> app   {"ev": ...}
    hello        {"ev":"hello","proto":1,"name":"Melon Pedal","version":"0.5","features":["chain","audio","split"]}
    plugins      {"ev":"plugins","list":[{"i","name","uri","n","cat","tag","type","fam","fam_label","cost"(,"cost_light")}],
                  "current":i,"families":[{"id","label","n"}],"types":["gate",...]}   (list sorted by family, type, name)
                 cost = DSP % one new block of it adds before the 1.1 chain factor (Melon NAM: with a model
                 at Full; cost_light = at Light)
    presets      {"ev":"presets","bank_size":6,"slots":[null | {"name","plugin_name","plugin"}]}
    pp           {"ev":"pp","gen":3,"plugin":"Melon Chorus","list":[{"name":"Default","f":true},...],
                  "cur":2,"name":"Wide","edited":false}       presets of the selected block's plugin (f = factory,
                                                             read-only; then the user's .melonpreset files, as on the
                                                             computer). cur = the block's preset (-1 = none). Sent
                                                             after hello, on get "pp", and when the list or cur /
                                                             edited changes
    plugin       {"ev":"plugin","gen":3,"i":4,"name","uri","controls":[{"l","min","max","d","u","k","log","o"}]}
                 k = "float" | "int" | "toggle" | "enum";  o = [[value,label],...] for enums
                 lib = "NAM" | "IR" for Melon NAM / Melon Cab file controls (model_index / ir_index)
    state        {"ev":"state","gen":3,"slot":0|null,"edited":bool,"bypass":bool,"page":0,"pages":8,
                  "mode":"play"|"browse"|"save","values":[...],
                  "layout":[[i,i,i,-1],...],"bands":[i,...] (knob pages / GraphicEQ bands in use, control indices),
                  "files":[null | "Marshall/JCM800.nam", ...],    chosen file per control (lib controls)
                  "cur":2, "chain":[{"b","i","name","uri","cat","tag","on","cost"}],
                  "dsp":{"predicted","limit","load","peak","xruns","temp","mix","clips":{"in","out"},
                         "timing":{"worst","high","late","xrun_ms","period_ms","buffer","since"}},
                  "scene":1|null, "missing":[{"kind","path","tone_id","model_id"}]}   values/files/plugin = selected block;
                                                             i = plugin index; cost and dsp in % of the JACK period
    param        {"ev":"param","gen":3,"i":5,"v":-2.5}       a knob, MIDI or another app moved it
    audio        {"ev":"audio","card":"Sono","info":"USB-Audio - Audient Sono (12 in / 4 out)",
                  "inputs":[{"id":"1","label":"In 1","stereo":false},{"id":"1+2",...}],
                  "outputs":[{"id":"1+2","label":"Out 1+2","stereo":true},...],"in":"1","out":"1+2"}
                 sent after hello, on get "audio", and whenever the inputs / outputs change
    bypass       {"ev":"bypass","on":true}
    split        {"ev":"split","on":bool,"active":bool,"available":bool,"why":"...","name":"Melon Cab",
                  "controls":[...as in ev plugin],"values":[...],"files":[...],"cost":3.2}
                 on = the setting, active = the cab is loaded now (needs Melon Cab and a stereo output pair)
    split_lib    like lib_list, for the split cab's IR control (no gen)
    hw           {"ev":"hw","flip":false,"knobs":[{"turn":0,"press":0,"reverse":false},...],"encoders":4,
                  "gpio":true,"theme":"watermelon",          gpio = the pedal's own controls are running
                  "themes":[{"key":"watermelon","name":"Watermelon"},...]}   theme = screen colours (hw_set)
    hw_input     {"ev":"hw_input","enc":2,"kind":"turn"|"press","dir":1|-1}   physical encoder 0-3 (only while
                                                             an app watches, see hw_watch); dir: 1 = clockwise
                                                             as wired (before the knob's "reverse")
    rec          {"ev":"rec","available":true,"on":true,"file":"take-0003.wav","elapsed":12.5,
                  "folder":"/data/media/Recordings","last":{"file":"take-0002.wav","seconds":95.1}|null}
                 elapsed = seconds recorded when sent (the app counts on); sent after hello, on get "rec",
                 when it starts / stops
    player       {"ev":"player","available":true,"file":"take-0003.wav"|null,"mode":"loop","level":0.0,
                  "playing":true,"play_mode":"loop"|"once"|null,"pos":3.2,"seconds":8.0|null,"cut":false,"error":""}
                 the first Melon Player block of the chain (available false = there is none; error says so);
                 pos = seconds into the take when sent. Sent after hello, on get "player", when it starts / stops
    rec_list     {"ev":"rec_list","files":[{"name":"take-0003.wav","bytes":2031616,"seconds":11.8,"mtime":...}],
                  "urls":["http://192.168.1.40:5602/rec/<token>/"]}   newest first; download = url + name over
                                                             Wi-Fi (rec_server.py; phone on the same network)
    lib_list     {"ev":"lib_list","gen":3,"i":8,"folder":"Marshall","dirs":[["Plexi",12],...],
                  "files":["JCM800.nam",...],"current":"Marshall/JCM800.nam"|null,"total":24}
    midi         {"ev":"midi","ports":[{"addr":"20:0","name":"Nexfoot MIDI","bt":false}],
                  "rules":[...as in midi_map_set],"actions":[["preset_next","Next preset"],...],"slots":24,
                  "builtin":[{"type":"cc","num":57,"trigger":"CC 57","text":"Turn knob 1","src":"NexFoot"},...],
                  "rev":7,"action_info":{"param":{"args":[{"key":"plugin","kind":"plugin","label":"Plugin"},...],
                  "cc_only":true},...},
                  "saved":[...],"found":[...],"bt":{...},"busy":...,"result":...}
                 ports / rules / actions come with every full message (hello, get, changes); the Bluetooth
                 fields only when they change (see bt_midi.py)
                 each rule also has "text" ("Delay 2290: Mix 0-100%") and "unused" (true = an earlier rule takes
                 the same message); both are ignored when sent back. action_info = the rule fields each action needs
                 and what to choose from (midi_map.ACTION_ARGS). builtin = what MIDI does without a rule (to show,
                 not to edit): the NexFoot's knobs, and Program Changes no rule takes (num -1, the hw "pc" setting)
                 ch = the pedal's channel (0 = any); out = the MIDI output, outs = [[id, name], ...] to choose from,
                 out_ok / out_why = is it open; a rule's other_ch = it waits for a channel the pedal ignores
    midi_params  {"ev":"midi_params","plugin":"https://...","name":"Melon Delay 2290",
                  "params":[{"key":"https://...:mix","l":"Mix"},...]}
    level        {"ev":"level","level":-3.5,"available":true,"why":"","lcd":false,"checking":false,
                  "target":[-12,-6],"nam_calibrated":true}   preset level, level meter state (level_meter.py)
    levels       {"ev":"levels","in_peak":-9.1,"out_peak":-4.0,"in_rms":-24.3,"out_rms":-20.0,"checking":6.5|null}
                 live, about 5 a second while watched (dBFS; null rms = melon-mix without loudness)
    level_check  {"ev":"level_check","in_peak":-8.2,"out_peak":-3.1,"verdict":"good"|"hot"|"clip"|"low"|"very_low"|
                  "none","msg":"...","adjust_db":0,"out_msg":"","playing":8.4,"level":0.0,"diff_db":4.2,
                  "match_db":-4.2,"match_msg":"..."}         result of a level check (diff = sound vs dry guitar)
    midi_in      {"ev":"midi_in","src":"CHOCOLATE","type":"cc","ch":1,"num":20,"value":127,"own":true}  (while watched)
    wifi         {"ev":"wifi","status":{...},"saved":[...],"networks":[...],"busy":"...","result":{"ok","msg"}}
                 only the fields that changed; see wifi.py. Wi-Fi jobs run on their own thread.
    scenes       {"ev":"scenes","list":[{"name":"Lead","trim":-1.5}|null,...x4],"cur":1|null,"ramp":0.5,
                  "mix":true}                                mix = melon-mix runs (level trim works)
    clip         {"ev":"clip","where":"in"|"out","counts":{"in":2,"out":0}}   input / output clipped (>= 0.98 FS)
    buffer       {"ev":"buffer","period":256,"nperiods":3,"rate":48000,"latency_ms":21.3,"card":"Sono",
                  "options":{"periods":[...],"nperiods":[2,3]}}
    t3k          {"ev":"t3k","state":"downloading"|"done"|"error","model_id","tone_id","path","kind","msg"}
    web          {"ev":"web","on":true,"user":"melon","default":true,"port":8080,"host":"melon-pedal.local",
                  "urls":["http://192.168.1.40:8080"]}       the web interface (on false = switched off; then no other
                                                             fields); default = the password is still the first one;
                                                             "result":{"ok","msg"} answers a web_password
    error        {"ev":"error","msg":"..."}

`gen` goes up every time another block is selected or the selected block gets another plugin,
so a "set" meant for the previous one is ignored instead of landing on the wrong parameter.
A refused chain change (full chain, not enough DSP) answers {"ev":"error","msg":...}.

The hub plugs in as a wrapper around Display: every place that already updates
the LCD also updates the apps, so the pedal logic needs no other changes.
"""
import json
import os
import queue
import socket
import threading
import time

from . import hardware, midi_map
from .bt_midi import BtMidi
from .presets import BANK_SIZE, CHARSET, NAME_LEN, SLOTS
from .wifi import Wifi

WIFI_OPS = ("wifi_status", "wifi_scan", "wifi_connect", "wifi_forget")
BT_MIDI_OPS = ("midi_status", "midi_scan", "midi_add", "midi_forget")
# reads and watches from the app: they don't count as input for the screen saver
PASSIVE_OPS = ("hello", "get", "lib_list", "split_lib", "rec_list", "hw_watch", "midi_watch", "midi_params", "level_watch",
               "dsp_reset")
MIDI_WATCH_SECONDS = 120
MIDI_LEARN_SECONDS = 20          # short: an app that goes away while learning must not leave MIDI dead

PROTO = 1
VERSION = "0.6"
FEATURES = ["chain", "audio", "split", "plugin_presets", "hw", "rec", "rec_download", "rec_delete",
            "scenes", "timing", "clip", "pc", "trails", "buffer", "t3k", "seamless", "midi", "levels",
            "player", "midi_edit", "web"]
HW_WATCH_SECONDS = 120


def _kind(c):
    if c.choices:
        return "enum"
    if c.toggled:
        return "toggle"
    return "int" if c.integer else "float"


def control_info(c, lib=None):
    d = {"l": c.label, "min": c.minimum, "max": c.maximum, "d": c.default, "k": _kind(c)}
    if lib:
        d["lib"] = lib
    if c.unit:
        d["u"] = c.unit
    if c.logarithmic:
        d["log"] = True
    if c.choices:
        d["o"] = [[v, lab] for v, lab in c.choices]
    return d


def _clamp(c, v):
    lo, hi = min(c.minimum, c.maximum), max(c.minimum, c.maximum)
    v = min(max(float(v), lo), hi)
    if c.choices:
        v = min((cv for cv, _ in c.choices), key=lambda cv: abs(cv - v))
    elif c.toggled:
        v = c.maximum if v >= (c.minimum + c.maximum) / 2 else c.minimum
    elif c.integer:
        v = float(round(v))
    return v


class _Client:
    def __init__(self, sock, addr):
        self.sock = sock
        self.addr = addr
        self.out = queue.Queue(maxsize=2000)
        self.alive = True

    def send(self, msg):
        if not self.alive:
            return
        try:
            self.out.put_nowait(json.dumps(msg, separators=(",", ":")) + "\n")
        except queue.Full:          # client stuck: drop it rather than slow the pedal down
            self.close()

    def writer(self):
        while self.alive:
            line = self.out.get()
            if line is None:
                break
            try:
                self.sock.sendall(line.encode())
            except OSError:
                break
        self.close()

    def close(self):
        if self.alive:
            self.alive = False
            try:
                self.out.put_nowait(None)
            except queue.Full:
                pass
            try:
                self.sock.close()
            except OSError:
                pass


class RemoteHub:
    def __init__(self, host="127.0.0.1", port=5601, name="Melon Pedal", bt_midi_path=None):
        self.addr = (host, port)
        self.bt_midi_path = bt_midi_path  # saved Bluetooth MIDI controllers (None = none, no file)
        self.bt = None                    # bt_midi.BtMidi worker
        self.midi_watch_until = 0.0       # apps get ev "midi_in" until then (MIDI screen open)
        self.name = name
        self.pedal = None
        self.display = None          # the real LCD Display
        self.clients = []
        self.clients_lock = threading.Lock()
        self.gen = 0
        self._plugin = None          # (block, plugin) last announced
        self._presets_sig = None
        self._pp_sig = None
        self._scenes_sig = None
        self._mode_sent = None
        self.wifi = None
        self.web = None              # web_server.WebServer (main() makes it) or None
        self.hw_watch_until = 0.0    # apps get ev "hw_input" until then (Setup screen open)

    # ------------------------------------------------------------------ setup
    def wrap(self, display):
        self.display = display
        return _HubDisplay(display, self)

    def start(self, pedal):
        self.pedal = pedal
        pedal.hw_listener = self._hw_input
        self.wifi = Wifi(lambda m: self.broadcast({"ev": "wifi", **m}))
        pedal.midi_listener = self._midi_in
        self.bt = BtMidi(lambda m: self.broadcast({"ev": "midi", **m}), lambda: dict(self.pedal.midi_ports),
                         path=self.bt_midi_path, reconnect=self.bt_midi_path is not None)
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(self.addr)
        srv.listen(4)
        threading.Thread(target=self._accept, args=(srv,), daemon=True, name="remote-accept").start()
        print(f"remote API on {self.addr[0]}:{self.addr[1]}")

    def _accept(self, srv):
        while True:
            sock, addr = srv.accept()
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            client = _Client(sock, addr)
            self.add_client(client)
            threading.Thread(target=client.writer, daemon=True).start()
            threading.Thread(target=self._reader, args=(client,), daemon=True).start()

    def _reader(self, client):
        buf = b""
        try:
            while client.alive:
                chunk = client.sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if line.strip():
                        self._handle(client, line)
                if len(buf) > 65536:
                    buf = b""
        except OSError:
            pass
        finally:
            client.close()
            self.remove_client(client)

    def add_client(self, client):
        with self.clients_lock:
            self.clients.append(client)

    def remove_client(self, client):
        with self.clients_lock:
            if client in self.clients:
                self.clients.remove(client)

    # ------------------------------------------------------------ messages out
    def broadcast(self, msg):
        with self.clients_lock:
            clients = list(self.clients)
        for c in clients:
            c.send(msg)

    def msg_plugins(self):
        p = self.pedal
        from .chain import CATEGORY_ORDER
        from .families import FAMILY_LABEL, groups
        return {"ev": "plugins", "current": p.idx, "types": CATEGORY_ORDER + ["other", "tuner"],
                "list": [self._plugin_entry(i, pl) for i, pl in enumerate(p.plugins)],
                "families": [{"id": f, "label": FAMILY_LABEL.get(f, "Other"), "n": c} for f, _, c in groups(p.plugins)]}

    def _plugin_entry(self, i, pl):
        from .chain import CATEGORY_LABEL, CATEGORY_NAME, NAM_COST, Block, _slug, category
        cat = category(pl)
        from .families import FAMILY_LABEL, family
        fam = pl.family or family(pl.uri)
        d = {"i": i, "name": pl.name, "uri": pl.uri, "n": len(pl.controls), "cat": cat,
             "tag": CATEGORY_LABEL.get(cat, "FX"), "type": CATEGORY_NAME.get(cat, "Other"), "fam": fam, "fam_label": FAMILY_LABEL.get(fam, "Other")}
        if _slug(pl.uri) == "nam":
            d.update(cost=NAM_COST["full"], cost_light=NAM_COST["light"])
        else:
            d["cost"] = round(self.pedal.costs.cost(Block(pl, inst=-1, values={c.key: c.default for c in pl.controls})), 1)
        return d

    def msg_presets(self):
        slots = []
        for i in range(SLOTS):
            pr = self.pedal.presets.get(i)
            slots.append({"name": pr["name"], "plugin_name": pr.get("plugin_name", ""),
                          "plugin": pr["plugin"]} if pr else None)
        return {"ev": "presets", "bank_size": BANK_SIZE, "slots": slots}

    def msg_pp(self):
        p = self.pedal
        entries = p.pp_entries()
        cur, name, edited = p.pp_state(entries)
        return {"ev": "pp", "gen": self.gen, "plugin": p.plugin.name if p.chain else "",
                "list": [{"name": e["name"], "f": e["factory"]} for e in entries],
                "cur": cur, "name": name, "edited": edited}

    def _send_pp(self, force=False):
        msg = self.msg_pp()
        sig = json.dumps(msg)
        if force or sig != self._pp_sig:
            self._pp_sig = sig
            self.broadcast(msg)

    def msg_plugin(self):
        p = self.pedal
        pl = p.plugin
        return {"ev": "plugin", "gen": self.gen, "i": p.idx, "name": pl.name, "uri": pl.uri,
                "controls": [control_info(c, self._lib_name(c)) for c in pl.controls]}

    def msg_audio(self):
        from . import audio_io
        p = self.pedal
        ins, outs = p.io_options()
        cur_in, cur_out = p.io_current()
        strip = lambda opts: [{"id": o["id"], "label": o["label"], "stereo": o["stereo"]} for o in opts]  # noqa: E731
        return {"ev": "audio", "card": audio_io.card(), "info": audio_io.card_info(),
                "inputs": strip(ins), "outputs": strip(outs), "in": cur_in, "out": cur_out}

    def msg_split(self):
        p = self.pedal
        cab = p.split_cab()
        ok, why = p.split_status()
        b = p.split_block
        d = {"ev": "split", "on": p.split.on, "active": b is not None, "available": ok, "why": why}
        if cab is not None:
            vals = b.values if b else p.split.values
            files = b.files if b else p.split.files
            d.update(name=cab.name,
                     controls=[control_info(c, self._lib_name(c)) for c in cab.controls],
                     values=[float(vals.get(c.key, c.default)) for c in cab.controls],
                     files=[files.get(c.key) for c in cab.controls],
                     cost=round(p.costs.cost(b or p._split_trial()), 1))
        return d

    def msg_scenes(self):
        p = self.pedal
        return {"ev": "scenes", "list": [{"name": sc.get("name", ""), "trim": sc.get("trim", 0.0)} if sc else None
                                         for sc in p.scenes],
                "cur": p.scene, "ramp": p.scene_ramp, "mix": p.mix_ok()}

    def _send_scenes(self, force=False):
        msg = self.msg_scenes()
        sig = json.dumps(msg)
        if force or sig != self._scenes_sig:
            self._scenes_sig = sig
            self.broadcast(msg)

    def msg_buffer(self):
        from . import audio_io, buffer
        cur = buffer.current()
        return {"ev": "buffer", **cur, "latency_ms": buffer.latency_ms(cur["period"], cur["nperiods"], cur["rate"] or 48000),
                "card": audio_io.card(), "options": buffer.options()}

    def msg_hw(self):
        p = self.pedal
        return {"ev": "hw", **p.hw.to_dict(), "encoders": len(p.hw.knobs), "gpio": bool(p.gpio_ok),
                "themes": [{"key": k, "name": n} for k, n in hardware.THEMES]}

    def msg_web(self):
        return {"ev": "web", "on": True, **self.web.info()} if self.web else {"ev": "web", "on": False}

    def msg_midi(self):
        p = self.pedal
        bt = self.bt
        saved_ports = {d["port"] for d in (bt.saved if bt else []) if d.get("port")}
        d = {"ev": "midi",
             "ports": [{"addr": a, "name": n, "bt": n in saved_ports} for a, n in sorted(p.midi_ports.items())],
             "rules": [{**r, "text": p.midi_text(r), "unused": p.midi_unused(i),
                        "other_ch": p.midi_other_channel(r["ch"])}
                       for i, r in enumerate(p.midi_map.to_list())],
             "builtin": p.midi_builtin(), "rev": p.midi_map.rev, "action_info": midi_map.action_info(), "actions": [[k, v] for k, v in midi_map.ACTIONS.items()],
             "slots": SLOTS, "ch": p.hw.midi_ch, **p.midi_out.status()}
        if bt:
            d.update(saved=bt.saved, bt=bt.bt)
        return d

    def msg_level(self):
        p = self.pedal
        m = p.level_meter
        mx = p.mixer
        ok = bool(mx is not None and mx.ok)
        why = ("" if ok and mx.has_levels else
               "needs melon-mix (software/melon-mix, re-run install.sh)" if not ok else
               "update melon-mix (re-run install.sh) for the loudness match")
        return {"ev": "level", "level": p.level, "available": bool(ok and m is not None), "why": why,
                "lcd": bool(m and m.lcd), "checking": bool(m and m.check is not None),
                "target": [-12, -6], "nam_calibrated": p.input_dbu is not None}

    def midi_ports_changed(self):
        """A MIDI input came or went (midi_input.py): apps update their list; Bluetooth status follows."""
        self.broadcast(self.msg_midi())
        if self.bt:
            self.bt.ports_changed()

    def _midi_in(self, event):
        """Every PC / CC that arrives (under the pedal lock): to the apps whose MIDI screen is open."""
        if time.monotonic() < self.midi_watch_until:
            self.broadcast({"ev": "midi_in", **event})

    def msg_rec(self):
        import os
        r = self.pedal.recorder
        if r is None:
            return {"ev": "rec", "available": False, "on": False}
        last = {"file": os.path.basename(r.last[0]), "seconds": round(r.last[1], 1)} if r.last else None
        from .recorder import FALLBACK_DIR, REC_DIR
        folder = (os.path.dirname(r.file) if r.file else
                  r.folder or (REC_DIR if os.path.isdir(os.path.dirname(REC_DIR)) else FALLBACK_DIR))
        return {"ev": "rec", "available": r.available(), "on": r.on,
                "file": os.path.basename(r.file) if r.file else None, "elapsed": round(r.elapsed(), 1),
                "folder": folder, "last": last}

    def msg_player(self):
        from . import player
        p = self.pedal
        b = p.player_block()
        st = p.play
        if b is None:
            return {"ev": "player", "available": False, "file": None, "mode": "loop", "level": 0.0,
                    "playing": False, "play_mode": None, "pos": 0.0, "seconds": None, "cut": False,
                    "error": "Add the Melon Player block to the chain (Plugins)"}
        take, level = b.plugin.control(player.TAKE), b.plugin.control(player.LEVEL)
        rel = b.files.get(take.key) if take else None
        return {"ev": "player", "available": True, "file": rel, "mode": player.mode_of(b),
                "level": round(b.values.get(level.key, 0.0), 1) if level else 0.0,
                "playing": st.playing, "play_mode": st.play_mode if st.playing else None,
                "pos": round(st.position(), 2), "seconds": st.seconds, "cut": False, "error": ""}

    def msg_rec_list(self):
        from .rec_server import list_takes
        p = self.pedal
        r, srv = p.recorder, p.rec_server
        files = list_takes(r.current_folder(), skip=r.file) if r else []
        return {"ev": "rec_list", "files": files, "urls": srv.base_urls() if srv else []}

    def _hw_input(self, event):
        """A physical encoder moved (called under the pedal lock): tell the apps that are watching."""
        if time.monotonic() < self.hw_watch_until:
            self.broadcast({"ev": "hw_input", **event})
        elif self.pedal.hw_learn:
            self.pedal.hw_learn = False            # watch ran out: the encoders act again

    def _hw_set(self, msg):
        p = self.pedal
        if msg.get("reset"):
            p.reset_hardware()
        if "flip" in msg:
            p.set_flip(bool(msg["flip"]))
        if "theme" in msg:
            p.set_theme(str(msg["theme"]))
        if msg.get("boot_anim"):
            p.display.boot_anim()
        if "saver" in msg or "screen_off" in msg or "shift" in msg:
            p.set_screen(msg.get("saver"), msg.get("screen_off"), msg.get("shift"))
        if "game" in msg:
            if msg["game"]:                        # also switches from one game to another
                p.enter_game(msg["game"] if isinstance(msg["game"], str) else "breakout")
            elif not msg["game"] and p.mode == "game":
                p.leave_game()
        if "knob" in msg:
            p.set_knob_map(int(msg["knob"]), msg.get("turn"), msg.get("press"), msg.get("reverse"))
        for n in (1, 2):
            if f"fs{n}" in msg:
                p.hw.set_footswitch(n, str(msg[f"fs{n}"]))
                p.hw.save()
                print(f"  footswitch {n}: {getattr(p.hw, f'fs{n}')}")
        if "pc" in msg or "trails" in msg:
            if "pc" in msg:
                p.hw.set_pc(str(msg["pc"]))
            if "trails" in msg:
                p.hw.trails = bool(msg["trails"])
            p.hw.save()
            print(f"  MIDI Program Change: {p.hw.pc} · trails {'on' if p.hw.trails else 'off'}")
        if "midi_ch" in msg or "midi_out" in msg:
            p.set_midi(msg.get("midi_ch"), msg.get("midi_out"))
        if msg.get("reset") or "flip" in msg or "theme" in msg:
            if p.mode == "play":
                p.show_page()                     # redraw the LCD the new way up
            else:
                p.show_menu()
        self.broadcast(self.msg_hw())
        if "pc" in msg or msg.get("reset"):
            p.midi_map_changed()                  # the MIDI lists show what Program Changes do

    def _player_set(self, msg):
        from . import player
        p = self.pedal
        b = p.player_block()
        if b is None:
            raise ValueError("add the Melon Player block to the chain first")
        if "file" in msg:
            c = b.plugin.control(player.TAKE)
            lib = p.lib_of(c)
            rel = msg["file"] or None
            if lib is not None:
                lib.refresh()                     # a take recorded since the last look
                if rel and lib.index_of(rel) < 0:
                    raise ValueError(f"{rel} is not on the pedal")
                p.play.playing and p.player_stop()
                p.set_file(c, rel, b)
                print(f"  player: {rel or 'no take'} (app)")
        if "mode" in msg:
            if msg["mode"] not in player.MODES:
                raise ValueError("mode must be once or loop")
            p.set_control(b, b.plugin.control(player.MODE), 1.0 if msg["mode"] == "loop" else 0.0)
        if "level" in msg:
            c = b.plugin.control(player.LEVEL)
            p.set_control(b, c, max(c.minimum, min(c.maximum, float(msg["level"]))))
        if b is p.block and p.mode == "play":
            p.show_page()
        self.broadcast(self.msg_player())

    def _split_lib(self, msg):
        p = self.pedal
        cab = p.split_cab()
        i = int(msg.get("i", -1))
        if cab is None or not 0 <= i < len(cab.controls) or p.lib_of(cab.controls[i]) is None:
            raise ValueError("not a Melon Cab file control")
        c, lib = cab.controls[i], p.lib_of(cab.controls[i])
        folder = str(msg.get("folder") or "").strip("/")
        if not folder:
            lib.refresh()
        dirs, files = lib.list_folder(folder)
        prefix = folder + "/" if folder else ""
        counts = [[d, sum(1 for f in lib.files if f.startswith(f"{prefix}{d}/"))] for d in dirs]
        cur = (p.split_block.files if p.split_block else p.split.files).get(c.key)
        return {"ev": "split_lib", "i": i, "folder": folder, "dirs": counts, "files": files,
                "current": cur, "total": len(lib.files)}

    def _lib_name(self, c):
        from .library import kind_of
        return kind_of(c) if self.pedal.lib_of(c) is not None else None

    def msg_state(self):
        p = self.pedal
        self._mode_sent = p.mode
        return {"ev": "state", "gen": self.gen, "slot": p.slot, "edited": p.edited,
                "bypass": p.bypassed, "page": p.page, "pages": p.pages,
                "mode": "browse" if p.mode in ("files", "midi") else p.mode,
                "values": [p.values.get(c.key, c.default) for c in p.plugin.controls],
                "files": [p.files.get(c.key) for c in p.plugin.controls],
                **self._layout(),
                "cur": p.cur, "chain": self._chain(), "dsp": p.dsp(), "scene": p.scene, "level": p.level,
                "missing": [{k: m[k] for k in ("kind", "path", "tone_id", "model_id")} for m in p.missing]}

    def _layout(self):
        """Knob pages and graph bands as control indices, so the app pages like the pedal
        (GraphicEQ shows only the bands in use). -1 = empty knob."""
        from . import views
        p = self.pedal
        index = {id(c): i for i, c in enumerate(p.plugin.controls)}
        out = {"layout": [[index.get(id(c), -1) if c is not None else -1 for c in pg] for pg in p.layout()]}
        eq = views.bands(p.plugin, p.values)
        if eq is not None:
            out["bands"] = [index[id(c)] for c in eq]
        return out

    def _chain(self):
        p = self.pedal
        index = {id(pl): i for i, pl in enumerate(p.plugins)}
        return [{"b": n, "i": index.get(id(b.plugin)), "name": b.plugin.name, "uri": b.plugin.uri,
                 "cat": b.category, "tag": b.tag, "on": b.on, "cost": round(p.costs.cost(b), 1)}
                for n, b in enumerate(p.chain)]

    def _sync(self):
        """Called whenever the LCD gets a full page: tell apps what changed."""
        p = self.pedal
        if p is None or (not p.chain and p.slot is None):    # nothing loaded yet (a blank preset has a slot)
            return
        key = (id(p.block), p.plugin)
        if key != self._plugin:
            self._plugin = key
            self.gen += 1
            self.broadcast(self.msg_plugins())
            self.broadcast(self.msg_plugin())
        sig = json.dumps(self.msg_presets()["slots"])
        if sig != self._presets_sig:
            self._presets_sig = sig
            self.broadcast(self.msg_presets())
        self.broadcast(self.msg_state())
        try:
            self._send_pp()
        except Exception as e:              # a broken preset folder must not stop the app updates
            print(f"! remote pp: {e!r}")
        self._send_scenes()

    def mode_changed(self):
        """Pedal opened its browser / save screen: apps show it (only once per change)."""
        if self.pedal is not None and self.pedal.mode != self._mode_sent:
            self.broadcast(self.msg_state())

    def param_changed(self, control, value):
        p = self.pedal
        try:
            i = p.plugin.controls.index(control)
        except (AttributeError, ValueError):
            return
        self.broadcast({"ev": "param", "gen": self.gen, "i": i, "v": value})
        if p.block is not None and p.block.preset:     # the "*" of the plugin preset may have changed
            try:
                self._send_pp()
            except Exception as e:
                print(f"! remote pp: {e!r}")

    # ------------------------------------------------------------- messages in
    def _handle(self, client, line):
        try:
            msg = json.loads(line)
            op = msg.get("op")
        except (ValueError, AttributeError):
            return client.send({"ev": "error", "msg": "bad json"})
        p = self.pedal
        if op in WIFI_OPS:                # slow NetworkManager work: own thread, not under the pedal lock
            return self.wifi.request(op, msg)
        if op in BT_MIDI_OPS and self.bt:   # slow bluetoothctl work: same
            if op == "midi_status":
                with p.lock:
                    client.send(self.msg_midi())
            return self.bt.request(op, msg)
        if op == "web_password":          # hashing takes a moment on the Pi: not under the pedal lock
            return self._web_password(client, msg)
        try:
            with p.lock:
                if op not in PASSIVE_OPS:
                    p.wake()                       # a change from the app wakes the LCD (and acts)
                if op == "hello":
                    client.send({"ev": "hello", "proto": PROTO, "name": self.name, "version": VERSION,
                                 "features": FEATURES})
                    # each part on its own: one that fails (e.g. jack_lsp hanging) must not hold back the rest
                    for make in (self.msg_plugins, self.msg_presets, self.msg_plugin, self.msg_state,
                                 self.msg_audio, self.msg_split, self.msg_pp, self.msg_hw, self.msg_rec,
                                 self.msg_scenes, self.msg_buffer, self.msg_midi,
                                 self.msg_level, self.msg_player, self.msg_web):
                        try:
                            client.send(make())
                        except Exception as e:
                            print(f"! remote hello: {make.__name__}: {e!r}")
                elif op == "get":
                    what = msg.get("what", "all")
                    makers = {"plugins": self.msg_plugins, "presets": self.msg_presets,
                              "plugin": self.msg_plugin, "state": self.msg_state, "audio": self.msg_audio,
                              "split": self.msg_split, "pp": self.msg_pp, "hw": self.msg_hw,
                              "rec": self.msg_rec, "scenes": self.msg_scenes, "buffer": self.msg_buffer,
                              "midi": self.msg_midi, "level": self.msg_level, "player": self.msg_player,
                              "web": self.msg_web}
                    for k, make in makers.items():
                        if what in ("all", k):
                            client.send(make())
                elif op == "set":
                    self._set(msg)
                elif op == "bypass":
                    on = msg.get("on")
                    p.set_bypass((not p.bypassed) if on is None else bool(on))
                elif op == "page":
                    n = int(msg.get("n", 0))
                    if 0 <= n < p.pages and p.mode == "play":
                        p.page = n
                        p.release_knobs()
                        p.show_page()
                elif op == "load_plugin":
                    i = int(msg["i"])
                    if not 0 <= i < len(p.plugins):
                        raise ValueError("no such plugin")
                    p.mode = "play"
                    p.load(i)
                elif op == "add_block":
                    i = int(msg["i"])
                    if not 0 <= i < len(p.plugins):
                        raise ValueError("no such plugin")
                    p.mode = "play"
                    p.add_block(i, msg.get("pos"))
                elif op == "remove_block":
                    p.mode = "play"
                    p.remove_block(msg["b"])
                elif op == "move_block":
                    p.move_block(msg["b"], msg["to"])
                elif op == "block_on":
                    p.block_on(msg["b"], msg.get("on"))
                elif op == "select_block":
                    p.mode = "play"
                    p.select_block(msg["b"])
                elif op == "load_preset":
                    slot = int(msg["slot"])
                    p.mode = "play"
                    if not p.load_preset(slot):
                        client.send({"ev": "error", "msg": "a plugin of this preset is not installed"})
                elif op == "save_preset":
                    self._save(msg)
                elif op in ("pp_load", "pp_save", "pp_delete"):
                    self._pp(client, op, msg)
                elif op == "lib_list":
                    client.send(self._lib_list(msg))
                elif op == "set_file":
                    self._set_file(msg)
                elif op == "split_set":
                    if "path" in msg:
                        p.set_split(control=msg.get("i"), file=True, path=msg.get("path") or None)
                    elif "i" in msg:
                        p.set_split(control=msg["i"], value=msg["v"])
                    if "on" in msg:
                        p.set_split(on=bool(msg["on"]))
                    if p.mode == "play":
                        p.show_page()             # LCD + the DSP number in the apps' state
                    else:
                        self._sync()
                elif op == "split_lib":
                    client.send(self._split_lib(msg))
                elif op == "rec":
                    p.set_rec(bool(msg.get("on", True)))
                elif op == "rec_list":
                    client.send(self.msg_rec_list())
                elif op == "rec_delete":
                    from .rec_server import delete_take
                    r = p.recorder
                    if r is None:
                        raise ValueError("recording is not available")
                    path = delete_take(r.current_folder(), msg.get("name"), busy=r.file)
                    print(f"  deleted recording {os.path.basename(path)} (app)")
                    p.take_deleted(os.path.basename(path))
                    self.broadcast(self.msg_rec_list())
                elif op == "player":
                    on, mode = msg.get("on"), msg.get("mode")
                    if on is None:
                        p.player_toggle(mode)
                    elif on:
                        p.player_play(mode)
                    else:
                        p.player_stop()
                    self.broadcast(self.msg_player())
                elif op == "player_set":
                    self._player_set(msg)
                elif op == "hw_set":
                    self._hw_set(msg)
                elif op == "hw_watch":
                    on = bool(msg.get("on", True))
                    self.hw_watch_until = time.monotonic() + HW_WATCH_SECONDS if on else 0.0
                    p.hw_learn = on and bool(msg.get("learn"))
                elif op in ("scene_recall", "scene_save", "scene_clear", "scene_ramp", "scene_trim"):
                    self._scene(op, msg)
                elif op == "dsp_reset":
                    if p.meter and hasattr(p.meter, "reset"):
                        p.meter.reset()
                    p.clips = {"in": 0, "out": 0}
                    self.broadcast(self.msg_state())
                elif op == "audio_buffer":
                    self._buffer(client, msg)
                elif op == "t3k_download":
                    if p.t3k is None:
                        raise ValueError("TONE3000 downloads are not available")
                    rel = p.t3k.download(msg, on_done=lambda kind, rel, mid: p.safely(p.t3k_done, kind, rel, mid))
                    print(f"  TONE3000: downloading {rel} (app)")
                elif op == "midi_map_set":
                    p.midi_map.set_rules(msg.get("rules"))
                    print(f"  MIDI map: {len(p.midi_map.rules)} rule(s) (app)")
                    p.midi_map_changed()
                elif op == "midi_rule_set":
                    i = p.midi_map.put(msg.get("i"), msg.get("rule"), msg.get("rev"))
                    print(f"  MIDI map: {midi_map.describe(p.midi_map.rules[i])} (app)")
                    p.midi_map_changed()
                elif op == "midi_rule_delete":
                    p.midi_map.delete(msg.get("i"), msg.get("rev"))
                    print("  MIDI map: a rule deleted (app)")
                    p.midi_map_changed()
                elif op == "midi_params":
                    pl = p.plugin_by_uri(str(msg.get("plugin", "")))
                    if pl is None:
                        raise ValueError("that plugin is not on the pedal")
                    client.send({"ev": "midi_params", "plugin": pl.uri, "name": pl.name,
                                 "params": [{"key": c.key, "l": c.label} for c in p.midi_params(pl)]})
                elif op == "midi_map_reset":
                    p.midi_map.reset()
                    print("  MIDI map: all rules removed (app)")
                    p.midi_map_changed()
                elif op in ("level_watch", "level_check", "level_cancel", "level_lcd"):
                    m = p.level_meter
                    if m is None:
                        raise ValueError("the level meter needs melon-mix (software/melon-mix, re-run install.sh)")
                    if op == "level_watch":
                        m.watch(bool(msg.get("on", True)))
                    elif op == "level_check":
                        if p.mixer is not None and not p.mixer.has_levels:
                            raise ValueError("update melon-mix (re-run install.sh) for the level check")
                        m.start_check(float(msg.get("seconds", 10)))
                    elif op == "level_cancel":
                        m.cancel_check()
                    else:
                        m.set_lcd(bool(msg.get("on", True)))
                    self.broadcast(self.msg_level())
                elif op == "level_set":
                    p.set_level(float(msg.get("db", 0.0)))
                    self.broadcast(self.msg_level())
                elif op == "midi_watch":
                    on = bool(msg.get("on", True))
                    self.midi_watch_until = time.monotonic() + MIDI_WATCH_SECONDS if on else 0.0
                    p.midi_learn_until = (time.monotonic() + MIDI_LEARN_SECONDS if on and msg.get("learn") else 0.0)
                elif op == "audio_set":
                    p.set_io(msg.get("in"), msg.get("out"))
                    if p.mode == "browse" and p.tab == "audio":
                        p.show_menu()
                else:
                    client.send({"ev": "error", "msg": f"unknown op {op!r}"})
        except Exception as e:      # a bad message must never take the pedal down
            print(f"! remote {op}: {e}")
            client.send({"ev": "error", "msg": f"{op}: {e}"})

    def _web_password(self, client, msg):
        try:
            if self.web is None:
                raise ValueError("the web interface is switched off")
            self.web.set_password(msg.get("password"))
        except ValueError as e:
            return client.send({**self.msg_web(), "result": {"ok": False, "msg": str(e)}})
        print("  web interface: password changed (app)")
        self.broadcast(self.msg_web())
        client.send({**self.msg_web(), "result": {"ok": True, "msg": "Password changed. Browsers must sign in again."}})

    def _scene(self, op, msg):
        p = self.pedal
        if op == "scene_recall":
            p.mode = "play"
            p.recall_scene(int(msg["n"]))
        elif op in ("scene_save", "scene_clear"):
            (p.save_scene(int(msg["n"]), str(msg.get("name", ""))[:16]) if op == "scene_save"
             else p.clear_scene(int(msg["n"])))
            sp = p.presets.get(p.slot) if p.slot is not None else None
            if msg.get("store") and sp:
                p.save_preset(p.slot, sp["name"])        # keep the scenes in the chain preset right away
                if p.mode == "play":
                    p.show_page()
        elif op == "scene_ramp":
            p.set_scene_ramp(msg.get("s", 0.0))
        else:
            p.set_scene_trim(float(msg.get("db", 0.0)))
        self._send_scenes(force=True)

    def _buffer(self, client, msg):
        from . import audio_io, buffer
        path = buffer.write(audio_io.card(), msg.get("period"), msg.get("nperiods", 2))
        print(f"  JACK buffer for {audio_io.card()}: {msg.get('period')} x {msg.get('nperiods', 2)} ({path}); restarting the audio")
        self.broadcast({"ev": "buffer", **self.msg_buffer(), "pending": {"period": int(msg["period"]),
                                                                          "nperiods": int(msg.get("nperiods", 2))}})
        err = buffer.restart_jack()
        if err:
            client.send({"ev": "error", "msg": f"saved; restart the pedal to use it ({err})"})

    def _set(self, msg):
        p = self.pedal
        if msg.get("gen", self.gen) != self.gen:
            return                    # meant for a plugin that is no longer loaded
        i = int(msg["i"])
        controls = p.plugin.controls
        if not 0 <= i < len(controls):
            return
        c = controls[i]
        v = _clamp(c, msg["v"])
        if abs(v - p.values.get(c.key, c.default)) < 1e-9:
            return
        was_edited = p.edited
        before = p.layout()
        lib = p.lib_of(c)
        if lib is not None:           # Melon NAM / Melon Cab: the number is a position in the library
            p.set_file(c, lib.path_at(int(v)) if v >= 0 else None)
            v = p.values[c.key]
        else:
            p.values[c.key] = v
            p.send(c, v)
        if p.mode == "play" and p.relayout(before, c):
            return                    # pages changed (GraphicEQ band mode): full state already sent
        page = p.page_controls()
        if p.mode == "play" and c not in page:
            # edited in the app on another page: the pedal follows, so the LCD shows the change
            to = next((n for n, pg in enumerate(p.layout()) if c in pg), None)
            if to is not None:
                p.page = to
                p.release_knobs()
                p.show_page()             # LCD page (graph, tiles) + full state to the apps
                page = p.page_controls()
        if p.mode == "play" and c in page:
            k = page.index(c)
            p.picked[k] = False       # the physical knob must pick the new value up again
            p.display.value(k, c, v)  # LCD pop-up; the wrapper tells the apps
        else:
            self.param_changed(c, v)
        if p.edited != was_edited and p.mode == "play":
            p.display.page(p, popup=False)

    def _lib_control(self, msg):
        p = self.pedal
        if msg.get("gen", self.gen) != self.gen:
            raise ValueError("another plugin is loaded now")
        i = int(msg["i"])
        controls = p.plugin.controls
        if not 0 <= i < len(controls) or p.lib_of(controls[i]) is None:
            raise ValueError("not a library control")
        return i, controls[i], p.lib_of(controls[i])

    def _lib_list(self, msg):
        i, c, lib = self._lib_control(msg)
        folder = str(msg.get("folder") or "").strip("/")
        if not folder:
            lib.refresh()                 # top level: pick up files from a USB import
        dirs, files = lib.list_folder(folder)
        prefix = folder + "/" if folder else ""
        counts = [[d, sum(1 for f in lib.files if f.startswith(f"{prefix}{d}/"))] for d in dirs]
        return {"ev": "lib_list", "gen": self.gen, "i": i, "folder": folder, "dirs": counts, "files": files,
                "current": self.pedal.files.get(c.key), "total": len(lib.files)}

    def _set_file(self, msg):
        p = self.pedal
        i, c, lib = self._lib_control(msg)
        path = msg.get("path") or None
        if path is not None and lib.index_of(str(path)) < 0:
            lib.refresh()
        code = p.set_file(c, str(path) if path else None)
        print(f"  {c.label}: {p.files.get(c.key) or 'none'} (app)" + ("" if code >= 0 else f"   ! mod-host error {code}"))
        if p.mode == "play":
            p.show_page()                 # LCD + full state to the apps (file name, EDITED)
        else:
            self._sync()

    def _pp(self, client, op, msg):
        p = self.pedal
        if msg.get("gen", self.gen) != self.gen:
            return client.send({"ev": "error", "msg": "the block changed; try again"})
        if op == "pp_load":
            p.mode = "play"
            p.load_plugin_preset(int(msg["i"]))
        elif op == "pp_save":
            name = " ".join(str(msg.get("name", "")).split())[:64]
            p.save_plugin_preset(name)
            if p.mode == "play":
                p.show_page()
        else:
            p.delete_plugin_preset(int(msg["i"]))
            if p.mode == "play":
                p.show_page()
        self._send_pp(force=True)

    def _save(self, msg):
        p = self.pedal
        slot = int(msg["slot"])
        if not 0 <= slot < SLOTS:
            raise ValueError("slot out of range")
        name = "".join(ch for ch in str(msg.get("name", "")) if ch in CHARSET)    # LCD charset only
        name = " ".join(name.split())[:NAME_LEN].strip()
        name = name or p.plugin.name
        p.save_preset(slot, name)
        print(f"  saved {slot // BANK_SIZE + 1}-{slot % BANK_SIZE + 1:02d} {name} (app)")
        if p.mode == "play":
            p.show_page()
        else:
            self._sync()


class _HubDisplay:
    """Looks like Display; forwards to the LCD and keeps the apps in step."""

    def __init__(self, display, hub):
        self._d = display
        self._hub = hub

    def __getattr__(self, name):
        return getattr(self._d, name)

    def page(self, pedal, popup=False):
        self._d.page(pedal, popup=popup)
        self._hub._sync()

    def value(self, k, control, value):
        self._d.value(k, control, value)
        self._hub.param_changed(control, value)

    def bypass(self, on):
        self._d.bypass(on)
        self._hub.broadcast({"ev": "bypass", "on": bool(on)})

    def browser(self, pedal):
        self._d.browser(pedal)
        self._hub.mode_changed()

    def save(self, pedal, where):
        self._d.save(pedal, where)
        self._hub.mode_changed()

    def midi_rule(self, edit):
        self._d.midi_rule(edit)
        self._hub.mode_changed()

    def midi_map(self, pedal):
        self._hub.broadcast(self._hub.msg_midi())

    def param(self, control, value):
        self._hub.param_changed(control, value)

    def files(self, pedal):
        self._d.files(pedal)
        self._hub.mode_changed()

    def audio(self, pedal):
        self._d.audio(pedal)
        self._hub.broadcast(self._hub.msg_audio())
        self._hub.broadcast(self._hub.msg_split())     # the output decides whether the split can run

    def split(self, pedal):
        self._d.split(pedal)
        self._hub.broadcast(self._hub.msg_split())

    def notice(self, text):
        self._d.notice(text)
        self._hub.broadcast({"ev": "error", "msg": str(text)})

    def rec(self, since):
        self._d.rec(since)
        self._hub.broadcast(self._hub.msg_rec())

    def player(self, st):
        self._d.player(st)
        self._hub.broadcast(self._hub.msg_player())

    def clip(self, where, counts=None):
        self._d.clip(where, counts)
        self._hub.broadcast({"ev": "clip", "where": where, "counts": dict(counts or {})})
