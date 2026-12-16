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
 * Melon, Guitarix, TAP, Poly, Infamous, Other. The pedal sends its plugin list sorted by family;
 * the app shows chips to see one family at a time.
 */

data class PluginFamily(val id: String, val label: String, val count: Int)

/** Families in the order the pedal sends them (an older pedal sends none: one group, no chips). */
fun pluginFamilies(plugins: List<PluginInfo>): List<PluginFamily> =
    plugins.groupBy { it.fam }.map { (id, list) -> PluginFamily(id, list.first().famLabel.ifEmpty { "Melon" }, list.size) }

fun List<PluginInfo>.inFamily(fam: String?): List<PluginInfo> = if (fam == null) this else filter { it.fam == fam }

/** "All" + one chip per family. Nothing when there is only one family. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FamilyChips(families: List<PluginFamily>, selected: String?, onSelect: (String?) -> Unit) {
    if (families.size < 2) return
    Row(
        Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(vertical = 4.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        val colors = FilterChipDefaults.filterChipColors(
            selectedContainerColor = Melon.lime, selectedLabelColor = Melon.ground, labelColor = Melon.cream,
        )
        FilterChip(selected = selected == null, onClick = { onSelect(null) }, label = { Text("All") }, colors = colors)
        families.forEach { f ->
            FilterChip(
                selected = selected == f.id, onClick = { onSelect(f.id) },
                label = { Text("${f.label} ${f.count}") }, colors = colors,
            )
        }
    }
}
