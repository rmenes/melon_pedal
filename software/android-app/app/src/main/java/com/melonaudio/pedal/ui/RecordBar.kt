package com.melonaudio.pedal.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.melonaudio.pedal.data.RecState
import kotlinx.coroutines.delay

/**
 * Record what the pedal sends to its outputs (as heard) into a WAV take on the pedal
 * (melon_pedald/recorder.py). The takes are fetched from the pedal with SFTP / the SMB share.
 */
@Composable
fun RecordBar(rec: RecState, onToggle: (Boolean) -> Unit, onList: (() -> Unit)? = null) {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(rec.on, rec.receivedAt) {
        while (rec.on) {
            now = System.currentTimeMillis()
            delay(250)
        }
    }
    val secs = if (rec.on) (rec.elapsed + (now - rec.receivedAt) / 1000f).toInt().coerceAtLeast(0) else 0
    Row(
        Modifier
            .fillMaxWidth()
            .padding(top = 8.dp)
            .background(if (rec.on) Melon.bypass.copy(alpha = 0.18f) else Melon.surface, RoundedCornerShape(8.dp))
            .border(1.dp, if (rec.on) Melon.bypass else Melon.line, RoundedCornerShape(8.dp))
            .clickable(enabled = rec.available) { onToggle(!rec.on) }
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier.size(14.dp).background(
                if (rec.available) Melon.bypass else Melon.dim,
                if (rec.on) RoundedCornerShape(2.dp) else CircleShape,       // ■ while recording, ● to start
            ),
        )
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            Text(
                when {
                    !rec.available -> "Recording needs python3-jack-client on the pedal"
                    rec.on -> "REC ${secs / 60}:${"%02d".format(secs % 60)} · tap to stop"
                    else -> "Record"
                },
                color = if (rec.on) Melon.cream else if (rec.available) Melon.cream else Melon.sage,
                fontSize = 15.sp, fontWeight = FontWeight.SemiBold,
            )
            val sub = when {
                !rec.available -> "sudo apt install python3-jack-client python3-numpy"
                rec.on -> rec.file.orEmpty()
                rec.lastFile != null -> "Last: ${rec.lastFile} (${rec.lastSeconds.toInt() / 60}:" +
                    "${"%02d".format(rec.lastSeconds.toInt() % 60)}) · ${rec.folder}"
                else -> "What you hear, to a WAV file on the pedal · ${rec.folder}"
            }
            if (sub.isNotEmpty()) Text(sub, color = Melon.sage, fontSize = 11.sp, maxLines = 1)
        }
        if (onList != null && !rec.on) {
            TextButton(onClick = onList) { Text("Takes ›", color = Melon.lime, fontSize = 13.sp) }
        }
    }
}
