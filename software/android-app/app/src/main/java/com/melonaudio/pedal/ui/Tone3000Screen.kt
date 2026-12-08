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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.melonaudio.pedal.PedalViewModel
import com.melonaudio.pedal.data.PedalState
import com.melonaudio.pedal.tone3000.T3kModel
import com.melonaudio.pedal.tone3000.T3kTone

/**
 * TONE3000 in the app: sign in (browser, OAuth + PKCE), pick a tone from your favorites / downloads /
 * trending or from TONE3000's own catalog (the Select flow), and send one of its models to the pedal, which
 * downloads it into its NAM or IR library over its own Wi-Fi. Files a preset needs that came from TONE3000
 * can be fetched again here.
 */
@Composable
fun Tone3000Screen(s: PedalState, vm: PedalViewModel, onClose: () -> Unit) {
    val ui by vm.t3kUi.collectAsStateWithLifecycle()
    val context = LocalContext.current
    BackHandler { if (ui.tone != null) vm.t3kBack() else onClose() }
    LaunchedEffect(ui.signedIn) {
        if (ui.signedIn && ui.tones == null && vm.t3k.configured) vm.t3kList(ui.list)
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = { if (ui.tone != null) vm.t3kBack() else onClose() }) { Text("‹ Back", color = Melon.sage) }
            Text("TONE3000", color = Melon.cream, fontSize = 20.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.sp,
                 modifier = Modifier.weight(1f))
            if (ui.signedIn) TextButton(onClick = { vm.t3kSignOut() }) { Text("Sign out", color = Melon.sage, fontSize = 12.sp) }
        }
        ui.error?.let { msg ->
            Text(
                msg, color = Melon.ground, fontSize = 13.sp,
                modifier = Modifier.fillMaxWidth().padding(bottom = 6.dp).background(Melon.amber, RoundedCornerShape(6.dp))
                    .padding(10.dp).clickable { vm.t3kClearError() },
            )
        }
        ui.busy?.let {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 6.dp)) {
                CircularProgressIndicator(Modifier.size(16.dp), color = Melon.lime, strokeWidth = 2.dp)
                Spacer(Modifier.width(8.dp))
                Text(it, color = Melon.sage, fontSize = 13.sp)
            }
        }
        when {
            !vm.t3k.configured -> Notice(
                "TONE3000 isn't set up in this build of the app: add your TONE3000 publishable key as " +
                    "TONE3000_CLIENT_ID=… in software/android-app/local.properties and build the app again. " +
                    "Register melonpedal://tone3000 as the redirect URI for that key on TONE3000.",
            )
            !ui.signedIn -> Splash { context.startActivity(vm.t3kAuthorize(null)) }
            ui.tone != null -> ToneDetail(s, ui.tone!!, ui.models, vm)
            else -> ToneList(s, ui, vm) { context.startActivity(vm.t3kAuthorize("select_tone")) }
        }
    }
}

@Composable
private fun Notice(text: String) {
    Text(text, color = Melon.sage, fontSize = 14.sp,
         modifier = Modifier.fillMaxWidth().padding(top = 12.dp).background(Melon.surface, RoundedCornerShape(8.dp)).padding(14.dp))
}

