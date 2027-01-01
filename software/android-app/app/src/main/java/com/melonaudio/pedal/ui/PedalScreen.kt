package com.melonaudio.pedal.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.TabRowDefaults
import androidx.compose.material3.TabRowDefaults.tabIndicatorOffset
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.melonaudio.pedal.PedalViewModel
import com.melonaudio.pedal.data.ChainBlock
import com.melonaudio.pedal.data.LibPath
import com.melonaudio.pedal.data.PedalState
import com.melonaudio.pedal.data.Protocol
import kotlinx.coroutines.delay

@Composable
fun PedalScreen(vm: PedalViewModel) {
    val s by vm.state.collectAsStateWithLifecycle()
    var tabName by rememberSaveable { mutableStateOf("Sound") }
    var saving by remember { mutableStateOf(false) }
    var browsing by remember { mutableStateOf<Int?>(null) }   // library control whose files are shown
    var wifiOpen by rememberSaveable { mutableStateOf(false) }
    var audioOpen by rememberSaveable { mutableStateOf(false) }
    var setupOpen by rememberSaveable { mutableStateOf(false) }
    var takesOpen by rememberSaveable { mutableStateOf(false) }
    var t3kOpen by rememberSaveable { mutableStateOf(false) }
    var midiOpen by rememberSaveable { mutableStateOf(false) }
    var levelsOpen by rememberSaveable { mutableStateOf(false) }

    // Wi-Fi works through the pedal's own service even before (or without) a full sync, e.g. to set
    // up the network on a pedal with no audio interface plugged in.
    if (wifiOpen) {
        WifiScreen(s.wifi, vm) { wifiOpen = false }
        return
    }

    if (!s.synced || s.plugin == null) {
        var slow by remember { mutableStateOf(false) }
        LaunchedEffect(Unit) {
            delay(6000)
            slow = true
        }
        Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
            TopBar(s.pedalName, onWifi = { wifiOpen = true }, onAudio = null, onSetup = null, onT3k = null) { vm.disconnect() }
            Column(
                Modifier.fillMaxWidth().weight(1f),
                verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                CircularProgressIndicator(color = Melon.lime)
                Spacer(Modifier.height(12.dp))
                Text("Reading the pedal…", color = Melon.sage)
                if (slow) {
                    Spacer(Modifier.height(16.dp))
                    Text(
                        "No full answer yet: the pedal's controller may be (re)starting.\nWi-Fi can still be opened above.",
                        color = Melon.dim, fontSize = 13.sp, textAlign = TextAlign.Center,
                    )
                    TextButton(onClick = { vm.resync() }) { Text("Ask again", color = Melon.lime) }
                }
            }
        }
        return
    }

    if (audioOpen) {
        AudioScreen(s, vm) { audioOpen = false }
        return
    }

    if (midiOpen) {
        MidiScreen(s, vm) { midiOpen = false }
        return
    }

    if (levelsOpen) {
        LevelsScreen(s, vm) { levelsOpen = false }
        return
    }

    if (setupOpen) {
        HardwareScreen(
            s, vm,
            onMidi = if (s.midiSupported) ({ midiOpen = true }) else null,
            onLevels = if (s.levelsSupported) ({ levelsOpen = true }) else null,
        ) { setupOpen = false }
        return
    }

    if (takesOpen) {
        RecordingsScreen(s, vm) { takesOpen = false }
        return
    }

    if (t3kOpen) {
        Tone3000Screen(s, vm) { t3kOpen = false }
        return
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        TopBar(s.pedalName, onWifi = { wifiOpen = true },
               onAudio = if (s.audioSupported || s.splitSupported) ({ audioOpen = true }) else null,
               onSetup = if (s.hwSupported) ({ setupOpen = true }) else null,
               onT3k = if (s.t3kSupported) ({ t3kOpen = true }) else null) { vm.disconnect() }
        PresetBand(s) { vm.toggleBypass() }
        MissingBanner(s.missing) { t3kOpen = true }
        if (s.chainSupported) ChainStrip(s) { b -> vm.selectBlock(b) }
        Spacer(Modifier.height(6.dp))
        // record + scenes + ramp/level + takes on one line (RecordBar is kept for older layouts)
        PerformBar(s, vm, onTakes = if (s.recDownloadSupported) ({ takesOpen = true }) else null)
        if (s.mode != "play") {
            Text(
                if (s.mode == "save") "The pedal is on its save screen" else "The pedal is in one of its browsers",
                color = Melon.amber, fontSize = 13.sp, modifier = Modifier.padding(top = 6.dp),
            )
        }
        Spacer(Modifier.height(8.dp))
        val titles = if (s.chainSupported) listOf("Chain", "Sound", "Presets", "Plugins")
                     else listOf("Sound", "Presets", "Plugins")
        val tab = titles.indexOf(tabName).coerceAtLeast(0)
        TabRow(
            selectedTabIndex = tab,
            containerColor = Melon.ground,
            contentColor = Melon.cream,
            indicator = { pos ->
                TabRowDefaults.SecondaryIndicator(Modifier.tabIndicatorOffset(pos[tab]), color = Melon.lime)
            },
        ) {
            titles.forEachIndexed { i, title ->
                Tab(
                    selected = tab == i, onClick = { tabName = title },
                    text = { Text(title, color = if (tab == i) Melon.cream else Melon.sage) },
                )
            }
        }
        Box(Modifier.weight(1f)) {
            when (titles[tab]) {
                "Chain" -> ChainTab(s, vm, onEdit = { b ->
                    vm.selectBlock(b)
                    tabName = "Sound"
                })
                "Sound" -> SoundTab(s, vm, onBrowse = { i ->
                    browsing = i
                    vm.openFolder(i, LibPath.folder(s.files.getOrNull(i)))
                })
                "Presets" -> PresetsTab(s, vm, onSave = { saving = true })
                else -> PluginsTab(s, vm)
            }
        }
        s.error?.let { msg ->
            LaunchedEffect(msg) {
                delay(4000)
                vm.clearError()
            }
            Text(
                msg, color = Melon.ground, fontSize = 13.sp,
                modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp)
                    .background(Melon.amber, RoundedCornerShape(6.dp)).padding(10.dp),
            )
        }
    }

    browsing?.let { i ->
        val def = s.plugin?.controls?.getOrNull(i)
        if (def?.lib == null) {
            browsing = null                       // another plugin was loaded meanwhile
        } else {
            LibraryDialog(
                title = def.label,
                listing = s.listing?.takeIf { it.index == i && it.gen == s.plugin?.gen },
                current = s.files.getOrNull(i),
                onOpen = { folder -> vm.openFolder(i, folder) },
                onChoose = { path ->
                    vm.chooseFile(i, path)
                    browsing = null
                },
                onDismiss = {
                    vm.closeLibrary()
                    browsing = null
                },
            )
        }
    }

    if (saving) SaveDialog(s, onDismiss = { saving = false }) { slot, name ->
        vm.savePreset(slot, name)
        saving = false
    }
}

