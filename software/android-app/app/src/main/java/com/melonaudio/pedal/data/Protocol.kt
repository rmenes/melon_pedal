package com.melonaudio.pedal.data

import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale
import kotlin.math.abs
import kotlin.math.ln
import kotlin.math.pow
import kotlin.math.roundToInt

/*
 * melon-pedald remote API (see software/melon-pedald/melon_pedald/remote.py).
 * One JSON object per line. App -> pedal: {"op": ...}. Pedal -> app: {"ev": ...}.
 */

enum class Kind { FLOAT, INT, TOGGLE, ENUM }

data class Choice(val value: Float, val label: String)

data class ControlDef(
    val label: String,
    val min: Float,
    val max: Float,
    val default: Float,
    val unit: String,
    val kind: Kind,
    val log: Boolean,
    val options: List<Choice>,
    /** "NAM" / "IR": Melon NAM / Melon Cab file control. The value is a position in the
     *  pedal's library; the app shows and picks the file by name instead (lib_list / set_file). */
    val lib: String? = null,
) {
    /** 0..1 slider position for a value (log scale for frequencies etc.). */
    fun toNorm(v: Float): Float {
        if (max == min) return 0f
        val n = if (log && min > 0f && v > 0f) (ln(v / min) / ln(max / min)) else (v - min) / (max - min)
        return n.coerceIn(0f, 1f)
    }

    fun fromNorm(n: Float): Float {
        val c = n.coerceIn(0f, 1f)
        val v = if (log && min > 0f) min * (max / min).pow(c) else min + c * (max - min)
        return if (kind == Kind.INT) v.roundToInt().toFloat() else v
    }

    fun nearestOption(v: Float): Int =
        options.indices.minByOrNull { abs(options[it].value - v) } ?: 0

    fun isOn(v: Float) = v >= (min + max) / 2f

    /** Same text as the pedal's LCD (catalog.Control.format). */
    fun format(v: Float): String {
        if (kind == Kind.ENUM && options.isNotEmpty()) return options[nearestOption(v)].label
        if (kind == Kind.TOGGLE) return if (isOn(v)) "On" else "Off"
        var value = v
        var u = unit
        if (u == "Hz" && abs(value) >= 1000f) {
            value /= 1000f; u = "kHz"
        }
        var txt = when {
            kind == Kind.INT || abs(value) >= 100f -> String.format(Locale.US, "%.0f", value)
            abs(value) >= 10f -> String.format(Locale.US, "%.1f", value)
            else -> String.format(Locale.US, "%.2f", value)
        }
        if (txt == "-0" || txt == "-0.0" || txt == "-0.00") txt = txt.substring(1)
        return "$txt $u".trim()
    }
}

data class PluginInfo(
    val index: Int,
    val name: String,
    val uri: String,
    val count: Int,
    val cat: String = "",            // category: gate, pitch, dynamics, fuzz, drive, amp, cab, mod, delay, reverb, eq, other
    val tag: String = "",            // short label as on the LCD chain strip ("DRIVE", "MOD", …)
    val type: String = "",           // the category in words ("Drive", "Modulation"); "" = older pedal
    val fam: String = "",            // family: melon, guitarix, gxplugins, toob, tap, ... ("" = older pedal)
    val famLabel: String = "",       // "Melon", "Guitarix", "TAP", "Poly", …
    val cost: Float? = null,         // DSP % one new block adds (before the 1.1 chain factor); NAM: at Full
    val costLight: Float? = null,    // Melon NAM at Model Size Light
)

/** One block of the multi-FX chain (state.chain), in signal order. */
data class ChainBlock(
    val b: Int,                      // position in the chain (0-based)
    val plugin: Int,                 // index into plugins (-1 = unknown)
    val name: String,
    val uri: String,
    val cat: String,
    val tag: String,
    val on: Boolean,
    val cost: Float,                 // DSP %
)

/** Timing stats of the pedal's DSP meter since the start or the last reset (pedal 0.6, chain.DspMeter):
 *  worst = highest JACK load (%), high = close calls (readings >= 90 %), late = late callbacks (xruns),
 *  xrunMs = the longest of those delays, periodMs = the JACK period. */
data class Timing(val worst: Float, val high: Int, val late: Int, val xrunMs: Float, val periodMs: Float?, val buffer: Int?, val since: Int)

/** DSP numbers in % of the JACK period (docs/dsp-budget.md). load/peak/xruns only with the live meter. */
/** temp: CPU temperature in °C (pedals before 0.6 send none). clips: input / output clips since the start;
 *  mix: melon-mix runs (seamless preset changes, scene level, clip indicator). */
data class Dsp(
    val predicted: Float, val limit: Float, val load: Float?, val peak: Float?, val xruns: Int?, val temp: Float? = null,
    val timing: Timing? = null, val clipsIn: Int = 0, val clipsOut: Int = 0, val mix: Boolean = false,
) {
    /** What fits: the pedal adds 1.1 x a block's cost to the chain's prediction. */
    fun fits(cost: Float): Boolean = maxOf(predicted, peak ?: 0f) + 1.1f * cost <= limit
    val shown: Float get() = load ?: predicted
}

/** One folder of a NAM / IR library, as sent by the pedal (ev "lib_list"). */
data class LibListing(
    val gen: Int,
    val index: Int,                       // control index
    val folder: String,                   // "" = top level
    val dirs: List<Pair<String, Int>>,    // sub-folder name, files inside (all levels)
    val files: List<String>,              // file names in this folder
    val current: String?,                 // chosen file (path inside the library)
    val total: Int,
)

object LibPath {
    /** "Marshall/JCM800/Crunch.nam" -> "Crunch" */
    fun title(path: String?): String {
        if (path.isNullOrEmpty()) return "None"
        val name = path.substringAfterLast('/')
        return if ('.' in name) name.substringBeforeLast('.') else name
    }

    /** "Marshall/JCM800/Crunch.nam" -> "Marshall/JCM800" */
    fun folder(path: String?): String = if (path != null && '/' in path) path.substringBeforeLast('/') else ""

    fun join(folder: String, name: String) = if (folder.isEmpty()) name else "$folder/$name"
}

data class PresetInfo(val name: String, val pluginName: String)

/** One preset of a plugin (ev "pp"): factory presets are read-only, user presets are .melonpreset files. */
data class PluginPreset(val name: String, val factory: Boolean)

/**
 * Presets of the selected block's plugin, like the preset row of Melon Plugins on the computer (ev "pp").
 * [cur] = the block's preset in [list] (-1 = none); [edited] = changed since it was loaded or saved.
 */
data class PluginPresets(
    val gen: Int,
    val plugin: String,
    val list: List<PluginPreset>,
    val cur: Int,
    val name: String,
    val edited: Boolean,
) {
    val userNames: Set<String> get() = list.filter { !it.factory }.map { it.name.lowercase() }.toSet()
}

data class LoadedPlugin(
    val gen: Int,
    val index: Int,
    val name: String,
    val uri: String,
    val controls: List<ControlDef>,
) {
    /** Ten or more dB controls with the same range around 0 (e.g. Melon GraphicEQ): draw a band graph. */
    val bands: List<Int> by lazy {
        val db = controls.indices.filter { controls[it].unit == "dB" && controls[it].kind == Kind.FLOAT }
        if (db.size < 10) return@lazy emptyList()
        val range = db.groupingBy { controls[it].min to controls[it].max }.eachCount().maxByOrNull { it.value }
        if (range == null || range.value < 10 || range.key.first >= 0f || range.key.second <= 0f) emptyList()
        else db.filter { controls[it].min to controls[it].max == range.key }
    }
}

