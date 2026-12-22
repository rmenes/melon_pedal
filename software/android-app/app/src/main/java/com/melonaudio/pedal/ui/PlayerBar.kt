package com.melonaudio.pedal.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.melonaudio.pedal.data.PlayerState
import kotlinx.coroutines.delay
import kotlin.math.roundToInt

/** Seconds into the take now: counted on from the pedal's last ev "player" (wraps in a loop). */
@Composable
private fun playerPos(p: PlayerState): Float {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(p.playing, p.receivedAt) {
        while (p.playing) {
            now = System.currentTimeMillis()
            delay(250)
        }
    }
    if (!p.playing) return 0f
    val t = p.pos + (now - p.receivedAt) / 1000f
    val len = p.seconds ?: return t
    return if (p.playMode == "loop" && len > 0f) t % len else t.coerceAtMost(len)
}

private fun clock(secs: Float) = secs.toInt().let { "${it / 60}:${"%02d".format(it % 60)}" }

/** Play button beside REC on the main screen: ▶ plays the take chosen in Recordings, ■ + time stops it. */
@Composable
fun PlayChip(p: PlayerState, onToggle: () -> Unit) {
    val pos = playerPos(p)
    Row(
        Modifier.fillMaxHeight()
            .background(if (p.playing) Melon.lime.copy(alpha = 0.18f) else Melon.surface, RoundedCornerShape(6.dp))
            .border(1.dp, if (p.playing) Melon.lime else Melon.line, RoundedCornerShape(6.dp))
            .clickable(onClick = onToggle)
            .padding(horizontal = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(if (p.playing) "■" else "▶", color = Melon.lime, fontSize = 13.sp)
        Spacer(Modifier.width(6.dp))
        Text(
            if (p.playing) clock(pos) else if (p.mode == "loop") "LOOP" else "ONCE",
            color = Melon.cream, fontSize = 13.sp, fontWeight = FontWeight.SemiBold,
        )
    }
}

/**
 * The Melon Player block (looper) on the Recordings screen: its take, once / loop, play / stop and level
 * (the same knobs as on the Sound tab). A take is chosen with ▶ on its row.
 */
@Composable
fun PlayerPanel(
    p: PlayerState, onToggle: () -> Unit, onMode: (String) -> Unit, onLevel: (Float) -> Unit,
) {
    val pos = playerPos(p)
    Column(
        Modifier.fillMaxWidth().padding(top = 8.dp)
            .background(Melon.surface, RoundedCornerShape(8.dp))
            .border(1.dp, if (p.playing) Melon.lime else Melon.line, RoundedCornerShape(8.dp))
            .padding(12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Player", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
                Text(
                    when {
                        !p.available -> p.error.ifEmpty { "Add the Melon Player block to the chain (Plugins)" }
                        p.file == null -> "Tap ▶ on a take to load it into the Player block and play it"
                        p.playing -> "${p.file} · ${clock(pos)}${p.seconds?.let { " / ${clock(it)}" } ?: ""}" +
                            if (p.playMode == "loop") " · looping" else " · once"
                        p.seconds == null -> "${p.file} · loading…"
                        else -> "${p.file} · ${clock(p.seconds)}" + if (p.cut) " (first 5 min)" else ""
                    },
                    color = Melon.sage, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
            }
            Box(
                Modifier.height(40.dp).width(64.dp)
                    .background(if (p.file != null) Melon.lime else Melon.line, RoundedCornerShape(6.dp))
                    .clickable(enabled = p.file != null && p.available, onClick = onToggle),
                contentAlignment = Alignment.Center,
            ) { Text(if (p.playing) "■" else "▶", color = Melon.ground, fontSize = 18.sp, fontWeight = FontWeight.Bold) }
        }
        Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            for ((mode, label) in listOf("once" to "Play once", "loop" to "Loop")) {
                val on = p.mode == mode
                Box(
                    Modifier.weight(1f).height(34.dp)
                        .background(if (on) Melon.lime else Melon.ground, RoundedCornerShape(6.dp))
                        .clickable { onMode(mode) },
                    contentAlignment = Alignment.Center,
                ) { Text(label, color = if (on) Melon.ground else Melon.sage, fontSize = 13.sp) }
            }
        }
        var level by remember(p.level) { mutableFloatStateOf(p.level) }
        Row(Modifier.padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("Level", color = Melon.cream, fontSize = 14.sp)
            Slider(
                value = level, onValueChange = { level = (it * 2).roundToInt() / 2f },
                onValueChangeFinished = { onLevel(level) },
                valueRange = -40f..6f, modifier = Modifier.weight(1f).padding(horizontal = 8.dp),
                colors = SliderDefaults.colors(
                    thumbColor = Melon.lime, activeTrackColor = Melon.lime, inactiveTrackColor = Melon.line,
                ),
            )
            Text("%+.1f dB".format(level), color = Melon.lime, fontSize = 13.sp)
        }
        Text(
            "On the pedal: set a footswitch to Player in Setup › Footswitches, or a MIDI button to a Player " +
                "action. These are the Melon Player block's knobs: it is also on the Sound tab and the pedal's LCD.",
            color = Melon.dim, fontSize = 11.sp,
        )
        if (p.available && p.error.isNotEmpty()) Text(p.error, color = Melon.amber, fontSize = 12.sp)
    }
}