@Composable
private fun TopBar(
    name: String, onWifi: () -> Unit, onAudio: (() -> Unit)?, onSetup: (() -> Unit)?, onT3k: (() -> Unit)?,
    onDisconnect: () -> Unit,
) {
    // Two lines: the pedal's name never gets squeezed (it used to wrap letter by letter when the buttons
    // took the whole width), and the buttons scroll sideways if a phone is narrow.
    Column(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(8.dp).background(Melon.lime, CircleShape))
            Spacer(Modifier.width(8.dp))
            Text(name, color = Melon.sage, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                 modifier = Modifier.weight(1f))
            TextButton(onClick = onDisconnect) { Text("Disconnect", color = Melon.sage, fontSize = 13.sp, maxLines = 1) }
        }
        Row(
            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically,
        ) {
            val pad = PaddingValues(horizontal = 10.dp, vertical = 4.dp)
            onAudio?.let { TextButton(onClick = it, contentPadding = pad) { Text("Audio", color = Melon.lime, fontSize = 14.sp, maxLines = 1) } }
            onSetup?.let { TextButton(onClick = it, contentPadding = pad) { Text("Setup", color = Melon.lime, fontSize = 14.sp, maxLines = 1) } }
            onT3k?.let {
                TextButton(onClick = it, contentPadding = pad) {
                    Text("TONE3000", color = Melon.lime, fontSize = 14.sp, fontWeight = FontWeight.Bold, maxLines = 1)
                }
            }
            TextButton(onClick = onWifi, contentPadding = pad) { Text("Wi-Fi", color = Melon.lime, fontSize = 14.sp, maxLines = 1) }
        }
    }
}

