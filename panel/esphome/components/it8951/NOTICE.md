# it8951 (modified copy of ESPHome's component)

This folder is a copy of the `it8951` display component from [ESPHome](https://github.com/esphome/esphome) 2026.10.1,
used as an `external_components` override by `e1003-food-panel.yaml`.

As in ESPHome, the C++ files here (`it8951.cpp`, `it8951.h`, `it8951_defs.h`) are licensed under the
GNU General Public License v3.0, and the Python files (`__init__.py`, `display.py`) under the MIT License.
Copyright belongs to the ESPHome authors listed in `CODEOWNERS` and in ESPHome's history.

Changes from ESPHome 2026.10.1:

- `it8951.h`: three lines that give the firmware direct access to the frame buffer (marked "Food Archiver P0"),
  so a pre-rendered 4-bit screen can be written without decoding an image.
- The controller is put to sleep 3 seconds after the last update, to save battery.
