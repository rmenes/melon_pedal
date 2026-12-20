package com.melonaudio.pedal.ui

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import com.melonaudio.pedal.data.RecState
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.clickable
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.melonaudio.pedal.PedalViewModel
import com.melonaudio.pedal.data.MissingFile
import com.melonaudio.pedal.data.PedalState
import com.melonaudio.pedal.data.ScenesState
import kotlinx.coroutines.delay
import java.util.Locale

/**
 * One compact line under the bypass button (pedal 0.6): record, scenes A-D, scene ramp / level, takes.
 *   ● / ■ 0:42   record what you hear (tap to start / stop)
 *   ▶ / ■ 0:12   the player's take (chosen in Recordings): play / stop
 *   A B C D      scenes: tap = recall, long press = save / rename / clear
 *   ⚙            scene change ramp and the level of the scene in use
 *   Takes ›      the recordings on the pedal
 * Scenes are left out on pedals without them, or when the chain is empty.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun PerformBar(s: PedalState, vm: PedalViewModel, onTakes: (() -> Unit)?) {
    val showScenes = s.scenesSupported && s.chain.isNotEmpty()
    val rec = s.rec
    val player = s.player?.takeIf { it.file != null && it.available }
    if (!showScenes && rec == null && player == null) return
    val sc = s.scenes ?: ScenesState(List(4) { null }, s.scene, 0f, s.dsp?.mix ?: false)
    var editing by remember { mutableStateOf<Int?>(null) }
    var settings by remember { mutableStateOf(false) }
    Row(
        Modifier.fillMaxWidth().padding(top = 8.dp).height(44.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        if (rec != null) RecChip(rec) { vm.setRec(it) }
        if (player != null) PlayChip(player) { vm.player(null) }
        if (showScenes) {
            for (i in 0 until 4) {
                val info = sc.list.getOrNull(i)
                val cur = sc.cur == i
                Box(
                    Modifier.weight(1f).fillMaxHeight()
                        .background(if (cur) Melon.lime else Melon.surface, RoundedCornerShape(6.dp))
                        .border(1.dp, if (info != null) Melon.lime else Melon.line, RoundedCornerShape(6.dp))
                        .combinedClickable(
                            onClick = { if (info != null) vm.recallScene(i) else editing = i },
                            onLongClick = { editing = i },
                        ),
                    contentAlignment = Alignment.Center,
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(
                            ScenesState.LETTERS[i].toString(), fontWeight = FontWeight.Bold, fontSize = 15.sp,
                            color = if (cur) Melon.ground else if (info != null) Melon.cream else Melon.dim,
                        )
                        if (!info?.name.isNullOrEmpty()) Text(
                            info!!.name, fontSize = 9.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                            color = if (cur) Melon.ground else Melon.sage,
                        )
                    }
                }
            }
            Box(
                Modifier.width(36.dp).fillMaxHeight().background(Melon.surface, RoundedCornerShape(6.dp))
                    .clickable { settings = true },
                contentAlignment = Alignment.Center,
            ) { Text("⚙", color = Melon.lime, fontSize = 18.sp) }
        } else {
            Spacer(Modifier.weight(1f))
        }
        if (onTakes != null && rec?.on != true) {
            Box(
                Modifier.fillMaxHeight().background(Melon.surface, RoundedCornerShape(6.dp)).clickable(onClick = onTakes)
                    .padding(horizontal = 8.dp),
                contentAlignment = Alignment.Center,
            ) { Text("Takes ›", color = Melon.lime, fontSize = 12.sp, maxLines = 1) }
        }
    }

    editing?.let { i ->
        SceneEditDialog(i, sc.list.getOrNull(i)?.name.orEmpty(), sc.list.getOrNull(i) != null,
            onDismiss = { editing = null },
            onSave = { name -> vm.saveScene(i, name); editing = null },
            onClear = { vm.clearScene(i); editing = null })
    }
    if (settings) SceneSettingsDialog(sc, onDismiss = { settings = false }, onRamp = vm::setSceneRamp, onTrim = vm::setSceneTrim)
}

/** Record button: ● to start, ■ + the running time while recording (red frame). */
@Composable
private fun RecChip(rec: RecState, onToggle: (Boolean) -> Unit) {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(rec.on, rec.receivedAt) {
        while (rec.on) {
            now = System.currentTimeMillis()
            delay(250)
        }
    }
    val secs = if (rec.on) (rec.elapsed + (now - rec.receivedAt) / 1000f).toInt().coerceAtLeast(0) else 0
    Row(
        Modifier.fillMaxHeight()
            .background(if (rec.on) Melon.bypass.copy(alpha = 0.18f) else Melon.surface, RoundedCornerShape(6.dp))
            .border(1.dp, if (rec.on) Melon.bypass else Melon.line, RoundedCornerShape(6.dp))
            .clickable(enabled = rec.available) { onToggle(!rec.on) }
            .padding(horizontal = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier.size(12.dp).background(
                if (rec.available) Melon.bypass else Melon.dim,
                if (rec.on) RoundedCornerShape(2.dp) else CircleShape,
            ),
        )
        Spacer(Modifier.width(6.dp))
        Text(
            if (rec.on) "${secs / 60}:${"%02d".format(secs % 60)}" else "REC",
            color = if (rec.available) Melon.cream else Melon.dim, fontSize = 13.sp, fontWeight = FontWeight.SemiBold,
        )
    }
}