/** Wi-Fi of the pedal (NetworkManager on the Pi), see melon_pedald/wifi.py. */
data class WifiStatus(
    val device: String?,          // "wlan0", or null when the Pi has no Wi-Fi adapter
    val connected: Boolean,
    val ssid: String?,
    val signal: Int?,             // 0-100
    val ip: String?,
    val hostname: String?,
    val user: String? = null,     // account on the pedal, for "ssh user@ip"
)

data class WifiNetwork(val ssid: String, val signal: Int, val secure: Boolean, val known: Boolean, val active: Boolean)

data class WifiResult(val ok: Boolean, val msg: String)

data class WifiState(
    val status: WifiStatus? = null,
    val saved: List<String> = emptyList(),
    val networks: List<WifiNetwork>? = null,   // null until the first scan
    val busy: String? = null,                  // "Scanning…", "Connecting to X…"
    val result: WifiResult? = null,
)

/** One input or output choice of the audio interface (ev "audio"): "In 1", "In 1+2", "Out 3+4"… */
data class IoOption(val id: String, val label: String, val stereo: Boolean)

/** Inputs / outputs of the interface the pedal runs on (melon_pedald/audio_io.py). */
data class AudioIo(
    val card: String,                 // "Sono", "AMS22", "sndrpihifiberry"…
    val info: String,                 // "USB-Audio - Audient Sono (12 in / 4 out)"
    val inputs: List<IoOption>,
    val outputs: List<IoOption>,
    val input: String,                // id of the input in use
    val output: String,               // id of the output in use
)

/**
 * Split output (ev "split"): Left = the chain, Right = the chain + Melon Cab. A setting of the pedal's
 * outputs, not of a preset. [on] = the setting; [active] = the cab is running now (it needs Melon Cab
 * installed and a stereo output pair; [why] says what is missing).
 */
data class SplitState(
    val on: Boolean,
    val active: Boolean,
    val available: Boolean,
    val why: String,
    val name: String,
    val controls: List<ControlDef>,
    val values: List<Float>,
    val files: List<String?>,
    val cost: Float?,
)

/** A colour theme of the pedal's screen (one per melon of the Melon branding). */
data class ThemeInfo(val key: String, val name: String)

/** Which physical encoder turns / presses one of the pedal's knobs 1-4 (hardware.py on the pedal). */
data class KnobMap(val turn: Int, val press: Int, val reverse: Boolean)

/** The pedal's own hardware settings (ev "hw"): LCD turned 180° and the knob <- encoder mapping. */
data class HardwareState(
    val flip: Boolean,
    val knobs: List<KnobMap>,
    val encoders: Int,
    val gpio: Boolean,              // the pedal's own knobs / footswitch are running
    val pc: String? = null,         // MIDI Program Change: chain / plugin / scene / off (pedal 0.6)
    val trails: Boolean? = null,    // delay / reverb tails ring out when switched off (pedal 0.6)
    val theme: String? = null,      // screen colours + boot animation (null = pedal software without themes)
    val themes: List<ThemeInfo> = emptyList(),
    val saver: Int? = null,         // minutes to the LCD screen saver, 0 = never (null = pedal without it)
    val screenOff: Int? = null,     // minutes to the LCD panel off, 0 = never
    val shift: Boolean? = null,     // move the LCD picture by a pixel every few minutes
    val fs1: String? = null,        // footswitch 1: "bypass" | "player" (null = pedal without the player)
    val fs2: String? = null,        // footswitch 2: "scenes" | "player"
)

/** One physical encoder event (ev "hw_input", only while the Setup screen watches). [seq] counts the events. */
data class HwInput(val enc: Int, val kind: String, val dir: Int, val seq: Long)

/** Recorder (ev "rec"): takes of the outputs as heard, WAV files on the pedal. [elapsed] = seconds when
 *  [receivedAt] (System.currentTimeMillis()); the app counts on from there. */
data class RecState(
    val available: Boolean,
    val on: Boolean,
    val file: String?,
    val elapsed: Float,
    val receivedAt: Long,
    val folder: String,
    val lastFile: String?,
    val lastSeconds: Float,
)

/** One recorder take on the pedal (ev "rec_list"). [seconds] null = header unreadable. */
data class RecFile(val name: String, val bytes: Long, val seconds: Float?, val mtime: Long)

/** Player / looper (ev "player"): one take played once or in a loop into the outputs, from a footswitch,
 *  MIDI or the app. [pos] = seconds into the take when [receivedAt]; [seconds] null = not loaded (yet). */
data class PlayerState(
    val available: Boolean = false,
    val file: String? = null,
    val mode: String = "loop",          // the next play: "once" | "loop"
    val level: Float = 0f,              // dB
    val playing: Boolean = false,
    val playMode: String? = null,       // mode of the play that runs now
    val pos: Float = 0f,
    val seconds: Float? = null,
    val cut: Boolean = false,
    val error: String = "",
    val receivedAt: Long = 0L,
)

/** The pedal's takes, newest first, and its Wi-Fi download base URLs ("http://ip:5602/rec/<token>/"). */
data class RecList(val files: List<RecFile>, val urls: List<String>)

/** One scene of the live sound (ev "scenes"): A-D. */
data class SceneInfo(val name: String, val trim: Float)

/** Scenes of the live sound: 4 slots (null = empty), the one in use, the change ramp (s), melon-mix running. */
data class ScenesState(val list: List<SceneInfo?>, val cur: Int?, val ramp: Float, val mix: Boolean) {
    companion object { const val LETTERS = "ABCD" }
}

/** JACK buffer of the interface (ev "buffer"). [pending] = asked for, the pedal is restarting its audio. */
data class BufferState(
    val period: Int?, val nperiods: Int?, val rate: Int?, val latencyMs: Float?, val card: String,
    val periods: List<Int>, val nperiodsOptions: List<Int>, val pending: Pair<Int, Int>? = null,
)

/** A file a preset needs that is not on the pedal (state "missing"), with its TONE3000 ids when it came from there. */
data class MissingFile(val kind: String, val path: String, val toneId: Long?, val modelId: Long?)

/** A TONE3000 download the pedal is doing (ev "t3k"). state: downloading / done / error. */
data class T3kDownload(val modelId: String, val state: String, val path: String, val kind: String, val msg: String?)
/** Preset level and level meter state (ev "level", melon_pedald/level_meter.py). */
/**
 * The pedal's web interface (ev "web"): the editor in a browser on the same network. [isDefault] = the password is
 * still the first one (melon). [result] answers a password change.
 */
data class WebState(
    val on: Boolean = false,
    val user: String = "melon",
    val isDefault: Boolean = false,
    val url: String = "",                 // http://melon-pedal.local:8080
    val urls: List<String> = emptyList(), // the same by IP address, for phones that don't find .local names
    val result: WifiResult? = null,
)

