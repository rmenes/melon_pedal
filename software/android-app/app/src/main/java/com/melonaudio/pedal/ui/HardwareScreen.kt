package com.melonaudio.pedal.ui

import androidx.activity.compose.BackHandler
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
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
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.melonaudio.pedal.PedalViewModel
import com.melonaudio.pedal.data.HardwareState
import com.melonaudio.pedal.data.HwInput
import com.melonaudio.pedal.data.KnobMap
import com.melonaudio.pedal.data.PedalState
import kotlinx.coroutines.delay

/**
 * The pedal's own hardware (melon_pedald/hardware.py):
 * - flip the LCD picture 180° (a screen mounted the other way up);
 * - the screen's colour theme and boot animation, one per melon (ThemeCard.kt);
 * - which physical encoder turns / presses each knob 1-4, and its direction. "Learn": turn the knob
 *   one click clockwise, then press it; the pedal reports which encoder that was.
 * Everything is saved on the pedal.
 */
@Composable
fun HardwareScreen(
    s: PedalState, vm: PedalViewModel, onMidi: (() -> Unit)? = null, onLevels: (() -> Unit)? = null,
    onClose: () -> Unit,
) {
    val h = s.hardware
    var learning by remember { mutableStateOf<Int?>(null) }        // knob being learned (0-3)
    var learnStep by remember { mutableStateOf("turn") }            // "turn", then "press"
    var lastSeen by remember { mutableStateOf(s.hwInput?.seq ?: 0L) } // events from before are ignored

    BackHandler {
        if (learning != null) {
            learning = null
        } else {
            onClose()
        }
    }
    LaunchedEffect(Unit) { vm.hwRefresh() }
    // the pedal reports encoder events while we watch (it stops by itself after 2 minutes: renew);
    // while learning, the encoders only report and don't change the sound
    LaunchedEffect(learning) {
        while (true) {
            vm.hwWatch(true, learn = learning != null)
            delay(60_000)
        }
    }
    DisposableEffect(Unit) { onDispose { vm.hwWatch(false) } }

    val input = s.hwInput
    LaunchedEffect(input?.seq) {
        val ev = input ?: return@LaunchedEffect
        if (ev.seq <= lastSeen) return@LaunchedEffect
        lastSeen = ev.seq
        val k = learning ?: return@LaunchedEffect
        if (learnStep == "turn" && ev.kind == "turn") {
            vm.setKnob(k, turn = ev.enc, reverse = ev.dir < 0)      // turned clockwise: counting down = reversed
            learnStep = "press"
        } else if (learnStep == "press" && ev.kind == "press") {
            vm.setKnob(k, press = ev.enc)
            learning = null
        }
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = onClose) { Text("‹ Back", color = Melon.sage) }
            Text("Pedal setup", color = Melon.cream, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
        }
        if (h == null) {
            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(color = Melon.lime)
                Spacer(Modifier.width(10.dp))
                Text(
                    if (s.hwSupported) "Reading the pedal…" else "This pedal's software has no hardware settings yet.",
                    color = Melon.sage,
                )
            }
            return@Column
        }
        LazyColumn(Modifier.weight(1f)) {
            onLevels?.let { open -> item { LevelsCard(s, open) } }
            onMidi?.let { open -> item { MidiControllersCard(s, open) } }
            if (s.webSupported) item { WebCard(s.web, vm) }
            item { ScreenCard(h) { vm.setFlip(it) } }
            if (h.theme != null && h.themes.isNotEmpty()) {
                item { ThemeCard(h, onPick = { vm.setTheme(it) }, onPreview = { vm.previewBoot() }, onGame = { vm.playGame(it) }) }
            }
            if (h.saver != null) {
                item {
                    ScreenSaverCard(
                        h,
                        onSaver = { vm.setScreenSaver(saver = it) },
                        onOff = { vm.setScreenSaver(screenOff = it) },
                        onShift = { vm.setScreenSaver(shift = it) },
                    )
                }
            }
            if (h.pc != null) item { MidiCard(h, onPc = { vm.setPc(it) }, onTrails = { vm.setTrails(it) }) }
            if (h.fs1 != null || h.fs2 != null) item { FootswitchCard(h) { n, mode -> vm.setFootswitch(n, mode) } }
            item {
                Column {                      // several views in one list item: stack them, don't overlap
                    Text(
                        "KNOBS", color = Melon.sage, fontSize = 12.sp, letterSpacing = 2.sp,
                        modifier = Modifier.padding(top = 16.dp, bottom = 2.dp),
                    )
                    Text(
                        "Knob 1-4 as numbered on the pedal's screen. If a knob moves the wrong parameter or turns " +
                            "the wrong way, tap Learn and follow the steps, or pick the encoder by hand.",
                        color = Melon.dim, fontSize = 12.sp,
                    )
                    if (!h.gpio) {
                        Text(
                            "The pedal's own knobs are not running (no GPIO): check the controller's log.",
                            color = Melon.amber, fontSize = 13.sp, modifier = Modifier.padding(top = 6.dp),
                        )
                    }
                    LastInput(input)
                }
            }
            items(h.knobs.indices.toList(), key = { "knob$it" }) { k ->
                KnobCard(
                    k = k, m = h.knobs[k], h = h,
                    learning = learning == k, step = learnStep,
                    onLearn = {
                        learnStep = "turn"
                        learning = if (learning == k) null else k
                    },
                    onTurn = { vm.setKnob(k, turn = it) },
                    onPress = { vm.setKnob(k, press = it) },
                    onReverse = { vm.setKnob(k, reverse = it) },
                )
            }
            item {
                TextButton(onClick = { learning = null; vm.resetHardware() }, modifier = Modifier.padding(vertical = 8.dp)) {
                    Text("Reset to the wiring guide (no flip, knob N = encoder N)", color = Melon.sage, fontSize = 13.sp)
                }
            }
        }
    }
}

