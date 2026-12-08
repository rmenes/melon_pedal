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
 * Scenes A-D of the live sound (pedal 0.6): tap = recall, long press = save / rename / clear.
 * "Ramp · Level" opens the ramp time and the level trim of the scene in use.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun ScenesBar(s: PedalState, vm: PedalViewModel) {
    val sc = s.scenes ?: ScenesState(List(4) { null }, s.scene, 0f, s.dsp?.mix ?: false)
    var editing by remember { mutableStateOf<Int?>(null) }
    var settings by remember { mutableStateOf(false) }
    Row(
        Modifier.fillMaxWidth().padding(top = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        Text("SCENE", color = Melon.sage, fontSize = 11.sp, letterSpacing = 2.sp)
        for (i in 0 until 4) {
            val info = sc.list.getOrNull(i)
            val cur = sc.cur == i
            Box(
                Modifier.weight(1f).height(40.dp)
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
        TextButton(onClick = { settings = true }) { Text("Ramp · Level", color = Melon.lime, fontSize = 11.sp) }
    }

    editing?.let { i ->
        SceneEditDialog(i, sc.list.getOrNull(i)?.name.orEmpty(), sc.list.getOrNull(i) != null,
            onDismiss = { editing = null },
            onSave = { name -> vm.saveScene(i, name); editing = null },
            onClear = { vm.clearScene(i); editing = null })
    }
    if (settings) SceneSettingsDialog(sc, onDismiss = { settings = false }, onRamp = vm::setSceneRamp, onTrim = vm::setSceneTrim)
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