data class LevelState(
    val level: Float = 0f,                 // the preset's level (dB); save the preset to keep it
    val available: Boolean = false,        // melon-mix runs: meter / check / level work
    val why: String = "",
    val lcd: Boolean = false,              // IN / OUT meter in the LCD header
    val checking: Boolean = false,
    val namCalibrated: Boolean = false,    // INPUT_DBU set: moving the interface gain changes NAM calibration
)

/** Live levels (ev "levels", about 5 a second while the Levels screen is open), dBFS. */
data class LiveLevels(
    val inPeak: Float, val outPeak: Float, val inRms: Float?, val outRms: Float?, val checking: Float?,
)

/** Result of a level check (ev "level_check"). */
data class LevelCheck(
    val inPeak: Float, val outPeak: Float, val verdict: String, val msg: String, val adjustDb: Float,
    val outMsg: String, val playing: Float, val level: Float, val diffDb: Float?, val matchDb: Float?,
    val matchMsg: String,
)

/** One MIDI input the pedal reads now (USB or Bluetooth), from ev "midi". */
data class MidiPort(val addr: String, val name: String, val bt: Boolean)

/** A Bluetooth MIDI controller the pedal remembers; [port] = its MIDI input when connected. */
data class MidiDevice(val mac: String, val name: String, val connected: Boolean, val port: String?)

/** A Bluetooth device found by a scan; [midi] = it offers the Bluetooth MIDI service. */
data class MidiFound(val mac: String, val name: String, val midi: Boolean, val rssi: Int?)

/**
 * One line of the pedal's MIDI map (melon_pedald/midi_map.py): a Program Change or Control Change
 * from a controller -> an action. [ch] 0 = any channel; [num] -1 = any program (PC only);
 * [whenCc] "press" | "release" | "any" (CC only); [slot] for "preset", "scene", "knob" or a block's position;
 * [src] "" = any controller. [plugin] (URI), [param] (control key), [lo] and [hi] (0-100 %) for the actions that
 * use them ([MidiState.actionArgs]). [text] and [unused] come from the pedal: what the rule does, and whether an
 * earlier rule takes the same message.
 */
data class MidiRule(
    val type: String = "cc",
    val ch: Int = 0,
    val num: Int = 0,
    val whenCc: String = "press",
    val action: String = "preset_next",
    val slot: Int = 0,
    val src: String = "",
    val plugin: String = "",
    val param: String = "",
    val lo: Int = 0,
    val hi: Int = 100,
    val text: String = "",
    val unused: Boolean = false,
    val otherCh: Boolean = false,             // unused because the pedal listens to another channel
)

/** What MIDI does without a rule (shown, not edited), e.g. [trigger] "CC 57", [text] "Turn knob 1", [src] "NexFoot". */
data class MidiBuiltin(val trigger: String, val text: String, val src: String)

/** A field of a MIDI rule an action needs: [key] = the field, [kind] = preset, scene, knob, block, plugin, param, percent. */
data class MidiArg(val key: String, val kind: String, val label: String)

/** The last MIDI message the pedal received (ev "midi_in", only while the MIDI screen is open). */
data class MidiIn(val src: String, val type: String, val ch: Int, val num: Int, val value: Int, val seq: Long,
                  val own: Boolean = true)     // false: on a channel the pedal ignores

/** MIDI controllers and what they do (ev "midi"; Bluetooth fields like the Wi-Fi ones: only when changed). */
data class MidiState(
    val ports: List<MidiPort> = emptyList(),
    val rules: List<MidiRule> = emptyList(),
    val actions: List<Pair<String, String>> = emptyList(),   // id -> label
    val builtin: List<MidiBuiltin> = emptyList(),
    val rev: Int? = null,                     // revision of the map (null = older pedal: whole-map writes, no learn)
    val actionArgs: Map<String, List<MidiArg>> = emptyMap(),
    val ccOnly: Set<String> = emptySet(),     // actions that follow a CC's value
    val params: Map<String, List<Pair<String, String>>> = emptyMap(),   // plugin URI -> control key, label
    val slots: Int = 24,
    val ch: Int = 0,                          // the pedal's own channel (0 = any)
    val out: String = "",                     // the MIDI output the other channels go to ("" = off)
    val outs: List<Pair<String, String>> = emptyList(),      // outputs: id -> name (empty = older pedal)
    val outOk: Boolean = false,
    val outWhy: String = "",
    val saved: List<MidiDevice> = emptyList(),
    val found: List<MidiFound>? = null,       // null until a scan
    val btAvailable: Boolean = true,
    val btWhy: String = "",
    val busy: String? = null,
    val result: WifiResult? = null,
)

data class PedalState(
    val pedalName: String = "Melon Pedal",
    val plugins: List<PluginInfo> = emptyList(),
    val presets: List<PresetInfo?> = List(24) { null },
    val bankSize: Int = 6,
    val plugin: LoadedPlugin? = null,
    val values: List<Float> = emptyList(),
    val slot: Int? = null,
    val edited: Boolean = false,
    val bypass: Boolean = false,
    val page: Int = 0,
    val pages: Int = 1,
    val layout: List<List<Int>>? = null,      // knob pages as control indices (-1 = empty knob); null = old pedal
    val bandIdx: List<Int>? = null,           // GraphicEQ bands in use (pedal decides); null = guess from controls
    val mode: String = "play",
    val files: List<String?> = emptyList(),   // chosen file per control (library controls only)
    val listing: LibListing? = null,          // last folder listing asked for
    val chainSupported: Boolean = false,      // pedal speaks the multi-FX chain API (hello "features")
    val chain: List<ChainBlock> = emptyList(),
    val cur: Int = 0,                         // selected block: the one on the knobs and on the Sound tab
    val dsp: Dsp? = null,
    val synced: Boolean = false,          // got the first full state after connecting
    val error: String? = null,
    val wifi: WifiState = WifiState(),
    val audioSupported: Boolean = false,      // pedal can choose inputs / outputs (hello "features")
    val audio: AudioIo? = null,
    val helloSeen: Boolean = false,           // the pedal answered our hello (features known)
    val splitSupported: Boolean = false,      // pedal has the split output (hello "features" or ev "split")
    val split: SplitState? = null,
    val splitListing: LibListing? = null,     // IR folder for the split cab (gen unused)
    val pluginPresetsSupported: Boolean = false,   // pedal has per-plugin presets (hello "features")
    val pp: PluginPresets? = null,            // presets of the selected block's plugin
    val hwSupported: Boolean = false,         // pedal has hardware settings (hello "features" or ev "hw")
    val hardware: HardwareState? = null,
    val hwInput: HwInput? = null,             // last encoder the user turned / pressed (Setup screen)
    val recSupported: Boolean = false,        // pedal has the recorder (hello "features" or ev "rec")
    val rec: RecState? = null,
    val recDownloadSupported: Boolean = false, // pedal serves its takes over Wi-Fi (hello "features")
    val recList: RecList? = null,
    val recDeleteSupported: Boolean = false,  // pedal can delete takes (hello "features")
    val playerSupported: Boolean = false,     // pedal has the player / looper (hello "features" or ev "player")
    val player: PlayerState? = null,
    val scenesSupported: Boolean = false,     // pedal 0.6: scenes, timing stats, clip, MIDI PC, buffer, TONE3000
    val scenes: ScenesState? = null,
    val scene: Int? = null,                   // scene in use (state)
    val clipAt: Long = 0L,                    // System.currentTimeMillis() of the last clip event
    val clipWhere: String = "",
    val bufferSupported: Boolean = false,
    val buffer: BufferState? = null,
    val t3kSupported: Boolean = false,
    val t3k: Map<String, T3kDownload> = emptyMap(),   // model id -> download
    val missing: List<MissingFile> = emptyList(),
    val midiSupported: Boolean = false,       // pedal has the MIDI map / Bluetooth MIDI (hello "features" or ev "midi")
    val midi: MidiState = MidiState(),
    val midiIn: MidiIn? = null,
    val levelsSupported: Boolean = false,     // pedal has the level meter (hello "features": "levels")
    val levelState: LevelState = LevelState(),
    val live: LiveLevels? = null,
    val levelCheck: LevelCheck? = null,
    val webSupported: Boolean = false,        // pedal has the web interface (hello "features": "web")
    val web: WebState? = null,
) {
    fun slotLabel(slot: Int) = "${slot / bankSize + 1}-${"%02d".format(slot % bankSize + 1)}"

    val selectedBlock: ChainBlock? get() = chain.getOrNull(cur)
}