/** Way into the Levels screen: input / output meters, level check, preset level. */
@Composable
private fun LevelsCard(s: PedalState, onOpen: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(bottom = 8.dp)
            .background(Melon.surface, RoundedCornerShape(8.dp))
            .clickable(onClick = onOpen)
            .padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text("Input & output levels", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
            Text(
                "Meters · level check · preset level " + "%+.1f dB".format(s.levelState.level),
                color = Melon.dim, fontSize = 12.sp,
            )
        }
        Text("›", color = Melon.lime, fontSize = 24.sp)
    }
}

/** Way into the MIDI screen: controllers (USB / Bluetooth) and what their buttons do. */
@Composable
private fun MidiControllersCard(s: PedalState, onOpen: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(bottom = 8.dp)
            .background(Melon.surface, RoundedCornerShape(8.dp))
            .clickable(onClick = onOpen)
            .padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text("MIDI controllers", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
            val n = s.midi.ports.size
            Text(
                (if (n == 0) "None connected" else "$n connected") +
                    " · Bluetooth pairing · what PC / CC messages do",
                color = Melon.dim, fontSize = 12.sp,
            )
        }
        Text("›", color = Melon.lime, fontSize = 24.sp)
    }
}

@Composable
private fun ScreenCard(h: HardwareState, onFlip: (Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text("Flip the screen 180°", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
            Text(
                "For a screen mounted the other way up. The pedal turns the picture; nothing to rewire.",
                color = Melon.dim, fontSize = 12.sp,
            )
        }
        Switch(
            checked = h.flip, onCheckedChange = onFlip,
            colors = SwitchDefaults.colors(checkedThumbColor = Melon.ground, checkedTrackColor = Melon.lime),
        )
    }
}

@Composable
private fun LastInput(input: HwInput?) {
    val text = when {
        input == null -> "Turn or press a knob on the pedal: its encoder shows here."
        input.kind == "press" -> "Last: encoder ${input.enc + 1} pressed"
        else -> "Last: encoder ${input.enc + 1} turned " + if (input.dir > 0) "clockwise ↻" else "counter-clockwise ↺"
    }
    Text(
        text, color = if (input == null) Melon.sage else Melon.lime, fontSize = 14.sp,
        modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp)
            .background(Melon.rind, RoundedCornerShape(6.dp)).padding(10.dp),
    )
}

