# Pixelm8tic for ArmorPaint

Pixelate a painted model and import the result as a new base-color fill. Uniform density adjusts the grid for each UV island so a small lock and a large panel can share the same pixel size.

![Treasure chest with unfiltered textures, a fixed grid, and two uniform densities](docs/chest.webp)

[Treasure Chest](https://opengameart.org/content/treasure-chest) by WeaponGuy, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The comparison uses rebuilt UVs and textures processed with Pixelm8tic, rendered in Blender.

## Install on Windows or Linux

**Use the latest [upstream ArmorPaint](https://github.com/armory3d/armory/tree/main/paint) build.** On Arch Linux, we recommend `armorpaint-git`. Pixelm8tic uses the newer MiniC layer API tested at revision `c592c21`. The older 1.0 build with `ui_handle_create` is incompatible.

Download the [native installer](https://github.com/realblobii/pixelm8tic/releases/latest) for your architecture. Choose amd64 for most Intel and AMD computers, or arm64 for ARM devices. You need an existing installation of ArmorPaint with the MiniC plugin API, an internet connection and one current user session. Older JavaScript plugin versions are incompatible.

1. Close ArmorPaint. Run the Windows EXE or extract the Linux archive and launch the executable. Linux requires glibc, Zenity (GTK) and a systemd user session.
2. Confirm the detected ArmorPaint folder with **Yes** or select **No, browse…** to choose the folder containing `data/plugins`.
   - Linux automatically runs `find` as your normal user. It checks package locations first. Only after you choose **Yes** does it request authorization for a protected package under `/usr/lib`, `/usr/share`, `/usr/local/lib` or `/usr/local/share`. This requires polkit and a desktop authentication agent. Launch setup as your regular user.
   - For other locations and Windows, choose a writable copy of ArmorPaint.
3. Start ArmorPaint directly and enable **Preferences → Plugins → pixelm8tic.c**.

For a protected Linux package, a small privileged step creates a private `data/Pixelm8tic` folder owned by the installing user and writes the plugin entry to `data/plugins/pixelm8tic.c`. This setup supports one user per ArmorPaint installation. Python, downloads and the background worker run as the desktop user. If downloading fails after authorization, rerun setup to complete the installation.

The installer uses native dialogs. It fetches the current [uv](https://github.com/astral-sh/uv) release, checks the download against the release digest, then installs stable CPython 3 and binary wheels for Pillow, NumPy and SciPy. It does not require a system Python installation.

```text
ArmorPaint/data/
├── plugins/pixelm8tic.c
└── Pixelm8tic/
    ├── py/runtime/
    ├── py/venv/
    ├── helper.py
    ├── density.py
    ├── jobs/
    └── results/
```

For installer users, put optional palette.png and dither.png in `data/Pixelm8tic/`. Results are saved under that same folder. Linux uses a systemd user path unit. Windows uses a lightweight pythonw watcher registered under the current user's Run key. The processing worker exits after 15 idle seconds. The watcher starts it again on demand. Use one session per installation.

To unregister the watcher and remove the plugin entry, close ArmorPaint and run the command for your OS from `data/Pixelm8tic/`. Keep the results folder if your projects reference these images.

- Windows PowerShell — `.\py\venv\Scripts\python.exe register.py --remove`
- Linux — `./py/venv/bin/python register.py --remove`

For a protected Linux installation, remove the root-owned `data/plugins/pixelm8tic.c` with administrator rights after unregistering the watcher.

The executable also supports `--install /path/to/ArmorPaint` to specify the folder directly. Protected folders still require authorization. To build from source with Go 1.25+ and Bash, run `./installer/build.sh linux/amd64 windows/amd64`. This stages the embedded plugin sources and creates binaries in `dist/`. Experimental build targets include darwin/amd64 and darwin/arm64. The [installer notices](installer/NOTICES.txt) cover bundled components.

## Alternative Linux source checkout

Install Git, Bash, flock, Python 3 with venv, and the [ArmorPaint build dependencies](https://github.com/armory3d/armory/blob/c592c21da588054d8c99e048add7541536c133dc/base/docs/linux_deps.md). Use a Vulkan-capable desktop session.

```sh
git clone https://github.com/realblobii/pixelm8tic.git
cd pixelm8tic
./Start
```

On first launch, Setup builds a local copy of ArmorPaint from a pinned upstream revision. If Python dependencies are missing it installs them into a local virtual environment. On Linux with a systemd user session, Setup installs a per-user path watcher for this checkout. It activates Python only when the plugin signals it. No root access is required.

### Automatic startup for a source checkout

After building from source, open `ArmorPaint/ArmorPaint` directly. Enabling Pixelm8tic in Preferences → Plugins starts the Python helper automatically, including when ArmorPaint restores enabled plugins at startup. After 15 idle seconds Python exits. Clicking **Pixelate** wakes it again, even if the app has stayed open. A single project session per checkout is supported.

For an existing source checkout, run `./Autostart` once after updating and restart ArmorPaint. The command installs the plugin into this checkout’s ArmorPaint folder and enables a systemd user path unit watching `jobs/wake`. The watcher persists across logins and runs the local `helper.py` as your user. Use a trusted checkout. Check it with `./Autostart status` or remove it with `./Autostart remove` before moving or deleting the checkout. Run `./Autostart` again at the new location.

Without systemd, or with the watcher disabled, use `./Start` to run the helper for the lifetime of the app.

## Defaults

Use **Reset Defaults** to restore 24 pixels per meter, 1 model unit per meter, nearest sampling, a generated 32-color palette, and 4×4 Bayer dithering at 20% strength. The full-size result imports as a base-color fill. The comparison above uses different settings to illustrate the effect of density.

## Using the plugin

1. Open a project. Select the top paint layer so the new fill appears above your work.
2. Open the Plugins tab and expand Pixelm8tic. If hidden, check Preferences → Plugins → pixelm8tic.c.
3. Leave Uniform texel density enabled. Start at 24 pixels/m, set Units/m to match your mesh, and choose Generated palette with 32 colors. Click Pixelate. The plugin exports using your current settings, processes the base map locally and imports a PNG. By default it also creates a material and base-color fill.
4. Change your paint or settings and click **Pixelate** again. Pixelm8tic excludes its previous fills from the export and refreshes the result in place. Wait for import before changing projects.

The previous fill stays visible while the helper works. A failed run leaves it intact. A successful refresh moves the ungrouped output above new paint layers and hides older generated copies. Grouped outputs keep their position. With **Add base color fill** off, the plugin imports the recalculated PNG without changing the existing fill.

The plugin recognizes base-color-only fills when both the layer and material are named `Pixelm8tic` or a numbered variant like `Pixelm8tic.001`. Reserve these names for plugin output. To keep a version, rename its layer and hide it before recalculating. If another layer shares the output material, the plugin creates a separate fill to avoid modifying the shared material. Previous PNGs remain available in Textures and on disk.

Keep the export settings at generic, visible layers, PNG and one texture set. The generic base map is opaque. The fill leaves the other PBR channels alone. The output is a snapshot. It does not update while you paint. Keep files in `results/` with your project or pack the textures before moving it. Temporary exports use `jobs/`.

## Uniform texel density

The default measures each connected UV island using the mesh exported by ArmorPaint. Choose OBJ as the mesh export format and use a single non-overlapping 0–1 UV tile. One model unit equals one meter by default. Set Units/m to 100 for centimeter coordinates or 1000 for millimeters. Apply object scaling before importing. The OBJ snapshot uses stored mesh coordinates, independent of camera zoom.

Set Overrides to a semicolon-separated list such as `Steel=64;Lock=16`. Exact object names take priority over visible fill material names assigned to that object. A fill without an object assignment applies across the atlas. The uppermost matching fill at each scope wins. Painted masks and layered materials cannot assign separate densities within one island.

Each island uses a grid proportional to the square root of its physical area divided by its UV area. Dithering repeats in grid cells and restarts at island boundaries. Generated palettes are computed per island. Use a common LUT for identical colors. The output stays at full atlas size. Uncovered areas keep their input pixels. Each result includes a CSV showing requested and achieved average densities. Grid rounding, stretched UVs, source resolution and the 2048-cell limit per axis can affect the result. Overlapping UVs share pixels, with the first island taking priority.

Turn off Uniform texel density for fixed columns, optional independent rows and grid-size output. Run `python3 test_density.py` to check equal UV areas with different physical sizes, overrides and unit scaling.

## Controls

- Nearest samples one texel per cell. Nearest softer averages the cell. Unlock Square pixels to specify rows separately. Each grid dimension is capped at 2048 and the input dimension.
- Generated palette uses median cut with 2–256 colors. Per channel uses 1–8 bits each. Lookup table offers ten original palettes. Original colors skips quantization.
- For custom lookup, place `palette.png` beside Start. Use up to 256 distinct visible swatches or an N² by N cube LUT with red across, green down and blue slices left to right.
- Dither offers two Bayer sizes, checker and custom. Place a grayscale `dither.png` beside Start to tile your own pattern. Blend adjusts the threshold strength and Scale enlarges the pattern.
- Save at grid size makes a small PNG. Leave it off for nearest-neighbor expansion to the export resolution. Disable Add base color fill for texture import only.

## Build and checks

This independent adaptation follows the [published Pixel8r feature list](https://actiondawg.itch.io/pixel8r2). Its algorithms, controls and palettes are original. Exact visual parity has not been verified.

The tested upstream [ArmorPaint](https://github.com/armory3d/armory/tree/c592c21da588054d8c99e048add7541536c133dc/paint) was built from unmodified source for Linux x86-64 with Vulkan. Setup enables Pixelm8tic and disables texture filtering. See ArmorPaint/license.md. Other builds may use incompatible plugin APIs.

The launcher uses Bash, flock and Python 3 with Pillow, NumPy and SciPy. Run `python3 test_filter.py` from the folder to check the algorithms.
