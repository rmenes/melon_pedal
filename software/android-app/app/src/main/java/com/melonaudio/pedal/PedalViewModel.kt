package com.melonaudio.pedal

import android.app.Application
import android.app.DownloadManager
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.melonaudio.pedal.ble.PedalBle
import com.melonaudio.pedal.data.MissingFile
import com.melonaudio.pedal.data.MidiRule
import com.melonaudio.pedal.data.PedalState
import com.melonaudio.pedal.data.Protocol
import com.melonaudio.pedal.tone3000.T3kModel
import com.melonaudio.pedal.tone3000.T3kTone
import com.melonaudio.pedal.tone3000.Tone3000
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

class PedalViewModel(app: Application) : AndroidViewModel(app) {

    private val ble = PedalBle(app, viewModelScope)
    private val prefs = app.getSharedPreferences("melon", Context.MODE_PRIVATE)

    val status: StateFlow<PedalBle.Status> = ble.status

    private val _state = MutableStateFlow(PedalState())
    val state: StateFlow<PedalState> = _state.asStateFlow()

    private val _found = MutableStateFlow<List<PedalBle.Found>>(emptyList())
    val found: StateFlow<List<PedalBle.Found>> = _found.asStateFlow()

    private val _scanning = MutableStateFlow(false)
    val scanning: StateFlow<Boolean> = _scanning.asStateFlow()

    private val _scanError = MutableStateFlow<String?>(null)
    val scanError: StateFlow<String?> = _scanError.asStateFlow()

    private var scanJob: Job? = null

    /** Parameter index -> time the user last moved it on the phone. */
    private val localEdits = HashMap<Int, Long>()
    private var handshakeJob: Job? = null
    private val splitPending = java.util.concurrent.ConcurrentHashMap<Int, Float>()
    private var splitFlush: Job? = null
    /** Latest slider values not sent yet (sent ~30 times per second, newest value only). */
    private val pending = LinkedHashMap<Int, Pair<Int, Float>>()   // index -> (plugin gen, value)

    val lastAddress: String? get() = prefs.getString("last_pedal", null)

    /** The pedal's screen theme last seen: the app opens in it before the pedal connects (ui/Theme.kt). */
    val savedTheme: String? get() = prefs.getString("app_theme", null)

    fun keepTheme(key: String) {
        if (prefs.getString("app_theme", null) != key) prefs.edit().putString("app_theme", key).apply()
    }
    val bluetoothOn: Boolean get() = ble.isEnabled

    init {
        viewModelScope.launch {
            ble.lines.collect { line ->
                _state.update { Protocol.apply(it, line, ::isLocal) }
            }
        }
        viewModelScope.launch {
            ble.status.collect { if (it == PedalBle.Status.Ready) startHandshake() }
        }
        viewModelScope.launch {
            while (true) {
                delay(33)
                flush()
            }
        }
    }

    /**
     * Say hello, and say it again until the pedal answers: if the first hello or its answer is lost
     * (Bluetooth busy right after connecting), the app would otherwise sync from the pedal's broadcasts
     * alone and never learn its features (Chain tab, DSP meter, Audio, split output).
     */
    private fun startHandshake() {
        handshakeJob?.cancel()
        handshakeJob = viewModelScope.launch {
            ble.send(Protocol.hello())
            repeat(5) {
                delay(2500)
                if (_state.value.helloSeen) return@launch
                ble.send(Protocol.hello())
            }
        }
    }

    /** "Reading the pedal…" for too long: ask again for everything. */
    fun resync() {
        ble.send(Protocol.hello())
        ble.send(Protocol.getAll())
    }

    private fun isLocal(i: Int): Boolean {
        val t = synchronized(localEdits) { localEdits[i] } ?: return false
        return System.currentTimeMillis() - t < 400
    }

    private fun flush() {
        val batch = synchronized(pending) { LinkedHashMap(pending).also { pending.clear() } }
        for ((i, gv) in batch) ble.send(Protocol.set(gv.first, i, gv.second))
    }