@Composable
private fun PresetBand(s: PedalState, onBypass: () -> Unit) {
    val preset = s.slot?.let { s.presets.getOrNull(it) }
    val blank = preset == null && s.slot != null           // blank preset on an empty slot
    // bypassed: the whole band gets a red frame, so the state reads at a glance (was a separate banner)
    Row(
        Modifier.fillMaxWidth()
            .background(Melon.surface, RoundedCornerShape(8.dp))
            .border(2.dp, if (s.bypass) Melon.bypass else Melon.surface, RoundedCornerShape(8.dp))
            .padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Box(
                Modifier.size(52.dp).background(
                    if (s.bypass) Melon.line else if (preset != null || blank) Melon.lime else Melon.line,
                    RoundedCornerShape(6.dp),
                ),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    if (preset != null || blank) s.slotLabel(s.slot!!) else "--",
                    color = if (s.bypass) Melon.cream else Melon.ground, fontWeight = FontWeight.Bold, fontSize = 15.sp,
                )
            }
            // EDITED under the preset number; the space is kept so the band doesn't jump
            Box(Modifier.width(52.dp).height(20.dp).padding(top = 4.dp), contentAlignment = Alignment.Center) {
                if (s.edited) {
                    Text(
                        "EDITED", color = Melon.ground, fontSize = 8.sp, lineHeight = 11.sp, letterSpacing = 0.sp,
                        fontWeight = FontWeight.Bold, maxLines = 1,
                        modifier = Modifier.fillMaxWidth().background(Melon.amber, RoundedCornerShape(4.dp))
                            .padding(vertical = 1.dp),
                        textAlign = TextAlign.Center,
                    )
                }
            }
        }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(
                preset?.name ?: if (blank) "New preset" else s.plugin?.name.orEmpty(), color = Melon.cream, fontSize = 22.sp,
                fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
            val block = if (s.chain.size > 1) "${s.cur + 1}/${s.chain.size} · " else ""
            val off = if (s.selectedBlock?.on == false) " · off" else ""
            Text(
                when {
                    preset != null -> block + s.plugin?.name.orEmpty() + off
                    blank && s.chain.isEmpty() -> "empty · add a block in Chain"
                    else -> "${block}not saved$off"
                },
                color = Melon.sage, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
        }
        ClipBadge(s)
        Spacer(Modifier.width(8.dp))
        BypassButton(s.bypass, onBypass)
    }
}

/** Bypass toggle in the preset band (where EDITED used to be): lime "ON" outline, or filled red "BYPASS". */
@Composable
private fun BypassButton(bypassed: Boolean, onClick: () -> Unit) {
    Box(
        Modifier
            .width(76.dp)
            .height(56.dp)
            .background(if (bypassed) Melon.bypass else Melon.ground, RoundedCornerShape(8.dp))
            .border(2.dp, if (bypassed) Melon.bypass else Melon.lime, RoundedCornerShape(8.dp))
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                if (bypassed) "BYPASS" else "ON",
                color = if (bypassed) Color.White else Melon.lime, fontSize = if (bypassed) 14.sp else 18.sp,
                fontWeight = FontWeight.Bold, letterSpacing = 1.sp, maxLines = 1,
            )
            Text(
                if (bypassed) "tap: on" else "tap: bypass",
                color = if (bypassed) Color.White.copy(alpha = 0.8f) else Melon.sage, fontSize = 10.sp, maxLines = 1,
            )
        }
    }
}

