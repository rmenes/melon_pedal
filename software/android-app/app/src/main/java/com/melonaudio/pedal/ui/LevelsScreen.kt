package com.melonaudio.pedal.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.melonaudio.pedal.PedalViewModel
import com.melonaudio.pedal.data.LevelCheck
import com.melonaudio.pedal.data.PedalState
import kotlinx.coroutines.delay
import kotlin.math.abs
import kotlin.math.roundToInt

private const val METER_MIN = -48f      // dBFS at the left end of a meter

/** Peak colour, like the pedal's LCD: grey too low, lime fine, amber hot, red clipping. */
private fun peakColour(db: Float?): Color = when {
    db == null || db < -24f -> Melon.line
    db >= -1f -> Melon.bypass
    db > -6f -> Melon.amber
    else -> Melon.lime
}

private fun fmtDb(db: Float?): String = when {
    db == null -> "–"
    db <= -100f -> "−∞"
    else -> "%.0f".format(db)
}

/**
 * Input and output levels (melon_pedald/level_meter.py, measured by melon-mix):
 * - live IN / OUT peak meters (target zone for the input: -12 to -6 dBFS peaks when playing hard);
 * - level check: 10 s of hard playing -> how much to turn the interface's gain, output clipping, and how much
 *   louder or quieter this sound is than the dry guitar, with a button that sets the preset level to match;
 * - the preset level (saved with the preset), and the IN / OUT meter on the pedal's LCD.
 */
@Composable
fun LevelsScreen(s: PedalState, vm: PedalViewModel, onClose: () -> Unit) {
    val ls = s.levelState
    val live = s.live
    BackHandler(onBack = onClose)
    LaunchedEffect(Unit) {
        while (true) {
            vm.levelWatch(true)
            delay(60_000)
        }
    }
    DisposableEffect(Unit) { onDispose { vm.levelWatch(false) } }

    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = onClose) { Text("‹ Back", color = Melon.sage) }
            Text("Levels", color = Melon.cream, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
        }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (!ls.available || ls.why.isNotEmpty()) {
                Text(
                    "Level meter: " + ls.why.ifEmpty { "not available" }, color = Melon.ground, fontSize = 14.sp,
                    modifier = Modifier.fillMaxWidth().background(Melon.amber, RoundedCornerShape(6.dp)).padding(10.dp),
                )
            }

            // ---- live meters
            Card {
                Meter("IN", live?.inPeak, live?.inRms, target = true)
                Spacer(Modifier.height(10.dp))
                Meter("OUT", live?.outPeak, live?.outRms, target = false)
                Text(
                    "Peaks in dBFS (0 = the interface's maximum). The input's green zone is the target for your " +
                        "hardest playing: −12 to −6.",
                    color = Melon.dim, fontSize = 12.sp, modifier = Modifier.padding(top = 8.dp),
                )
            }

            // ---- level check
            Card {
                Text("Level check", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
                if (ls.checking) {
                    Row(Modifier.padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                        CircularProgressIndicator(Modifier.size(18.dp), color = Melon.lime, strokeWidth = 2.dp)
                        Spacer(Modifier.width(10.dp))
                        Text(
                            "Play your hardest" + (live?.checking?.let { " · ${it.roundToInt()} s" } ?: "…"),
                            color = Melon.lime, fontSize = 15.sp, modifier = Modifier.weight(1f),
                        )
                        TextButton(onClick = { vm.levelCancel() }) { Text("Cancel", color = Melon.sage) }
                    }
                } else {
                    Text(
                        "Switch the effect on, press Check and play your loudest for 10 seconds (hard chords, " +
                            "digging in). The pedal judges the input gain, checks the output and compares this sound " +
                            "with your dry guitar.",
                        color = Melon.dim, fontSize = 13.sp, modifier = Modifier.padding(vertical = 6.dp),
                    )
                    Button(onClick = { vm.levelCheck() }, enabled = ls.available) { Text("Check levels") }
                }
                s.levelCheck?.let { r -> CheckResult(r, ls.namCalibrated, onMatch = { vm.setLevel(it) }) }
            }

            // ---- preset level
            Card {
                LevelSlider(ls.level, enabled = ls.available, onSet = { vm.setLevel(it) })
                Text(
                    "Saved with the preset (save it to keep a change). Bypass always plays the dry guitar at 0 dB, so " +
                        "set the interface's output knob and the amp once with the pedal in bypass.",
                    color = Melon.dim, fontSize = 12.sp,
                )
            }

            // ---- LCD meter
            Card {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Meter on the pedal's screen", color = Melon.cream, fontSize = 16.sp)
                        Text("IN / OUT bars in the LCD header (until the pedal restarts)", color = Melon.dim, fontSize = 12.sp)
                    }
                    Switch(
                        checked = ls.lcd, onCheckedChange = { vm.levelLcd(it) }, enabled = ls.available,
                        colors = SwitchDefaults.colors(checkedThumbColor = Melon.ground, checkedTrackColor = Melon.lime),
                    )
                }
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
private fun Card(content: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth().background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp)) { content() }
}

