# Pixelm8tic

A small cross-platform desktop app for pixelating model textures. Open a texture image, an OBJ + MTL model, or a GLB/glTF model, adjust the pixel grid, palette, and dithering with a live side-by-side preview, then save a pixelated copy.

![Treasure chest with unfiltered textures, a fixed grid, and two uniform densities](docs/chest-comparison.png)

[Treasure Chest](https://opengameart.org/content/treasure-chest) by WeaponGuy, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The comparison uses rebuilt UVs and textures processed with Pixelm8tic, rendered in Blender. See [old vs new vs untouched](docs/chest-new-vs-old-vs-untouched.png) for a direct comparison against the earlier shared-atlas output and original textures.

![Damaged Helmet standard vs pixelated at 256, 128 and 64](docs/helmet-comparison.png)

[Damaged Helmet](https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/DamagedHelmet) © 2018 ctxwing, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Shown unfiltered and pixelated at three resolutions, with the filtered base color shown unlit below each shaded render.

## Run

Requires Python 3 with Tkinter plus Pillow, NumPy and SciPy:

```sh
python3 -m pip install -r requirements.txt
python3 pixelm8tic.py
```

On Debian/Ubuntu, Tkinter may also need `sudo apt install python3-tk`. On Windows you can launch with `pythonw pixelm8tic.py` or double-click the file if `.py` is associated with Python. An optional file argument opens it immediately:

```sh
python3 pixelm8tic.py path/to/texture.png
python3 pixelm8tic.py path/to/model.glb
```

## Supported files

- **Texture images** — PNG, JPG, BMP, TGA, WebP and TIFF. The pixelated image is saved as PNG. An optional OBJ mesh can be selected for uniform texel density.
- **OBJ models** — textures come from `map_Kd` entries in the referenced MTL library. Saving writes a copy of the OBJ, its MTL, and the processed PNG textures.
- **GLB / glTF models** — base-color textures referenced by materials are loaded and previewed. Multiple textures can be picked from the Base texture list. Saving writes a copy of the model with the updated PNG textures. For GLB, images are embedded in the copy.

Original files are never overwritten. Temporary work is kept in memory; there are no background workers or installers.

## Uniform texel density

Enable **Use mesh + UV area per island** to give every UV island the same physical pixel size instead of using one fixed grid for the whole atlas. This uses the model's mesh and UV coordinates, or an optional OBJ mesh when editing a standalone texture.

- **Pixels / m** sets the target density and **Units / m** matches the model coordinates (1 for meters, 100 for centimeters, 1000 for millimeters).
- **Overrides** takes entries separated by semicolons such as `Chest=32;Lock=16`. Object names from the model take priority, and the fallback is the global Pixels / m value.
- The output stays at the full atlas size. Uncovered areas keep their input pixels. The status bar reports how many UV islands were processed.
- The mesh should use triangulated faces and one unwrapped 0–1 UV tile. Grid dimensions are capped at 2048 cells per axis.

Each island's grid is proportional to the square root of its physical area divided by its UV area. Dithering repeats in grid cells and restarts at island boundaries. Generated palettes are computed per island. Grid rounding, stretched UVs and source resolution can affect the achieved density.

## Controls

- **Grid** — columns, with optional separate rows when Square pixels is unchecked. Each grid dimension is capped at 2048 and the source dimension.
- **Sampling** — Nearest samples one texel per cell. Nearest softer averages the cell with a box filter.
- **Color mode** — Generated palette uses median cut with 2–256 colors. Per channel uses 1–8 bits per channel. Palette offers ten built-in ramps or a custom image: up to 256 distinct visible swatches, or an N² by N cube LUT with red across, green down and blue slices left to right. Original colors skips quantization.
- **Dither** — Off, Bayer 4×4, Bayer 8×8, Checker, or a custom grayscale pattern image. Blend controls threshold strength and Scale enlarges the pattern.
- **Save at grid size** — produces a small PNG. Leave it off to expand with nearest-neighbor to the source resolution. Uniform density always saves at full atlas size.
- **Reset Defaults** — restores 24 pixels/m, 1 unit/m, nearest sampling, a generated 32-color palette and 4×4 Bayer dithering at 20% strength.

## Checks

```sh
python3 test_filter.py
python3 test_density.py
```

The algorithms, controls and palettes are an independent adaptation of the [published Pixel8r feature list](https://actiondawg.itch.io/pixel8r2). Exact visual parity has not been verified.
