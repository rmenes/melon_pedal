"""Plugin families: who made a plugin (Melon, Guitarix, TAP, Poly, ...).

The pedal groups its plugin lists by family, so a plugin is easy to find among many:
- LCD plugin browser: knob 2 picks the family, knob 1 scrolls inside it.
- Phone app: family chips over the plugin lists (Plugins tab, Add block).

Families are told apart by plugin URI. Third-party plugins also get a clean display name
and a chain category (where "Add block" puts them) here; Melon Plugins keep theirs in chain.py.
To add a plugin from a new maker: one line in FAMILIES (and lines in THIRD_PARTY for names/categories).
Anything not matched goes to "Other". See docs/plugin-families.md.
"""
import re

# id, label (lists and LCD), short code (LCD row badge), URI prefixes. List order = order on the pedal.
FAMILIES = [
    ("melon", "Melon", "ME", ("https://github.com/melon-audio/",)),
    ("guitarix", "Guitarix", "GX", ("http://guitarix.sourceforge.net/",)),
    ("tap", "TAP", "TP", ("http://moddevices.com/plugins/tap/", "http://tap-plugins.sf.net/",
                          "http://tap-plugins.sourceforge.net/")),
    ("poly", "Poly", "PO", ("http://polyeffects.com/",)),
    ("infamous", "Infamous", "IN", ("http://ssj71.github.io/infamousPlugins",)),
    ("other", "Other", "OT", ()),
]
FAMILY_IDS = [f[0] for f in FAMILIES]
FAMILY_LABEL = {f[0]: f[1] for f in FAMILIES}
FAMILY_CODE = {f[0]: f[2] for f in FAMILIES}

GX = "http://guitarix.sourceforge.net/plugins/"
TAP = "http://moddevices.com/plugins/tap/"
POLY = "http://polyeffects.com/lv2/"
INF = "http://ssj71.github.io/infamousPlugins/plugs.html#"