object Protocol {
    const val NAME_LEN = 16
    const val CHARSET = " ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.'&!#+"

    private fun op(name: String) = JSONObject().put("op", name)

    fun hello() = op("hello").put("app", "android").put("proto", 1).toString()
    fun set(gen: Int, index: Int, value: Float) =
        op("set").put("gen", gen).put("i", index).put("v", value.toDouble()).toString()
    fun bypass(on: Boolean) = op("bypass").put("on", on).toString()
    fun page(n: Int) = op("page").put("n", n).toString()
    fun loadPlugin(i: Int) = op("load_plugin").put("i", i).toString()
    fun loadPreset(slot: Int) = op("load_preset").put("slot", slot).toString()
    fun savePreset(slot: Int, name: String) = op("save_preset").put("slot", slot).put("name", name).toString()
    fun libList(gen: Int, index: Int, folder: String) =
        op("lib_list").put("gen", gen).put("i", index).put("folder", folder).toString()
    fun setFile(gen: Int, index: Int, path: String?) =
        op("set_file").put("gen", gen).put("i", index).put("path", path ?: JSONObject.NULL).toString()

    // multi-FX chain (blocks are 0-based positions)
    fun addBlock(plugin: Int) = op("add_block").put("i", plugin).toString()
    fun removeBlock(b: Int) = op("remove_block").put("b", b).toString()
    fun moveBlock(b: Int, to: Int) = op("move_block").put("b", b).put("to", to).toString()
    fun blockOn(b: Int, on: Boolean) = op("block_on").put("b", b).put("on", on).toString()
    fun selectBlock(b: Int) = op("select_block").put("b", b).toString()

    // presets of the selected block's plugin (gen = the plugin they are meant for)
    fun ppLoad(gen: Int, i: Int) = op("pp_load").put("gen", gen).put("i", i).toString()
    fun ppSave(gen: Int, name: String) = op("pp_save").put("gen", gen).put("name", name).toString()
    fun ppDelete(gen: Int, i: Int) = op("pp_delete").put("gen", gen).put("i", i).toString()

    fun getAudio() = op("get").put("what", "audio").toString()
    fun getAll() = op("get").put("what", "all").toString()

    // split output: Left = chain, Right = chain + Melon Cab
    fun getSplit() = op("get").put("what", "split").toString()
    fun splitOn(on: Boolean) = op("split_set").put("on", on).toString()
    fun splitValue(index: Int, value: Float) = op("split_set").put("i", index).put("v", value.toDouble()).toString()
    fun splitFile(index: Int, path: String?) =
        op("split_set").put("i", index).put("path", path ?: JSONObject.NULL).toString()
    fun splitLib(index: Int, folder: String) = op("split_lib").put("i", index).put("folder", folder).toString()
    /** Use input [input] and/or output [output] (ids from AudioIo); null = leave as it is. */
    fun audioSet(input: String?, output: String?) = op("audio_set").apply {
        input?.let { put("in", it) }
        output?.let { put("out", it) }
    }.toString()

    fun rec(on: Boolean) = op("rec").put("on", on).toString()
    fun getRec() = op("get").put("what", "rec").toString()
    fun recList() = op("rec_list").toString()
    fun recDelete(name: String) = op("rec_delete").put("name", name).toString()
    /** Play / stop the player's take ([on] null = toggle; [mode] null = the pedal's setting). */
    fun player(on: Boolean?, mode: String? = null) = op("player").apply {
        on?.let { put("on", it) }
        mode?.let { put("mode", it) }
    }.toString()
    fun playerFile(name: String?) = op("player_set").put("file", name ?: JSONObject.NULL).toString()
    fun playerMode(mode: String) = op("player_set").put("mode", mode).toString()
    fun playerLevel(db: Float) = op("player_set").put("level", db.toDouble()).toString()
    fun hwFootswitch(n: Int, mode: String) = op("hw_set").put("fs$n", mode).toString()
    fun getHw() = op("get").put("what", "hw").toString()
    fun hwFlip(on: Boolean) = op("hw_set").put("flip", on).toString()
    fun hwKnob(knob: Int, turn: Int? = null, press: Int? = null, reverse: Boolean? = null) =
        op("hw_set").put("knob", knob).apply {
            turn?.let { put("turn", it) }
            press?.let { put("press", it) }
            reverse?.let { put("reverse", it) }
        }.toString()
    fun hwReset() = op("hw_set").put("reset", true).toString()
    fun hwWatch(on: Boolean, learn: Boolean) = op("hw_watch").put("on", on).put("learn", learn).toString()

    fun hwPc(mode: String) = op("hw_set").put("pc", mode).toString()
    fun hwMidiChannel(ch: Int) = op("hw_set").put("midi_ch", ch).toString()
    fun hwMidiOut(id: String) = op("hw_set").put("midi_out", id).toString()
    fun hwTrails(on: Boolean) = op("hw_set").put("trails", on).toString()
    /** LCD screen protection: minutes to the saver (0/2/5/10/30) and panel off (0/15/30/60), pixel shift. */
    fun hwScreen(saver: Int? = null, screenOff: Int? = null, shift: Boolean? = null) = op("hw_set").apply {
        saver?.let { put("saver", it) }
        screenOff?.let { put("screen_off", it) }
        shift?.let { put("shift", it) }
    }.toString()
    fun hwTheme(key: String) = op("hw_set").put("theme", key).toString()
    fun hwBootAnim() = op("hw_set").put("boot_anim", true).toString()
    /** Start a game on the pedal's screen: breakout, tempest, kaboom, snake. */
    fun hwGame(name: String) = op("hw_set").put("game", name).toString()

    // scenes of the live sound (A-D = 0-3)
    fun sceneRecall(n: Int) = op("scene_recall").put("n", n).toString()
    fun sceneSave(n: Int, name: String, store: Boolean) =
        op("scene_save").put("n", n).put("name", name).put("store", store).toString()
    fun sceneClear(n: Int, store: Boolean) = op("scene_clear").put("n", n).put("store", store).toString()
    fun sceneRamp(seconds: Float) = op("scene_ramp").put("s", seconds.toDouble()).toString()
    fun sceneTrim(db: Float) = op("scene_trim").put("db", db.toDouble()).toString()
    fun getScenes() = op("get").put("what", "scenes").toString()