/** A horizontal meter, METER_MIN..0 dBFS: peak bar, a thin RMS mark, and (input) the -12..-6 target zone. */
@Composable
private fun Meter(label: String, peak: Float?, rms: Float?, target: Boolean) {
    fun frac(db: Float?) = if (db == null) 0f else ((db - METER_MIN) / -METER_MIN).coerceIn(0f, 1f)
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(label, color = Melon.sage, fontSize = 13.sp, modifier = Modifier.width(40.dp))
        BoxWithConstraints(Modifier.weight(1f).height(18.dp).background(Melon.ground, RoundedCornerShape(4.dp))) {
            val w = maxWidth
            if (target) {
                Box(
                    Modifier.offset(x = w * frac(-12f)).width(w * (frac(-6f) - frac(-12f))).fillMaxHeight()
                        .background(Melon.rind),
                )
            }
            Box(
                Modifier.width(w * frac(peak)).fillMaxHeight()
                    .background(peakColour(peak), RoundedCornerShape(4.dp)),
            )
            if (rms != null && rms > METER_MIN) {
                Box(Modifier.offset(x = w * frac(rms)).width(2.dp).fillMaxHeight().background(Melon.cream))
            }
        }
        Text(fmtDb(peak), color = Melon.cream, fontSize = 14.sp, modifier = Modifier.width(44.dp).padding(start = 8.dp))
    }
}

@Composable
private fun CheckResult(r: LevelCheck, namCalibrated: Boolean, onMatch: (Float) -> Unit) {
    val good = r.verdict == "good"
    Column(Modifier.padding(top = 10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(
            r.msg, color = Melon.ground, fontSize = 14.sp,
            modifier = Modifier.fillMaxWidth()
                .background(if (good) Melon.lime else Melon.amber, RoundedCornerShape(6.dp)).padding(10.dp),
        )
        Text(
            "Input peaks ${fmtDb(r.inPeak)} dBFS · output peaks ${fmtDb(r.outPeak)} dBFS · playing ${"%.0f".format(r.playing)} s",
            color = Melon.sage, fontSize = 12.sp,
        )
        if (r.outMsg.isNotEmpty()) Text(r.outMsg, color = Melon.amber, fontSize = 13.sp)
        if (r.matchMsg.isNotEmpty()) Text(r.matchMsg, color = Melon.cream, fontSize = 14.sp)
        val m = r.matchDb
        val d = r.diffDb
        if (m != null && d != null && abs(d) >= 1f) {
            OutlinedButton(onClick = { onMatch(m) }) { Text("Set preset level to %+.1f dB".format(m)) }
        }
        if (!good && namCalibrated && r.verdict != "none") {
            Text(
                "Tip: if your NAM captures sound right, you can also leave the interface gain where INPUT_DBU was " +
                    "measured and only watch for clipping.",
                color = Melon.dim, fontSize = 12.sp,
            )
        }
    }
}

@Composable
private fun LevelSlider(level: Float, enabled: Boolean, onSet: (Float) -> Unit) {
    var v by remember(level) { mutableFloatStateOf(level) }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text("Preset level", color = Melon.cream, fontSize = 16.sp, modifier = Modifier.weight(1f))
        Text("%+.1f dB".format(v), color = Melon.lime, fontSize = 16.sp)
        TextButton(onClick = { v = 0f; onSet(0f) }, enabled = enabled && abs(v) > 0.01f) { Text("0 dB", color = Melon.sage) }
    }
    Slider(
        value = v, valueRange = -24f..12f, enabled = enabled,
        onValueChange = { n -> v = (n * 2f).roundToInt() / 2f },
        onValueChangeFinished = { onSet(v) },
        colors = SliderDefaults.colors(thumbColor = Melon.lime, activeTrackColor = Melon.lime, inactiveTrackColor = Melon.line),
    )
}