# Third-party plugins: URI -> (display name, chain category). Categories as in chain.CATEGORY_ORDER.
THIRD_PARTY = {
    # Guitarix
    GX + "gx_expander#_expander": ("Gx Expander", "gate"),
    GX + "gx_detune_#_detune_": ("Gx Detune", "pitch"),
    GX + "gx_oc_2_#_oc_2_": ("Gx OC-2 Octave", "pitch"),
    GX + "gxautowah#autowah": ("Gx Auto Wah", "filter"),
    GX + "gxautowah#wah": ("Gx Wah", "filter"),
    GX + "gx_gcb_95_#_gcb_95_": ("Gx GCB-95 Wah", "filter"),
    GX + "gx_mbcompressor_#_mbcompressor_": ("Gx Multiband Comp", "dynamics"),
    GX + "gx_slowgear_#_slowgear_": ("Gx Slow Gear", "dynamics"),
    GX + "gx_fuzz_#fuzz_": ("Gx Fuzz", "drive"),
    GX + "gx_fuzzface_#_fuzzface_": ("Gx Fuzz Face JH-2", "drive"),
    GX + "gx_fuzzfacefm_#_fuzzfacefm_": ("Gx Fuzz Face Fuller", "drive"),
    GX + "gx_fumaster_#_fumaster_": ("Gx Fuzz Master", "drive"),
    GX + "gx_muff_#_muff_": ("Gx Muff", "drive"),
    GX + "gx_mbdistortion_#_mbdistortion_": ("Gx Multiband Dist", "drive"),
    GX + "gx_mxrdist_#_mxrdist_": ("Gx MXR Distortion", "drive"),
    GX + "gx_rangem_#_rangem_": ("Gx Range Master", "drive"),
    GX + "gx_scream_#_scream_": ("Gx Screaming Bird", "drive"),
    GX + "gxts9#ts9sim": ("Gx Tube Screamer", "drive"),
    GX + "gxtilttone#tilttone": ("Gx Tilt Tone", "drive"),
    GX + "gxtape#tape": ("Gx Tape", "drive"),
    GX + "gxtape_st#tape": ("Gx Tape Stereo", "drive"),
    GX + "gx_chorus_stereo#_chorus_stereo": ("Gx Chorus Stereo", "mod"),
    GX + "gx_flanger#_flanger": ("Gx Flanger", "mod"),
    GX + "gx_phaser#_phaser": ("Gx Phaser", "mod"),
    GX + "gx_tremolo#_tremolo": ("Gx Tremolo", "mod"),
    GX + "gxtubetremelo#tubetremelo": ("Gx Tube Tremolo", "mod"),
    GX + "gxtubevibrato#tubevibrato": ("Gx Tube Vibrato", "mod"),
    GX + "gx_vibe_#_vibe_": ("Gx Vibe Stereo", "mod"),
    GX + "gx_vibe_#_vibe_mono": ("Gx Vibe", "mod"),
    GX + "gx_delay_stereo#_delay_stereo": ("Gx Delay Stereo", "delay"),
    GX + "gx_digital_delay_#_digital_delay_": ("Gx Digital Delay", "delay"),
    GX + "gx_digital_delay_st_#_digital_delay_st_": ("Gx Digital Delay Stereo", "delay"),
    GX + "gx_duck_delay_#_duck_delay_": ("Gx Duck Delay", "delay"),
    GX + "gx_duck_delay_st_#_duck_delay_st_": ("Gx Duck Delay Stereo", "delay"),
    GX + "gx_echo_stereo#_echo_stereo": ("Gx Echo Stereo", "delay"),
    GX + "gx_mbdelay_#_mbdelay_": ("Gx Multiband Delay", "delay"),
    GX + "gx_mbecho_#_mbecho_": ("Gx Multiband Echo", "delay"),
    GX + "gxtubedelay#tubedelay": ("Gx Tube Delay", "delay"),
    GX + "gx_reverb_stereo#_reverb_stereo": ("Gx Reverb Stereo", "reverb"),
    GX + "gx_mbreverb_#_mbreverb_": ("Gx Multiband Reverb", "reverb"),
    # Guitarix, from Debian's guitarix-lv2 package (/usr/lib/lv2), not in other_lv2/
    GX + "gx_amp#GUITARIX": ("Gx Amplifier", "amp"),
    GX + "gx_amp_stereo#GUITARIX_ST": ("Gx Amplifier Stereo", "amp"),
    GX + "gx_jcm800pre_#_jcm800pre_": ("Gx JCM800 Pre", "amp"),
    GX + "gx_jcm800pre_st#_jcm800pre_st": ("Gx JCM800 Pre Stereo", "amp"),
    GX + "gxmetal_amp#metal_amp": ("Gx Metal Amp", "amp"),
    GX + "gxmetal_head#metal_head": ("Gx Metal Head", "amp"),
    GX + "gx_redeye#bigchump": ("Gx Redeye Big Chump", "amp"),
    GX + "gx_redeye#chump": ("Gx Redeye Chump", "amp"),
    GX + "gx_redeye#vibrochump": ("Gx Redeye Vibro Chump", "amp"),
    GX + "gx_cabinet#CABINET": ("Gx Cabinet", "cab"),
    GX + "gx_bmp_#_bmp_": ("Gx Big Muff Pi", "drive"),
    GX + "gxbooster#booster": ("Gx Booster", "drive"),
    GX + "gx_bossds1_#_bossds1_": ("Gx Boss DS-1", "drive"),
    GX + "gx_cstb_#_cstb_": ("Gx Colorsound Tonebender", "drive"),
    GX + "gx_hogsfoot_#_hogsfoot_": ("Gx Hog's Foot", "drive"),
    GX + "gx_hornet_#_hornet_": ("Gx Hornet", "drive"),
    GX + "gx_mole_#_mole_": ("Gx Mole", "drive"),
    GX + "gx_aclipper_#_aclipper_": ("Gx Rat", "drive"),
    GX + "gx_compressor#_compressor": ("Gx Compressor", "dynamics"),
    GX + "gx_susta_#_susta_": ("Gx Sustainer", "dynamics"),
    GX + "gx_colwah_#_colwah_": ("Gx Wah Wah", "filter"),
    GX + "gx_switched_tremolo_#_switched_tremolo_": ("Gx Switched Tremolo", "mod"),
    GX + "gxechocat#echocat": ("Gx Echo Cat", "delay"),
    GX + "gx_room_simulator_#_room_simulator_": ("Gx Room Simulator", "reverb"),
    GX + "gx_shimmizita_#_shimmizita_": ("Gx Shimmer Reverb", "reverb"),
    GX + "gx_zita_rev1_stereo#_zita_rev1_stereo": ("Gx Zita Reverb Stereo", "reverb"),
    GX + "gx_barkgraphiceq_#_barkgraphiceq_": ("Gx Bark Graphic EQ", "eq"),
    GX + "gx_graphiceq_#_graphiceq_": ("Gx Graphic EQ", "eq"),
    GX + "gx_hfb_#_hfb_": ("Gx HF Brightener", "eq"),
    GX + "gx_livelooper_#_livelooper_": ("Gx Live Looper", "other"),
    # TAP
    TAP + "chorusflanger": ("TAP Chorus/Flanger", "mod"),
    TAP + "doubler": ("TAP Fractal Doubler", "mod"),
    TAP + "vibrato": ("TAP Vibrato", "mod"),
    TAP + "echo": ("TAP Stereo Echo", "delay"),
    # Poly Effects (Beebo)
    POLY + "chorus": ("Poly Chorus", "mod"),
    POLY + "chorus_ext": ("Poly Chorus Ext", "mod"),
    POLY + "flanger": ("Poly Flanger", "mod"),
    POLY + "flanger_ext": ("Poly Flanger Ext", "mod"),
    POLY + "harm_trem": ("Poly Harmonic Trem", "mod"),
    POLY + "harm_trem_ext": ("Poly Harmonic Trem Ext", "mod"),
    POLY + "vibrato": ("Poly Vibrato", "mod"),
    POLY + "bitcrushed_delay": ("Poly Bitcrushed Delay", "delay"),
    # Infamous Plugins
    INF + "cheapdist": ("Infamous Cheap Dist", "drive"),
    INF + "bentdelay": ("Infamous Bent Delay", "delay"),
    # Other
    "https://chrisarndt.de/plugins/ykchorus": ("YK Chorus", "mod"),
}


