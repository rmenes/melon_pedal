package com.melonaudio.pedal.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.melonaudio.pedal.PedalViewModel
import com.melonaudio.pedal.data.MidiArg
import com.melonaudio.pedal.data.MidiFound
import com.melonaudio.pedal.data.MidiIn
import com.melonaudio.pedal.data.MidiRule
import com.melonaudio.pedal.data.PedalState
import kotlinx.coroutines.delay
import kotlin.math.roundToInt

/** A rule being edited: [index] null = a new one. */
private data class Editing(val index: Int?, val rule: MidiRule)

/**
 * MIDI controllers (melon_pedald/midi_map.py + bt_midi.py):
 * - the MIDI inputs the pedal reads now (USB and Bluetooth);
 * - Bluetooth MIDI controllers: scan, add (connect + remember), forget. The pedal reconnects them by itself;
 * - the MIDI map: what each Program Change / Control Change does (presets, scenes, blocks, parameters, ...).
 *   The pedal's own browser (MIDI tab) edits the same map;
 * - the last message the pedal received, to see what a button sends.
 * Everything is saved on the pedal.
 */
@Composable
fun MidiScreen(s: PedalState, vm: PedalViewModel, onClose: () -> Unit) {
    val m = s.midi
    val busy = m.busy != null
    var editing by remember { mutableStateOf<Editing?>(null) }
    var forget by remember { mutableStateOf<Pair<String, String>?>(null) }   // mac, name
    var resetAsk by remember { mutableStateOf(false) }

    BackHandler(onBack = onClose)
    LaunchedEffect(Unit) { vm.midiRefresh() }
    // the pedal reports every PC / CC while we watch (it stops by itself after 2 minutes: renew)
    // while a rule is open, buttons only report (learn): that lasts 20 s on the pedal, so renew it sooner
    val learning = editing != null && m.rev != null
    LaunchedEffect(learning) {
        while (true) {
            vm.midiWatch(true, learn = learning)
            delay(if (learning) 8_000 else 60_000)
        }
    }
    DisposableEffect(Unit) { onDispose { vm.midiWatch(false) } }
    m.result?.let { r ->
        LaunchedEffect(r) {
            delay(if (r.ok) 6000 else 12000)
            vm.clearMidiResult()
        }
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = onClose) { Text("‹ Back", color = Melon.sage) }
            Text("MIDI", color = Melon.cream, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
        }
        if (busy) {
            Row(Modifier.padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(Modifier.size(16.dp), color = Melon.lime, strokeWidth = 2.dp)
                Spacer(Modifier.width(8.dp))
                Text(m.busy ?: "", color = Melon.sage, fontSize = 14.sp)
            }
        }
        m.result?.let { r ->
            Text(
                r.msg, color = Melon.ground, fontSize = 14.sp,
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp)
                    .background(if (r.ok) Melon.lime else Melon.amber, RoundedCornerShape(6.dp))
                    .clickable { vm.clearMidiResult() }
                    .padding(10.dp),
            )
        }

        LazyColumn(Modifier.weight(1f)) {
            // ---- what the pedal hears
            item { Section("Last message") }
            item { LastMessage(s.midiIn) }

            item { Section("MIDI inputs now") }
            if (m.ports.isEmpty()) {
                item { Hint("No MIDI controller connected. Plug one in over USB, or add a Bluetooth one below.") }
            }
            items(m.ports, key = { "p-" + it.addr }) { p ->
                Row(Modifier.fillMaxWidth().padding(vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text("●", color = Melon.lime, fontSize = 12.sp)
                    Spacer(Modifier.width(8.dp))
                    Text(p.name, color = Melon.cream, fontSize = 15.sp, modifier = Modifier.weight(1f))
                    Text(if (p.bt) "Bluetooth" else "USB", color = Melon.sage, fontSize = 12.sp)
                }
            }

            // ---- the pedal's channel, MIDI OUT to the next pedals
            if (m.outs.isNotEmpty()) {
                item { Section("Channel and MIDI OUT") }
                item {
                    Picker("Channel", m.ch.toString(),
                           (0..16).map { it.toString() to if (it == 0) "Any" else "$it" }) { vm.setMidiChannel(it.toInt()) }
                    Picker("Send on to", m.out, m.outs) { vm.setMidiOut(it) }
                    if (m.out.isNotEmpty() && !m.outOk) Text(m.outWhy, color = Melon.amber, fontSize = 13.sp)
                    Hint(
                        when {
                            m.ch > 0 && m.out.isNotEmpty() ->
                                "The pedal reacts to channel ${m.ch} only. Messages on every other channel go out unchanged."
                            m.ch > 0 -> "The pedal reacts to channel ${m.ch} only."
                            else -> "The pedal reacts to every channel. Give it its own when other pedals share the controller."
                        }
                    )
                }
            }

            // ---- Bluetooth controllers
            item {
                Row(Modifier.fillMaxWidth().padding(top = 16.dp, bottom = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text("BLUETOOTH CONTROLLERS", color = Melon.sage, fontSize = 12.sp, letterSpacing = 2.sp,
                         modifier = Modifier.weight(1f))
                    OutlinedButton(onClick = { vm.midiScan() }, enabled = !busy && m.btAvailable) { Text("Scan") }
                }
            }
            if (!m.btAvailable) item { Text(m.btWhy, color = Melon.amber, fontSize = 13.sp) }
            if (m.saved.isEmpty()) {
                item {
                    Hint("Switch the controller on in Bluetooth MIDI mode, keep it close to the pedal and tap Scan. " +
                         "The phone app stays connected while the pedal talks to the controller.")
                }
            }
            items(m.saved, key = { "s-" + it.mac }) { d ->
                Row(
                    Modifier.fillMaxWidth().padding(vertical = 3.dp)
                        .background(if (d.connected) Melon.rind else Melon.surface, RoundedCornerShape(6.dp))
                        .padding(horizontal = 12.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(d.name.ifEmpty { d.mac }, color = Melon.cream, fontSize = 17.sp)
                        Text(
                            when {
                                d.connected && d.port != null -> "connected · MIDI ok"
                                d.connected -> "connected · no MIDI port (Bluetooth MIDI mode?)"
                                else -> "not connected · the pedal reconnects it when it's switched on"
                            },
                            color = if (d.connected && d.port != null) Melon.lime else Melon.sage, fontSize = 12.sp,
                        )
                    }
                    TextButton(onClick = { forget = d.mac to d.name.ifEmpty { d.mac } }, enabled = !busy) {
                        Text("Forget", color = Melon.sage)
                    }
                }
            }
            val found = m.found
            if (found != null) {
                item {
                    Text(
                        if (found.isEmpty()) "Nothing found. Is the controller on and in Bluetooth mode?" else "FOUND",
                        color = Melon.sage, fontSize = 12.sp, letterSpacing = if (found.isEmpty()) 0.sp else 2.sp,
                        modifier = Modifier.padding(top = 8.dp),
                    )
                }
                items(found, key = { "f-" + it.mac }) { f -> FoundRow(f, enabled = !busy) { vm.midiAdd(f.mac, f.name) } }
            }

            // ---- MIDI map
            item {
                Column(Modifier.padding(top = 16.dp)) {
                    Text("WHAT THE BUTTONS DO", color = Melon.sage, fontSize = 12.sp, letterSpacing = 2.sp)
                    Text(
                        "For every controller (USB and Bluetooth). The NexFoot's knobs stay the pedal's knobs; a " +
                            "Program Change without a rule follows the Program Change setting (Setup). Press a " +
                            "button on the controller to see what it sends under Last message.",
                        color = Melon.dim, fontSize = 12.sp,
                    )
                }
            }
            if (m.rules.isEmpty()) {
                item { Hint("No rules yet. Program Changes follow the Program Change setting on the Setup screen.") }
            }
            items(m.rules.indices.toList(), key = { "r$it-" + m.rules[it].hashCode() }) { i ->
                val r = m.rules[i]
                Row(
                    Modifier.fillMaxWidth().padding(vertical = 3.dp)
                        .background(Melon.surface, RoundedCornerShape(6.dp))
                        .clickable { editing = Editing(i, r) }
                        .padding(start = 12.dp, top = 8.dp, bottom = 8.dp, end = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(trigger(s, r), color = Melon.sage, fontSize = 13.sp)
                        Text("→ " + actionText(s, r), color = if (r.unused) Melon.dim else Melon.cream, fontSize = 16.sp,
                             maxLines = 1, overflow = TextOverflow.Ellipsis)
                        if (r.unused) {
                            Text(if (r.otherCh) "Not used: the pedal only listens to channel ${m.ch}"
                                 else "Not used: a rule above takes the same message", color = Melon.amber, fontSize = 12.sp)
                        }
                    }
                    TextButton(onClick = { vm.deleteMidiRule(i) }) {
                        Text("✕", color = Melon.sage, fontSize = 16.sp)
                    }
                }
            }
            item {
                Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Button(onClick = { editing = Editing(null, newRule(s.midiIn)) }) { Text("+ Add rule") }
                    Spacer(Modifier.weight(1f))
                    TextButton(onClick = { resetAsk = true }) { Text("Reset", color = Melon.sage) }
                }
            }

            // ---- what the pedal does without any rule
            if (m.builtin.isNotEmpty()) {
                item { Section("Built in") }
                item {
                    Hint("Always there, can't be edited here. What Program Changes without a rule do is set on the " +
                             "Setup screen (MIDI Program Change).")
                }
            }
            items(m.builtin) { b ->
                Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 5.dp)) {
                    Text(listOf(b.src, b.trigger).filter { it.isNotEmpty() }.joinToString(" · "),
                         color = Melon.dim, fontSize = 13.sp)
                    Text("→ " + b.text, color = Melon.sage, fontSize = 15.sp)
                }
            }
        }
    }

    editing?.let { e ->
        RuleDialog(
            s, vm, e.rule, isNew = e.index == null,
            onDismiss = { editing = null },
            onSave = { r ->
                vm.saveMidiRule(e.index, r)
                editing = null
            },
        )
    }
    forget?.let { (mac, name) ->
        AlertDialog(
            onDismissRequest = { forget = null },
            containerColor = Melon.surface,
            title = { Text("Forget $name?", color = Melon.cream) },
            text = { Text("The pedal disconnects it and won't reconnect it any more.", color = Melon.sage) },
            confirmButton = { Button(onClick = { vm.midiForget(mac); forget = null }) { Text("Forget") } },
            dismissButton = { TextButton(onClick = { forget = null }) { Text("Cancel") } },
        )
    }
    if (resetAsk) {
        AlertDialog(
            onDismissRequest = { resetAsk = false },
            containerColor = Melon.surface,
            title = { Text("Reset the MIDI map?", color = Melon.cream) },
            text = {
                Text("Removes all rules. Program Changes then follow the Program Change setting on the Setup screen.",
                     color = Melon.sage)
            },
            confirmButton = { Button(onClick = { vm.resetMidiRules(); resetAsk = false }) { Text("Reset") } },
            dismissButton = { TextButton(onClick = { resetAsk = false }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun Section(title: String) {
    Text(title.uppercase(), color = Melon.sage, fontSize = 12.sp, letterSpacing = 2.sp,
         modifier = Modifier.padding(top = 12.dp, bottom = 2.dp))
}

@Composable
private fun Hint(text: String) {
    Text(text, color = Melon.dim, fontSize = 13.sp, modifier = Modifier.padding(vertical = 4.dp))
}

@Composable
private fun LastMessage(m: MidiIn?) {
    Text(
        if (m == null) "Press a button on a controller: what it sends shows here."
        else listOf(
            if (m.type == "pc") "Program Change ${m.num}" else "CC ${m.num} = ${m.value}",
            "channel ${m.ch}",
            m.src.ifEmpty { "?" },
            if (m.own) "" else "not for this pedal",
        ).filter { it.isNotEmpty() }.joinToString(" · "),
        color = if (m == null) Melon.sage else Melon.lime, fontSize = 14.sp,
        modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp)
            .background(Melon.rind, RoundedCornerShape(6.dp)).padding(10.dp),
    )
}

@Composable
private fun FoundRow(f: MidiFound, enabled: Boolean, onAdd: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(vertical = 3.dp)
            .background(Melon.surface, RoundedCornerShape(6.dp))
            .clickable(enabled = enabled, onClick = onAdd)
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(f.name, color = if (f.midi) Melon.cream else Melon.dim, fontSize = 16.sp,
                 maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(
                listOfNotNull(if (f.midi) "Bluetooth MIDI" else "not a MIDI device?", f.rssi?.let { "$it dBm" })
                    .joinToString(" · "),
                color = if (f.midi) Melon.lime else Melon.dim, fontSize = 12.sp,
            )
        }
        Text("Add", color = if (enabled) Melon.lime else Melon.dim, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
    }
}

private fun trigger(s: PedalState, r: MidiRule): String {
    val what = if (r.type == "pc") "Program Change " + (if (r.num < 0) "any" else "${r.num}")
               else if (r.action in s.midi.ccOnly) "CC ${r.num}"
               else "CC ${r.num} · " + when (r.whenCc) { "release" -> "release"; "any" -> "every message"; else -> "press" }
    return listOfNotNull(what, if (r.ch > 0) "ch ${r.ch}" else null, r.src.ifEmpty { null }?.let { "from $it" })
        .joinToString(" · ")
}

private fun actionText(s: PedalState, r: MidiRule): String {
    val label = s.midi.actions.firstOrNull { it.first == r.action }?.second ?: r.action
    return when (r.action) {
        "preset" -> "$label ${slotText(s, r.slot)}"
        "scene" -> "$label ${"ABCD".getOrElse(r.slot) { '?' }}"
        else -> r.text.ifEmpty { label }
    }
}

private fun pluginName(s: PedalState, uri: String): String =
    (s.plugins.firstOrNull { it.uri == uri }?.name ?: uri.trimEnd('/').substringAfterLast('/')).removePrefix("Melon ")

private fun slotText(s: PedalState, slot: Int): String {
    val name = s.presets.getOrNull(slot)?.name
    return s.slotLabel(slot) + if (name != null) " $name" else " (empty)"
}

/** A new rule: from the last message the pedal received if there is one, else a CC 'next preset'. */
private fun newRule(last: MidiIn?): MidiRule = when {
    last == null -> MidiRule()
    last.type == "pc" -> MidiRule(type = "pc", num = last.num, action = "preset", slot = last.num.coerceIn(0, 23))
    else -> MidiRule(type = "cc", num = last.num, whenCc = "press", action = "preset_next")
}

@Composable
private fun RuleDialog(s: PedalState, vm: PedalViewModel, start: MidiRule, isNew: Boolean, onDismiss: () -> Unit, onSave: (MidiRule) -> Unit) {
    var r by remember { mutableStateOf(start) }
    var numText by remember { mutableStateOf(if (start.num < 0) "" else start.num.toString()) }
    val anyProgram = r.type == "pc" && r.num < 0
    val num = numText.toIntOrNull()
    val numOk = anyProgram || (num != null && num in 0..127)
    val m = s.midi
    val actions = m.actions.ifEmpty { listOf("preset_next" to "Next preset") }
        .filter { r.type == "cc" || it.first !in m.ccOnly }
    // older pedals (no action_info) only know these two
    val args = m.actionArgs[r.action] ?: when (r.action) {
        "preset" -> listOf(MidiArg("slot", "preset", "Preset"))
        "scene" -> listOf(MidiArg("slot", "scene", "Scene"))
        else -> emptyList()
    }
    val needsPlugin = args.any { it.kind == "plugin" }
    val needsParam = args.any { it.kind == "param" }
    val complete = (!needsPlugin || r.plugin.isNotEmpty()) && (!needsParam || r.param.isNotEmpty()) &&
        (r.action != "param_toggle" || r.lo != r.hi)

    // learn: a button pressed on the controller fills in the message (the pedal does nothing with it meanwhile)
    val learn = m.rev != null
    val firstSeq = remember { s.midiIn?.seq ?: 0L }
    var learned by remember { mutableStateOf(false) }
    LaunchedEffect(s.midiIn?.seq) {
        val msg = s.midiIn
        if (!learn || msg == null || msg.seq <= firstSeq || !msg.own) return@LaunchedEffect
        // the release of another button
        if (learned && msg.type == "cc" && msg.value < 64 && msg.num != r.num) return@LaunchedEffect
        learned = true
        r = withType(r, msg.type, m.ccOnly).copy(
            num = msg.num, ch = if (r.ch > 0) msg.ch else 0, src = if (r.src.isNotEmpty()) msg.src else "")
        numText = msg.num.toString()
    }
    LaunchedEffect(r.plugin, needsParam) {
        if (needsParam && r.plugin.isNotEmpty() && r.plugin !in m.params) vm.midiParams(r.plugin)
    }
    val sources = (listOf("" to "Any controller") +
        (s.midi.ports.map { it.name } + s.midi.saved.map { it.name } + listOf(r.src))
            .filter { it.isNotBlank() }.distinct().map { it to it })

    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Melon.surface,
        title = { Text(if (isNew) "New rule" else "Edit rule", color = Melon.cream) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                if (learn) {
                    Text(
                        if (learned) "Learned from ${s.midiIn?.src?.ifEmpty { null } ?: "the controller"}"
                        else "Press a button or move a pedal on your controller to fill this in",
                        color = if (learned) Melon.lime else Melon.sage, fontSize = 13.sp,
                    )
                }
                s.midiIn?.takeIf { !learn }?.let { last ->
                    OutlinedButton(onClick = {
                        r = r.copy(type = last.type, num = last.num, ch = last.ch,
                                   src = last.src, whenCc = if (last.type == "cc") r.whenCc else "any")
                        numText = last.num.toString()
                    }) {
                        Text("Use last: " + (if (last.type == "pc") "PC ${last.num}" else "CC ${last.num}") +
                             " · ${last.src.ifEmpty { "?" }}", fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
                Chips("Message", listOf("pc" to "Program Change", "cc" to "Control Change"), r.type) { t ->
                    r = withType(r, t, m.ccOnly)
                    if (t == "cc" && numText.isEmpty()) numText = "0"
                }
                if (r.type == "pc") {
                    Chips("Program", listOf("any" to "Any", "one" to "One number"),
                          if (anyProgram) "any" else "one") { c ->
                        if (c == "any") {
                            r = r.copy(num = -1)
                            numText = ""
                        } else {
                            r = r.copy(num = num ?: 0)
                            if (numText.isEmpty()) numText = "0"
                        }
                    }
                }
                if (!anyProgram) {
                    OutlinedTextField(
                        value = numText,
                        onValueChange = { t ->
                            numText = t.filter { it.isDigit() }.take(3)
                            numText.toIntOrNull()?.let { v -> r = r.copy(num = v) }
                        },
                        label = { Text(if (r.type == "pc") "Program number (0-127)" else "CC number (0-127)") },
                        singleLine = true, isError = !numOk,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    )
                }
                if (r.type == "cc" && r.action !in m.ccOnly) {
                    Chips("When", listOf("press" to "Press", "release" to "Release", "any" to "Every msg"), r.whenCc) {
                        r = r.copy(whenCc = it)
                    }
                    Text(
                        "Press = value goes to 64 or more. Every msg = for latching switches that send 127 / 0 " +
                            "on alternate presses.",
                        color = Melon.dim, fontSize = 11.sp,
                    )
                }
                Picker("Channel", r.ch.toString(), listOf("0" to "Any") + (1..16).map { "$it" to "$it" }) {
                    r = r.copy(ch = it.toInt())
                }
                Picker("Does", r.action, actions) {
                    val wantsPlugin = m.actionArgs[it].orEmpty().any { a -> a.key == "plugin" }
                    r = r.copy(
                        action = it, slot = 0, lo = 0, hi = 100, param = "",
                        plugin = if (wantsPlugin) r.plugin.ifEmpty { s.chain.firstOrNull()?.uri ?: "" } else "",
                        whenCc = if (r.type == "pc" || it in m.ccOnly) "any"
                                 else if (r.action in m.ccOnly) "press" else r.whenCc,
                    )
                }
                for (a in args) {
                    when (a.kind) {
                        "preset" -> Picker(a.label, r.slot.toString(), (0 until m.slots).map { "$it" to slotText(s, it) }) {
                            r = r.copy(slot = it.toInt())
                        }
                        "scene" -> Chips(a.label, (0 until 4).map { "$it" to "ABCD"[it].toString() }, r.slot.toString()) {
                            r = r.copy(slot = it.toInt())
                        }
                        "knob" -> Chips(a.label, (0 until 4).map { "$it" to "${it + 1}" }, r.slot.toString()) {
                            r = r.copy(slot = it.toInt())
                        }
                        "plugin" -> Picker(a.label, r.plugin, pluginOptions(s, r.plugin)) {
                            r = r.copy(plugin = it, param = "")
                        }
                        "block" -> Picker(
                            a.label, r.plugin.ifEmpty { "#${r.slot}" },
                            (0 until 10).map { n ->
                                "#$n" to "Position ${n + 1}" + (s.chain.getOrNull(n)?.let { " (now ${pluginName(s, it.uri)})" } ?: "")
                            } + pluginOptions(s, r.plugin),
                        ) {
                            r = if (it.startsWith("#")) r.copy(plugin = "", slot = it.drop(1).toInt())
                                else r.copy(plugin = it, slot = 0)
                        }
                        "param" -> Picker(
                            a.label, r.param,
                            m.params[r.plugin] ?: listOfNotNull(r.param.ifEmpty { null }?.let { it to it.substringAfterLast(':') }),
                            empty = if (r.plugin.isEmpty()) "Choose a plugin first" else "Choose…",
                        ) { r = r.copy(param = it) }
                        "percent" -> {
                            val v = if (a.key == "lo") r.lo else r.hi
                            Text("${a.label} $v%", color = Melon.sage, fontSize = 13.sp)
                            Slider(
                                value = v.toFloat(), valueRange = 0f..100f,
                                onValueChange = { x ->
                                    val n = x.roundToInt()
                                    r = if (a.key == "lo") r.copy(lo = n) else r.copy(hi = n)
                                },
                            )
                        }
                    }
                }
                if (r.action in m.ccOnly && needsParam) {
                    Text("The parameter follows the pedal from the first value (heel) to the second (toe). " +
                             "Set From higher than To to reverse it.", color = Melon.dim, fontSize = 11.sp)
                }
                Picker("From", r.src, sources) { r = r.copy(src = it) }
            }
        },
        confirmButton = {
            Button(
                onClick = { onSave(if (anyProgram) r.copy(num = -1) else r.copy(num = num ?: 0)) },
                enabled = numOk && complete,
            ) { Text("Save") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

/** The rule with another message type; what doesn't fit it any more goes back to a default. */
private fun withType(r: MidiRule, type: String, ccOnly: Set<String>): MidiRule {
    if (type == r.type) return r
    val action = if (type == "pc" && r.action in ccOnly) "preset_next" else r.action
    return r.copy(
        type = type, action = action, whenCc = if (type == "cc") "press" else "any",
        num = if (type == "cc" && r.num < 0) 0 else r.num,
        plugin = if (action == r.action) r.plugin else "", param = if (action == r.action) r.param else "",
    )
}

/** Plugins to choose from: the ones in the chain now first, then all the others. */
private fun pluginOptions(s: PedalState, current: String): List<Pair<String, String>> =
    (s.chain.map { it.uri } + listOf(current) + s.plugins.map { it.uri })
        .filter { it.isNotEmpty() }.distinct().map { it to pluginName(s, it) }

@Composable
private fun Chips(label: String, options: List<Pair<String, String>>, selected: String, onPick: (String) -> Unit) {
    Column {
        Text(label, color = Melon.sage, fontSize = 13.sp)
        Row(Modifier.fillMaxWidth().padding(top = 3.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            for ((id, text) in options) {
                val on = id == selected
                Text(
                    text, color = if (on) Melon.ground else Melon.cream, fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center, maxLines = 1,
                    modifier = Modifier.weight(1f)
                        .background(if (on) Melon.lime else Melon.surfaceHigh, RoundedCornerShape(6.dp))
                        .clickable(enabled = !on) { onPick(id) }
                        .padding(vertical = 8.dp),
                )
            }
        }
    }
}

@Composable
private fun Picker(label: String, current: String, options: List<Pair<String, String>>, empty: String = "",
                   onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().padding(vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, color = Melon.sage, fontSize = 13.sp, modifier = Modifier.width(76.dp))
        Box(Modifier.weight(1f)) {
            Text(
                (options.firstOrNull { it.first == current }?.second ?: current.ifEmpty { empty }) + "  ▾",
                color = Melon.cream, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.fillMaxWidth()
                    .background(Melon.surfaceHigh, RoundedCornerShape(6.dp))
                    .clickable { open = true }
                    .padding(10.dp),
            )
            DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                for ((id, text) in options) {
                    DropdownMenuItem(text = { Text(text) }, onClick = { onPick(id); open = false })
                }
            }
        }
    }
}
