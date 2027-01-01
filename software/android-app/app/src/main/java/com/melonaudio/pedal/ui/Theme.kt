package com.melonaudio.pedal.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import kotlin.math.roundToInt

/** The app's colours: the same tokens as the pedal's LCD (docs/lcd-gui-design.md §3), in one palette per melon. */
data class MelonPalette(
    val ground: Color, val surface: Color, val surfaceHigh: Color, val line: Color, val rind: Color,
    val cream: Color, val sage: Color, val dim: Color, val lime: Color, val amber: Color, val bypass: Color,
    val flesh: Color,
)

/**
 * The app follows the pedal's screen theme (ev "hw" theme), so both show the same melon.
 * Reading a colour here inside a composable redraws it when the theme changes.
 */
object Melon {
    var palette by mutableStateOf(MelonThemes.palette(null))
        private set
    var themeKey: String = MelonThemes.DEFAULT
        private set

    /** Switch the app to the pedal's theme `key` (unknown or null = Watermelon). */
    fun use(key: String?) {
        val k = key?.takeIf { MelonThemes.has(it) } ?: MelonThemes.DEFAULT
        if (k == themeKey) return
        themeKey = k
        palette = MelonThemes.palette(k)
    }

    val ground: Color get() = palette.ground
    val surface: Color get() = palette.surface
    val surfaceHigh: Color get() = palette.surfaceHigh
    val line: Color get() = palette.line
    val rind: Color get() = palette.rind
    val cream: Color get() = palette.cream
    val sage: Color get() = palette.sage
    val dim: Color get() = palette.dim
    val lime: Color get() = palette.lime
    val amber: Color get() = palette.amber
    val bypass: Color get() = palette.bypass
    val flesh: Color get() = palette.flesh
}

/**
 * Melon palettes, worked out like the pedal's screen themes (melon-display/melon_display/themes.py: PALETTES,
 * derive(), OVERRIDES). Add a melon there and here (and its swatch in ThemeCard.kt).
 * Status colours keep their meaning in every melon: amber = edited / warning, red = bypass.
 */
object MelonThemes {
    const val DEFAULT = "watermelon"

    private class Src(val ink: Long, val accent: Long, val text: Long, val flesh: Long)

    // From melon-branding/tools/palettes.json (same values as themes.py)
    private val SOURCES = mapOf(
        "canary-melon" to Src(0xFF3A2E12, 0xFFFFD84A, 0xFFFFF8E1, 0xFFFFF4D2),
        "honeydew" to Src(0xFF2C4A2E, 0xFFB9E59A, 0xFFF3F8E2, 0xFFC6EBA2),
        "cantaloupe" to Src(0xFF3D2B1C, 0xFFFFB36B, 0xFFFFF3E6, 0xFFFF9E50),
        "santa-claus-melon" to Src(0xFF1F3320, 0xFFE8D24A, 0xFFF8F5DC, 0xFFF8F5DC),
        "charentais-melon" to Src(0xFF2B3A26, 0xFFFFA85A, 0xFFFBF3E4, 0xFFFF8636),
        "blood-melon" to Src(0xFF111111, 0xFFFF3B47, 0xFFFFFFFF, 0xFFD8101E),
        "gothic-melon" to Src(0xFF120B17, 0xFFC38BEB, 0xFFEDE3F7, 0xFF8A3DBA),
        "synthwave-melon" to Src(0xFF1A0B2E, 0xFF2DE2E6, 0xFFFF6AD5, 0xFFFF7AD9),
    )

    private val AMBER = Color(0xFFFFB547)
    private val BYPASS = Color(0xFFC8262B)

    /** Watermelon = the original design, token for token. */
    private val WATERMELON = MelonPalette(
        ground = Color(0xFF0D1610), surface = Color(0xFF172A1F), surfaceHigh = Color(0xFF203629),
        line = Color(0xFF2E4A39), rind = Color(0xFF1E3A2B), cream = Color(0xFFF3ECD6), sage = Color(0xFF93AC9A),
        dim = Color(0xFF7A9582), lime = Color(0xFFA6E07A), amber = AMBER, bypass = BYPASS, flesh = Color(0xFFFF7B8A),
    )

    fun has(key: String) = key == DEFAULT || key in SOURCES

    fun palette(key: String?): MelonPalette {
        val src = SOURCES[key] ?: return WATERMELON
        val p = derive(src)
        return when (key) {
            // red accent: the bypass colour goes white (as on the pedal)
            "blood-melon" -> p.copy(bypass = Color(0xFFF2F2F2))
            // outrun look: deep purple night for cards and lines, lavender labels
            "synthwave-melon" -> p.copy(
                ground = Color(0xFF0D0221), surface = Color(0xFF1E0A3C), surfaceHigh = Color(0xFF2B0F54),
                line = Color(0xFF3B1A6E), sage = Color(0xFFB9A3D9), dim = Color(0xFF9A84BD),
            )
            else -> p
        }
    }

    /** themes.py derive(): ground, cards and lines are steps from the ink towards black and the accent. */
    private fun derive(s: Src): MelonPalette {
        val ink = Color(s.ink); val acc = Color(s.accent); val txt = Color(s.text)
        val ground = mix(ink, Color.Black, 0.55f)
        val lum = (ink.red + ink.green + ink.blue) / 3f * 255f
        val lift = if (lum < 30f) 0.13f else 0.09f        // near-black inks: lift the cards a bit more
        return MelonPalette(
            ground = ground,
            surface = mix(ground, acc, lift),
            surfaceHigh = mix(ground, acc, lift + 0.06f),
            line = mix(ground, acc, lift + 0.15f),
            rind = ink,
            cream = txt,
            sage = mix(mix(ground, txt, 0.62f), acc, 0.18f),
            dim = mix(mix(ground, txt, 0.50f), acc, 0.15f),
            lime = acc,
            amber = AMBER,
            bypass = BYPASS,
            flesh = Color(s.flesh),
        )
    }

    private fun mix(a: Color, b: Color, t: Float): Color {
        fun ch(x: Float, y: Float) = ((x + (y - x) * t) * 255f).roundToInt().coerceIn(0, 255)
        return Color(ch(a.red, b.red), ch(a.green, b.green), ch(a.blue, b.blue))
    }
}

@Composable
fun MelonTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Melon.lime,
            onPrimary = Melon.ground,
            primaryContainer = Melon.rind,
            onPrimaryContainer = Melon.cream,
            secondary = Melon.amber,
            onSecondary = Melon.ground,
            secondaryContainer = Melon.rind,
            onSecondaryContainer = Melon.cream,
            background = Melon.ground,
            onBackground = Melon.cream,
            surface = Melon.ground,
            onSurface = Melon.cream,
            surfaceVariant = Melon.surface,
            onSurfaceVariant = Melon.sage,
            surfaceContainerLowest = Melon.ground,
            surfaceContainerLow = Melon.surface,
            surfaceContainer = Melon.surface,
            surfaceContainerHigh = Melon.surfaceHigh,
            surfaceContainerHighest = Melon.surfaceHigh,
            outline = Melon.line,
            outlineVariant = Melon.line,
            error = Melon.bypass,
            onError = Color.White,
        ),
        content = content,
    )
}
