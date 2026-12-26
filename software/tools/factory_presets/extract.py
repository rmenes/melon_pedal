#!/usr/bin/env python3
"""Builds melon-pedald's factory_presets.json from melon_plugins' FactoryPresets.h files.

Each plugin's FactoryPresets.h is compiled with g++ against a small JUCE-free stub
(stub/MelonPresets.h), so the pedal gets exactly the presets the plugins have on the computer.

    python3 extract.py ~/melon_plugins            # writes ../../melon-pedald/melon_pedald/factory_presets.json
    python3 extract.py ~/melon_plugins out.json

Output: {"Melon Chorus": [{"name": "...", "values": {"rate": 0.8, ...}}, ...], ...}
keyed by the plugin's PRODUCT_NAME (= LV2 doap:name). Values are in real units by parameter id;
parameters not listed take their default (as in the plugins). "Default" is not stored: the pedal adds it.

The mda synths' presets (Debian package mda-lv2) are read from /usr/lib/lv2/mda.lv2; without the package the ones
already in the output file are kept.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "melon-pedald", "melon_pedald", "factory_presets.json")

MDA_LV2 = "/usr/lib/lv2/mda.lv2"
PSET = "http://lv2plug.in/ns/ext/presets#"

MAIN = r"""
#include <cstdio>
#include "FactoryPresets.h"
static void esc (const std::string& s) { std::putchar ('"'); for (char c : s) { if (c == '"' || c == '\\') std::putchar ('\\'); std::putchar (c); } std::putchar ('"'); }
int main() {
    auto list = NS::factoryPresets();
    std::printf ("[");
    for (size_t i = 0; i < list.size(); ++i) {
        std::printf (i ? ",{\"name\":" : "{\"name\":"); esc (list[i].name); std::printf (",\"values\":{");
        for (size_t j = 0; j < list[i].values.size(); ++j) {
            if (j) std::printf (","); esc (list[i].values[j].first); std::printf (":%.9g", (double) list[i].values[j].second);
        }
        std::printf ("}}");
    }
    std::printf ("]\n");
}
"""


def mda_presets():
    """{display name on the pedal: presets} of the mda synths, from their LV2 preset files."""
    sys.path.insert(0, os.path.join(HERE, "..", "..", "melon-pedald"))
    from melon_pedald.catalog import LV2, RDF, RDFS
    from melon_pedald.families import MDA, THIRD_PARTY
    from melon_pedald.ttl import IRI, Graph
    result = {}
    for uri, (name, _) in THIRD_PARTY.items():
        path = os.path.join(MDA_LV2, uri[len(MDA):] + "-presets.ttl")
        if not (uri.startswith(MDA) and os.path.isfile(path)):
            continue
        g = Graph()
        with open(path, encoding="utf-8") as f:
            g.parse(f.read(), base="file://" + path)
        presets = []
        for p in g.subjects(IRI(RDF + "type"), IRI(PSET + "Preset")):
            values = {str(g.value(port, IRI(LV2 + "symbol"))): float(g.value(port, IRI(PSET + "value")))
                      for port in g.objects(p, IRI(LV2 + "port"))}
            label = str(g.value(p, IRI(RDFS + "label"))).strip()
            if label != "Default":            # the pedal adds its own
                presets.append({"name": label, "values": values})
        result[name] = sorted(presets, key=lambda p: p["name"].lower())
    return result


def main():
    src = os.path.abspath(os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/melon_plugins"))
    out = sys.argv[2] if len(sys.argv) > 2 else OUT
    result, failed = {}, []
    plugins = os.path.join(src, "plugins")
    for d in sorted(os.listdir(plugins)):
        hdr = os.path.join(plugins, d, "Source", "FactoryPresets.h")
        cml = os.path.join(plugins, d, "CMakeLists.txt")
        if not (os.path.isfile(hdr) and os.path.isfile(cml)):
            continue
        with open(cml, encoding="utf-8") as f:
            m = re.search(r'PRODUCT_NAME\s+"([^"]+)"', f.read())
        with open(hdr, encoding="utf-8") as f:
            ns = re.search(r"namespace\s+(\w+)\s*\{?\s*\n\s*(?:\{\s*)?inline\s+std::vector<melon::FactoryPreset>", f.read())
        if not (m and ns):
            failed.append(f"{d} (no product name / namespace)")
            continue
        with tempfile.TemporaryDirectory() as tmp:
            cpp, exe = os.path.join(tmp, "dump.cpp"), os.path.join(tmp, "dump")
            with open(cpp, "w") as f:
                f.write(MAIN.replace("NS::", ns.group(1) + "::"))
            cc = subprocess.run(["g++", "-std=c++17", "-O0", "-w", "-I", os.path.join(HERE, "stub"),
                                 "-I", os.path.join(plugins, d, "Source"), "-I", os.path.join(src, "shared"),
                                 cpp, "-o", exe], capture_output=True, text=True)
            if cc.returncode != 0:
                failed.append(f"{d}: {cc.stderr.strip().splitlines()[0] if cc.stderr else 'g++ failed'}")
                continue
            run = subprocess.run([exe], capture_output=True, text=True, check=True)
        result[m.group(1)] = json.loads(run.stdout)
        print(f"  {m.group(1):<32} {len(result[m.group(1)])} presets")
    mda = mda_presets()
    if not mda and os.path.isfile(out):
        with open(out, encoding="utf-8") as f:
            mda = {k: v for k, v in json.load(f).items() if k.startswith("mda ")}
        print("  mda-lv2 is not installed: its presets are kept as they are")
    for name, presets in mda.items():
        print(f"  {name:<32} {len(presets)} presets")
    result.update(mda)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1, sort_keys=True)
        f.write("\n")
    print(f"wrote {out} ({len(result)} plugins)")
    for x in failed:
        print(f"  ! skipped {x}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