# Never offered: the pedal has its own tuner (footswitch hold).
HIDDEN = {GX + "gxtuner#tuner"}

# Plugins in neither table: chain category from the plugin's LV2 class (lv2:DelayPlugin, ...), when it has one.
CLASS_CATEGORY = {
    "DelayPlugin": "delay", "ReverbPlugin": "reverb",
    "ChorusPlugin": "mod", "FlangerPlugin": "mod", "PhaserPlugin": "mod", "ModulatorPlugin": "mod",
    "DistortionPlugin": "drive", "WaveshaperPlugin": "drive", "AmplifierPlugin": "amp",
    "CompressorPlugin": "dynamics", "LimiterPlugin": "dynamics", "DynamicsPlugin": "dynamics",
    "GatePlugin": "gate", "ExpanderPlugin": "gate",
    "EQPlugin": "eq", "ParaEQPlugin": "eq", "MultiEQPlugin": "eq", "PitchPlugin": "pitch",
}


def class_category(plugin):
    """Chain category from the LV2 class, or None."""
    for c in getattr(plugin, "classes", None) or []:
        cat = CLASS_CATEGORY.get(c.rsplit("#", 1)[-1])
        if cat:
            return cat
    return None


def tidy_name(name, fam):
    """Readable name for a plugin not in THIRD_PARTY: \"Gxroom_simulator\" -> \"Gx Room Simulator\"."""
    if fam == "guitarix" and name[:2].lower() == "gx":
        rest = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name[2:].replace("_", " ").replace("-", " ")).split()
        return " ".join(["Gx"] + [w[:1].upper() + w[1:] for w in rest])
    if name[:1].islower():
        return name.replace("_", " ").title()
    return name


def family(uri):
    """Family id of a plugin URI ("other" when no family claims it)."""
    for fid, _, _, prefixes in FAMILIES:
        if any(uri.startswith(p) for p in prefixes):
            return fid
    tail = re.sub(r"[^a-z0-9]", "", uri.rstrip("/").rsplit("/", 1)[-1].lower())
    return "melon" if tail.startswith("melon") else "other"


def known_category(uri):
    """Chain category from THIRD_PARTY, or None."""
    entry = THIRD_PARTY.get(uri)
    return entry[1] if entry else None


def playable(plugin):
    """A pedal effect needs audio in and out (skips test-signal generators, MIDI-only plugins, ...)."""
    return bool(plugin.audio_in) and bool(plugin.audio_out)


def prepare(plugins):
    """Clean names for third-party plugins, drop the unplayable ones and sort by family, then name.
    Returns the new list (the order the LCD, the app and the plugin indexes use)."""
    out = []
    for p in plugins:
        if p.uri in HIDDEN:
            continue
        if not playable(p):
            print(f"  - {p.name}: no audio in/out, not offered on the pedal")
            continue
        p.family = family(p.uri)
        entry = THIRD_PARTY.get(p.uri)
        if entry:
            p.name = entry[0]
        elif p.family != "melon":
            p.name = tidy_name(p.name, p.family)
        out.append(p)
    out.sort(key=lambda p: (FAMILY_IDS.index(p.family), p.name.lower()))
    return out


def groups(plugins):
    """[(family id, first index, count)] for a list sorted by prepare()."""
    res = []
    for i, p in enumerate(plugins):
        fid = getattr(p, "family", None) or family(p.uri)
        if res and res[-1][0] == fid:
            res[-1][2] += 1
        else:
            res.append([fid, i, 1])
    return [tuple(g) for g in res]
