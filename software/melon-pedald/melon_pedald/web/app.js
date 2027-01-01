/* Melon Pedal web interface. Speaks the pedal's remote API (melon_pedald/remote.py): events come in over
   /api/events, changes go out through /api/op (web_server.py). No build step, no libraries.

   S holds the last message of every kind (S.state, S.plugin, S.hw, ...). paint() redraws one part of the page and
   only when what it shows changed, so a knob turned on the pedal doesn't disturb what is open here. */
"use strict";

const $ = (id) => document.getElementById(id);
const S = {};
const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);
const db = (v) => `${v > 0 ? "+" : ""}${Number(v).toFixed(1)} dB`;

/** h("button.primary", {onclick, disabled}, "text", child, ...) -> element */
function h(tag, props, ...kids) {
  const [name, ...cls] = tag.split(".");
  const el = document.createElement(name);
  if (cls.length) el.className = cls.join(" ");
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.className += " " + v;
    else if (k.startsWith("on") || k === "value" || k === "checked" || k === "disabled") el[k] = v;
    else if (k === "style") Object.assign(el.style, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(3).filter((x) => x !== null && x !== undefined && x !== false));
  return el;
}

const painted = {};
/** Fill #id with build() when `sig` (what it shows) changed; keeps the keyboard focus on the same control. */
function paint(id, sig, build) {
  const key = String(JSON.stringify(sig));      // nothing to show yet is a state to draw too
  if (painted[id] === key) return;
  painted[id] = key;
  const box = $(id);
  const focus = box.contains(document.activeElement) ? document.activeElement.getAttribute("data-k") : null;
  const kids = build();
  box.replaceChildren(...[kids].flat(3).filter(Boolean));
  if (focus) [...box.querySelectorAll("[data-k]")].find((e) => e.getAttribute("data-k") === focus)?.focus();
}

function toast(msg) {
  const t = h("div", null, msg);
  $("toasts").append(t);
  while ($("toasts").children.length > 3) $("toasts").firstChild.remove();
  setTimeout(() => t.remove(), 5000);
}

/* ------------------------------------------------------------------ connection */
let events = null, stream = null, online = false, retry = 0;
let queue = [], sending = false;

async function post(path, body) {
  const r = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    signal: AbortSignal.timeout(15000),
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(d.error || "The pedal didn't accept that."), { status: r.status });
  return d;
}

/** Send one operation. A newer value for the same `key` replaces one that is still waiting (sliders). */
function op(name, args, key) {
  if (!online) return;
  const m = { key, op: { op: name, ...args } };
  const old = key ? queue.find((q) => q.key === key) : null;
  if (old) old.op = m.op; else queue.push(m);
  flush();
}

async function flush() {
  if (sending || !queue.length || !stream) return;
  sending = true;
  const batch = queue.splice(0);
  try {
    await post("/api/op", { stream, ops: batch.map((q) => q.op) });
  } catch (e) {
    connect();                       // signed out, pedal restarted or gone: start over, the pedal's state wins
  }
  await new Promise((r) => setTimeout(r, 30));
  sending = false;
  flush();
}

function setOnline(on) {
  online = on;
  $("app").classList.toggle("offline", !on);
  drawNotice();
}

/** Open the event stream; the login form when this browser isn't signed in. */
async function connect() {
  clearTimeout(retry);
  if (events) events.close();
  events = stream = null;
  queue = [];
  setOnline(false);
  try {
    const r = await fetch("/api/session", { signal: AbortSignal.timeout(8000) });
    const s = await r.json();
    show(s.auth);
    if (!s.auth) return;
  } catch (e) {
    retry = setTimeout(connect, 2000);
    return;
  }
  const es = events = new EventSource("/api/events");
  es.onmessage = (e) => { if (es === events) receive(JSON.parse(e.data)); };
  es.onerror = () => {
    if (es !== events) return;
    es.close();
    setOnline(false);
    retry = setTimeout(connect, 1500);
  };
}

function show(auth) {
  $("login").hidden = auth;
  $("app").hidden = !auth;
  if (!auth) {
    document.querySelectorAll("dialog").forEach((d) => d.close());
    $("login-form").elements.password.value = "";
    $("login-form").elements[$("login-form").elements.user.value ? "password" : "user"].focus();
  }
}

$("login-form").onsubmit = async (e) => {
  e.preventDefault();
  const f = e.target, err = f.querySelector(".form-error"), b = f.querySelector("button");
  err.textContent = "";
  b.disabled = true;
  try {
    await post("/api/login", { user: f.elements.user.value, password: f.elements.password.value });
    connect();
  } catch (x) {
    err.textContent = x.status ? x.message : "The pedal doesn't answer.";
  }
  b.disabled = false;
};

/* -------------------------------------------------------------------- messages */
const edits = new Map();             // control index -> {v, t}: values being moved here, shown until the pedal's arrive
const listeners = new Set();         // open dialogs that wait for messages (library, MIDI learn, level check)
let recAt = 0;

function receive(m) {
  switch (m.ev) {
    case "stream":
      stream = m.id;
      setOnline(true);
      enterPage();
      return;
    case "state":
      if (S.plugin && m.gen !== S.plugin.gen) edits.clear();
      S.state = m;
      break;
    case "param":
      if (S.state && S.plugin && m.gen === S.plugin.gen) S.state.values[m.i] = m.v;
      updateValues();
      return;
    case "plugin": edits.clear(); S.plugin = m; break;
    case "bypass": if (S.state) S.state.bypass = m.on; break;
    case "midi": case "wifi": S[m.ev] = { ...S[m.ev], ...m }; break;
    case "buffer": S.buffer = m; break;
    case "rec": S.rec = m; recAt = Date.now(); if (page === "recordings") op("rec_list"); break;
    case "clip": S.clipAt = Date.now(); setTimeout(draw, 2600); break;
    case "error": toast(m.msg); break;
    case "levels": S.levels = m; drawMeters(); return;
    default: S[m.ev] = m;
  }
  listeners.forEach((f) => f(m));
  draw();
}

let drawing = false;
function draw() {
  if (drawing) return;
  drawing = true;
  requestAnimationFrame(() => {
    drawing = false;
    theme();
    drawTop();
    drawNotice();
    if (S.state && S.plugin) PAGES[page].draw();
  });
}

/* ------------------------------------------------------ colours: the pedal's screen theme */
// ink, accent, text, flesh: melon-display/themes.py PALETTES, worked out the same way as derive() there
const PALETTES = {
  "canary-melon": ["#3A2E12", "#FFD84A", "#FFF8E1", "#FFF4D2"], "honeydew": ["#2C4A2E", "#B9E59A", "#F3F8E2", "#C6EBA2"],
  "cantaloupe": ["#3D2B1C", "#FFB36B", "#FFF3E6", "#FF9E50"], "santa-claus-melon": ["#1F3320", "#E8D24A", "#F8F5DC", "#F8F5DC"],
  "charentais-melon": ["#2B3A26", "#FFA85A", "#FBF3E4", "#FF8636"], "blood-melon": ["#111111", "#FF3B47", "#FFFFFF", "#D8101E"],
  "gothic-melon": ["#120B17", "#C38BEB", "#EDE3F7", "#8A3DBA"], "synthwave-melon": ["#1A0B2E", "#2DE2E6", "#FF6AD5", "#FF7AD9"],
};
const OVERRIDES = {
  "blood-melon": { bypass: "#F2F2F2", "on-bypass": "#111111" },
  "synthwave-melon": { ground: "#0D0221", surface: "#1E0A3C", high: "#2B0F54", line: "#3B1A6E", sage: "#B9A3D9" },
};
const VARS = ["ground", "surface", "high", "line", "rind", "cream", "sage", "lime", "flesh", "bypass", "on-bypass"];
const rgb = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
const mix = (a, b, t) => {
  const x = rgb(a), y = rgb(b);
  return "#" + x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, "0")).join("");
};
let themed = "watermelon";
function theme() {
  const key = S.hw?.theme;
  if (!key || key === themed) return;
  themed = key;
  const root = document.documentElement.style, p = PALETTES[key];
  VARS.forEach((v) => root.removeProperty("--" + v));      // Watermelon = the values in app.css
  const bar = document.querySelector("meta[name=theme-color]");
  bar.content = "#0D1610";
  if (!p) return;
  const [ink, acc, txt, flesh] = p, ground = mix(ink, "#000000", 0.55);
  const lift = rgb(ink).reduce((a, b) => a + b) / 3 < 30 ? 0.13 : 0.09;
  const t = {
    ground, surface: mix(ground, acc, lift), high: mix(ground, acc, lift + 0.06), line: mix(ground, acc, lift + 0.15),
    rind: ink, cream: txt, sage: mix(mix(ground, txt, 0.62), acc, 0.18), lime: acc, flesh, ...OVERRIDES[key],
  };
  for (const [k, v] of Object.entries(t)) root.setProperty("--" + k, v);
  bar.content = t.ground;
}