/** Partnership splash before sign-in (TONE3000 design requirements). */
@Composable
private fun Splash(onSignIn: () -> Unit) {
    Column(
        Modifier.fillMaxWidth().padding(top = 24.dp).background(Melon.surface, RoundedCornerShape(10.dp)).padding(20.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text("TONE3000  ×  Melon Pedal", color = Melon.cream, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(10.dp))
        Text(
            "Melon Pedal works with TONE3000, the free library of amp, pedal and cab captures made by players. " +
                "Sign in with your TONE3000 account to load its tones straight into your pedal.",
            color = Melon.sage, fontSize = 14.sp,
        )
        Spacer(Modifier.height(16.dp))
        Button(onClick = onSignIn) { Text("Sign in with TONE3000") }
        Spacer(Modifier.height(8.dp))
        Text("tone3000.com", color = Melon.dim, fontSize = 12.sp)
    }
}

@Composable
private fun ToneList(s: PedalState, ui: PedalViewModel.T3kUi, vm: PedalViewModel, onBrowse: () -> Unit) {
    if (s.missing.any { it.toneId != null }) {
        Column(Modifier.fillMaxWidth().padding(bottom = 8.dp).background(Melon.rind, RoundedCornerShape(8.dp)).padding(10.dp)) {
            Text("NEEDED BY THIS PRESET", color = Melon.amber, fontSize = 11.sp, letterSpacing = 2.sp)
            s.missing.filter { it.toneId != null }.forEach { m ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(m.path, color = Melon.cream, fontSize = 13.sp, modifier = Modifier.weight(1f), maxLines = 1,
                         overflow = TextOverflow.Ellipsis)
                    val dl = s.t3k[m.modelId?.toString() ?: ""]
                    if (dl?.state == "downloading") Text("downloading…", color = Melon.sage, fontSize = 12.sp)
                    else TextButton(onClick = { vm.t3kFetchMissing(m) }) { Text("Fetch", color = Melon.lime) }
                }
            }
        }
    }
    // Always a way into the full catalog (TONE3000 design requirements): the Select flow
    Button(onClick = onBrowse, modifier = Modifier.fillMaxWidth()) { Text("Browse the TONE3000 catalog") }
    Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        for ((key, label) in listOf("favorites" to "Favorites", "downloaded" to "Downloaded", "trending" to "Trending")) {
            val on = ui.list == key
            OutlinedButton(onClick = { vm.t3kList(key) }, modifier = Modifier.weight(1f)) {
                Text(label, color = if (on) Melon.lime else Melon.sage, fontSize = 12.sp)
            }
        }
    }
    val tones = ui.tones
    if (tones == null) return
    if (tones.isEmpty()) {
        Text("Nothing here yet. Favorite tones on tone3000.com, or browse the catalog.", color = Melon.dim, fontSize = 13.sp)
        return
    }
    LazyColumn(Modifier.fillMaxWidth()) {
        items(tones, key = { it.id }) { t -> ToneRow(t) { vm.t3kOpen(t) } }
    }
}

@Composable
private fun ToneRow(t: T3kTone, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(vertical = 3.dp).background(Melon.surface, RoundedCornerShape(8.dp))
            .clickable(onClick = onClick).padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(t.title, color = if (t.usable) Melon.cream else Melon.dim, fontSize = 16.sp, fontWeight = FontWeight.SemiBold,
                 maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(
                listOfNotNull(t.gear.ifEmpty { null }, t.format.uppercase(), t.user?.username?.let { "@$it" }).joinToString(" · "),
                color = Melon.sage, fontSize = 12.sp,
            )
        }
        Text(if (t.usable) "${t.modelsCount} ›" else "not for the pedal", color = if (t.usable) Melon.lime else Melon.dim, fontSize = 12.sp)
    }
}

@Composable
private fun ToneDetail(s: PedalState, t: T3kTone, models: List<T3kModel>?, vm: PedalViewModel) {
    Column(Modifier.fillMaxWidth().background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp)) {
        Text(t.title, color = Melon.cream, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
        Text(
            listOfNotNull(t.gear.ifEmpty { null }, t.format.uppercase(), t.user?.username?.let { "by @$it" }).joinToString(" · "),
            color = Melon.sage, fontSize = 13.sp,
        )
        if (!t.usable) Text("The pedal plays NAM / AIDA-X models and IRs; this tone is ${t.format}.", color = Melon.amber, fontSize = 13.sp)
    }
    Text(
        "Send a model to the pedal: it downloads it over its own Wi-Fi into " +
            (if (t.format == "ir") "IR" else "NAM") + "/TONE3000/${t.title}. Then pick it in Melon " +
            (if (t.format == "ir") "Cab" else "NAM") + "'s file list.",
        color = Melon.dim, fontSize = 12.sp, modifier = Modifier.padding(vertical = 8.dp),
    )
    if (models == null) return
    LazyColumn(Modifier.fillMaxWidth()) {
        items(models, key = { it.id }) { m ->
            val dl = s.t3k[m.id.toString()]
            Row(
                Modifier.fillMaxWidth().padding(vertical = 3.dp).background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text(m.name, color = Melon.cream, fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(
                        when (dl?.state) {
                            "downloading" -> "the pedal is downloading it…"
                            "done" -> "on the pedal: ${dl.path}"
                            "error" -> dl.msg ?: "download failed"
                            else -> m.size?.let { "size: $it" } ?: ""
                        },
                        color = if (dl?.state == "error") Melon.amber else Melon.sage, fontSize = 12.sp,
                    )
                }
                if (t.usable && dl?.state != "downloading") {
                    TextButton(onClick = { vm.t3kSend(t, m) }) {
                        Text(if (dl?.state == "done") "Again" else "To pedal", color = Melon.lime)
                    }
                }
            }
        }
    }
}