    fun dspReset() = op("dsp_reset").toString()
    fun getBuffer() = op("get").put("what", "buffer").toString()
    fun audioBuffer(period: Int, nperiods: Int) = op("audio_buffer").put("period", period).put("nperiods", nperiods).toString()

    /** Ask the pedal to download a TONE3000 model into its library (it uses [token] for this download only). */
    fun t3kDownload(url: String, token: String, format: String, tone: String, name: String, toneId: Long, modelId: Long) =
        op("t3k_download").put("url", url).put("token", token).put("format", format).put("tone", tone)
            .put("name", name).put("tone_id", toneId).put("model_id", modelId).toString()
    fun levelWatch(on: Boolean) = op("level_watch").put("on", on).toString()
    fun levelCheck(seconds: Int = 10) = op("level_check").put("seconds", seconds).toString()
    fun levelCancel() = op("level_cancel").toString()
    fun levelSet(db: Float) = op("level_set").put("db", db.toDouble()).toString()
    fun levelLcd(on: Boolean) = op("level_lcd").put("on", on).toString()
    private fun optF(o: JSONObject, k: String): Float? = if (!o.has(k) || o.isNull(k)) null else o.optDouble(k).toFloat()

    fun midiStatus() = op("midi_status").toString()
    fun midiScan() = op("midi_scan").toString()
    fun midiAdd(mac: String, name: String) = op("midi_add").put("mac", mac).put("name", name).toString()
    fun midiForget(mac: String) = op("midi_forget").put("mac", mac).toString()
    fun midiWatch(on: Boolean, learn: Boolean = false) =
        op("midi_watch").put("on", on).apply { if (learn) put("learn", true) }.toString()
    fun midiParams(plugin: String) = op("midi_params").put("plugin", plugin).toString()
    fun midiRuleSet(i: Int?, rule: MidiRule, rev: Int) =
        op("midi_rule_set").put("i", i ?: JSONObject.NULL).put("rule", ruleJson(rule)).put("rev", rev).toString()
    fun midiRuleDelete(i: Int, rev: Int) = op("midi_rule_delete").put("i", i).put("rev", rev).toString()
    fun midiMapReset() = op("midi_map_reset").toString()
    fun midiMapSet(rules: List<MidiRule>) = op("midi_map_set").put("rules", JSONArray().apply {
        rules.forEach { put(ruleJson(it)) }
    }).toString()
    private fun ruleJson(r: MidiRule) = JSONObject()
        .put("type", r.type).put("ch", r.ch).put("num", r.num).put("when", r.whenCc)
        .put("action", r.action).put("slot", r.slot).put("src", r.src).apply {
            if (r.plugin.isNotEmpty()) put("plugin", r.plugin)
            if (r.param.isNotEmpty()) put("param", r.param).put("lo", r.lo).put("hi", r.hi)
        }

    private fun applyMidi(m: MidiState, o: JSONObject): MidiState {
        var n = m
        o.optJSONArray("ports")?.let { arr ->
            n = n.copy(ports = (0 until arr.length()).map {
                arr.getJSONObject(it).let { p -> MidiPort(p.optString("addr"), p.optString("name"), p.optBoolean("bt")) }
            })
        }
        o.optJSONArray("rules")?.let { arr ->
            n = n.copy(rules = (0 until arr.length()).map {
                arr.getJSONObject(it).let { r ->
                    MidiRule(
                        type = r.optString("type", "cc"), ch = r.optInt("ch"), num = r.optInt("num"),
                        whenCc = r.optString("when", "press"), action = r.optString("action"),
                        slot = r.optInt("slot"), src = r.optString("src", ""),
                        plugin = r.optString("plugin", ""), param = r.optString("param", ""),
                        lo = r.optInt("lo", 0), hi = r.optInt("hi", 100),
                        text = r.optString("text", ""), unused = r.optBoolean("unused"),
                        otherCh = r.optBoolean("other_ch"),
                    )
                }
            })
        }
        o.optJSONArray("actions")?.let { arr ->
            n = n.copy(actions = (0 until arr.length()).map { arr.getJSONArray(it).let { a -> a.optString(0) to a.optString(1) } })
        }
        o.optJSONArray("builtin")?.let { arr ->
            n = n.copy(builtin = (0 until arr.length()).map {
                arr.getJSONObject(it).let { b -> MidiBuiltin(b.optString("trigger"), b.optString("text"), b.optString("src")) }
            })
        }
        if (o.has("rev")) n = n.copy(rev = o.optInt("rev"))
        o.optJSONObject("action_info")?.let { info ->
            val ids = info.keys().asSequence().toList()
            n = n.copy(
                actionArgs = ids.associateWith { id ->
                    val args = info.getJSONObject(id).optJSONArray("args") ?: JSONArray()
                    (0 until args.length()).map { i ->
                        args.getJSONObject(i).let { a -> MidiArg(a.optString("key"), a.optString("kind"), a.optString("label")) }
                    }
                },
                ccOnly = ids.filter { info.getJSONObject(it).optBoolean("cc_only") }.toSet(),
            )
        }
        if (o.has("slots")) n = n.copy(slots = o.optInt("slots", 24))
        o.optJSONArray("outs")?.let { arr ->
            n = n.copy(ch = o.optInt("ch"), out = o.optString("out"), outOk = o.optBoolean("out_ok"), outWhy = o.optString("out_why"),
                       outs = (0 until arr.length()).map { arr.getJSONArray(it).let { a -> a.optString(0) to a.optString(1) } })
        }
        o.optJSONArray("saved")?.let { arr ->
            n = n.copy(saved = (0 until arr.length()).map {
                arr.getJSONObject(it).let { d ->
                    MidiDevice(d.optString("mac"), d.optString("name"), d.optBoolean("connected"), optStr(d, "port"))
                }
            })
        }
        o.optJSONArray("found")?.let { arr ->
            n = n.copy(found = (0 until arr.length()).map {
                arr.getJSONObject(it).let { d ->
                    MidiFound(d.optString("mac"), d.optString("name"), d.optBoolean("midi"),
                              if (d.isNull("rssi")) null else d.optInt("rssi"))
                }
            })
        }
        o.optJSONObject("bt")?.let { b -> n = n.copy(btAvailable = b.optBoolean("available", true), btWhy = b.optString("why", "")) }
        if (o.has("busy")) n = n.copy(busy = optStr(o, "busy"))
        if (o.has("result")) n = n.copy(result = o.optJSONObject("result")?.let { WifiResult(it.optBoolean("ok"), it.optString("msg")) })
        return n
    }

    fun getWeb() = op("get").put("what", "web").toString()
    fun webPassword(password: String) = op("web_password").put("password", password).toString()

    fun wifiStatus() = op("wifi_status").toString()
    fun wifiScan() = op("wifi_scan").toString()
    fun wifiConnect(ssid: String, password: String?, hidden: Boolean) =
        op("wifi_connect").put("ssid", ssid).put("password", password ?: JSONObject.NULL).put("hidden", hidden).toString()
    fun wifiForget(ssid: String) = op("wifi_forget").put("ssid", ssid).toString()

    private fun optStr(o: JSONObject, key: String): String? = if (o.isNull(key)) null else o.optString(key)

