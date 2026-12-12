package com.melonaudio.pedal.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.melonaudio.pedal.PedalViewModel
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import com.melonaudio.pedal.data.IoOption
import com.melonaudio.pedal.data.LibPath
import com.melonaudio.pedal.data.PedalState
import com.melonaudio.pedal.data.SplitState

/**
 * Which inputs and outputs of the audio interface the pedal uses (for interfaces with many
 * channels, like the Audient Sono). A change is instant on the pedal (only the routing changes)
 * and the pedal remembers it for that interface.
 */
@Composable
fun AudioScreen(s: PedalState, vm: PedalViewModel, onClose: () -> Unit) {
    val a = s.audio
    var tab by remember { mutableStateOf(if (s.audioSupported) "in" else "split") }

    BackHandler(onBack = onClose)
    LaunchedEffect(Unit) {
        vm.audioRefresh()
        if (s.splitSupported) vm.splitRefresh()
        if (s.bufferSupported) vm.bufferRefresh()
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = onClose) { Text("‹ Back", color = Melon.sage) }
            Text("Audio inputs & outputs", color = Melon.cream, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
        }
        if (a == null && tab != "split") {
            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(color = Melon.lime)
                Spacer(Modifier.width(10.dp))
                Text("Reading the interface…", color = Melon.sage)
            }
            return@Column
        }

        if (a != null) Column(
            Modifier.fillMaxWidth().background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp),
        ) {
            Text(a.card, color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
            if (a.info.isNotEmpty()) Text(a.info, color = Melon.sage, fontSize = 12.sp)
            Spacer(Modifier.height(6.dp))
            Text(
                "Using ${label(a.inputs, a.input)} → ${label(a.outputs, a.output)}",
                color = Melon.lime, fontSize = 14.sp,
            )
        }

        Row(Modifier.fillMaxWidth().padding(top = 12.dp, bottom = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Chip("Input", tab == "in", Modifier.weight(1f)) { tab = "in" }
            Chip("Output", tab == "out", Modifier.weight(1f)) { tab = "out" }
            if (s.splitSupported) Chip("Split", tab == "split", Modifier.weight(1f)) { tab = "split" }
            if (s.bufferSupported) Chip("Buffer", tab == "buffer", Modifier.weight(1f)) { tab = "buffer" }
        }
        if (tab == "split") {
            SplitTab(s, vm, Modifier.weight(1f))
            return@Column
        }
        if (tab == "buffer") {
            BufferTab(s, vm, Modifier.weight(1f))
            return@Column
        }
        if (a == null) return@Column
        Text(
            if (tab == "in") "Mono: one input feeds both sides of the chain. Stereo: a pair of inputs."
            else "Stereo: a pair of outputs. Mono: the left side of the chain only.",
            color = Melon.dim, fontSize = 12.sp, modifier = Modifier.padding(bottom = 6.dp),
        )

        val opts = if (tab == "in") a.inputs else a.outputs
        val current = if (tab == "in") a.input else a.output
        LazyColumn(Modifier.weight(1f)) {
            items(opts, key = { tab + it.id }) { o ->
                OptionRow(o, o.id == current) {
                    if (tab == "in") vm.setAudio(input = o.id) else vm.setAudio(output = o.id)
                }
            }
        }
        Text(
            "Turn off direct monitoring / loopback on the interface itself, so only the pedal's sound is heard.",
            color = Melon.dim, fontSize = 12.sp, modifier = Modifier.padding(vertical = 8.dp),
        )
    }
}

private fun label(opts: List<IoOption>, id: String) = opts.firstOrNull { it.id == id }?.label ?: id

@Composable
private fun Chip(text: String, on: Boolean, modifier: Modifier, onClick: () -> Unit) {
    Text(
        text, color = if (on) Melon.ground else Melon.cream, fontSize = 15.sp, fontWeight = FontWeight.SemiBold,
        modifier = modifier
            .background(if (on) Melon.lime else Melon.surface, RoundedCornerShape(6.dp))
            .clickable(onClick = onClick)
            .padding(vertical = 10.dp),
        textAlign = androidx.compose.ui.text.style.TextAlign.Center,
    )
}