/* --------------------------------------------------------------------- dialogs */
function dialog(cls, build) {
  const d = h("dialog" + cls);
  const close = () => d.close();
  d.append(...[build(close, d)].flat().filter(Boolean));
  d.onclose = () => { d.cleanup?.(); d.remove(); };
  d.onpointerdown = (e) => { if (e.target === d) d.close(); };      // a press outside
  document.body.append(d);
  d.showModal();
  if (cls === ".big" && matchMedia("(pointer: coarse)").matches) document.activeElement.blur();     // no keyboard over the list
  return d;
}

function ask(title, text, action, fn) {
  dialog("", (close) => h("form", { onsubmit: (e) => { e.preventDefault(); close(); fn(); } },
    h("h2", null, title), h("p", null, text),
    h("div.foot", null, h("button.quiet", { type: "button", onclick: close }, "Cancel"), h("button.primary", null, action))));
}

function askName(title, value, max, fn, extra) {
  dialog("", (close) => {
    const input = h("input", { value: value || "", maxlength: max, required: true, autocomplete: "off", spellcheck: "false" });
    return h("form", { onsubmit: (e) => { e.preventDefault(); if (input.value.trim()) { close(); fn(input.value.trim()); } } },
      h("h2", null, title), h("label", null, "Name", input), extra,
      h("div.foot", null, h("button.quiet", { type: "button", onclick: close }, "Cancel"), h("button.primary", null, "Save")));
  });
}

/* -------------------------------------------------------------- controls of a plugin */
const toNorm = (c, v) => (c.max === c.min ? 0
  : clamp(c.log && c.min > 0 && v > 0 ? Math.log(v / c.min) / Math.log(c.max / c.min) : (v - c.min) / (c.max - c.min), 0, 1));
const fromNorm = (c, n) => (c.log && c.min > 0 ? c.min * Math.pow(c.max / c.min, n) : c.min + n * (c.max - c.min));
const isOn = (c, v) => v >= (c.min + c.max) / 2;

/** Same text as the pedal's screen (catalog.Control.format). */
function format(c, v) {
  if (c.k === "toggle") return isOn(c, v) ? "On" : "Off";
  let u = c.u || "";
  if (u === "Hz" && Math.abs(v) >= 1000) { v /= 1000; u = "kHz"; }
  const a = Math.abs(v), t = v.toFixed(c.k === "int" || a >= 100 ? 0 : a >= 10 ? 1 : 2);
  return `${/^-0(\.0+)?$/.test(t) ? t.slice(1) : t} ${u}`.trim();
}
const fileTitle = (p) => (p ? p.split("/").pop().replace(/\.[^.]+$/, "") : "None");

/** One control. set(value) sends it; browse() opens the file list of a library control. -> {el, update(value, file)} */
function control(c, set, browse, key) {
  const name = h("span.lab.ellipsis", { title: c.l }, c.l);
  if (c.lib) {
    const b = h("button.file.ellipsis", { onclick: browse, "data-k": key, "aria-label": `${c.l}: choose a file` });
    return { el: h("div.ctl", null, h("div.top", null, name), b), update: (v, file) => { b.textContent = fileTitle(file); b.title = file || ""; } };
  }
  if (c.k === "toggle") {
    const led = h("span.led"), txt = h("span");
    let on = false;
    const b = h("button.switch", { role: "switch", "aria-label": c.l, "data-k": key, onclick: () => set(on ? c.min : c.max) }, led, txt);
    return {
      el: h("div.ctl", null, h("div.top", null, name), b),
      update: (v) => { on = isOn(c, v); b.classList.toggle("on", on); b.setAttribute("aria-checked", on); txt.textContent = on ? "On" : "Off"; },
    };
  }
  if (c.k === "enum") {
    const near = (v) => c.o.reduce((a, b) => (Math.abs(b[0] - v) < Math.abs(a[0] - v) ? b : a))[0];
    const s = h("select", { "aria-label": c.l, "data-k": key, onchange: () => set(Number(s.value)) },
      c.o.map(([v, l]) => h("option", { value: v }, l)));
    return { el: h("div.ctl", null, h("div.top", null, name), s), update: (v) => { s.value = near(v); } };
  }
  const whole = c.k === "int" && !c.log;
  const r = whole
    ? h("input", { type: "range", min: c.min, max: c.max, step: 1, "aria-label": c.l, "data-k": key })
    : h("input", { type: "range", min: 0, max: 400, step: 1, "aria-label": c.l, "data-k": key });
  r.oninput = () => {
    const v = whole ? Number(r.value) : fromNorm(c, r.value / 400);
    set(c.k === "int" ? Math.round(v) : v);
  };
  let cur = c.d;
  const val = h("button.val.num", { title: "Type a value", "aria-label": `${c.l}: type a value` });
  val.onclick = () => {
    const i = h("input.type.num", { inputmode: "decimal", value: String(Number(cur.toPrecision(5))), "aria-label": `${c.l}${c.u ? ` in ${c.u}` : ""}` });
    let done = false;
    const finish = (save) => {
      if (done) return;
      done = true;
      const v = parseFloat(i.value.replace(",", "."));
      i.replaceWith(val);
      if (save && Number.isFinite(v)) set(clamp(v, Math.min(c.min, c.max), Math.max(c.min, c.max)));
      if (save !== "blur") val.focus();
    };
    i.onkeydown = (e) => {
      if (e.key !== "Enter" && e.key !== "Escape") return;
      e.preventDefault();            // or the same key press clicks the value that gets the focus back
      finish(e.key === "Enter");
    };
    i.onblur = () => finish("blur");
    val.replaceWith(i);
    i.select();
  };
  name.title = `${c.l} (double-click: back to ${format(c, c.d)})`;
  name.ondblclick = () => set(c.d);
  return {
    el: h("div.ctl", null, h("div.top", null, name, val), r),
    update: (v) => {
      cur = v;
      val.textContent = format(c, v);
      r.value = whole ? v : toNorm(c, v) * 400;
      r.setAttribute("aria-valuetext", val.textContent);
    },
  };
}