@Composable
private fun SceneEditDialog(
    i: Int, name: String, used: Boolean, onDismiss: () -> Unit, onSave: (String) -> Unit, onClear: () -> Unit,
) {
    var text by remember { mutableStateOf(name) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Melon.surface,
        title = { Text("Scene ${ScenesState.LETTERS[i]}", color = Melon.cream) },
        text = {
            Column {
                Text(
                    "Saves every block's values and on/off as they are now. It is kept in the preset " +
                        "(tap a scene to recall it; on the pedal: footswitch 2, or MIDI Program Change in scene mode).",
                    color = Melon.sage, fontSize = 13.sp,
                )
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(text, { text = it.take(16) }, singleLine = true, label = { Text("Name (optional)") })
            }
        },
        confirmButton = { TextButton(onClick = { onSave(text) }) { Text(if (used) "Save over it" else "Save", color = Melon.lime) } },
        dismissButton = {
            Row {
                if (used) TextButton(onClick = onClear) { Text("Clear", color = Melon.amber) }
                TextButton(onClick = onDismiss) { Text("Cancel", color = Melon.sage) }
            }
        },
    )
}

@Composable
private fun SceneSettingsDialog(sc: ScenesState, onDismiss: () -> Unit, onRamp: (Float) -> Unit, onTrim: (Float) -> Unit) {
    var ramp by remember(sc.ramp) { mutableFloatStateOf(sc.ramp) }
    val curTrim = sc.cur?.let { sc.list.getOrNull(it)?.trim }
    var trim by remember(curTrim) { mutableFloatStateOf(curTrim ?: 0f) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Melon.surface,
        title = { Text("Scenes", color = Melon.cream) },
        text = {
            Column {
                Text("Change ramp: ${if (ramp < 0.05f) "at once" else String.format(Locale.US, "%.1f s", ramp)}", color = Melon.cream)
                Text("Values move smoothly to the new scene over this time.", color = Melon.dim, fontSize = 12.sp)
                Slider(
                    ramp, { ramp = (it * 10f).toInt() / 10f }, valueRange = 0f..10f,
                    onValueChangeFinished = { onRamp(ramp) },
                    colors = SliderDefaults.colors(thumbColor = Melon.lime, activeTrackColor = Melon.lime),
                )
                Spacer(Modifier.height(8.dp))
                if (sc.cur == null) {
                    Text("Level: recall or save a scene first", color = Melon.dim, fontSize = 13.sp)
                } else {
                    Text(
                        "Level of scene ${ScenesState.LETTERS[sc.cur]}: ${String.format(Locale.US, "%+.1f dB", trim)}",
                        color = Melon.cream,
                    )
                    if (!sc.mix) Text("Needs melon-mix on the pedal (software/melon-mix).", color = Melon.amber, fontSize = 12.sp)
                    Slider(
                        trim, { trim = (it * 2f).toInt() / 2f }, valueRange = -24f..12f,
                        onValueChangeFinished = { onTrim(trim) },
                        colors = SliderDefaults.colors(thumbColor = Melon.lime, activeTrackColor = Melon.lime),
                    )
                    Text("Save the scene or the preset to keep it.", color = Melon.dim, fontSize = 12.sp)
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Done", color = Melon.lime) } },
    )
}

/** "CLIP IN" / "CLIP OUT" for 1.5 s after the pedal reports a clip (ev "clip"). */
@Composable
fun ClipBadge(s: PedalState) {
    var show by remember { mutableStateOf(false) }
    LaunchedEffect(s.clipAt) {
        if (s.clipAt == 0L) return@LaunchedEffect
        show = true
        delay(1500)
        show = false
    }
    if (show) {
        Text(
            if (s.clipWhere == "in") "CLIP IN" else "CLIP OUT", color = Melon.cream, fontSize = 11.sp, fontWeight = FontWeight.Bold,
            modifier = Modifier.padding(start = 6.dp).background(Melon.bypass, RoundedCornerShape(4.dp))
                .padding(horizontal = 6.dp, vertical = 2.dp),
        )
    }
}

/** Files the preset needs that are not on the pedal. Those from TONE3000 can be fetched again. */
@Composable
fun MissingBanner(missing: List<MissingFile>, onFetch: () -> Unit) {
    if (missing.isEmpty()) return
    val fetchable = missing.count { it.toneId != null }
    Row(
        Modifier.fillMaxWidth().padding(top = 8.dp).background(Melon.rind, RoundedCornerShape(6.dp)).padding(10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(
                "${missing.size} file${if (missing.size > 1) "s" else ""} of this preset ${if (missing.size > 1) "are" else "is"} not on the pedal",
                color = Melon.amber, fontSize = 13.sp,
            )
            Text(missing.joinToString { it.path.substringAfterLast('/') }, color = Melon.sage, fontSize = 11.sp, maxLines = 1,
                 overflow = TextOverflow.Ellipsis)
        }
        if (fetchable > 0) {
            Spacer(Modifier.width(8.dp))
            TextButton(onClick = onFetch) { Text("Fetch from TONE3000", color = Melon.lime, fontSize = 12.sp) }
        }
    }
}