@Composable
private fun SoundTab(s: PedalState, vm: PedalViewModel, onBrowse: (Int) -> Unit) {
    val plugin = s.plugin ?: return
    val controls = plugin.controls
    // The pedal's own knob pages (GraphicEQ: only the bands in use); older pedals: 4 per page in order
    val pages: List<List<Int>> = s.layout?.map { pg -> pg.filter { it in controls.indices } }
        ?: controls.indices.chunked(4)
    val bands = s.bandIdx ?: plugin.bands
    var ppDialog by remember { mutableStateOf<String?>(null) }      // "list" | "save" | null
    val pp = s.pp?.takeIf { s.pluginPresetsSupported && controls.isNotEmpty() && it.gen == plugin.gen }
    Column(Modifier.fillMaxSize()) {
        // above the list, so it stays in reach while the knobs scroll
        s.selectedBlock?.let { b -> BlockOnRow(b, s.chain.size) { on -> vm.setBlockOn(b.b, on) } }
        LazyColumn(Modifier.fillMaxWidth().weight(1f)) {
            if (pp != null) {
                item(key = "pp-${plugin.gen}") {
                    PluginPresetRow(
                        pp = pp,
                        onPrev = { vm.stepPluginPreset(-1) },
                        onNext = { vm.stepPluginPreset(1) },
                        onList = { ppDialog = "list" },
                        onSave = {
                            val mine = pp.list.getOrNull(pp.cur)?.takeIf { !it.factory }
                            if (mine != null) vm.savePluginPreset(mine.name) else ppDialog = "save"
                        },
                        onSaveAs = { ppDialog = "save" },
                    )
                }
            }
            if (bands.isNotEmpty()) {
                item {
                    val onKnobs = pages.getOrElse(s.page) { emptyList() }.toSet()
                    val first = bands.first()
                    BandGraph(
                        values = bands.map { s.values.getOrElse(it) { 0f } },
                        min = controls[first].min, max = controls[first].max,
                        highlight = bands.indices.filter { bands[it] in onKnobs }.toSet(),
                    )
                    Spacer(Modifier.height(4.dp))
                }
            }
            if (controls.isEmpty()) {
                val msg = if (s.chainSupported && s.chain.isEmpty()) "Empty chain (dry signal): add a block in Chain."
                          else "This plugin has no parameters."
                item { Text(msg, color = Melon.sage, modifier = Modifier.padding(16.dp)) }
            }
            pages.forEachIndexed { page, members ->
                if (members.isEmpty()) return@forEachIndexed
                item(key = "page$page-${plugin.gen}") {
                    Row(Modifier.fillMaxWidth().padding(top = 12.dp, bottom = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text("PAGE ${page + 1}", color = Melon.sage, fontSize = 12.sp, letterSpacing = 2.sp, modifier = Modifier.weight(1f))
                        if (page == s.page) {
                            Text("ON THE KNOBS", color = Melon.lime, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                        } else if (s.mode == "play") {
                            Text(
                                "put on knobs", color = Melon.sage, fontSize = 12.sp,
                                modifier = Modifier.clickable { vm.putPageOnKnobs(page) }.padding(4.dp),
                            )
                        }
                    }
                }
                val knobOf = s.layout?.getOrNull(page)
                items(members, key = { "c$it-${plugin.gen}" }) { i ->
                    ControlCard(
                        def = controls[i],
                        value = s.values.getOrElse(i) { controls[i].default },
                        knob = if (page == s.page) (knobOf?.indexOf(i) ?: members.indexOf(i)) + 1 else null,
                        onChange = { v -> vm.setValue(i, v) },
                        onReset = { vm.resetValue(i) },
                        file = s.files.getOrNull(i),
                        onBrowse = { onBrowse(i) },
                    )
                }
            }
            item { Spacer(Modifier.height(24.dp)) }
        }
    }
    if (pp != null && ppDialog == "list") {
        PluginPresetListDialog(
            pp = pp,
            onDismiss = { ppDialog = null },
            onLoad = { i -> vm.loadPluginPreset(i); ppDialog = null },
            onDelete = { i -> vm.deletePluginPreset(i) },
        )
    }
    if (pp != null && ppDialog == "save") {
        PluginPresetSaveDialog(
            pp = pp,
            onDismiss = { ppDialog = null },
            onSave = { name -> vm.savePluginPreset(name); ppDialog = null },
        )
    }
}

/** The block on the Sound tab, with a button to bypass only this block (the big button above is the whole pedal). */
@Composable
private fun BlockOnRow(b: ChainBlock, count: Int, onSet: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(top = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f).padding(end = 10.dp)) {
            Text("BLOCK ${b.b + 1} OF $count", color = Melon.sage, fontSize = 12.sp, letterSpacing = 2.sp, maxLines = 1)
            Text(
                b.name.removePrefix("Melon "), color = if (b.on) Melon.cream else Melon.dim, fontSize = 16.sp,
                maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
        }
        Box(
            Modifier
                .width(132.dp)
                .height(44.dp)
                .background(if (b.on) Melon.ground else Melon.bypass, RoundedCornerShape(8.dp))
                .border(1.dp, if (b.on) Melon.lime else Melon.bypass, RoundedCornerShape(8.dp))
                .clickable { onSet(!b.on) },
            contentAlignment = Alignment.Center,
        ) {
            Text(
                if (b.on) "Bypass block" else "Block bypassed", color = if (b.on) Melon.lime else Color.White,
                fontSize = 14.sp, fontWeight = FontWeight.Bold, maxLines = 1,
            )
        }
    }
}

/** The plugin's preset row, as on the computer:  ◀ [ Preset name * ] ▶  Save  Save as */
@Composable
private fun PluginPresetRow(
    pp: com.melonaudio.pedal.data.PluginPresets,
    onPrev: () -> Unit, onNext: () -> Unit, onList: () -> Unit, onSave: () -> Unit, onSaveAs: () -> Unit,
) {
    Column(Modifier.fillMaxWidth().padding(top = 10.dp)) {
        Text("PLUGIN PRESET", color = Melon.sage, fontSize = 12.sp, letterSpacing = 2.sp)
        Spacer(Modifier.height(4.dp))
        Row(
            Modifier.fillMaxWidth().background(Melon.surface, RoundedCornerShape(8.dp)).padding(horizontal = 4.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextButton(onClick = onPrev) { Text("◀", color = Melon.cream, fontSize = 16.sp) }
            Column(
                Modifier.weight(1f).clickable(onClick = onList).padding(vertical = 6.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    (pp.name.ifEmpty { "— no preset —" }) + if (pp.edited) " *" else "",
                    color = if (pp.name.isEmpty()) Melon.sage else Melon.cream, fontSize = 17.sp,
                    fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
                val kind = pp.list.getOrNull(pp.cur)?.let { if (it.factory) "factory" else "user" }
                Text(
                    listOfNotNull(kind, "${pp.list.size} presets · tap for the list").joinToString(" · "),
                    color = Melon.sage, fontSize = 11.sp,
                )
            }
            TextButton(onClick = onNext) { Text("▶", color = Melon.cream, fontSize = 16.sp) }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            val canOverwrite = pp.list.getOrNull(pp.cur)?.factory == false
            TextButton(onClick = onSave) { Text(if (canOverwrite) "Save" else "Save…", color = Melon.lime) }
            TextButton(onClick = onSaveAs) { Text("Save as…", color = Melon.lime) }
        }
    }
}

@Composable
private fun PluginPresetListDialog(
    pp: com.melonaudio.pedal.data.PluginPresets,
    onDismiss: () -> Unit, onLoad: (Int) -> Unit, onDelete: (Int) -> Unit,
) {
    var confirm by remember { mutableStateOf<Int?>(null) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Melon.surface,
        title = { Text("${pp.plugin.removePrefix("Melon ")} presets", color = Melon.cream) },
        text = {
            LazyColumn(Modifier.heightIn(max = 460.dp)) {
                pp.list.forEachIndexed { i, p ->
                    val header = when {
                        i == 0 -> "FACTORY"
                        !p.factory && pp.list[i - 1].factory -> "MY PRESETS"
                        else -> null
                    }
                    if (header != null) item(key = "h$i") {
                        Text(header, color = Melon.sage, fontSize = 11.sp, letterSpacing = 2.sp,
                             modifier = Modifier.padding(top = 10.dp, bottom = 2.dp))
                    }
                    item(key = "p$i") {
                        Row(
                            Modifier.fillMaxWidth().padding(vertical = 2.dp)
                                .background(if (i == pp.cur) Melon.rind else Melon.ground, RoundedCornerShape(6.dp))
                                .clickable { onLoad(i) }
                                .padding(horizontal = 12.dp, vertical = 10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(p.name, color = Melon.cream, fontSize = 15.sp, maxLines = 1,
                                 overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                            if (i == pp.cur) Text("▶ ", color = Melon.lime, fontSize = 14.sp)
                            if (!p.factory) Text(
                                "✕", color = Melon.sage, fontSize = 15.sp,
                                modifier = Modifier.clickable { confirm = i }.padding(horizontal = 6.dp),
                            )
                        }
                    }
                }
                if (pp.list.none { !it.factory }) item {
                    Text("No presets of your own yet: use Save as…", color = Melon.sage, fontSize = 13.sp,
                         modifier = Modifier.padding(top = 10.dp))
                }
            }
        },
        confirmButton = {},
        dismissButton = { TextButton(onClick = onDismiss) { Text("Close") } },
    )
    confirm?.let { i ->
        AlertDialog(
            onDismissRequest = { confirm = null },
            containerColor = Melon.surface,
            title = { Text("Delete preset?", color = Melon.cream) },
            text = { Text("\"${pp.list.getOrNull(i)?.name}\" will be deleted from the pedal. This can't be undone.", color = Melon.sage) },
            confirmButton = { Button(onClick = { onDelete(i); confirm = null }) { Text("Delete") } },
            dismissButton = { TextButton(onClick = { confirm = null }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun PluginPresetSaveDialog(pp: com.melonaudio.pedal.data.PluginPresets, onDismiss: () -> Unit, onSave: (String) -> Unit) {
    val start = pp.list.getOrNull(pp.cur)?.takeIf { !it.factory }?.name ?: ""
    var name by remember { mutableStateOf(start) }
    val clean = name.trim()
    val factoryClash = pp.list.any { it.factory && it.name.equals(clean, ignoreCase = true) }
    val replaces = clean.lowercase() in pp.userNames
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Melon.surface,
        title = { Text("Save ${pp.plugin.removePrefix("Melon ")} preset", color = Melon.cream) },
        text = {
            Column {
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it.filter { ch -> ch !in "\\/:*?\"<>|" }.take(64) },
                    label = { Text("Preset name") },
                    singleLine = true,
                )
                Spacer(Modifier.height(8.dp))
                Text(
                    when {
                        factoryClash -> "That is a factory preset name: choose another."
                        replaces -> "Replaces your preset \"$clean\"."
                        else -> "Saved on the pedal as a .melonpreset file, like on the computer."
                    },
                    color = if (factoryClash || replaces) Melon.amber else Melon.sage, fontSize = 12.sp,
                )
            }
        },
        confirmButton = { Button(enabled = clean.isNotEmpty() && !factoryClash, onClick = { onSave(clean) }) { Text("Save") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
private fun PresetsTab(s: PedalState, vm: PedalViewModel, onSave: () -> Unit) {
    val banks = (s.presets.size + s.bankSize - 1) / s.bankSize
    var bank by remember { mutableIntStateOf((s.slot ?: 0) / s.bankSize) }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for (b in 0 until banks) {
                BankChip("Bank ${b + 1}", b == bank) { bank = b }
            }
        }
        LazyColumn(Modifier.weight(1f)) {
            items((bank * s.bankSize until minOf((bank + 1) * s.bankSize, s.presets.size)).toList()) { slot ->
                val p = s.presets[slot]
                val loaded = slot == s.slot
                Row(
                    Modifier
                        .fillMaxWidth()
                        .padding(vertical = 3.dp)
                        .background(if (loaded) Melon.rind else Melon.surface, RoundedCornerShape(6.dp))
                        .clickable { vm.loadPreset(slot) }      // empty slot: the pedal starts a blank preset
                        .padding(horizontal = 12.dp, vertical = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("%02d".format(slot % s.bankSize + 1), color = Melon.sage, fontSize = 14.sp, modifier = Modifier.width(32.dp))
                    Column(Modifier.weight(1f)) {
                        Text(p?.name ?: "— empty —", color = if (p != null) Melon.cream else Melon.dim, fontSize = 17.sp)
                        Text(p?.pluginName?.removePrefix("Melon ") ?: "tap to start a new preset", color = Melon.sage, fontSize = 12.sp)
                    }
                    if (loaded) Text("▶", color = Melon.lime, fontSize = 16.sp)
                }
            }
        }
        Button(onClick = onSave, modifier = Modifier.fillMaxWidth().padding(vertical = 10.dp)) {
            Text("Save current sound…")
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun BankChip(text: String, selected: Boolean, onClick: () -> Unit) {
    FilterChip(
        selected = selected, onClick = onClick, label = { Text(text) },
        colors = FilterChipDefaults.filterChipColors(
            selectedContainerColor = Melon.lime, selectedLabelColor = Melon.ground, labelColor = Melon.cream,
        ),
    )
}

@Composable
private fun PluginsTab(s: PedalState, vm: PedalViewModel) {
    // Plugins come in families (Melon, Guitarix, TAP, Poly, …): and types (fuzz, drive, amp, …): a row of chips for each.
    val families = remember(s.plugins) { pluginFamilies(s.plugins) }
    var fam by rememberSaveable { mutableStateOf<String?>(null) }
    if (fam != null && families.none { it.id == fam }) fam = null
    var cat by rememberSaveable { mutableStateOf<String?>(null) }
    val mine = s.plugins.inFamily(fam)
    val types = pluginTypes(mine)
    if (cat != null && types.none { it.cat == cat }) cat = null
    val shown = mine.ofType(cat)
    Column(Modifier.fillMaxSize().padding(top = 4.dp)) {
        FamilyChips(families, fam) { fam = it }
        TypeChips(types, cat) { cat = it }
        LazyColumn(Modifier.fillMaxSize().padding(top = 4.dp)) {
            shown.forEachIndexed { n, p ->
                val head = p.heading(fam, cat, families.size)
                if (head.isNotEmpty() && (n == 0 || shown[n - 1].heading(fam, cat, families.size) != head)) {
                    item(key = "head-$n-$head") { ListHeading(head) }
                }
                item(key = p.uri) { PluginRow(p, loaded = p.index == s.plugin?.index) { vm.loadPlugin(p.index) } }
            }
            item {
                Text(
                    if (s.chainSupported) "Tapping a plugin replaces the selected block (${s.selectedBlock?.name ?: "-"}). " +
                        "To add one to the chain, use + Add block on the Chain tab."
                    else "Loading a plugin switches the pedal to dry signal for a moment.",
                    color = Melon.dim, fontSize = 12.sp, modifier = Modifier.padding(vertical = 12.dp),
                )
            }
        }
    }
}

@Composable
private fun PluginRow(p: com.melonaudio.pedal.data.PluginInfo, loaded: Boolean, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .padding(vertical = 3.dp)
            .background(if (loaded) Melon.rind else Melon.surface, RoundedCornerShape(6.dp))
            .clickable(enabled = !loaded, onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(p.name, color = Melon.cream, fontSize = 17.sp)
            val maker = if (p.famLabel.isNotEmpty()) "${p.famLabel} · " else ""
            val tag = if (p.tag.isNotEmpty()) "${p.tag} · " else ""
            Text("$maker$tag${p.count} parameters", color = Melon.sage, fontSize = 12.sp)
        }
        if (loaded) {
            Text(
                "LOADED", color = Melon.ground, fontSize = 11.sp, fontWeight = FontWeight.Bold,
                modifier = Modifier.background(Melon.lime, RoundedCornerShape(4.dp)).padding(horizontal = 6.dp, vertical = 2.dp),
            )
        }
    }
}

/** Browse the pedal's NAM / IR library folder by folder and pick a file. */
@Composable
internal fun LibraryDialog(
    title: String,
    listing: com.melonaudio.pedal.data.LibListing?,   // null = waiting for the pedal
    current: String?,
    onOpen: (String) -> Unit,
    onChoose: (String?) -> Unit,
    onDismiss: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Melon.surface,
        title = {
            Column {
                Text(title, color = Melon.cream)
                Text(
                    listing?.folder?.ifEmpty { null } ?: "Library" + (listing?.let { " · ${it.total} files" } ?: ""),
                    color = Melon.sage, fontSize = 13.sp, maxLines = 2, overflow = TextOverflow.Ellipsis,
                )
            }
        },
        text = {
            if (listing == null) {
                Box(Modifier.fillMaxWidth().height(120.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = Melon.lime)
                }
            } else {
                LazyColumn(Modifier.fillMaxWidth().heightIn(max = 440.dp)) {
                    if (listing.folder.isNotEmpty()) {
                        item(key = "up") {
                            LibraryRow("◂  Up", null, false, dim = true) { onOpen(LibPath.folder(listing.folder)) }
                        }
                    } else {
                        item(key = "none") { LibraryRow("— None —", null, current == null, dim = true) { onChoose(null) } }
                    }
                    items(listing.dirs, key = { "d/" + it.first }) { (name, count) ->
                        LibraryRow("▸  $name", "$count", false) { onOpen(LibPath.join(listing.folder, name)) }
                    }
                    items(listing.files, key = { "f/$it" }) { name ->
                        val path = LibPath.join(listing.folder, name)
                        LibraryRow(LibPath.title(name), name.substringAfterLast('.', "").uppercase(), path == current) {
                            onChoose(path)
                        }
                    }
                    if (listing.dirs.isEmpty() && listing.files.isEmpty()) {
                        item(key = "empty") {
                            Text(
                                "No files here. Add them with a USB stick (put_NAM_here / put_IR_here).",
                                color = Melon.sage, fontSize = 13.sp, modifier = Modifier.padding(8.dp),
                            )
                        }
                    }
                }
            }
        },
        confirmButton = {},
        dismissButton = { TextButton(onClick = onDismiss) { Text("Close") } },
    )
}

@Composable
private fun LibraryRow(name: String, meta: String?, selected: Boolean, dim: Boolean = false, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .padding(vertical = 2.dp)
            .background(if (selected) Melon.rind else Melon.ground, RoundedCornerShape(6.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 11.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            name, color = if (dim) Melon.sage else Melon.cream, fontSize = 15.sp,
            maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
        )
        if (meta != null) Text(meta, color = Melon.sage, fontSize = 12.sp, modifier = Modifier.padding(start = 8.dp))
        if (selected) Text("  ✓", color = Melon.lime, fontSize = 15.sp)
    }
}

@Composable
private fun SaveDialog(s: PedalState, onDismiss: () -> Unit, onSave: (Int, String) -> Unit) {
    val current = s.slot?.let { s.presets.getOrNull(it) }
    val firstEmpty = s.presets.indexOfFirst { it == null }
    var slot by remember { mutableIntStateOf(s.slot ?: if (firstEmpty >= 0) firstEmpty else 0) }
    var name by remember { mutableStateOf(current?.name ?: s.plugin?.name?.removePrefix("Melon ")?.takeIf { s.chain.isNotEmpty() }.orEmpty()) }
    val target = s.presets.getOrNull(slot)

    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Melon.surface,
        title = { Text("Save preset", color = Melon.cream) },
        text = {
            Column {
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = Protocol.cleanName(it) },
                    label = { Text("Name (max ${Protocol.NAME_LEN})") },
                    singleLine = true,
                )
                Spacer(Modifier.height(16.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = { slot = (slot - 1 + s.presets.size) % s.presets.size }) { Text("◀", fontSize = 18.sp) }
                    Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                        Text("Slot ${s.slotLabel(slot)}", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
                        Text(
                            if (target == null) "empty" else "replaces ${target.name}",
                            color = if (target == null || slot == s.slot) Melon.sage else Melon.amber, fontSize = 12.sp,
                        )
                    }
                    TextButton(onClick = { slot = (slot + 1) % s.presets.size }) { Text("▶", fontSize = 18.sp) }
                }
            }
        },
        confirmButton = { Button(onClick = { onSave(slot, name) }) { Text("Save") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
