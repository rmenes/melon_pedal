package com.melonaudio.pedal.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.melonaudio.pedal.data.HardwareState
import com.melonaudio.pedal.data.ThemeInfo

/** Swatch colours (melon-branding/tools/palettes.json): background (ink), rind, band, flesh, screen accent. */
private data class Swatch(val ink: Long, val rind: Long, val band: Long, val flesh: Long, val accent: Long)

private val SWATCHES = mapOf(
    "watermelon" to Swatch(0xFF1E3A2B, 0xFF4CB35A, 0xFFF4FBE9, 0xFFFF5D73, 0xFF7FD68A),
    "canary-melon" to Swatch(0xFF3A2E12, 0xFFF6C915, 0xFFE6F0C4, 0xFFFFF4D2, 0xFFFFD84A),
    "honeydew" to Swatch(0xFF2C4A2E, 0xFFC9DE8E, 0xFFF3F8E2, 0xFFC6EBA2, 0xFFB9E59A),
    "cantaloupe" to Swatch(0xFF3D2B1C, 0xFFCDB78C, 0xFFD3E4B2, 0xFFFF9E50, 0xFFFFB36B),
    "santa-claus-melon" to Swatch(0xFF1F3320, 0xFF3F7D3A, 0xFFD8E8B0, 0xFFF8F5DC, 0xFFE8D24A),
    "charentais-melon" to Swatch(0xFF2B3A26, 0xFFA9BA8F, 0xFFD7E3B5, 0xFFFF8636, 0xFFFFA85A),
    "blood-melon" to Swatch(0xFF111111, 0xFF111111, 0xFFFFFFFF, 0xFFD8101E, 0xFFFF3B47),
    "gothic-melon" to Swatch(0xFF120B17, 0xFF1B1222, 0xFFD8C7EA, 0xFF8A3DBA, 0xFFC38BEB),
    "synthwave-melon" to Swatch(0xFF1A0B2E, 0xFF2DE2E6, 0xFF2B0F54, 0xFFFF2E97, 0xFF2DE2E6),
)

/** The pedal's games (melon-display/melon_display/<id>.py), as in the pedal's Games tab. */
private val GAMES = listOf("breakout" to "Breakout", "tempest" to "Tempest", "kaboom" to "Kaboom", "snake" to "Snake")

/** Theme of the pedal's screen: one per melon. Tap = the pedal switches at once (and boots in it). */
@Composable
fun ThemeCard(h: HardwareState, onPick: (String) -> Unit, onPreview: () -> Unit, onGame: (String) -> Unit = {}) {
    Column(
        Modifier.fillMaxWidth().padding(top = 8.dp)
            .background(Melon.surface, RoundedCornerShape(8.dp)).padding(12.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Screen theme", color = Melon.cream, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
                Text(
                    "Colours of the pedal's screen, its boot animation and this app. Status colours " +
                        "(in tune, edited, bypass) keep their meaning in every melon.",
                    color = Melon.dim, fontSize = 12.sp,
                )
            }
        }
        Spacer(Modifier.height(10.dp))
        h.themes.chunked(4).forEach { row ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                row.forEach { t ->
                    ThemeSwatch(t, selected = t.key == h.theme, modifier = Modifier.weight(1f)) { onPick(t.key) }
                }
                repeat(4 - row.size) { Spacer(Modifier.weight(1f)) }
            }
            Spacer(Modifier.height(8.dp))
        }
        TextButton(onClick = onPreview) { Text("▶ Play the boot animation on the pedal", color = Melon.lime) }
        Text(
            "Games on the pedal", color = Melon.cream, fontSize = 15.sp, fontWeight = FontWeight.SemiBold,
            modifier = Modifier.padding(start = 12.dp, top = 6.dp),
        )
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(2.dp)) {
            GAMES.forEach { (id, name) ->
                TextButton(onClick = { onGame(id) }, modifier = Modifier.weight(1f)) {
                    Text("▶ $name", color = Melon.lime, fontSize = 13.sp, maxLines = 1)
                }
            }
        }
        Text(
            "Played with the pedal's knobs: turn to move or steer, press 4 to start, press 1 to quit. " +
                "The footswitch still bypasses.",
            color = Melon.dim, fontSize = 12.sp, modifier = Modifier.padding(horizontal = 12.dp),
        )
    }
}

@Composable
private fun ThemeSwatch(t: ThemeInfo, selected: Boolean, modifier: Modifier, onClick: () -> Unit) {
    val sw = SWATCHES[t.key] ?: SWATCHES.getValue("watermelon")
    Column(modifier.clickable(onClick = onClick), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            Modifier.fillMaxWidth().height(52.dp)
                .background(Color(sw.ink), RoundedCornerShape(8.dp))
                .border(
                    if (selected) 2.dp else 1.dp,
                    if (selected) Color(sw.accent) else Melon.line,
                    RoundedCornerShape(8.dp),
                ),
            contentAlignment = Alignment.Center,
        ) {
            Canvas(Modifier.size(width = 44.dp, height = 24.dp)) {
                // the half slice of the mascot: rind, band, flesh (top edge flat)
                val w = size.width
                fun half(inset: Float, c: Color) = drawArc(
                    color = c, startAngle = 0f, sweepAngle = 180f, useCenter = true,
                    topLeft = Offset(inset, -w / 2 + inset), size = Size(w - 2 * inset, w - 2 * inset),
                )
                half(0f, if (sw.rind == sw.ink) Color(sw.accent) else Color(sw.rind))
                half(w * 0.06f, Color(sw.band))
                half(w * 0.12f, Color(sw.flesh))
            }
        }
        Text(
            t.name.removeSuffix(" Melon"), color = if (selected) Melon.cream else Melon.sage,
            fontSize = 11.sp, textAlign = TextAlign.Center, maxLines = 1,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
            modifier = Modifier.padding(top = 3.dp),
        )
    }
}
