package com.melonaudio.pedal.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.melonaudio.pedal.PedalViewModel
import com.melonaudio.pedal.data.WebState
import kotlinx.coroutines.delay

private const val MIN_PASSWORD = 5          // web_auth.py MIN_LEN
private const val MAX_PASSWORD = 128

/**
 * Setup > Web interface: the pedal's editor for a browser on the same network (melon_pedald/web_server.py).
 * Shows its address (tap to copy) and changes its password. Over Bluetooth the pedal doesn't ask for the current
 * one, so this is also the way back in when it is forgotten.
 */
@Composable
fun WebCard(w: WebState?, vm: PedalViewModel) {
    var changing by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { vm.webRefresh() }        // the addresses follow the pedal's Wi-Fi
    w?.result?.let { r ->
        LaunchedEffect(r) {
            delay(if (r.ok) 6000 else 10000)
            vm.clearWebResult()
        }
    }
    Column(
        Modifier.fillMaxWidth().padding(bottom = 8.dp)
            .background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Text("Web interface", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
        when {
            w == null -> Text("Asking the pedal…", color = Melon.sage, fontSize = 13.sp)
            !w.on -> Text("Switched off on the pedal.", color = Melon.amber, fontSize = 13.sp)
            else -> {
                Text(
                    "Edit the pedal in a browser on a computer or tablet in the same Wi-Fi network.",
                    color = Melon.dim, fontSize = 12.sp,
                )
                if (w.urls.isEmpty()) {
                    Text("The pedal is not on a network: connect it with the Wi-Fi button.", color = Melon.amber, fontSize = 13.sp)
                } else {
                    (listOf(w.url) + w.urls).forEach { AddressRow(it) }
                }
                Text(
                    "Username ${w.user}" + if (w.isDefault) ", password still melon: anyone on the network can sign in" else "",
                    color = if (w.isDefault) Melon.amber else Melon.sage, fontSize = 13.sp,
                )
                OutlinedButton(onClick = { changing = true }) { Text("Change password") }
            }
        }
        w?.result?.let { r ->
            Text(
                r.msg.replaceFirstChar { it.uppercase() }, color = Melon.ground, fontSize = 14.sp,
                modifier = Modifier.fillMaxWidth()
                    .background(if (r.ok) Melon.lime else Melon.amber, RoundedCornerShape(6.dp))
                    .clickable { vm.clearWebResult() }
                    .padding(10.dp),
            )
        }
    }
    if (changing) {
        PasswordDialog(onDismiss = { changing = false }) {
            vm.setWebPassword(it)
            changing = false
        }
    }
}

@Composable
private fun AddressRow(url: String) {
    val clipboard = LocalClipboardManager.current
    var copied by remember { mutableStateOf(false) }
    if (copied) {
        LaunchedEffect(Unit) {
            delay(2000)
            copied = false
        }
    }
    Row(
        Modifier.fillMaxWidth()
            .background(Melon.surfaceHigh, RoundedCornerShape(6.dp))
            .clickable {
                clipboard.setText(AnnotatedString(url))
                copied = true
            }
            .padding(horizontal = 10.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(url, color = Melon.cream, fontSize = 15.sp, modifier = Modifier.weight(1f))
        Text(if (copied) "Copied" else "Copy", color = Melon.lime, fontSize = 13.sp)
    }
}

@Composable
private fun PasswordDialog(onDismiss: () -> Unit, onSave: (String) -> Unit) {
    var password by remember { mutableStateOf("") }
    var show by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Melon.surface,
        title = { Text("Web interface password", color = Melon.cream) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = password, onValueChange = { password = it.take(MAX_PASSWORD) },
                    label = { Text("New password") }, singleLine = true,
                    visualTransformation = if (show) VisualTransformation.None else PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                )
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.clickable { show = !show }) {
                    Checkbox(
                        checked = show, onCheckedChange = { show = it },
                        colors = CheckboxDefaults.colors(checkedColor = Melon.lime, checkmarkColor = Melon.ground),
                    )
                    Text("Show password", color = Melon.sage, fontSize = 14.sp)
                }
                Text(
                    "At least $MIN_PASSWORD characters. Browsers that are signed in must sign in again.",
                    color = Melon.sage, fontSize = 12.sp,
                )
            }
        },
        confirmButton = {
            Button(onClick = { onSave(password) }, enabled = password.length >= MIN_PASSWORD) { Text("Change") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