    // ------------------------------------------------------------------ scan
    fun startScan() {
        scanJob?.cancel()
        _found.value = emptyList()
        _scanError.value = null
        scanJob = viewModelScope.launch {
            _scanning.value = true
            try {
                withTimeoutOrNull(15_000) {
                    ble.scan().collect { f ->
                        _found.update { list -> (list.filter { it.address != f.address } + f).sortedByDescending { it.rssi } }
                    }
                }
            } catch (e: Exception) {
                _scanError.value = e.message
            } finally {
                _scanning.value = false
            }
        }
    }

    fun stopScan() {
        scanJob?.cancel()
        _scanning.value = false
    }

    fun connect(address: String) {
        stopScan()
        prefs.edit().putString("last_pedal", address).apply()
        _state.value = PedalState()
        ble.connect(address)
    }

    fun disconnect() {
        handshakeJob?.cancel()
        ble.close()
        _state.value = PedalState()
    }

    // --------------------------------------------------------------- actions
    fun setValue(i: Int, v: Float) {
        val s = _state.value
        val gen = s.plugin?.gen ?: return
        if (i !in s.values.indices) return
        synchronized(localEdits) { localEdits[i] = System.currentTimeMillis() }
        synchronized(pending) { pending[i] = gen to v }
        _state.update { it.copy(values = it.values.toMutableList().also { vals -> if (i in vals.indices) vals[i] = v }) }
    }

    fun resetValue(i: Int) {
        val c = _state.value.plugin?.controls?.getOrNull(i) ?: return
        setValue(i, c.default)
    }

    fun toggleBypass() {
        val on = !_state.value.bypass
        _state.update { it.copy(bypass = on) }
        ble.send(Protocol.bypass(on))
    }

    fun putPageOnKnobs(page: Int) = ble.send(Protocol.page(page))
    fun loadPlugin(i: Int) = ble.send(Protocol.loadPlugin(i))
    fun loadPreset(slot: Int) = ble.send(Protocol.loadPreset(slot))
    fun savePreset(slot: Int, name: String) = ble.send(Protocol.savePreset(slot, Protocol.cleanName(name)))
    fun clearError() = _state.update { it.copy(error = null) }

    // presets of the selected block's plugin (like the preset row of the plugin on the computer)
    private fun ppGen() = _state.value.pp?.gen ?: _state.value.plugin?.gen
    fun loadPluginPreset(i: Int) { ppGen()?.let { ble.send(Protocol.ppLoad(it, i)) } }
    fun stepPluginPreset(delta: Int) {
        val pp = _state.value.pp ?: return
        if (pp.list.isEmpty()) return
        val from = if (pp.cur >= 0) pp.cur else if (delta > 0) -1 else 0
        loadPluginPreset(Math.floorMod(from + delta, pp.list.size))
    }
    fun savePluginPreset(name: String) {
        val clean = name.trim()
        if (clean.isNotEmpty()) ppGen()?.let { ble.send(Protocol.ppSave(it, clean)) }
    }
    fun deletePluginPreset(i: Int) { ppGen()?.let { ble.send(Protocol.ppDelete(it, i)) } }

    // ------------------------------------------------------ multi-FX chain
    /** Add plugin [plugin] as a new block; the pedal puts it at its category's place and selects it. */
    fun addBlock(plugin: Int) = ble.send(Protocol.addBlock(plugin))
    fun removeBlock(b: Int) = ble.send(Protocol.removeBlock(b))
    fun moveBlock(b: Int, to: Int) {
        val n = _state.value.chain.size
        if (b in 0 until n && to in 0 until n && b != to) ble.send(Protocol.moveBlock(b, to))
    }

    fun setBlockOn(b: Int, on: Boolean) {
        _state.update { st ->               // show it at once; the pedal's state confirms it
            st.copy(chain = st.chain.map { if (it.b == b) it.copy(on = on) else it })
        }
        ble.send(Protocol.blockOn(b, on))
    }

    /** Put block [b] on the pedal's knobs (and on the Sound tab). */
    fun selectBlock(b: Int) {
        if (b != _state.value.cur) ble.send(Protocol.selectBlock(b))
    }

