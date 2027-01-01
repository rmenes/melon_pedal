# Melon Panel for the Waveshare ESP32-S3-Touch-LCD-3.5B. ESP-IDF 5.5. Run ../tools/prepare.sh once, then:
#   idf.py build && idf.py merge-bin -o melon-panel.bin
cmake_minimum_required(VERSION 3.16)
set(COMPONENTS main)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(melon-panel)
