// Stand-in for melon_plugins' shared/MelonPresets.h (JUCE-free), used only by extract.py:
// just enough of juce::String and melon::FactoryPreset to compile each plugin's FactoryPresets.h.
#pragma once
#include <algorithm>
#include <cmath>
#include <string>
#include <utility>
#include <vector>

namespace juce
{
struct String : std::string
{
    String() = default;
    String (const char* s) : std::string (s) {}
    String (const std::string& s) : std::string (s) {}
    explicit String (int v) : std::string (std::to_string (v)) {}
    explicit String (size_t v) : std::string (std::to_string (v)) {}
};
inline String operator+ (const char* a, const String& b) { return String (std::string (a) + (const std::string&) b); }
inline String operator+ (const String& a, const char* b) { return String ((const std::string&) a + b); }
inline String operator+ (const String& a, const String& b) { return String ((const std::string&) a + (const std::string&) b); }
template <typename T> T jlimit (T lo, T hi, T v) { return std::max (lo, std::min (hi, v)); }
template <typename T> T jmin (T a, T b) { return std::min (a, b); }
template <typename T> T jmax (T a, T b) { return std::max (a, b); }
} // namespace juce

namespace melon
{
struct FactoryPreset
{
    juce::String name;
    std::vector<std::pair<juce::String, float>> values;
};
} // namespace melon