@Composable
private fun OptionRow(o: IoOption, selected: Boolean, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .padding(vertical = 3.dp)
            .background(if (selected) Melon.rind else Melon.surface, RoundedCornerShape(6.dp))
            .clickable(enabled = !selected, onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(o.label, color = Melon.cream, fontSize = 16.sp, modifier = Modifier.weight(1f))
        Text(if (o.stereo) "stereo" else "mono", color = Melon.sage, fontSize = 12.sp)
        if (selected) {
            Spacer(Modifier.width(10.dp))
            Text("✓", color = Melon.lime, fontSize = 16.sp)
        }
    }
}

/**
 * Split output: Left = the chain as it is (e.g. into a guitar amp), Right = the chain + Melon Cab
 * (e.g. to the desk / headphones). Optional; a setting of the pedal, not of a preset.
 */
@Composable
private fun SplitTab(s: PedalState, vm: PedalViewModel, modifier: Modifier) {
    val sp = s.split
    var browsing by remember { mutableStateOf<Int?>(null) }
    if (sp == null) {
        Row(modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            CircularProgressIndicator(color = Melon.lime)
            Spacer(Modifier.width(10.dp))
            Text("Reading the split output…", color = Melon.sage)
        }
        return
    }
    LazyColumn(modifier) {
        item { SplitCard(sp, s.audio?.let { a -> a.outputs.firstOrNull { it.id == a.output } }) { vm.setSplitOn(it) } }
        if (sp.controls.isNotEmpty()) {
            item {
                Text(
                    "${sp.name.uppercase()} (RIGHT OUTPUT)" + (sp.cost?.let { " · DSP ${"%.1f".format(it)} %" } ?: ""),
                    color = Melon.sage, fontSize = 12.sp, letterSpacing = 2.sp,
                    modifier = Modifier.padding(top = 14.dp, bottom = 2.dp),
                )
            }
            items(sp.controls.indices.toList(), key = { "split$it" }) { i ->
                val def = sp.controls[i]
                ControlCard(
                    def = def,
                    value = sp.values.getOrElse(i) { def.default },
                    knob = null,
                    onChange = { v -> vm.setSplitValue(i, v) },
                    onReset = { vm.setSplitValue(i, def.default) },
                    file = sp.files.getOrNull(i),
                    onBrowse = {
                        browsing = i
                        vm.openSplitFolder(i, LibPath.folder(sp.files.getOrNull(i)))
                    },
                )
            }
            item {
                Text(
                    "These settings are kept on the pedal, also while the split is off.",
                    color = Melon.dim, fontSize = 12.sp, modifier = Modifier.padding(vertical = 8.dp),
                )
            }
        }
    }
    browsing?.let { i ->
        val def = sp.controls.getOrNull(i)
        if (def?.lib == null) {
            browsing = null
        } else {
            LibraryDialog(
                title = def.label,
                listing = s.splitListing?.takeIf { it.index == i },
                current = sp.files.getOrNull(i),
                onOpen = { folder -> vm.openSplitFolder(i, folder) },
                onChoose = { path ->
                    vm.chooseSplitFile(i, path)
                    browsing = null
                },
                onDismiss = {
                    vm.closeSplitLibrary()
                    browsing = null
                },
            )
        }
    }
}