    private fun applyWifi(w: WifiState, o: JSONObject): WifiState {
        var n = w
        o.optJSONObject("status")?.let { st ->
            n = n.copy(status = WifiStatus(
                device = optStr(st, "device"),
                connected = st.optBoolean("connected"),
                ssid = optStr(st, "ssid"),
                signal = if (st.isNull("signal")) null else st.optInt("signal"),
                ip = optStr(st, "ip"),
                hostname = optStr(st, "hostname"),
                user = optStr(st, "user"),
            ))
        }
        o.optJSONArray("saved")?.let { arr -> n = n.copy(saved = (0 until arr.length()).map { arr.optString(it) }) }
        o.optJSONArray("networks")?.let { arr ->
            n = n.copy(networks = (0 until arr.length()).map {
                val x = arr.getJSONObject(it)
                WifiNetwork(x.optString("ssid"), x.optInt("signal"), x.optBoolean("secure"), x.optBoolean("known"), x.optBoolean("active"))
            })
        }
        if (o.has("busy")) n = n.copy(busy = optStr(o, "busy"))
        if (o.has("result")) n = n.copy(result = o.optJSONObject("result")?.let { WifiResult(it.optBoolean("ok"), it.optString("msg")) })
        return n
    }

    fun cleanName(s: String) = s.filter { it in CHARSET }.take(NAME_LEN)

    private fun parseControl(o: JSONObject): ControlDef {
        val opts = o.optJSONArray("o")?.let { arr ->
            (0 until arr.length()).map { i ->
                val pair = arr.getJSONArray(i)
                Choice(pair.getDouble(0).toFloat(), pair.getString(1))
            }
        } ?: emptyList()
        return ControlDef(
            label = o.optString("l"),
            min = o.optDouble("min", 0.0).toFloat(),
            max = o.optDouble("max", 1.0).toFloat(),
            default = o.optDouble("d", 0.0).toFloat(),
            unit = o.optString("u", ""),
            kind = when (o.optString("k")) {
                "int" -> Kind.INT
                "toggle" -> Kind.TOGGLE
                "enum" -> Kind.ENUM
                else -> Kind.FLOAT
            },
            log = o.optBoolean("log", false),
            options = opts,
            lib = o.optString("lib", "").ifEmpty { null },
        )
    }

    private fun optFloat(o: JSONObject, key: String): Float? =
        if (!o.has(key) || o.isNull(key)) null else o.optDouble(key).toFloat()

    private fun parseChain(arr: JSONArray?): List<ChainBlock> =
        if (arr == null) emptyList() else (0 until arr.length()).map {
            val b = arr.getJSONObject(it)
            ChainBlock(
                b = b.optInt("b", it),
                plugin = if (b.isNull("i")) -1 else b.optInt("i", -1),
                name = b.optString("name"),
                uri = b.optString("uri"),
                cat = b.optString("cat"),
                tag = b.optString("tag").ifEmpty { b.optString("name").removePrefix("Melon ").take(5).uppercase() },
                on = b.optBoolean("on", true),
                cost = b.optDouble("cost", 0.0).toFloat(),
            )
        }

    private fun parseDsp(o: JSONObject?): Dsp? = o?.let {
        Dsp(
            predicted = it.optDouble("predicted", 0.0).toFloat(),
            limit = it.optDouble("limit", 85.0).toFloat(),
            load = optFloat(it, "load"),
            peak = optFloat(it, "peak"),
            xruns = if (it.has("xruns") && !it.isNull("xruns")) it.optInt("xruns") else null,
            temp = optFloat(it, "temp"),
            timing = it.optJSONObject("timing")?.let { t ->
                Timing(
                    worst = t.optDouble("worst", 0.0).toFloat(), high = t.optInt("high"), late = t.optInt("late"),
                    xrunMs = t.optDouble("xrun_ms", 0.0).toFloat(), periodMs = optFloat(t, "period_ms"),
                    buffer = if (t.has("buffer")) t.optInt("buffer") else null, since = t.optInt("since"),
                )
            },
            clipsIn = it.optJSONObject("clips")?.optInt("in") ?: 0,
            clipsOut = it.optJSONObject("clips")?.optInt("out") ?: 0,
            mix = it.optBoolean("mix", false),
        )
    }

    private fun parseMissing(arr: JSONArray?): List<MissingFile> =
        if (arr == null) emptyList() else (0 until arr.length()).map {
            val m = arr.getJSONObject(it)
            MissingFile(
                kind = m.optString("kind"), path = m.optString("path"),
                toneId = if (m.isNull("tone_id") || !m.has("tone_id")) null else m.optLong("tone_id"),
                modelId = if (m.isNull("model_id") || !m.has("model_id")) null else m.optLong("model_id"),
            )
        }

    private fun strings(arr: JSONArray?): List<String?> =
        if (arr == null) emptyList() else (0 until arr.length()).map { if (arr.isNull(it)) null else arr.optString(it) }

    private fun floats(arr: JSONArray?): List<Float> =
        if (arr == null) emptyList() else (0 until arr.length()).map { arr.optDouble(it, 0.0).toFloat() }

    private fun ints(arr: JSONArray): List<Int> = (0 until arr.length()).map { arr.optInt(it, -1) }