    // ------------------------------------------------------ NAM / IR library
    /** Ask the pedal for one folder of the library behind control [i] ("" = top level). */
    fun openFolder(i: Int, folder: String) {
        val gen = _state.value.plugin?.gen ?: return
        _state.update { it.copy(listing = null) }          // show "loading" until the answer arrives
        ble.send(Protocol.libList(gen, i, folder))
    }

    /** Load [path] (inside the library; null = no file) into control [i]. */
    fun chooseFile(i: Int, path: String?) {
        val gen = _state.value.plugin?.gen ?: return
        _state.update { st ->
            st.copy(files = st.files.toMutableList().also { if (i in it.indices) it[i] = path }, listing = null)
        }
        ble.send(Protocol.setFile(gen, i, path))
    }

    fun closeLibrary() = _state.update { it.copy(listing = null) }

    // ------------------------------------------------------- audio interface
    fun audioRefresh() = ble.send(Protocol.getAudio())

    /** Use input [input] and/or output [output] of the interface (ids from AudioIo). Instant on the pedal. */
    fun setAudio(input: String? = null, output: String? = null) {
        _state.update { st ->               // show it at once; the pedal's ev "audio" confirms it
            st.copy(audio = st.audio?.let { a -> a.copy(input = input ?: a.input, output = output ?: a.output) })
        }
        ble.send(Protocol.audioSet(input, output))
    }

    // ---------------------------------------------------------- split output
    fun splitRefresh() = ble.send(Protocol.getSplit())

    fun setSplitOn(on: Boolean) {
        _state.update { st -> st.copy(split = st.split?.copy(on = on)) }   // the pedal's ev "split" confirms it
        ble.send(Protocol.splitOn(on))
    }

    fun setSplitValue(i: Int, v: Float) {
        _state.update { st ->
            st.copy(split = st.split?.let { sp ->
                sp.copy(values = sp.values.toMutableList().also { if (i in it.indices) it[i] = v })
            })
        }
        splitPending[i] = v
        if (splitFlush?.isActive != true) {
            splitFlush = viewModelScope.launch {        // a slider sends ~15 values per second, newest only
                while (splitPending.isNotEmpty()) {
                    val batch = HashMap(splitPending).also { splitPending.clear() }
                    for ((k, value) in batch) ble.send(Protocol.splitValue(k, value))
                    delay(66)
                }
            }
        }
    }

    fun openSplitFolder(i: Int, folder: String) {
        _state.update { it.copy(splitListing = null) }
        ble.send(Protocol.splitLib(i, folder))
    }

    fun chooseSplitFile(i: Int, path: String?) {
        _state.update { st ->
            st.copy(splitListing = null, split = st.split?.let { sp ->
                sp.copy(files = sp.files.toMutableList().also { if (i in it.indices) it[i] = path })
            })
        }
        ble.send(Protocol.splitFile(i, path))
    }

    fun closeSplitLibrary() = _state.update { it.copy(splitListing = null) }

    // --------------------------------------------------------------- recorder
    /** Start / stop a take of the pedal's outputs (WAV on the pedal). The pedal's ev "rec" confirms it. */
    fun setRec(on: Boolean) = ble.send(Protocol.rec(on))

    // ------------------------------------------------------- player / looper
    /** Play / stop the chosen take ([on] null = toggle; [mode] "once" / "loop", null = the setting). */
    fun player(on: Boolean?, mode: String? = null) = ble.send(Protocol.player(on, mode))
    /** Choose the take the footswitch plays (null = none); the pedal loads it at once. */
    fun playerFile(name: String?) {
        _state.update { st -> st.copy(player = st.player?.copy(file = name, seconds = null)) }
        ble.send(Protocol.playerFile(name))
    }
    fun playerMode(mode: String) {
        _state.update { st -> st.copy(player = st.player?.copy(mode = mode)) }
        ble.send(Protocol.playerMode(mode))
    }
    fun playerLevel(db: Float) = ble.send(Protocol.playerLevel(db))
    /** What footswitch [n] (1 / 2) does: 1 = "bypass" | "player", 2 = "scenes" | "player". */
    fun setFootswitch(n: Int, mode: String) {
        _state.update { st ->
            st.copy(hardware = st.hardware?.let { if (n == 1) it.copy(fs1 = mode) else it.copy(fs2 = mode) })
        }
        ble.send(Protocol.hwFootswitch(n, mode))
    }