@Composable
private fun SplitCard(sp: SplitState, output: IoOption?, onToggle: (Boolean) -> Unit) {
    Column(Modifier.fillMaxWidth().background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Split output", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
                Text(
                    when {
                        sp.active -> "On"
                        sp.on && !sp.available -> "On, waiting: ${sp.why}"
                        sp.on -> "On (starting…)"
                        else -> "Off: both outputs carry the chain"
                    },
                    color = if (sp.active) Melon.lime else if (sp.on) Melon.amber else Melon.sage, fontSize = 13.sp,
                )
            }
            Switch(
                checked = sp.on, onCheckedChange = onToggle,
                colors = SwitchDefaults.colors(checkedThumbColor = Melon.ground, checkedTrackColor = Melon.lime),
            )
        }
        Spacer(Modifier.height(8.dp))
        val pair = output?.takeIf { it.stereo }?.label?.removePrefix("Out ")?.split("+")
        val left = pair?.getOrNull(0)?.let { "Out $it" } ?: "Left"
        val right = pair?.getOrNull(1)?.let { "Out $it" } ?: "Right"
        Text("$left (left, mono): the chain as it is", color = Melon.cream, fontSize = 14.sp)
        Text("$right (right): the chain + ${sp.name}", color = Melon.cream, fontSize = 14.sp)
        Text(
            "E.g. left into a guitar amp, right to the desk or headphones. Not part of the presets; " +
                "the cab stays on when the pedal is bypassed.",
            color = Melon.dim, fontSize = 12.sp, modifier = Modifier.padding(top = 6.dp),
        )
        if (!sp.available && sp.why.isNotEmpty()) {
            Text(sp.why.replaceFirstChar { it.uppercase() }, color = Melon.amber, fontSize = 13.sp, modifier = Modifier.padding(top = 6.dp))
        }
    }
}

/**
 * JACK buffer for this interface (pedal 0.6): smaller = less latency, more DSP load. Changing it restarts the
 * pedal's audio for a few seconds; the same sound comes back. Watch "late" in the Chain tab's DSP card.
 */
@Composable
private fun BufferTab(s: PedalState, vm: PedalViewModel, modifier: Modifier) {
    val b = s.buffer
    LazyColumn(modifier) {
        item {
            Column(Modifier.fillMaxWidth().background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp)) {
                if (b == null) {
                    Text("Reading the buffer…", color = Melon.sage)
                    return@Column
                }
                Text(
                    "Now: ${b.period ?: "?"} × ${b.nperiods ?: "?"}" + (b.latencyMs?.let { " · about $it ms through the pedal" } ?: ""),
                    color = Melon.cream, fontSize = 16.sp, fontWeight = FontWeight.SemiBold,
                )
                b.pending?.let { (p, n) ->
                    Text("Switching to $p × $n: the audio restarts, a few seconds…", color = Melon.amber, fontSize = 13.sp)
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    "Smaller buffers lower the latency but leave the Pi less time per period. Pick one, play your " +
                        "heaviest preset, and check \"late\" in the Chain tab's DSP card (Reset first). If it counts up, go back up.",
                    color = Melon.dim, fontSize = 12.sp,
                )
            }
        }
        if (b != null) {
            item {
                Text("PERIOD (frames)", color = Melon.sage, fontSize = 12.sp, letterSpacing = 2.sp,
                     modifier = Modifier.padding(top = 14.dp, bottom = 4.dp))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    b.periods.forEach { p ->
                        Chip("$p", p == (b.pending?.first ?: b.period), Modifier.weight(1f)) {
                            vm.setBuffer(p, b.pending?.second ?: b.nperiods ?: 2)
                        }
                    }
                }
                Text("PERIODS", color = Melon.sage, fontSize = 12.sp, letterSpacing = 2.sp,
                     modifier = Modifier.padding(top = 14.dp, bottom = 4.dp))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    b.nperiodsOptions.forEach { n ->
                        Chip("$n", n == (b.pending?.second ?: b.nperiods), Modifier.weight(1f)) {
                            vm.setBuffer(b.pending?.first ?: b.period ?: 256, n)
                        }
                    }
                }
                Text(
                    "Saved for ${b.card} only; other interfaces keep their own.",
                    color = Melon.dim, fontSize = 12.sp, modifier = Modifier.padding(top = 10.dp),
                )
            }
        }
    }
}