@Composable
private fun KnobCard(
    k: Int, m: KnobMap, h: HardwareState, learning: Boolean, step: String,
    onLearn: () -> Unit, onTurn: (Int) -> Unit, onPress: (Int) -> Unit, onReverse: (Boolean) -> Unit,
) {
    Column(
        Modifier.fillMaxWidth().padding(vertical = 4.dp)
            .background(Melon.surface, RoundedCornerShape(8.dp))
            .then(if (learning) Modifier.border(2.dp, Melon.amber, RoundedCornerShape(8.dp)) else Modifier)
            .padding(12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Knob ${k + 1}", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold,
                 modifier = Modifier.weight(1f))
            TextButton(onClick = onLearn) {
                Text(if (learning) "Cancel" else "Learn", color = if (learning) Melon.amber else Melon.lime)
            }
        }
        if (learning) {
            Text(
                if (step == "turn") "Turn knob ${k + 1} on the pedal one click CLOCKWISE…"
                else "Now press knob ${k + 1}…",
                color = Melon.amber, fontSize = 15.sp, fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(bottom = 6.dp),
            )
        }
        EncoderRow("Turn", m.turn, h.encoders, onTurn)
        EncoderRow("Press", m.press, h.encoders, onPress)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Reverse direction", color = Melon.cream, fontSize = 14.sp, modifier = Modifier.weight(1f))
            Switch(
                checked = m.reverse, onCheckedChange = onReverse,
                colors = SwitchDefaults.colors(checkedThumbColor = Melon.ground, checkedTrackColor = Melon.lime),
            )
        }
        val sameTurn = h.knobs.indices.filter { it != k && h.knobs[it].turn == m.turn }
        val samePress = h.knobs.indices.filter { it != k && h.knobs[it].press == m.press }
        if (sameTurn.isNotEmpty() || samePress.isNotEmpty()) {
            val parts = mutableListOf<String>()
            if (sameTurn.isNotEmpty()) parts += "encoder ${m.turn + 1} also turns knob ${sameTurn.joinToString { "${it + 1}" }}"
            if (samePress.isNotEmpty()) parts += "encoder ${m.press + 1} also presses knob ${samePress.joinToString { "${it + 1}" }}"
            Text(parts.joinToString("; ").replaceFirstChar { it.uppercase() }, color = Melon.amber, fontSize = 12.sp)
        }
    }
}

@Composable
private fun EncoderRow(label: String, selected: Int, count: Int, onPick: (Int) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, color = Melon.sage, fontSize = 14.sp, modifier = Modifier.width(52.dp))
        Row(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            for (e in 0 until count) {
                val on = e == selected
                Text(
                    "Enc ${e + 1}", color = if (on) Melon.ground else Melon.cream, fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center,
                    modifier = Modifier.weight(1f)
                        .background(if (on) Melon.lime else Melon.surfaceHigh, RoundedCornerShape(6.dp))
                        .clickable(enabled = !on) { onPick(e) }
                        .padding(vertical = 8.dp),
                )
            }
        }
    }
}

/** LCD screen protection against image retention: screen saver, panel off, pixel shift (hardware.py). */
@Composable
private fun ScreenSaverCard(h: HardwareState, onSaver: (Int) -> Unit, onOff: (Int) -> Unit, onShift: (Boolean) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = 10.dp).background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp)) {
        Text("Screen saver", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
        Text(
            "Keeps the pedal's screen from holding a picture (image retention). With no knob, footswitch, MIDI, " +
                "app or pad input for a while, a slice drifts over black; later the screen turns off. " +
                "The first knob turn or press only wakes it; the footswitch always works.",
            color = Melon.dim, fontSize = 12.sp,
        )
        Text("Screen saver after", color = Melon.cream, fontSize = 15.sp, modifier = Modifier.padding(top = 10.dp))
        Choices(listOf(0 to "Off", 2 to "2 min", 5 to "5 min", 10 to "10 min", 30 to "30 min"), h.saver, onSaver)
        Text("Screen off after", color = Melon.cream, fontSize = 15.sp, modifier = Modifier.padding(top = 10.dp))
        Choices(listOf(0 to "Off", 15 to "15 min", 30 to "30 min", 60 to "60 min"), h.screenOff, onOff)
        if (h.shift != null) {
            Row(Modifier.fillMaxWidth().padding(top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Pixel shift", color = Melon.cream, fontSize = 16.sp)
                    Text("Moves the picture by a pixel every few minutes. You won't see it.", color = Melon.dim, fontSize = 12.sp)
                }
                Switch(
                    checked = h.shift, onCheckedChange = onShift,
                    colors = SwitchDefaults.colors(checkedThumbColor = Melon.ground, checkedTrackColor = Melon.lime),
                )
            }
        }
    }
}