/** Folder browser of a NAM / IR library. request(folder) asks the pedal; the answer comes as ev `ev`. */
function browseFiles(title, ev, i, request, choose) {
  let list = null, filter = "";
  dialog(".big", (close, d) => {
    const body = h("div.pick-list"), where = h("div.row");
    const search = h("input", { placeholder: "Filter this folder", "aria-label": "Filter this folder", oninput: () => { filter = search.value.toLowerCase(); fill(); } });
    const go = (folder) => { filter = search.value = ""; request(folder); };
    const fill = () => {
      if (!list) return body.replaceChildren(h("p.hint", null, "Reading the pedal's library…"));
      const base = list.folder ? list.folder + "/" : "", hit = (n) => n.toLowerCase().includes(filter);
      where.replaceChildren(
        list.folder ? h("button", { onclick: () => go(list.folder.split("/").slice(0, -1).join("/")) }, "Up") : "",
        h("span.grow.ellipsis", null, list.folder || "All files"), search);
      body.replaceChildren(
        list.folder ? "" : h("button", { class: list.current ? "" : "cur", onclick: () => { close(); choose(null); } }, "No file"),
        ...list.dirs.filter(([n]) => hit(n)).map(([n, count]) => h("button", { onclick: () => go(base + n) }, h("b.grow", null, n + "/"), h("span.cost", null, count))),
        ...list.files.filter(hit).map((n) => h("button", { class: base + n === list.current ? "cur" : "", onclick: () => { close(); choose(base + n); } }, fileTitle(n))));
      if (!list.total) body.append(h("p.hint", null, "The library is empty. Import files from a USB drive or send them from TONE3000 in the app."));
    };
    const on = (m) => { if (m.ev === ev && m.i === i) { list = m; fill(); } };
    listeners.add(on);
    d.cleanup = () => listeners.delete(on);
    fill();
    return h("form", { onsubmit: (e) => e.preventDefault() }, h("h2", null, title), where, body,
      h("div.foot", null, h("button.quiet", { type: "button", onclick: close }, "Close")));
  });
  request("");
}

/* ------------------------------------------------------------------------- top */
const slotName = (n) => {
  const size = S.presets?.bank_size || 6;
  return `${Math.floor(n / size) + 1}-${String((n % size) + 1).padStart(2, "0")}`;
};

function drawTop() {
  const st = S.state;
  if (!st) return paint("top", "wait", () => [h("img", { src: "/icon.svg", alt: "", width: 46, height: 28 }), h("div.now", null, h("div.name", null, "Reading the pedal…"))]);
  const pr = st.slot === null ? null : S.presets?.slots[st.slot];
  const clip = Date.now() - (S.clipAt || 0) < 2500 ? S.clip?.where || "in" : "";
  const name = st.slot === null ? "Unsaved sound" : pr ? pr.name : "Empty preset";
  paint("top", [st.slot, name, st.edited, st.bypass, clip, S.rec?.on, st.mode], () => [
    h("img", { src: "/icon.svg", alt: "", width: 46, height: 28 }),
    h("div.now", null,
      h("div.slot.row", null, st.slot === null ? "No preset" : `Preset ${slotName(st.slot)}`,
        st.edited && h("span.chip", null, "Edited"), S.rec?.on && h("span.chip.rec", null, "Recording"),
        clip && h("span.chip", null, clip === "in" ? "Input clips" : "Output clips"),
        st.mode !== "play" && h("span", null, "A menu is open on the pedal")),
      h("div.name.ellipsis", null, name)),
    h("button", { onclick: () => savePreset(st.slot), "data-k": "save" }, "Save"),
    h("button.bypass", { class: st.bypass ? "off" : "", "data-k": "bypass", "aria-pressed": String(st.bypass), onclick: () => op("bypass", { on: !st.bypass }) },
      st.bypass ? "Bypassed" : "Effect on"),
  ]);
}

function drawNotice() {
  paint("notice", [online, online && S.web?.default], () => {
    if (!online) return h("div", null, "Not connected to the pedal. Trying again…");
    if (S.web?.default) return h("div", null, h("span.grow", null, "The password is still melon, so anyone on this network can edit the pedal."), h("button", { onclick: changePassword }, "Change password"));
  });
}

function savePreset(slot) {
  const slots = S.presets?.slots || [], first = slot ?? Math.max(0, slots.findIndex((p) => !p));
  const sel = h("select", null, slots.map((p, i) => h("option", { value: i }, `${slotName(i)}  ${p ? p.name : "(empty)"}`)));
  const warn = h("p.warn");
  sel.value = first;
  sel.onchange = () => { const p = slots[sel.value]; warn.textContent = p && Number(sel.value) !== S.state.slot ? `Replaces ${p.name}.` : ""; };
  sel.onchange();
  askName("Save the sound as a preset", slots[first]?.name || "", 16, (name) => op("save_preset", { slot: Number(sel.value), name }),
    [h("label", null, "Slot", sel), warn]);
}

