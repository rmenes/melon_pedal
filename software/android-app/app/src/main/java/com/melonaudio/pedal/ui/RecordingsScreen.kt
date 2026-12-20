package com.melonaudio.pedal.ui

import android.content.Intent
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.melonaudio.pedal.PedalViewModel
import com.melonaudio.pedal.data.PedalState
import com.melonaudio.pedal.data.RecFile
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * The recorder's takes on the pedal (listed over Bluetooth) with a Wi-Fi download each: Bluetooth is far
 * too slow for audio. Files go to Downloads/MelonPedal; Share sends one to another app.
 * With the player (pedal "player" feature): ▶ on a take plays it on the pedal and makes it the footswitch's take.
 */
@Composable
fun RecordingsScreen(s: PedalState, vm: PedalViewModel, onClose: () -> Unit) {
    val downloads by vm.downloads.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val list = s.recList
    var confirmDelete by remember { mutableStateOf<String?>(null) }

    BackHandler(onBack = onClose)
    LaunchedEffect(Unit) { vm.recList() }

    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = onClose) { Text("‹ Back", color = Melon.sage) }
            Text("Recordings", color = Melon.cream, fontSize = 20.sp, fontWeight = FontWeight.SemiBold,
                 modifier = Modifier.weight(1f))
            TextButton(onClick = { vm.recList() }) { Text("Refresh", color = Melon.lime, fontSize = 13.sp) }
        }
        Column(
            Modifier.fillMaxWidth().background(Melon.rind, RoundedCornerShape(8.dp)).padding(12.dp),
        ) {
            Text(
                "Wi-Fi download only works if the phone and the pedal are on the same Wi-Fi network.",
                color = Melon.amber, fontSize = 14.sp, fontWeight = FontWeight.SemiBold,
            )
            val host = list?.urls?.firstOrNull()?.removePrefix("http://")?.substringBefore(":")
            Text(
                when {
                    list == null -> "Reading the pedal…"
                    host == null -> "The pedal is not on a Wi-Fi network right now: connect it with the Wi-Fi button."
                    else -> "Pedal at $host · files go to Downloads/MelonPedal on this phone"
                },
                color = Melon.sage, fontSize = 12.sp, modifier = Modifier.padding(top = 4.dp),
            )
        }
        if (list == null) {
            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(color = Melon.lime)
                Spacer(Modifier.width(10.dp))
                Text("Reading the takes…", color = Melon.sage)
            }
            return@Column
        }
        val pl = s.player
        if (pl != null) {
            PlayerPanel(
                pl, onToggle = { vm.player(null) }, onMode = { vm.playerMode(it) }, onLevel = { vm.playerLevel(it) },
            )
        }
        if (list.files.isEmpty()) {
            Text("No recordings yet: tap Record under the bypass button.", color = Melon.sage,
                 modifier = Modifier.padding(vertical = 16.dp))
            return@Column
        }
        confirmDelete?.let { name ->
            AlertDialog(
                onDismissRequest = { confirmDelete = null },
                containerColor = Melon.surface,
                title = { Text("Delete $name?", color = Melon.cream) },
                text = {
                    Text(
                        "It is removed from the pedal and can't be recovered. A copy already downloaded to this phone stays.",
                        color = Melon.sage,
                    )
                },
                confirmButton = {
                    TextButton(onClick = {
                        vm.deleteTake(name)
                        confirmDelete = null
                    }) { Text("Delete", color = Melon.flesh) }
                },
                dismissButton = {
                    TextButton(onClick = { confirmDelete = null }) { Text("Cancel", color = Melon.sage) }
                },
            )
        }
        LazyColumn(Modifier.weight(1f).padding(top = 8.dp)) {
            items(list.files, key = { it.name }) { f ->
                val dl = downloads[f.name]
                TakeRow(
                    f = f, dl = dl, canDownload = list.urls.isNotEmpty(),
                    onDownload = { vm.downloadTake(f.name) },
                    onDelete = if (s.recDeleteSupported) ({ confirmDelete = f.name }) else null,
                    chosen = pl?.file == f.name, playing = pl?.playing == true && pl?.file == f.name,
                    onPlay = if (pl != null && pl.available) ({
                        if (pl.file == f.name && pl.playing) vm.player(false)
                        else {
                            if (pl.file != f.name) vm.playerFile(f.name)
                            vm.player(true)
                        }
                    }) else null,
                    onShare = {
                        val uri = dl?.uri ?: return@TakeRow
                        val send = Intent(Intent.ACTION_SEND)
                            .setType("audio/wav")
                            .putExtra(Intent.EXTRA_STREAM, uri)
                            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        context.startActivity(Intent.createChooser(send, f.name))
                    },
                )
            }
        }
    }
}

@Composable
private fun TakeRow(
    f: RecFile, dl: PedalViewModel.TakeDownload?, canDownload: Boolean,
    onDownload: () -> Unit, onShare: () -> Unit, onDelete: (() -> Unit)? = null,
    chosen: Boolean = false, playing: Boolean = false, onPlay: (() -> Unit)? = null,
) {
    Column(
        Modifier.fillMaxWidth().padding(vertical = 4.dp)
            .background(Melon.surface, RoundedCornerShape(8.dp))
            .border(1.dp, if (chosen) Melon.lime else Melon.surface, RoundedCornerShape(8.dp))
            .padding(12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (onPlay != null) {
                TextButton(onClick = onPlay) {
                    Text(if (playing) "■" else "▶", color = Melon.lime, fontSize = 18.sp)
                }
            }
            Column(Modifier.weight(1f)) {
                Text(f.name, color = Melon.cream, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
                Text(details(f) + if (chosen) " · on the player" else "", color = Melon.sage, fontSize = 12.sp)
            }
            val downloading = dl != null && !dl.done && dl.error == null
            if (onDelete != null && !downloading) {
                TextButton(onClick = onDelete) { Text("Delete", color = Melon.flesh, fontSize = 13.sp) }
            }
            when {
                dl?.done == true -> TextButton(onClick = onShare) { Text("Share", color = Melon.lime) }
                dl != null && dl.error == null -> Text(
                    "${(dl.progress * 100).toInt()} %", color = Melon.sage, fontSize = 13.sp,
                    modifier = Modifier.padding(horizontal = 12.dp),
                )
                else -> TextButton(onClick = onDownload, enabled = canDownload) {
                    Text(if (dl?.error != null) "Retry" else "Download",
                         color = if (canDownload) Melon.lime else Melon.dim)
                }
            }
        }
        if (dl != null && !dl.done && dl.error == null) {
            LinearProgressIndicator(
                progress = { dl.progress }, color = Melon.lime, trackColor = Melon.line,
                modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
            )
        }
        if (dl?.done == true) Text("Saved in Downloads/MelonPedal", color = Melon.dim, fontSize = 12.sp)
        dl?.error?.let { Text(it, color = Melon.amber, fontSize = 12.sp, modifier = Modifier.padding(top = 4.dp)) }
    }
}

private fun details(f: RecFile): String {
    val len = f.seconds?.let { "${it.toInt() / 60}:${"%02d".format(it.toInt() % 60)}" } ?: "?:??"
    val mb = "%.1f MB".format(Locale.US, f.bytes / 1_048_576.0)
    val date = SimpleDateFormat("dd/MM HH:mm", Locale.getDefault()).format(Date(f.mtime * 1000))
    return "$len · $mb · $date"
}