/** What the footswitches do: footswitch 1 bypass or player, footswitch 2 scenes or player (looper). */
@Composable
private fun FootswitchCard(h: HardwareState, onSet: (Int, String) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = 10.dp).background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp)) {
        Text("Footswitches", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
        Text(
            "Player = press plays the take chosen in Recordings (once or in a loop), press again stops it.",
            color = Melon.dim, fontSize = 12.sp,
        )
        h.fs1?.let { fs1 ->
            Choice(
                "Footswitch 1", if (fs1 == "player") "Press = play / stop · hold = tuner" else "Press = bypass · hold = tuner",
                listOf("bypass" to "Bypass", "player" to "Player"), fs1,
            ) { onSet(1, it) }
        }
        h.fs2?.let { fs2 ->
            Choice(
                "Footswitch 2 (two-switch lid)",
                if (fs2 == "player") "Press = play / stop · hold = once ↔ loop" else "Press = next scene · hold = previous scene",
                listOf("scenes" to "Scenes", "player" to "Player"), fs2,
            ) { onSet(2, it) }
        }
    }
}

@Composable
private fun Choices(options: List<Pair<Int, String>>, current: Int?, onPick: (Int) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        for ((value, label) in options) {
            val on = current == value
            Box(
                Modifier.weight(1f).height(36.dp)
                    .background(if (on) Melon.lime else Melon.ground, RoundedCornerShape(6.dp))
                    .clickable { onPick(value) },
                contentAlignment = Alignment.Center,
            ) { Text(label, color = if (on) Melon.ground else Melon.sage, fontSize = 13.sp, maxLines = 1) }
        }
    }
}

@Composable
private fun Choice(title: String, info: String, options: List<Pair<String, String>>, cur: String, onPick: (String) -> Unit) {
    Text(title, color = Melon.cream, fontSize = 16.sp, modifier = Modifier.padding(top = 12.dp))
    Text(info, color = Melon.dim, fontSize = 12.sp)
    Row(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        for ((mode, label) in options) {
            val on = cur == mode
            Box(
                Modifier.weight(1f).height(36.dp)
                    .background(if (on) Melon.lime else Melon.ground, RoundedCornerShape(6.dp))
                    .clickable { onPick(mode) },
                contentAlignment = Alignment.Center,
            ) { Text(label, color = if (on) Melon.ground else Melon.sage, fontSize = 13.sp) }
        }
    }
}

/** MIDI Program Change and trails (pedal 0.6). */
@Composable
private fun MidiCard(h: HardwareState, onPc: (String) -> Unit, onTrails: (Boolean) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = 10.dp).background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp)) {
        Text("MIDI Program Change", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
        Text(
            when (h.pc) {
                "plugin" -> "PC n loads plugin preset n of the selected block (0 = Default, 1-10 = factory, then yours)."
                "scene" -> "PC 0-3 recalls scene A-D (4-7 again A-D, and so on)."
                "off" -> "Program Change is ignored."
                else -> "PC n loads chain preset n + 1 (0-23); empty ones are skipped. A rule on the MIDI controllers screen takes priority."
            },
            color = Melon.dim, fontSize = 12.sp,
        )
        Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            for ((mode, label) in listOf("chain" to "Presets", "plugin" to "Plugin", "scene" to "Scenes", "off" to "Off")) {
                val on = h.pc == mode
                Box(
                    Modifier.weight(1f).height(36.dp)
                        .background(if (on) Melon.lime else Melon.ground, RoundedCornerShape(6.dp))
                        .clickable { onPc(mode) },
                    contentAlignment = Alignment.Center,
                ) { Text(label, color = if (on) Melon.ground else Melon.sage, fontSize = 13.sp) }
            }
        }
        if (h.trails != null) {
            Row(Modifier.fillMaxWidth().padding(top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Trails", color = Melon.cream, fontSize = 16.sp)
                    Text("A delay or reverb switched off lets its echoes ring out.", color = Melon.dim, fontSize = 12.sp)
                }
                Switch(
                    checked = h.trails, onCheckedChange = onTrails,
                    colors = SwitchDefaults.colors(checkedThumbColor = Melon.ground, checkedTrackColor = Melon.lime),
                )
            }
        }
    }
}