    // ------------------------------------------ recordings: list + Wi-Fi download
    /** One download of a take: progress 0..1, then done (with a shareable content Uri) or an error. */
    data class TakeDownload(
        val id: Long, val progress: Float = 0f, val done: Boolean = false,
        val error: String? = null, val uri: Uri? = null,
    )

    private val _downloads = MutableStateFlow<Map<String, TakeDownload>>(emptyMap())
    val downloads: StateFlow<Map<String, TakeDownload>> = _downloads.asStateFlow()

    /** Ask the pedal (over Bluetooth) for its takes and the Wi-Fi download address. */
    fun recList() = ble.send(Protocol.recList())

    /** Delete take [name] on the pedal (copies already downloaded to the phone stay). The pedal's
     *  ev "rec_list" confirms it; an error (e.g. it is being recorded) comes back as ev "error". */
    fun deleteTake(name: String) {
        _state.update { st -> st.copy(recList = st.recList?.let { l -> l.copy(files = l.files.filter { it.name != name }) }) }
        _downloads.update { it - name }
        ble.send(Protocol.recDelete(name))
    }

    /**
     * Download take [name] over Wi-Fi (Bluetooth is far too slow for audio) with Android's download
     * manager, into Downloads/MelonPedal. Works only when the phone and the pedal are on the same Wi-Fi.
     */
    fun downloadTake(name: String) {
        val base = _state.value.recList?.urls?.firstOrNull()
        if (base == null) {
            _state.update { it.copy(error = "The pedal is not on a Wi-Fi network: connect it with the Wi-Fi button") }
            return
        }
        val app = getApplication<Application>()
        val dm = app.getSystemService(DownloadManager::class.java) ?: return
        val req = DownloadManager.Request(Uri.parse(base + Uri.encode(name)))
            .setTitle(name)
            .setDescription("Melon Pedal recording")
            .setMimeType("audio/wav")
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
        if (Build.VERSION.SDK_INT >= 29) {
            req.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, "MelonPedal/$name")
        } else {
            req.setDestinationInExternalFilesDir(app, Environment.DIRECTORY_DOWNLOADS, name)
        }
        val id = try {
            dm.enqueue(req)
        } catch (e: Exception) {
            _downloads.update { it + (name to TakeDownload(-1, error = "Couldn't start the download: ${e.message}")) }
            return
        }
        _downloads.update { it + (name to TakeDownload(id)) }
        viewModelScope.launch { watchDownload(dm, name, id) }
    }

    private suspend fun watchDownload(dm: DownloadManager, name: String, id: Long) {
        while (true) {
            delay(300)
            val c = dm.query(DownloadManager.Query().setFilterById(id)) ?: return
            c.use {
                if (!it.moveToFirst()) {
                    _downloads.update { m -> m + (name to TakeDownload(id, error = "Download cancelled")) }
                    return
                }
                val status = it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS))
                val got = it.getLong(it.getColumnIndexOrThrow(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR))
                val total = it.getLong(it.getColumnIndexOrThrow(DownloadManager.COLUMN_TOTAL_SIZE_BYTES))
                when (status) {
                    DownloadManager.STATUS_SUCCESSFUL -> {
                        _downloads.update { m ->
                            m + (name to TakeDownload(id, 1f, done = true, uri = dm.getUriForDownloadedFile(id)))
                        }
                        return
                    }
                    DownloadManager.STATUS_FAILED -> {
                        val reason = it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_REASON))
                        _downloads.update { m ->
                            m + (name to TakeDownload(
                                id,
                                error = "Couldn't reach the pedal over Wi-Fi (error $reason). " +
                                    "The phone and the pedal must be on the same Wi-Fi network.",
                            ))
                        }
                        return
                    }
                    else -> _downloads.update { m ->
                        m + (name to TakeDownload(id, if (total > 0) got.toFloat() / total else 0f))
                    }
                }
            }
        }
    }

    // ----------------------------------------------- pedal hardware (Setup screen)
    fun hwRefresh() = ble.send(Protocol.getHw())

    /** Turn the pedal's LCD picture 180° (for a screen mounted the other way up). */
    fun setFlip(on: Boolean) {
        _state.update { st -> st.copy(hardware = st.hardware?.copy(flip = on)) }   // ev "hw" confirms it
        ble.send(Protocol.hwFlip(on))
    }

    /** Knob [knob] (0-3) is turned / pressed by physical encoder [turn] / [press] (0-3). Null = unchanged. */
    fun setKnob(knob: Int, turn: Int? = null, press: Int? = null, reverse: Boolean? = null) {
        _state.update { st ->
            st.copy(hardware = st.hardware?.let { h ->
                h.copy(knobs = h.knobs.mapIndexed { k, m ->
                    if (k != knob) m
                    else m.copy(turn = turn ?: m.turn, press = press ?: m.press, reverse = reverse ?: m.reverse)
                })
            })
        }
        ble.send(Protocol.hwKnob(knob, turn, press, reverse))
    }

    fun resetHardware() = ble.send(Protocol.hwReset())

    /** Colour theme of the pedal's screen and boot animation (a melon key from ev "hw" themes). */
    fun setTheme(key: String) {
        _state.update { st -> st.copy(hardware = st.hardware?.copy(theme = key)) }   // ev "hw" confirms it
        ble.send(Protocol.hwTheme(key))
    }

    /** Play the boot animation once on the pedal's screen (to see the theme). */
    fun previewBoot() = ble.send(Protocol.hwBootAnim())

    /** A game on the pedal's screen (played with the pedal's knobs; knob 1 press quits). */
    fun playGame(name: String) = ble.send(Protocol.hwGame(name))

    /**
     * Ask the pedal to report every encoder turn / press (ev "hw_input") while the Setup screen is open.
     * [learn] = the encoders only report and don't change the sound (while a knob is being learned).
     * The pedal stops by itself after 2 minutes, so the screen renews it.
     */
    fun hwWatch(on: Boolean, learn: Boolean = false) = ble.send(Protocol.hwWatch(on, learn))

    // ------------------------------------------------------------------ levels
    /** Live meter while the Levels screen is open (the pedal stops by itself after 2 minutes: renew). */
    fun levelWatch(on: Boolean) = ble.send(Protocol.levelWatch(on))
    fun levelCheck() {
        _state.update { it.copy(levelCheck = null, levelState = it.levelState.copy(checking = true)) }
        ble.send(Protocol.levelCheck())
    }
    fun levelCancel() = ble.send(Protocol.levelCancel())
    fun setLevel(db: Float) {
        _state.update { it.copy(levelState = it.levelState.copy(level = db)) }
        ble.send(Protocol.levelSet(db))
    }
    fun levelLcd(on: Boolean) = ble.send(Protocol.levelLcd(on))
    fun clearLevelCheck() = _state.update { it.copy(levelCheck = null) }

    // ------------------------------------------------------------------ MIDI
    fun midiRefresh() = ble.send(Protocol.midiStatus())
    fun midiScan() {
        _state.update { it.copy(midi = it.midi.copy(busy = "Scanning for Bluetooth MIDI controllers…")) }
        ble.send(Protocol.midiScan())
    }
    fun midiAdd(mac: String, name: String) {
        _state.update { it.copy(midi = it.midi.copy(busy = "Connecting to $name…", result = null)) }
        ble.send(Protocol.midiAdd(mac, name))
    }
    fun midiForget(mac: String) = ble.send(Protocol.midiForget(mac))
    fun clearMidiResult() = _state.update { it.copy(midi = it.midi.copy(result = null)) }

    /** Show every PC / CC the pedal receives (ev "midi_in"); the pedal stops by itself after 2 minutes.
     *  [learn]: for 20 s the messages only report and do nothing on the pedal (a rule is being edited). */
    fun midiWatch(on: Boolean, learn: Boolean = false) = ble.send(Protocol.midiWatch(on, learn))

    /** What a MIDI rule can move in a plugin (ev "midi_params" -> MidiState.params). */
    fun midiParams(plugin: String) = ble.send(Protocol.midiParams(plugin))

    /** Save one rule ([i] null = a new one). The pedal refuses it when the map changed since we last saw it. */
    fun saveMidiRule(i: Int?, rule: MidiRule) {
        val m = _state.value.midi
        val rev = m.rev
        if (rev != null) ble.send(Protocol.midiRuleSet(i, rule, rev))
        else setMidiRules(if (i == null) m.rules + rule else m.rules.mapIndexed { j, r -> if (j == i) rule else r })
    }
    fun deleteMidiRule(i: Int) {
        val m = _state.value.midi
        val rev = m.rev
        if (rev != null) ble.send(Protocol.midiRuleDelete(i, rev))
        else setMidiRules(m.rules.filterIndexed { j, _ -> j != i })
    }

    /** Replace the pedal's MIDI map; the pedal answers with the saved map (ev "midi"). */
    fun setMidiRules(rules: List<MidiRule>) {
        _state.update { it.copy(midi = it.midi.copy(rules = rules)) }
        ble.send(Protocol.midiMapSet(rules))
    }
    fun resetMidiRules() = ble.send(Protocol.midiMapReset())

    // ---------------------------------------------------------- web interface
    fun webRefresh() = ble.send(Protocol.getWeb())
    /** New password of the pedal's web interface; the answer comes back as WebState.result. */
    fun setWebPassword(password: String) = ble.send(Protocol.webPassword(password))
    fun clearWebResult() = _state.update { it.copy(web = it.web?.copy(result = null)) }

    // ------------------------------------------------------------------ Wi-Fi
    fun wifiRefresh() = ble.send(Protocol.wifiStatus())
    fun wifiScan() {
        _state.update { it.copy(wifi = it.wifi.copy(busy = "Scanning…")) }
        ble.send(Protocol.wifiScan())
    }
    fun wifiConnect(ssid: String, password: String?, hidden: Boolean = false) {
        _state.update { it.copy(wifi = it.wifi.copy(busy = "Connecting to $ssid…", result = null)) }
        ble.send(Protocol.wifiConnect(ssid, password?.takeIf { it.isNotEmpty() }, hidden))
    }
    fun wifiForget(ssid: String) = ble.send(Protocol.wifiForget(ssid))

    // ---------------------------------------------------------------- scenes
    fun recallScene(n: Int) = ble.send(Protocol.sceneRecall(n))
    /** Save the live values as scene [n]; also into the chain preset the sound came from (if any). */
    fun saveScene(n: Int, name: String) = ble.send(Protocol.sceneSave(n, name.trim().take(16), store = true))
    fun clearScene(n: Int) = ble.send(Protocol.sceneClear(n, store = true))
    fun setSceneRamp(seconds: Float) = ble.send(Protocol.sceneRamp(seconds))
    fun setSceneTrim(db: Float) = ble.send(Protocol.sceneTrim(db))

    // ------------------------------------------------- DSP timing, buffer, MIDI, trails
    fun resetTiming() = ble.send(Protocol.dspReset())
    fun bufferRefresh() = ble.send(Protocol.getBuffer())
    /** New JACK buffer for this interface: the pedal restarts its audio (a few seconds) with it. */
    fun setBuffer(period: Int, nperiods: Int) = ble.send(Protocol.audioBuffer(period, nperiods))
    fun setPc(mode: String) {
        _state.update { st -> st.copy(hardware = st.hardware?.copy(pc = mode)) }
        ble.send(Protocol.hwPc(mode))
    }
    /** The pedal's own MIDI channel (0 = any) and where the other channels go; the pedal answers with ev "midi". */
    fun setMidiChannel(ch: Int) = ble.send(Protocol.hwMidiChannel(ch))
    fun setMidiOut(id: String) = ble.send(Protocol.hwMidiOut(id))
    /** LCD screen protection (any of the three; the others stay). */
    fun setScreenSaver(saver: Int? = null, screenOff: Int? = null, shift: Boolean? = null) {
        _state.update { st ->
            st.copy(hardware = st.hardware?.let { h ->
                h.copy(saver = saver ?: h.saver, screenOff = screenOff ?: h.screenOff, shift = shift ?: h.shift)
            })
        }
        ble.send(Protocol.hwScreen(saver, screenOff, shift))
    }
    fun setTrails(on: Boolean) {
        _state.update { st -> st.copy(hardware = st.hardware?.copy(trails = on)) }
        ble.send(Protocol.hwTrails(on))
    }

    // -------------------------------------------------------------- TONE3000
    val t3k = Tone3000(app, BuildConfig.TONE3000_CLIENT_ID)

    data class T3kUi(
        val signedIn: Boolean = false,
        val busy: String? = null,
        val error: String? = null,
        val list: String = "favorites",            // favorites / downloaded / trending
        val tones: List<T3kTone>? = null,
        val tone: T3kTone? = null,                 // opened tone
        val models: List<T3kModel>? = null,
    )

    private val _t3kUi = MutableStateFlow(T3kUi(signedIn = t3k.signedIn))
    val t3kUi: StateFlow<T3kUi> = _t3kUi.asStateFlow()

    private fun t3kJob(what: String, block: suspend () -> Unit) {
        viewModelScope.launch {
            _t3kUi.update { it.copy(busy = what, error = null) }
            try {
                block()
            } catch (e: Exception) {
                _t3kUi.update { it.copy(error = e.message ?: e.toString(), signedIn = t3k.signedIn) }
            } finally {
                _t3kUi.update { it.copy(busy = null) }
            }
        }
    }

    /** Browser intent: sign in ([prompt] null) or browse the catalog (select_tone). */
    fun t3kAuthorize(prompt: String?) = t3k.authorizeIntent(prompt)

    /** The browser came back with melonpedal://tone3000?... (MainActivity). */
    fun t3kRedirect(uri: Uri) = t3kJob("Signing in…") {
        val cb = t3k.handleRedirect(uri)
        _t3kUi.update { it.copy(signedIn = t3k.signedIn) }
        val id = cb.toneId
        if (id != null) openTone(t3k.tone(id)) else if (!cb.canceled) loadTones(_t3kUi.value.list)
    }

    fun t3kSignOut() {
        t3k.signOut()
        _t3kUi.value = T3kUi(signedIn = false)
    }

    fun t3kList(which: String) = t3kJob("Reading TONE3000…") { loadTones(which) }

    private suspend fun loadTones(which: String) {
        val list = when (which) {
            "downloaded" -> t3k.downloaded()
            "trending" -> t3k.trending()
            else -> t3k.favorites()
        }
        _t3kUi.update { it.copy(list = which, tones = list, tone = null, models = null, signedIn = true) }
    }

    fun t3kOpen(tone: T3kTone) = t3kJob("Reading ${tone.title}…") { openTone(tone) }

    private suspend fun openTone(tone: T3kTone) {
        val models = t3k.models(tone.id)
        _t3kUi.update { it.copy(tone = tone, models = models, signedIn = true) }
    }

    fun t3kBack() = _t3kUi.update { it.copy(tone = null, models = null) }

    /** Ask the pedal to download [model] of [tone] into its library (over its own Wi-Fi). */
    fun t3kSend(tone: T3kTone, model: T3kModel) = t3kJob("Asking the pedal…") {
        if (!tone.usable) throw IllegalStateException("The pedal can use NAM and IR tones only (this one is ${tone.format})")
        ble.send(Protocol.t3kDownload(model.url, t3k.token(), tone.format, tone.title, model.name, tone.id, model.id))
    }

    /** Fetch a preset's missing file again (it came from TONE3000: tone and model ids known). */
    fun t3kFetchMissing(m: MissingFile) = t3kJob("Fetching ${m.path}…") {
        val toneId = m.toneId ?: throw IllegalStateException("${m.path} did not come from TONE3000")
        val tone = t3k.tone(toneId)
        val model = t3k.models(toneId).firstOrNull { it.id == m.modelId }
            ?: throw IllegalStateException("that model is not on TONE3000 any more")
        ble.send(Protocol.t3kDownload(model.url, t3k.token(), tone.format, tone.title, model.name, tone.id, model.id))
    }

    fun t3kClearError() = _t3kUi.update { it.copy(error = null) }
    fun clearWifiResult() = _state.update { it.copy(wifi = it.wifi.copy(result = null)) }

    override fun onCleared() {
        ble.close()
    }
}