    /**
     * Applies one event line to the state.
     * [keepLocal] says which parameter indexes the user is moving right now: incoming
     * values for them are ignored so the slider doesn't jump back while dragging.
     */
    fun apply(s: PedalState, line: String, keepLocal: (Int) -> Boolean): PedalState {
        val o = try { JSONObject(line) } catch (e: Exception) { return s }
        return when (o.optString("ev")) {
            "hello" -> {
                val f = o.optJSONArray("features")
                val has = { name: String -> f != null && (0 until f.length()).any { f.optString(it) == name } }
                // features only ever switch on: an older pedal simply doesn't list them
                s.copy(pedalName = o.optString("name", s.pedalName), helloSeen = true,
                       chainSupported = s.chainSupported || has("chain"),
                       audioSupported = s.audioSupported || has("audio"),
                       splitSupported = s.splitSupported || has("split"),
                       pluginPresetsSupported = s.pluginPresetsSupported || has("plugin_presets"),
                       hwSupported = s.hwSupported || has("hw"),
                       recSupported = s.recSupported || has("rec"),
                       recDownloadSupported = s.recDownloadSupported || has("rec_download"),
                       recDeleteSupported = s.recDeleteSupported || has("rec_delete"),
                       playerSupported = s.playerSupported || has("player"),
                       scenesSupported = s.scenesSupported || has("scenes"),
                       bufferSupported = s.bufferSupported || has("buffer"),
                       t3kSupported = s.t3kSupported || has("t3k"),
                       midiSupported = s.midiSupported || has("midi"),
                       levelsSupported = s.levelsSupported || has("levels"),
                       webSupported = s.webSupported || has("web"))
            }
            "plugins" -> {
                val arr = o.optJSONArray("list") ?: JSONArray()
                s.copy(plugins = (0 until arr.length()).map {
                    val p = arr.getJSONObject(it)
                    PluginInfo(
                        p.optInt("i", it), p.optString("name"), p.optString("uri"), p.optInt("n"),
                        cat = p.optString("cat"), tag = p.optString("tag"), type = p.optString("type"),
                        fam = p.optString("fam"), famLabel = p.optString("fam_label"),
                        cost = optFloat(p, "cost"), costLight = optFloat(p, "cost_light"),
                    )
                })
            }
            "presets" -> {
                val arr = o.optJSONArray("slots") ?: JSONArray()
                s.copy(
                    bankSize = o.optInt("bank_size", 6),
                    presets = (0 until arr.length()).map {
                        if (arr.isNull(it)) null
                        else arr.getJSONObject(it).let { p -> PresetInfo(p.optString("name"), p.optString("plugin_name")) }
                    },
                )
            }
            "plugin" -> {
                val arr = o.optJSONArray("controls") ?: JSONArray()
                val controls = (0 until arr.length()).map { parseControl(arr.getJSONObject(it)) }
                s.copy(
                    plugin = LoadedPlugin(o.optInt("gen"), o.optInt("i"), o.optString("name"), o.optString("uri"), controls),
                    values = controls.map { it.default },
                    files = controls.map { null },
                    listing = null,
                    layout = null,
                    bandIdx = null,
                    pp = null,
                )
            }
            "state" -> {
                if (s.plugin != null && o.optInt("gen") != s.plugin.gen) return s
                val incoming = floats(o.optJSONArray("values"))
                val merged = incoming.mapIndexed { i, v -> if (keepLocal(i) && i < s.values.size) s.values[i] else v }
                s.copy(
                    values = merged,
                    slot = if (o.isNull("slot")) null else o.optInt("slot"),
                    edited = o.optBoolean("edited"),
                    bypass = o.optBoolean("bypass"),
                    page = o.optInt("page"),
                    pages = o.optInt("pages", 1),
                    layout = o.optJSONArray("layout")?.let { a -> (0 until a.length()).map { ints(a.getJSONArray(it)) } },
                    bandIdx = o.optJSONArray("bands")?.let { ints(it) },
                    mode = o.optString("mode", "play"),
                    files = if (o.has("files")) strings(o.optJSONArray("files")) else s.files,
                    chain = if (o.has("chain")) parseChain(o.optJSONArray("chain")) else s.chain,
                    cur = o.optInt("cur", s.cur),
                    dsp = if (o.has("dsp")) parseDsp(o.optJSONObject("dsp")) else s.dsp,
                    scene = if (o.has("scene")) (if (o.isNull("scene")) null else o.optInt("scene")) else s.scene,
                    levelState = if (o.has("level")) s.levelState.copy(level = o.optDouble("level", 0.0).toFloat())
                                 else s.levelState,
                    missing = if (o.has("missing")) parseMissing(o.optJSONArray("missing")) else s.missing,
                    synced = true,
                    // a pedal that sends a chain speaks the chain API, even if its hello got lost on the way
                    chainSupported = s.chainSupported || o.has("chain"),
                )
            }
            "param" -> {
                val i = o.optInt("i", -1)
                if (s.plugin == null || o.optInt("gen") != s.plugin.gen || i !in s.values.indices || keepLocal(i)) s
                else s.copy(values = s.values.toMutableList().also { it[i] = o.optDouble("v").toFloat() })
            }
            "lib_list" -> {
                if (s.plugin == null || o.optInt("gen") != s.plugin.gen) return s
                val d = o.optJSONArray("dirs") ?: JSONArray()
                s.copy(
                    listing = LibListing(
                        gen = o.optInt("gen"),
                        index = o.optInt("i"),
                        folder = o.optString("folder", ""),
                        dirs = (0 until d.length()).map { d.getJSONArray(it).let { a -> a.getString(0) to a.optInt(1) } },
                        files = strings(o.optJSONArray("files")).filterNotNull(),
                        current = if (o.isNull("current")) null else o.optString("current"),
                        total = o.optInt("total"),
                    ),
                )
            }
            "audio" -> {
                fun opts(arr: JSONArray?) = if (arr == null) emptyList() else (0 until arr.length()).map {
                    val x = arr.getJSONObject(it)
                    IoOption(x.optString("id"), x.optString("label"), x.optBoolean("stereo"))
                }
                s.copy(audioSupported = true, audio = AudioIo(
                    card = o.optString("card"),
                    info = o.optString("info"),
                    inputs = opts(o.optJSONArray("inputs")),
                    outputs = opts(o.optJSONArray("outputs")),
                    input = o.optString("in"),
                    output = o.optString("out"),
                ))
            }
            "split" -> {
                val arr = o.optJSONArray("controls") ?: JSONArray()
                s.copy(
                    splitSupported = true,
                    split = SplitState(
                        on = o.optBoolean("on"),
                        active = o.optBoolean("active"),
                        available = o.optBoolean("available"),
                        why = o.optString("why", ""),
                        name = o.optString("name", "Melon Cab"),
                        controls = (0 until arr.length()).map { parseControl(arr.getJSONObject(it)) },
                        values = floats(o.optJSONArray("values")),
                        files = strings(o.optJSONArray("files")),
                        cost = optFloat(o, "cost"),
                    ),
                )
            }
            "split_lib" -> {
                val d = o.optJSONArray("dirs") ?: JSONArray()
                s.copy(
                    splitListing = LibListing(
                        gen = 0,
                        index = o.optInt("i"),
                        folder = o.optString("folder", ""),
                        dirs = (0 until d.length()).map { d.getJSONArray(it).let { a -> a.getString(0) to a.optInt(1) } },
                        files = strings(o.optJSONArray("files")).filterNotNull(),
                        current = if (o.isNull("current")) null else o.optString("current"),
                        total = o.optInt("total"),
                    ),
                )
            }
            "pp" -> {
                if (s.plugin != null && o.optInt("gen") != s.plugin.gen) return s
                val arr = o.optJSONArray("list") ?: JSONArray()
                s.copy(
                    pluginPresetsSupported = true,
                    pp = PluginPresets(
                        gen = o.optInt("gen"),
                        plugin = o.optString("plugin"),
                        list = (0 until arr.length()).map {
                            arr.getJSONObject(it).let { p -> PluginPreset(p.optString("name"), p.optBoolean("f")) }
                        },
                        cur = o.optInt("cur", -1),
                        name = o.optString("name", ""),
                        edited = o.optBoolean("edited"),
                    ),
                )
            }
            "hw" -> {
                val arr = o.optJSONArray("knobs") ?: JSONArray()
                s.copy(
                    hwSupported = true,
                    hardware = HardwareState(
                        flip = o.optBoolean("flip"),
                        knobs = (0 until arr.length()).map {
                            arr.getJSONObject(it).let { k ->
                                KnobMap(k.optInt("turn", it), k.optInt("press", it), k.optBoolean("reverse"))
                            }
                        },
                        encoders = o.optInt("encoders", 4),
                        gpio = o.optBoolean("gpio"),
                        pc = if (o.has("pc")) o.optString("pc") else null,
                        trails = if (o.has("trails")) o.optBoolean("trails") else null,
                        theme = if (o.has("theme")) o.optString("theme") else null,
                        themes = o.optJSONArray("themes")?.let { t ->
                            (0 until t.length()).map { i ->
                                t.getJSONObject(i).let { ThemeInfo(it.optString("key"), it.optString("name")) }
                            }
                        } ?: emptyList(),
                        saver = if (o.has("saver")) o.optInt("saver") else null,
                        screenOff = if (o.has("screen_off")) o.optInt("screen_off") else null,
                        shift = if (o.has("shift")) o.optBoolean("shift") else null,
                        fs1 = if (o.has("fs1")) o.optString("fs1") else null,
                        fs2 = if (o.has("fs2")) o.optString("fs2") else null,
                    ),
                )
            }
            "player" -> s.copy(
                playerSupported = true,
                player = PlayerState(
                    available = o.optBoolean("available"),
                    file = if (o.isNull("file")) null else o.optString("file", "").ifEmpty { null },
                    mode = o.optString("mode", "loop"),
                    level = o.optDouble("level", 0.0).toFloat(),
                    playing = o.optBoolean("playing"),
                    playMode = if (o.isNull("play_mode")) null else o.optString("play_mode", "").ifEmpty { null },
                    pos = o.optDouble("pos", 0.0).toFloat(),
                    seconds = if (o.isNull("seconds")) null else o.optDouble("seconds").toFloat(),
                    cut = o.optBoolean("cut"),
                    error = o.optString("error", ""),
                    receivedAt = System.currentTimeMillis(),
                ),
            )
            "rec" -> {
                val last = o.optJSONObject("last")
                s.copy(
                    recSupported = true,
                    rec = RecState(
                        available = o.optBoolean("available"),
                        on = o.optBoolean("on"),
                        file = if (o.isNull("file")) null else o.optString("file", "").ifEmpty { null },
                        elapsed = o.optDouble("elapsed", 0.0).toFloat(),
                        receivedAt = System.currentTimeMillis(),
                        folder = o.optString("folder", ""),
                        lastFile = last?.optString("file"),
                        lastSeconds = last?.optDouble("seconds", 0.0)?.toFloat() ?: 0f,
                    ),
                )
            }
            "rec_list" -> {
                val arr = o.optJSONArray("files") ?: JSONArray()
                s.copy(
                    recDownloadSupported = true,
                    recList = RecList(
                        files = (0 until arr.length()).map {
                            arr.getJSONObject(it).let { f ->
                                RecFile(
                                    f.optString("name"), f.optLong("bytes"),
                                    if (f.isNull("seconds")) null else f.optDouble("seconds").toFloat(),
                                    f.optLong("mtime"),
                                )
                            }
                        },
                        urls = strings(o.optJSONArray("urls")).filterNotNull(),
                    ),
                )
            }
            "hw_input" -> s.copy(
                hwInput = HwInput(o.optInt("enc"), o.optString("kind"), o.optInt("dir", 0), (s.hwInput?.seq ?: 0L) + 1),
            )
            "scenes" -> {
                val arr = o.optJSONArray("list") ?: JSONArray()
                s.copy(
                    scenesSupported = true,
                    scenes = ScenesState(
                        list = (0 until 4).map { i ->
                            if (i >= arr.length() || arr.isNull(i)) null
                            else arr.getJSONObject(i).let { x -> SceneInfo(x.optString("name"), x.optDouble("trim", 0.0).toFloat()) }
                        },
                        cur = if (o.isNull("cur")) null else o.optInt("cur"),
                        ramp = o.optDouble("ramp", 0.0).toFloat(),
                        mix = o.optBoolean("mix"),
                    ),
                    scene = if (o.isNull("cur")) null else o.optInt("cur"),
                )
            }
            "clip" -> s.copy(clipAt = System.currentTimeMillis(), clipWhere = o.optString("where"))
            "buffer" -> {
                val opt = o.optJSONObject("options")
                val pend = o.optJSONObject("pending")
                s.copy(
                    bufferSupported = true,
                    buffer = BufferState(
                        period = if (o.isNull("period") || !o.has("period")) null else o.optInt("period"),
                        nperiods = if (o.isNull("nperiods") || !o.has("nperiods")) null else o.optInt("nperiods"),
                        rate = if (o.isNull("rate") || !o.has("rate")) null else o.optInt("rate"),
                        latencyMs = optFloat(o, "latency_ms"),
                        card = o.optString("card"),
                        periods = opt?.optJSONArray("periods")?.let { ints(it) } ?: listOf(64, 128, 256),
                        nperiodsOptions = opt?.optJSONArray("nperiods")?.let { ints(it) } ?: listOf(2, 3),
                        pending = pend?.let { it.optInt("period") to it.optInt("nperiods") },
                    ),
                )
            }
            "t3k" -> {
                val id = o.optString("model_id")
                s.copy(t3kSupported = true, t3k = s.t3k + (id to T3kDownload(
                    id, o.optString("state"), o.optString("path"), o.optString("kind"),
                    if (o.has("msg")) o.optString("msg") else null,
                )))
            }
            "bypass" -> s.copy(bypass = o.optBoolean("on"))
            "web" -> s.copy(
                webSupported = true,
                web = WebState(
                    on = o.optBoolean("on"), user = o.optString("user", "melon"), isDefault = o.optBoolean("default"),
                    url = if (o.has("host")) "http://${o.optString("host")}:${o.optInt("port")}" else "",
                    urls = strings(o.optJSONArray("urls")).filterNotNull(),
                    result = o.optJSONObject("result")?.let { WifiResult(it.optBoolean("ok"), it.optString("msg")) },
                ),
            )
            "wifi" -> s.copy(wifi = applyWifi(s.wifi, o))
            "midi" -> s.copy(midiSupported = true, midi = applyMidi(s.midi, o))
            "level" -> s.copy(
                levelsSupported = true,
                levelState = LevelState(
                    level = o.optDouble("level", 0.0).toFloat(), available = o.optBoolean("available"),
                    why = o.optString("why", ""), lcd = o.optBoolean("lcd"), checking = o.optBoolean("checking"),
                    namCalibrated = o.optBoolean("nam_calibrated"),
                ),
            )
            "levels" -> s.copy(
                live = LiveLevels(
                    inPeak = o.optDouble("in_peak", -120.0).toFloat(), outPeak = o.optDouble("out_peak", -120.0).toFloat(),
                    inRms = optF(o, "in_rms"), outRms = optF(o, "out_rms"), checking = optF(o, "checking"),
                ),
            )
            "level_check" -> s.copy(
                levelState = s.levelState.copy(checking = false),
                levelCheck = LevelCheck(
                    inPeak = o.optDouble("in_peak", -120.0).toFloat(), outPeak = o.optDouble("out_peak", -120.0).toFloat(),
                    verdict = o.optString("verdict"), msg = o.optString("msg"),
                    adjustDb = o.optDouble("adjust_db", 0.0).toFloat(), outMsg = o.optString("out_msg", ""),
                    playing = o.optDouble("playing", 0.0).toFloat(), level = o.optDouble("level", 0.0).toFloat(),
                    diffDb = optF(o, "diff_db"), matchDb = optF(o, "match_db"), matchMsg = o.optString("match_msg", ""),
                ),
            )
            "midi_params" -> {
                val arr = o.optJSONArray("params") ?: JSONArray()
                val list = (0 until arr.length()).map { i ->
                    arr.getJSONObject(i).let { it.optString("key") to it.optString("l") }
                }
                s.copy(midi = s.midi.copy(params = s.midi.params + (o.optString("plugin") to list)))
            }
            "midi_in" -> s.copy(
                midiIn = MidiIn(o.optString("src"), o.optString("type"), o.optInt("ch"), o.optInt("num"),
                                o.optInt("value"), (s.midiIn?.seq ?: 0L) + 1, o.optBoolean("own", true)),
            )
            "error" -> s.copy(error = o.optString("msg"))
            else -> s
        }
    }
}
