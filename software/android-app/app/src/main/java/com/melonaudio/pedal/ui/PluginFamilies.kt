package com.melonaudio.pedal.ui

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.melonaudio.pedal.data.PluginInfo

/*
 * Plugin families (melon-pedald families.py, docs/plugin-families.md): who made a plugin —
 * Melon, Guitarix, GxPlugins, TooB, TAP, Poly, Infamous, Other. The pedal sends its plugin list sorted by
 * family, then by type (fuzz, drive, amp, delay, …); the app shows a row of chips for each.
 */

data class PluginFamily(val id: String, val label: String, val count: Int)

/** Families in the order the pedal sends them (an older pedal sends none: one group, no chips). */
fun pluginFamilies(plugins: List<PluginInfo>): List<PluginFamily> =
    plugins.groupBy { it.fam }.map { (id, list) -> PluginFamily(id, list.first().famLabel.ifEmpty { "Melon" }, list.size) }

data class PluginType(val cat: String, val label: String, val count: Int)

private val PluginInfo.typeLabel get() = type.ifEmpty { tag.ifEmpty { "FX" } }

/** The types among `plugins`, in chain order. */
fun pluginTypes(plugins: List<PluginInfo>): List<PluginType> =
    plugins.groupBy { it.cat }.map { (cat, list) -> PluginType(cat, list.first().typeLabel, list.size) }
        .sortedBy { typeRank(it.cat) }

fun List<PluginInfo>.ofType(cat: String?): List<PluginInfo> = if (cat == null) this else filter { it.cat == cat }

/** Heading over a plugin in a list: what the chips don't say already ("GxPlugins · Fuzz", "Fuzz" or ""). */
fun PluginInfo.heading(fam: String?, cat: String?, families: Int): String = listOfNotNull(
    famLabel.ifEmpty { "Other" }.takeIf { fam == null && families > 1 },
    typeLabel.takeIf { cat == null },
).joinToString(" · ")

fun List<PluginInfo>.inFamily(fam: String?): List<PluginInfo> = if (fam == null) this else filter { it.fam == fam }

/** "All makers" + one chip per family. Nothing when there is only one family. */
@Composable
fun FamilyChips(families: List<PluginFamily>, selected: String?, onSelect: (String?) -> Unit) {
    if (families.size < 2) return
    ChipRow(families.map { it.id to "${it.label} ${it.count}" }, "All makers", selected, onSelect)
}

/** "All types" + one chip per type of the plugins on show. */
@Composable
fun TypeChips(types: List<PluginType>, selected: String?, onSelect: (String?) -> Unit) {
    if (types.size < 2 && selected == null) return
    ChipRow(types.map { it.cat to "${it.label} ${it.count}" }, "All types", selected, onSelect)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ChipRow(chips: List<Pair<String, String>>, all: String, selected: String?, onSelect: (String?) -> Unit) {
    Row(
        Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(vertical = 4.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        val colors = FilterChipDefaults.filterChipColors(
            selectedContainerColor = Melon.lime, selectedLabelColor = Melon.ground, labelColor = Melon.cream,
        )
        FilterChip(selected = selected == null, onClick = { onSelect(null) }, label = { Text(all) }, colors = colors)
        chips.forEach { (id, label) ->
            FilterChip(
                selected = selected == id, onClick = { onSelect(id) },
                label = { Text(label) }, colors = colors,
            )
        }
    }
}