/* ----------------------------------------------------------------------- sound */
let dragged = null;
function drawChain() {
  const st = S.state;
  paint("chain", [st.chain.map((b) => [b.name, b.tag, b.on]), st.cur], () => {
    const move = (from, to) => { if (to !== from && to >= 0 && to < st.chain.length) op("move_block", { b: from, to }); };
    return h("div.chain", null, h("span.end", null, "IN"), h("span.wire"),
      st.chain.map((b) => [h("div.blk", {
        class: `${b.b === st.cur ? "sel" : ""} ${b.on ? "" : "off"}`, draggable: "true",
        ondragstart: (e) => { dragged = b.b; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", b.name); },
        ondragend: () => { dragged = null; },
        ondragover: (e) => { if (dragged !== null) { e.preventDefault(); e.currentTarget.classList.add("drop"); } },
        ondragleave: (e) => e.currentTarget.classList.remove("drop"),
        ondrop: (e) => { e.preventDefault(); e.currentTarget.classList.remove("drop"); if (dragged !== null) move(dragged, b.b); },
      },
      h("button.pick", { onclick: () => op("select_block", { b: b.b }), "data-k": "b" + b.b, "aria-pressed": String(b.b === st.cur) },
        h("span.tag", null, b.tag), h("span.nm", null, b.name)),
      h("button.power", { class: b.on ? "on" : "", "data-k": "p" + b.b, "aria-label": `${b.name}: ${b.on ? "on" : "off"}`, onclick: () => op("block_on", { b: b.b, on: !b.on }) },
        h("span.led"), b.on ? "On" : "Off")), h("span.wire")]),
      h("button.add", { onclick: () => pickPlugin("Add a block", (i) => op("add_block", { i })), "data-k": "add" }, "+ Add block"), h("span.wire"), h("span.end", null, "OUT"));
  });
}

function pickPlugin(title, choose, replaces = 0) {
  const fams = S.plugins?.families || [], dsp = S.state.dsp || {};
  let fam = "", type = "", text = "";
  dialog(".big", (close) => {
    const list = h("div.pick-list"), chips = h("div.chips", { role: "group", "aria-label": "Maker" });
    const types = h("div.chips.types", { role: "group", "aria-label": "Type" });
    const chip = (label, on, go) => h("button", { type: "button", "aria-pressed": String(on), onclick: () => { go(); fill(); } }, label);
    const search = h("input", { placeholder: "Search plugins", "aria-label": "Search plugins", oninput: () => { text = search.value.toLowerCase(); fill(); } });
    const fits = (cost) => Math.max(dsp.predicted || 0, dsp.peak || 0) - 1.1 * replaces + 1.1 * cost <= (dsp.limit || 85);
    const fill = () => {
      const mine = S.plugins.list.filter((p) => !fam || p.fam === fam);
      const found = new Map(mine.map((p) => [p.cat, p.type || p.tag]));      // the types this maker has, in chain order
      const cats = (S.plugins.types || [...found.keys()]).filter((c) => found.has(c));
      if (type && !found.has(type)) type = "";
      chips.replaceChildren(...[{ id: "", label: "All makers" }, ...fams].map((f) => chip(f.label, f.id === fam, () => { fam = f.id; })));
      types.replaceChildren(...["", ...cats].map((c) => chip(c ? found.get(c) : "All types", c === type, () => { type = c; })));
      const hits = mine.filter((p) => (!type || p.cat === type) && `${p.name} ${p.tag} ${p.type || ""}`.toLowerCase().includes(text));
      const head = (p, i) => {                       // a heading where the maker or the type changes
        const name = (q) => q && [!fam && q.fam_label, !type && (q.type || q.tag)].filter(Boolean).join(" · ");
        return name(p) && name(p) !== name(hits[i - 1]) ? h("h3", null, name(p)) : null;
      };
      list.replaceChildren(...hits.flatMap((p, i) => [head(p, i), h("button", { type: "button", onclick: () => { close(); choose(p.i); } },
        h("span.tag", null, p.tag), h("span.grow", null, p.name),
        h("span.cost.num", { class: fits(p.cost_light ?? p.cost) ? "" : "warn" },
          `DSP ${p.cost_light !== undefined ? `${p.cost_light} to ` : ""}${p.cost} %${fits(p.cost_light ?? p.cost) ? "" : ", too much"}`))]).filter(Boolean));
      if (!hits.length) list.append(h("p.hint", null, "No plugin matches."));
    };
    fill();
    return h("form", { onsubmit: (e) => e.preventDefault() }, h("h2", null, title), search, chips, types, list,
      h("div.foot", null, h("button.quiet", { type: "button", onclick: close }, "Close")));
  });
}

let widgets = [];                    // [{i, w}] controls on screen
function setValue(i, v) {
  edits.set(i, { v, t: Date.now() });
  updateValues();
  op("set", { gen: S.plugin.gen, i, v }, `set${S.plugin.gen}/${i}`);
  setTimeout(updateValues, 650);     // then the pedal's own value again (it may have rounded it)
}

function updateValues() {
  const st = S.state;
  if (!st) return;
  for (const { i, w } of widgets) {
    const e = edits.get(i);
    if (e && Date.now() - e.t > 600) edits.delete(i);
    w.update(edits.has(i) ? edits.get(i).v : st.values[i], st.files[i]);
  }
}

function drawBlock() {
  const st = S.state, pl = S.plugin, pp = S.pp && S.pp.gen === pl.gen ? S.pp : null, b = st.chain[st.cur];
  if (st.gen !== pl.gen) return;     // the matching half is on its way
  paint("block", [pl.gen, st.layout, st.page, st.cur, st.chain.length, b?.on, pp && [pp.list, pp.cur, pp.name, pp.edited], st.missing], () => {
    if (!b) return h("div.card", null, h("h2", null, "The chain is empty"), h("p.hint", null, "The dry guitar goes straight through. Add a block to start a sound."));
    widgets = [];
    const pages = st.layout.map((idx, n) => {
      const here = idx.filter((i) => i >= 0 && pl.controls[i]);
      if (!here.length) return null;
      return h("div.kpage", { class: n === st.page ? "knobs" : "" },
        h("div.row", null, h("span.hint", null, n === st.page ? "On the pedal's knobs" : `Page ${n + 1}`),
          n !== st.page && h("button.quiet", { onclick: () => op("page", { n }), "data-k": "page" + n }, "Put on knobs")),
        h("div.ctls", null, here.map((i) => {
          const c = pl.controls[i];
          const w = control(c, (v) => setValue(i, v),
            () => browseFiles(c.l, "lib_list", i, (folder) => op("lib_list", { gen: pl.gen, i, folder }), (path) => op("set_file", { gen: pl.gen, i, path })), "c" + i);
          widgets.push({ i, w });
          return w.el;
        })));
    });
    const own = pp && pp.cur >= 0 && !pp.list[pp.cur].f;
    return [
      h("div.block-head", null, h("h2", null, pl.name),
        h("button", { "data-k": "left", disabled: st.cur === 0, onclick: () => op("move_block", { b: st.cur, to: st.cur - 1 }) }, "Move left"),
        h("button", { "data-k": "right", disabled: st.cur >= st.chain.length - 1, onclick: () => op("move_block", { b: st.cur, to: st.cur + 1 }) }, "Move right"),
        h("button", { "data-k": "repl", onclick: () => pickPlugin(`Replace ${pl.name}`, (i) => op("load_plugin", { i }), b.cost) }, "Replace"),
        h("button.danger", { "data-k": "rm", disabled: st.chain.length < 2, onclick: () => op("remove_block", { b: st.cur }) }, "Remove")),
      pp && h("div.block-head", null,
        (() => {
          const s = h("select.grow", { "aria-label": "Plugin preset", "data-k": "pp", onchange: () => op("pp_load", { gen: pp.gen, i: Number(s.value) }) },
            pp.cur < 0 && h("option", { value: -1, disabled: true }, pp.name || "Plugin presets"),
            h("optgroup", { label: "Factory" }, pp.list.map((p, i) => p.f && h("option", { value: i }, p.name))),
            pp.list.some((p) => !p.f) && h("optgroup", { label: "Yours" }, pp.list.map((p, i) => !p.f && h("option", { value: i }, p.name))));
          s.value = pp.cur;
          return s;
        })(),
        pp.edited && h("span.chip", null, "Edited"),
        h("button", { "data-k": "pps", onclick: () => askName(`Save a ${pl.name} preset`, own ? pp.name : "", 64, (name) => op("pp_save", { gen: pp.gen, name })) }, "Save plugin preset"),
        own && h("button.quiet", { "data-k": "ppd", onclick: () => ask(`Delete ${pp.name}?`, "The sound that is loaded stays as it is.", "Delete", () => op("pp_delete", { gen: pp.gen, i: pp.cur })) }, "Delete")),
      st.missing.length > 0 && h("p.warn", null, `Not on the pedal: ${st.missing.map((m) => m.path).join(", ")}`),
      h("div.pages", null, pages),
    ];
  });
  updateValues();
}

function drawScenes() {
  const sc = S.scenes, st = S.state;
  if (!sc) return;
  paint("scenes", [sc, st.scene], () => {
    const cur = sc.cur;
    const ramp = control({ l: "Change time", min: 0, max: 10, d: 0, k: "float", u: "s" }, (s) => op("scene_ramp", { s: Math.round(s * 20) / 20 }, "ramp"), null, "ramp");
    ramp.update(sc.ramp);
    let trim = null;
    if (cur !== null && sc.mix) {
      trim = control({ l: `Level of scene ${"ABCD"[cur]}`, min: -12, max: 12, d: 0, k: "float", u: "dB" }, (v) => op("scene_trim", { db: Math.round(v * 10) / 10 }, "trim"), null, "trim");
      trim.update(sc.list[cur]?.trim || 0);
    }
    return h("div.card", null, h("h2", null, "Scenes"),
      h("div.list", null, sc.list.map((x, n) => h("div.scene", null,
        h("button.go.ellipsis", { class: x && cur === n ? "cur" : "", disabled: !x, "data-k": "s" + n, onclick: () => op("scene_recall", { n }) }, `${"ABCD"[n]}  ${x ? x.name || "Scene" : "empty"}`),
        h("button.quiet", { "data-k": "ss" + n, "aria-label": `Save the sound as scene ${"ABCD"[n]}`, onclick: () => askName(`Save the sound as scene ${"ABCD"[n]}`, x?.name || `Scene ${"ABCD"[n]}`, 16, (name) => op("scene_save", { n, name, store: true })) }, "Save"),
        x && h("button.quiet", { "data-k": "sc" + n, "aria-label": `Clear scene ${"ABCD"[n]}`, onclick: () => ask(`Clear scene ${"ABCD"[n]}?`, "It is removed from the preset too.", "Clear", () => op("scene_clear", { n, store: true })) }, "Clear")))),
      ramp.el, trim?.el);
  });
}

function drawSide() {
  const st = S.state, lv = S.level, d = st.dsp || {};
  if (lv) {
    paint("level", [lv.level, lv.available], () => {
      const w = control({ l: "Preset level", min: -24, max: 12, d: 0, k: "float", u: "dB" }, (v) => op("level_set", { db: Math.round(v * 10) / 10 }, "level"), null, "level");
      w.update(lv.level);
      return h("div.card", null, w.el, lv.available ? h("p.hint", null, "Save the preset to keep it.") : h("p.warn", null, lv.why));
    });
  }
  const load = Math.round(d.load ?? d.predicted ?? 0);
  paint("dsp", [load, d.limit, d.xruns, Math.round(d.temp || 0), Math.round(d.predicted || 0)], () => h("div.card", null,
    h("div.row", null, h("h2.grow", null, "DSP"), h("span.num", null, `${load} %`)),
    h("div.meter", { class: load > d.limit ? "hot" : "" }, h("i", { style: { width: `${clamp(load, 0, 100)}%` } })),
    h("dl.facts.num", null, h("dt", null, "Predicted"), h("dd", null, `${Math.round(d.predicted || 0)} of ${d.limit} %`),
      d.xruns !== undefined && [h("dt", null, "Dropouts"), h("dd", null, d.xruns)], d.temp !== undefined && [h("dt", null, "Temperature"), h("dd", null, `${Math.round(d.temp)} °C`)])));
}

/* --------------------------------------------------------------------- presets */
function drawPresets() {
  const p = S.presets, st = S.state;
  if (!p) return;
  paint("presets", [p.slots, st.slot], () => {
    const banks = [];
    for (let b = 0; b < p.slots.length; b += p.bank_size) {
      banks.push(h("div.bank", null, h("h3", null, `Bank ${b / p.bank_size + 1}`), h("div.slots", null,
        p.slots.slice(b, b + p.bank_size).map((x, k) => {
          const slot = b + k, load = () => op("load_preset", { slot });
          return h("div.slot-card", { class: `${slot === st.slot ? "cur" : ""} ${x ? "" : "empty"}` },
            h("button.load", { "data-k": "l" + slot, onclick: x ? load : () => ask("Start with an empty chain?", "This slot is empty: the current sound goes away and the dry guitar plays.", "Start empty", load) },
              h("span.hint", null, slotName(slot)), h("b.ellipsis", null, x ? x.name : "Empty")),
            h("button.quiet.save", { "data-k": "w" + slot, onclick: () => savePreset(slot) }, "Save here"));
        }))));
    }
    return banks;
  });
}

/* ------------------------------------------------------------------------ MIDI */
const WHENS = [["press", "Press"], ["release", "Release"], ["any", "Every message"]];
const midiText = (m) => (m.type === "pc" ? `Program Change ${m.num}` : `CC ${m.num}`);
const trigger = (r) => [r.type === "pc" ? `Program Change ${r.num < 0 ? "(any)" : r.num}`
  : `CC ${r.num}${S.midi.action_info[r.action]?.cc_only ? "" : `, ${WHENS.find((w) => w[0] === r.when)?.[1].toLowerCase()}`}`,
  r.ch ? `channel ${r.ch}` : "", r.src ? `from ${r.src}` : ""].filter(Boolean).join(", ");

function drawMidi() {
  const m = S.midi, last = S.midi_in;
  if (!m) return;
  paint("midi-last", last, () => h("div", null, h("div.hint", null, "Last MIDI message"),
    last ? h("div.big.num", null, `${midiText(last)}${last.type === "cc" ? ` = ${last.value}` : ""}, channel ${last.ch}${last.src ? `, ${last.src}` : ""}${last.own === false ? " (not for this pedal)" : ""}`)
      : h("div", null, "Press a button or move a pedal on your controller. What it sends shows here.")));
  paint("midi-chain", [m.ch, m.out, m.outs, m.out_ok, m.out_why], () => m.outs && h("div.card", null, h("h2", null, "Channel and MIDI OUT"),
    choice("mch", "This pedal's channel", m.ch, [[0, "Any"], ...Array.from({ length: 16 }, (_, i) => [i + 1, String(i + 1)])], (v) => op("hw_set", { midi_ch: Number(v) })),
    choice("mout", "Send on to", m.out, m.outs, (v) => op("hw_set", { midi_out: v })),
    m.out && !m.out_ok && h("p.warn", null, m.out_why),
    h("p.hint", null, m.ch ? `The pedal reacts to channel ${m.ch} only. ${m.out ? "Messages on every other channel go out unchanged." : "Choose an output to send the other channels on to your other pedals."}`
      : `The pedal reacts to every channel. ${m.out ? "Everything also goes out. " : ""}Give it its own channel when other pedals share the controller.`)));
  paint("midi-rules", [m.rules, m.rev, m.actions, m.ch], () => {
    const rev = m.rev;               // the pedal refuses a change made on an older list (LCD and app edit it too)
    return h("div.card", null, h("div.row", null, h("h2.grow", null, "What the messages do"),
      m.rules.length > 0 && h("button.quiet", { onclick: () => ask("Remove every rule?", "Program Changes then follow the setting on the Setup page.", "Remove all", () => op("midi_map_reset")) }, "Remove all"),
      h("button.primary", { "data-k": "new", onclick: () => editRule(null, (rule) => op("midi_rule_set", { i: null, rule, rev })) }, "Add rule")),
    m.rules.length ? h("div.list", null, m.rules.map((r, i) => h("div.item", null,
      h("div.grow", null, h("b", null, r.text), h("span.hint", null, trigger(r)),
        r.unused && h("span.warn", null, r.other_ch ? `Never used: the pedal only listens to channel ${m.ch}.` : "Never used: a rule above takes the same message.")),
      h("button.quiet", { "data-k": "e" + i, onclick: () => editRule(r, (rule) => op("midi_rule_set", { i, rule, rev })) }, "Edit"),
      h("button.quiet", { "data-k": "d" + i, onclick: () => op("midi_rule_delete", { i, rev }) }, "Delete"))))
      : h("p.hint", null, "No rules yet. Program Changes follow the setting on the Setup page."));
  });
  paint("midi-builtin", m.builtin, () => m.builtin?.length > 0 && h("div.card", null, h("h2", null, "Built in"),
    h("p.hint", null, "What the pedal already does without a rule. These can't be edited here; Program Changes follow the setting on the Setup page."),
    h("div.list.builtin", null, m.builtin.map((b) => h("div.item", null,
      h("div.grow", null, h("b", null, b.text), h("span.hint.num", null, [b.src, b.trigger].filter(Boolean).join(", "))))))));
  paint("midi-ports", m.ports, () => h("div.card", null, h("h2", null, "Connected controllers"),
    m.ports.length ? h("div.list", null, m.ports.map((p) => h("div.item", null, h("span.grow", null, p.name), h("span.hint", null, p.bt ? "Bluetooth" : "USB"))))
      : h("p.hint", null, "None. Plug one in over USB or add a Bluetooth one.")));
  const bt = m.bt || {};
  paint("midi-bt", [m.saved, m.found, m.busy, m.result, bt], () => h("div.card", null,
    h("div.row", null, h("h2.grow", null, "Bluetooth controllers"), h("button", { disabled: !!m.busy || bt.available === false, "data-k": "scan", onclick: () => op("midi_scan") }, "Scan")),
    bt.available === false && h("p.warn", null, bt.why), m.busy && h("p.hint", null, m.busy), !m.busy && m.result && h("p", { class: m.result.ok ? "" : "warn" }, m.result.msg),
    h("div.list", null, (m.saved || []).map((d) => h("div.item", null, h("div.grow", null, h("b", null, d.name || d.mac), h("span.hint", null, d.connected ? (d.port ? "Connected" : "Connected, no MIDI port") : "Not connected")),
      h("button.quiet", { disabled: !!m.busy, onclick: () => ask(`Forget ${d.name || d.mac}?`, "The pedal disconnects it and won't reconnect it.", "Forget", () => op("midi_forget", { mac: d.mac })) }, "Forget"))),
    (m.found || []).map((d) => h("div.item", null, h("div.grow", null, h("b", null, d.name), h("span.hint", null, d.midi ? "Bluetooth MIDI" : "Maybe not a MIDI device")),
      h("button", { disabled: !!m.busy, onclick: () => op("midi_add", { mac: d.mac, name: d.name }) }, "Add")))),
    !m.saved?.length && !m.found?.length && !m.busy && h("p.hint", null, "Switch the controller on in Bluetooth mode, keep it near the pedal and scan.")));
}

/** Form of one rule. Which fields an action needs, and what to choose from, comes from the pedal (action_info). */
function editRule(rule, save) {
  const last = S.midi_in, m = S.midi;
  let r = rule ? { ...rule } : { type: last?.type || "cc", ch: 0, num: last?.num ?? 20, when: last?.type === "pc" ? "any" : "press", action: "preset_next", slot: 0, src: "" };
  let learning = 0, params = null;                      // learning = timer that keeps the pedal's learn mode on
  const args = () => m.action_info[r.action]?.args || [];
  const follows = () => m.action_info[r.action]?.cc_only;
  dialog("", (close, d) => {
    const form = h("form", { onsubmit: (e) => { e.preventDefault(); close(); save(r); } });
    const learn = (on) => {
      clearInterval(learning);
      const send = () => op("midi_watch", { on: true, learn: on });
      learning = on ? setInterval(send, 10000) : 0;     // the pedal ends it after 20 s when this page goes away
      send();
    };
    const pick = (label, value, options, set) => {
      const s = h("select", { "data-k": label, onchange: () => { set(s.value); fill(); } }, options.map(([v, l]) => h("option", { value: v }, l)));
      s.value = value;
      return h("label", null, label, s);
    };
    const slot = (a, options) => pick(a.label, r.slot, options, (v) => { r.slot = Number(v); });
    const number = (label, value, max, set, off) => {
      const i = h("input", { type: "number", min: 0, max, required: true, value, disabled: off, oninput: () => set(clamp(parseInt(i.value, 10) || 0, 0, max)) });
      return h("label", null, label, i);
    };
    const askParams = () => {
      params = null;
      if (r.plugin && args().some((a) => a.kind === "param")) op("midi_params", { plugin: r.plugin });
    };
    const plugins = () => {                             // the ones in the chain first
      const here = new Set(S.state.chain.map((b) => b.uri)), all = S.plugins.list.map((p) => [p.uri, p.name]);
      const gone = r.plugin && !all.some(([u]) => u === r.plugin) ? [[r.plugin, "A plugin that is not installed"]] : [];
      return [...gone, ...all.filter(([u]) => here.has(u)), ...all.filter(([u]) => !here.has(u))];
    };
    const setAction = (action) => {
      const { type, ch, num, src } = r, old = follows();
      r = { type, ch, num, src, when: r.when, action, slot: 0 };
      if (follows()) Object.assign(r, { type: "cc", when: "any", num: Math.max(0, num) });
      else if (old) r.when = "press";
      for (const a of args()) {
        if (a.kind === "block") r.plugin = "";
        if (a.kind === "plugin") r.plugin = S.state.chain[S.state.cur]?.uri || S.plugins.list[0].uri;
        if (a.kind === "percent") r[a.key] = a.key === "hi" ? 100 : 0;
      }
      askParams();
    };
    const arg = (a) => {
      switch (a.kind) {
        case "preset": return slot(a, (S.presets?.slots || []).map((p, i) => [i, `${slotName(i)}  ${p ? p.name : "(empty)"}`]));
        case "scene": return slot(a, [..."ABCD"].map((x, i) => [i, x]));
        case "knob": return slot(a, [0, 1, 2, 3].map((i) => [i, i + 1]));
        case "percent": return number(`${a.label} (%)`, r[a.key], 100, (v) => { r[a.key] = v; });
        case "plugin": return pick(a.label, r.plugin, plugins(), (v) => { r.plugin = v; delete r.param; askParams(); });
        case "block": {
          const places = Array.from({ length: 10 }, (_, i) => [`#${i}`, `Position ${i + 1}${S.state.chain[i] ? ` (now ${S.state.chain[i].name})` : ""}`]);
          return pick(a.label, r.plugin || `#${r.slot}`, [...places, ...plugins()],
            (v) => Object.assign(r, v[0] === "#" ? { plugin: "", slot: Number(v.slice(1)) } : { plugin: v, slot: 0 }));
        }
        case "param":
          if (!params) return h("p.hint", null, "Reading the parameters…");
          if (!params.length) return h("p.warn", null, "This plugin has nothing to control.");
          if (!params.some((p) => p.key === r.param)) r.param = params[0].key;
          return pick(a.label, r.param, params.map((p) => [p.key, p.l]), (v) => { r.param = v; });
        default: return h("p.warn", null, `${a.label}: reload this page to edit it.`);
      }
    };
    const fill = () => {
      const focus = form.contains(document.activeElement) ? document.activeElement.getAttribute("data-k") : null;
      const list = args(), pct = list.filter((a) => a.kind === "percent"), rest = list.filter((a) => a.kind !== "percent");
      const srcs = [...new Set([...m.ports.map((p) => p.name), ...(m.saved || []).map((p) => p.name), r.src])].filter(Boolean);
      const types = [["cc", "Control Change"], ["pc", "Program Change"]].slice(0, follows() ? 1 : 2);
      const parts = [h("h2", null, rule ? "Edit rule" : "New rule"),
        pick("What it does", r.action, m.actions, setAction),
        rest.map(arg), pct.length > 0 && h("div.two", null, pct.map(arg)),
        h("button", { type: "button", "data-k": "learn", onclick: () => { learn(!learning); fill(); } }, learning ? "Press or move it now… (cancel)" : "Learn from the controller"),
        h("div.two", null,
          pick("Message", r.type, types, (v) => Object.assign(r, { type: v, when: v === "pc" ? "any" : "press", num: Math.max(0, r.num) })),
          number(r.type === "cc" ? "CC number" : "Program", Math.max(0, r.num), 127, (v) => { r.num = v; }, r.num < 0)),
        r.type === "pc" && h("label.check", null, h("input", { type: "checkbox", checked: r.num < 0, "data-k": "any", onchange: (e) => { r.num = e.target.checked ? -1 : 0; fill(); } }), "Any program"),
        h("div.two", null, r.type === "cc" && !follows() && pick("When", r.when, WHENS, (v) => { r.when = v; }),
          pick("Channel", r.ch, [[0, "Any"], ...Array.from({ length: 16 }, (_, i) => [i + 1, i + 1])], (v) => { r.ch = Number(v); })),
        pick("Controller", r.src, [["", "Any"], ...srcs.map((s) => [s, s])], (v) => { r.src = v; }),
        h("div.foot", null, h("button.quiet", { type: "button", onclick: close }, "Cancel"),
          h("button.primary", { disabled: rest.some((a) => a.kind === "param") && !params?.length }, "Save"))];
      form.replaceChildren(...parts.flat().filter(Boolean));
      if (focus) [...form.querySelectorAll("[data-k]")].find((e) => e.getAttribute("data-k") === focus)?.focus();
    };
    const on = (x) => {
      if (x.ev === "midi_params" && x.plugin === r.plugin) { params = x.params; fill(); }
      if (x.ev !== "midi_in" || !learning) return;
      if (x.own === false) return toast(`That is channel ${x.ch}. This pedal listens to channel ${S.midi.ch}.`);
      if (follows() && x.type !== "cc") return toast("This needs a Control Change (a knob, fader or pedal).");
      learn(false);
      const when = x.type === "pc" || follows() ? "any" : r.type === "cc" ? r.when : "press";
      Object.assign(r, { type: x.type, num: x.num, ch: x.ch, src: x.src || "", when });
      fill();
    };
    listeners.add(on);
    d.cleanup = () => { listeners.delete(on); if (learning) learn(false); };
    askParams();
    fill();
    return form;
  });
}

/* ------------------------------------------------------------------ recordings */
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
function drawRecordings() {
  const r = S.rec, pl = S.player, files = S.rec_list?.files;
  paint("recorder", [r?.on, r?.available, r?.file, pl?.available, pl?.playing, pl?.file, pl?.mode], () => h("div.card", null,
    h("div.row", null,
      h("button.recbtn", { disabled: !r?.available, "data-k": "rec", onclick: () => op("rec", { on: !r.on }) }, r?.on ? "Stop recording" : "Record"),
      r?.on ? h("span.num", null, h("span", { id: "elapsed" }), ` ${r.file || ""}`) : h("span.hint", null, r?.available ? "Records what you hear to a WAV file on the pedal." : "Recording is not available on this pedal.")),
    pl?.available && h("div.row", null, h("button", { "data-k": "play", disabled: !pl.file, onclick: () => op("player", { on: !pl.playing }) }, pl.playing ? "Stop the player" : "Play"),
      h("span.grow.ellipsis", null, `Player block: ${pl.file || "no take chosen"}`),
      h("div.seg", null, [["once", "Once"], ["loop", "Loop"]].map(([k, l]) => h("button", { "data-k": k, "aria-pressed": String(pl.mode === k), onclick: () => op("player_set", { mode: k }) }, l)))),
    pl && !pl.available && h("p.hint", null, "To play a take through the pedal, add the Melon Player block to the chain.")));
  paint("takes", [files, pl?.available, pl?.file], () => {
    if (!files) return h("p.hint", null, "Reading the recordings…");
    if (!files.length) return h("p.hint", null, "No recordings yet.");
    return h("div.list", null, files.map((f) => h("div.item", null,
      h("div.grow", null, h("b.ellipsis", null, f.name), h("span.hint.num", null, `${f.seconds === null ? "" : `${clock(f.seconds)}, `}${(f.bytes / 1e6).toFixed(1)} MB, ${new Date(f.mtime * 1000).toLocaleString()}`)),
      pl?.available && (pl.file === f.name ? h("span.hint", null, "In the player") : h("button.quiet", { onclick: () => op("player_set", { file: f.name }) }, "Use in player")),
      h("a.btn", { href: `/api/rec/${encodeURIComponent(f.name)}`, download: f.name }, "Download"),
      h("button.quiet", { onclick: () => ask(`Delete ${f.name}?`, "It is removed from the pedal for good.", "Delete", () => op("rec_delete", { name: f.name })) }, "Delete"))));
  });
  tick();
}
function tick() {
  if (S.rec?.on && $("elapsed")) $("elapsed").textContent = clock(S.rec.elapsed + (Date.now() - recAt) / 1000);
}
setInterval(tick, 500);

/* ----------------------------------------------------------------------- setup */
const seg = (key, value, options, set) => h("div.seg", null, options.map(([v, l]) => h("button", { "data-k": key + v, "aria-pressed": String(v === value), onclick: () => set(v) }, l)));
const field = (label, el) => h("div.ctl", null, h("span.lab", null, label), el);
const check = (key, label, value, set) => h("label.check", null, h("input", { type: "checkbox", checked: !!value, "data-k": key, onchange: (e) => set(e.target.checked) }), label);
function choice(key, label, value, options, set) {
  const s = h("select", { "data-k": key, onchange: () => set(s.value) }, options.map(([v, l]) => h("option", { value: v }, l)));
  s.value = value;
  return h("label", null, label, s);
}
const hw = (args) => op("hw_set", args);

function drawSetup() {
  const a = S.audio, b = S.buffer, w = S.hw, lv = S.level, web = S.web;
  if (a) {
    paint("set-audio", [a, b], () => h("div.card", null, h("h2", null, "Audio interface"), h("p.hint", null, a.info || a.card),
      choice("in", "Input", a.in, a.inputs.map((o) => [o.id, o.label]), (v) => op("audio_set", { in: v })),
      choice("out", "Output", a.out, a.outputs.map((o) => [o.id, o.label]), (v) => op("audio_set", { out: v })),
      b?.period && (() => {
        const all = b.options.periods.flatMap((p) => b.options.nperiods.map((n) => [`${p}/${n}`, `${p} x ${n} (about ${((n + 1) * p * 1000 / (b.rate || 48000)).toFixed(1)} ms)`]));
        const cur = b.pending || b;
        return choice("buf", "Buffer", `${cur.period}/${cur.nperiods}`, all, (v) => {
          const [period, nperiods] = v.split("/").map(Number);
          delete painted["set-audio"];       // Cancel: the menu shows the real buffer again
          drawSetup();
          ask("Restart the audio?", "The sound stops for a few seconds while the pedal changes its buffer.", "Restart audio", () => op("audio_buffer", { period, nperiods }));
        });
      })()));
  }
  if (lv) {
    paint("set-levels", [lv.available, lv.checking, lv.lcd, lv.why, S.level_check], () => {
      const c = S.level_check;
      return h("div.card", null, h("h2", null, "Input and output levels"),
        !lv.available ? h("p.warn", null, lv.why) : [
          h("div.ctl", null, h("div.top", null, h("span.lab", null, "Input"), h("span.num", { id: "m-in-t" })), h("div.meter", null, h("i", { id: "m-in" }))),
          h("div.ctl", null, h("div.top", null, h("span.lab", null, "Output"), h("span.num", { id: "m-out-t" })), h("div.meter", null, h("i", { id: "m-out" }))),
          h("p.hint", null, `Aim for input peaks between ${lv.target[0]} and ${lv.target[1]} dBFS when you play hard.`),
          h("div.row", null, lv.checking ? h("button", { onclick: () => op("level_cancel") }, "Stop checking") : h("button", { "data-k": "chk", onclick: () => { delete S.level_check; op("level_check", { seconds: 10 }); } }, "Check for 10 seconds"),
            lv.checking && h("span", null, "Play hard…")),
          c && [h("p", null, c.msg), c.out_msg && h("p.warn", null, c.out_msg), c.match_msg && h("p", null, c.match_msg),
            c.match_db !== null && c.match_db !== undefined && h("button", { onclick: () => op("level_set", { db: c.match_db }) }, `Set preset level to ${db(c.match_db)}`)],
          check("lcd", "Show the meter on the pedal's screen", lv.lcd, (on) => op("level_lcd", { on }))]);
    });
    drawMeters();
  }
  if (w) {
    paint("set-foot", [w.fs1, w.fs2, w.pc, w.trails], () => h("div.card", null, h("h2", null, "Footswitches and MIDI"),
      field("Footswitch 1", seg("fs1", w.fs1, [["bypass", "Bypass"], ["player", "Player"]], (v) => hw({ fs1: v }))),
      field("Footswitch 2", seg("fs2", w.fs2, [["scenes", "Scenes"], ["player", "Player"]], (v) => hw({ fs2: v }))),
      field("Program Change loads", seg("pc", w.pc, [["chain", "Presets"], ["plugin", "Plugin presets"], ["scene", "Scenes"], ["off", "Nothing"]], (v) => hw({ pc: v }))),
      check("trails", "Let delays and reverbs ring out when switched off", w.trails, (v) => hw({ trails: v }))));
    const mins = (list) => list.map((n) => [n, n ? `${n} min` : "Off"]);
    paint("set-screen", [w.theme, w.themes, w.flip, w.saver, w.screen_off, w.shift], () => h("div.card", null,
      h("div.row", null, h("h2.grow", null, "Screen"), h("button.quiet", { "data-k": "boot", onclick: () => hw({ boot_anim: true }) }, "Play boot animation")),
      h("div.themes", null, w.themes.map((t) => {
        const p = PALETTES[t.key] || ["#1E3A2B", "#A6E07A", "", "#FF7B8A"];
        return h("button", { "data-k": t.key, "aria-pressed": String(t.key === w.theme), onclick: () => hw({ theme: t.key }) }, h("span.swatch", { style: { background: p[3], borderColor: p[1] } }), t.name);
      })),
      field("Screen saver after", seg("sv", w.saver, mins([0, 2, 5, 10, 30]), (v) => hw({ saver: v }))),
      field("Screen off after", seg("so", w.screen_off, mins([0, 15, 30, 60]), (v) => hw({ screen_off: v }))),
      check("shift", "Move the picture by a pixel now and then", w.shift, (v) => hw({ shift: v })),
      check("flip", "Turn the picture upside down", w.flip, (v) => hw({ flip: v }))));
    paint("set-knobs", [w.knobs, w.encoders, w.gpio], () => {
      const enc = Array.from({ length: w.encoders }, (_, i) => [i, `Encoder ${i + 1}`]);
      const pick = (k, what) => {
        const s = h("select", { "data-k": what + k, "aria-label": `Knob ${k + 1} ${what}`, onchange: () => hw({ knob: k, [what]: Number(s.value) }) }, enc.map(([v, l]) => h("option", { value: v }, l)));
        s.value = w.knobs[k][what];
        return s;
      };
      return h("div.card", null, h("h2", null, "Knobs"), h("p.hint", null, "Which encoder turns and presses each knob. The app can learn this from the pedal."),
        !w.gpio && h("p.warn", null, "The pedal's own knobs are not running."),
        h("div.knobmap", null, h("span"), h("span.hint", null, "Turn"), h("span.hint", null, "Press"), h("span.hint", null, "Reverse"),
          w.knobs.map((m, k) => [h("span", null, `Knob ${k + 1}`), pick(k, "turn"), pick(k, "press"),
            h("input", { type: "checkbox", checked: m.reverse, "data-k": "rev" + k, "aria-label": `Knob ${k + 1} reversed`, onchange: (e) => hw({ knob: k, reverse: e.target.checked }) })])));
    });
  }
  paint("set-web", web, () => h("div.card", null, h("h2", null, "Web interface"),
    h("p", null, `Open it at http://${web?.host}:${web?.port}`),
    web?.urls?.length > 0 && h("p.hint", null, `or ${web.urls.join(", ")}`),
    h("p.hint", null, "The connection is not encrypted. Use it on networks you trust, and don't reuse a password from somewhere else."),
    h("div.row", null, h("button", { "data-k": "pw", onclick: changePassword }, "Change password"),
      h("button.quiet", { "data-k": "out", onclick: async () => { try { await post("/api/logout", {}); } catch (e) { /* the login form shows either way */ } connect(); } }, "Sign out"))));
  drawSplit();
}

function drawMeters() {
  if (page !== "setup" || !$("m-in") || !S.levels) return;
  for (const [id, v] of [["m-in", S.levels.in_peak], ["m-out", S.levels.out_peak]]) {
    $(id).style.width = `${clamp((v + 60) / 60 * 100, 0, 100)}%`;
    $(id).parentNode.classList.toggle("hot", v > -1);
    $(id + "-t").textContent = v <= -100 ? "silent" : `${v.toFixed(1)} dBFS`;
  }
}

let splitWidgets = [];
const splitEdits = new Map();
function drawSplit() {
  const sp = S.split;
  if (!sp) return;
  paint("set-split", [sp.on, sp.active, sp.available, sp.why, sp.controls, sp.cost], () => {
    splitWidgets = [];
    return h("div.card", null, h("h2", null, "Split output"),
      h("p.hint", null, "Left: the chain, for an amp. Right: the chain with a cabinet, for a mixer or headphones."),
      check("split", "Use the split output", sp.on, (on) => op("split_set", { on })), !sp.available && h("p.warn", null, sp.why),
      sp.on && sp.controls && h("div.ctls", null, sp.controls.map((c, i) => {
        const w = control(c, (v) => {
          splitEdits.set(i, { v, t: Date.now() });
          updateSplit();
          op("split_set", { i, v }, "split" + i);
          setTimeout(updateSplit, 650);
        }, () => browseFiles(c.l, "split_lib", i, (folder) => op("split_lib", { i, folder }), (path) => op("split_set", { i, path })), "sp" + i);
        splitWidgets.push({ i, w });
        return w.el;
      })));
  });
  updateSplit();
}
function updateSplit() {
  for (const { i, w } of splitWidgets) {
    const e = splitEdits.get(i);
    if (e && Date.now() - e.t > 600) splitEdits.delete(i);
    w.update(splitEdits.has(i) ? splitEdits.get(i).v : S.split.values[i], S.split.files[i]);
  }
}

function changePassword() {
  dialog("", (close) => {
    const err = h("p.form-error", { role: "alert" });
    const pw = (label, auto) => { const i = h("input", { type: "password", autocomplete: auto, required: true, maxlength: 128 }); return [i, h("label", null, label, i)]; };
    const [cur, curL] = pw("Current password", "current-password"), [a, aL] = pw("New password", "new-password"), [b, bL] = pw("New password again", "new-password");
    return h("form", {
      onsubmit: async (e) => {
        e.preventDefault();
        if (a.value !== b.value) { err.textContent = "The two new passwords are different."; return; }
        try {
          await post("/api/password", { current: cur.value, new: a.value });
          close();
          toast("Password changed. Other browsers are signed out.");
        } catch (x) {
          err.textContent = x.status ? x.message : "The pedal doesn't answer.";
        }
      },
    }, h("h2", null, "Change the password"), h("input", { name: "user", autocomplete: "username", value: "melon", hidden: true }), curL, aL, bL, err,
    h("div.foot", null, h("button.quiet", { type: "button", onclick: close }, "Cancel"), h("button.primary", null, "Change password")));
  });
}

/* ----------------------------------------------------------------------- pages */
const PAGES = {
  sound: { title: "Sound", draw() { drawChain(); drawBlock(); drawScenes(); drawSide(); } },
  presets: { title: "Presets", draw: drawPresets },
  midi: { title: "MIDI", draw: drawMidi, watch: "midi_watch", enter: () => op("midi_status") },
  recordings: { title: "Recordings", draw: drawRecordings, enter: () => op("rec_list") },
  setup: { title: "Setup", draw: drawSetup, watch: "level_watch", enter: () => { op("get", { what: "audio" }); op("get", { what: "web" }); } },
};
let page = "sound", watching = null;

/** The pedal reports MIDI / levels for two minutes at a time, and only while such a page is in front. */
function watch() {
  let want = online && !document.hidden ? PAGES[page].watch || null : null;
  if (want === "level_watch" && !S.level?.available) want = null;
  if (watching && watching !== want) op(watching, { on: false });
  if (want) op(want, { on: true });
  watching = want;
}
function enterPage() {
  PAGES[page].enter?.();
  watch();
}
function route() {
  const p = location.hash.slice(1);
  page = PAGES[p] ? p : "sound";
  for (const k of Object.keys(PAGES)) $("page-" + k).hidden = k !== page;
  $("tabs").replaceChildren(...Object.entries(PAGES).map(([k, v]) => h("a", { href: "#" + k, "aria-current": k === page ? "page" : null }, v.title)));
  scrollTo(0, 0);
  enterPage();
  draw();
}
setInterval(watch, 60000);
let hiddenAt = 0;
document.addEventListener("visibilitychange", () => {
  if (document.hidden) hiddenAt = Date.now();
  // a phone freezes a page in the background and its connection dies unnoticed: start it again
  else if (!$("app").hidden && Date.now() - hiddenAt > 10000) return connect();
  watch();
});
window.addEventListener("hashchange", route);
route();
connect();
