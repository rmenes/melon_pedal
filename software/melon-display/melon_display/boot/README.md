# Boot animation sheets

One PNG per melon theme: the 88 frames of the Melon Pedal boot animation (320×240 each), 10 frames per
row, in frame order. `boot.json` holds the timing shared by every melon: 20 fps, frames 0–47 = the
2.4 s intro (played once), 48–87 = the 2.0 s loop (repeated until the controller is up).

The frames are made in the branding folder, `E:\ai-projects\melon-branding\boot-animation\<melon>\frames\`
(tools `build_boot_animation.py`, or `build_boot_chrome.py` where Edge or the web fonts aren't
available). To add a melon:

1. Build its frames in melon-branding.
2. Pack them into `<melon>.png` here (from `software/melon-display`):

   ```bash
   python3 - <<'PY'
   from PIL import Image
   key, src = "my-melon", r"E:/ai-projects/melon-branding/boot-animation/my-melon/frames"
   sheet = Image.new("RGB", (3200, 2160))
   for i in range(88):
       sheet.paste(Image.open(f"{src}/boot_{i:03d}.png").convert("RGB"), ((i % 10) * 320, (i // 10) * 240))
   sheet.save(f"melon_display/boot/{key}.png", optimize=True)
   PY
   ```

3. Add the melon to `PALETTES` in `../themes.py`, to `THEMES` in `melon-pedald/melon_pedald/hardware.py`
   and to `SWATCHES` in the app's `ui/ThemeCard.kt`.

A theme without a sheet falls back to the Watermelon animation.
