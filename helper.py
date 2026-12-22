"""Pixelm8tic image processing: resampling, palette reduction and dithering."""
import numpy as np
from PIL import Image, ImageColor
from scipy.spatial import cKDTree

RAMPS = [
    '171326 423453 975076 e47a73 f2b477 fff0c2',
    '0d1932 19446c 247ba0 43b7b2 97dbcb eaffeb',
    '14261e 315443 70964c b8c960 f5edab',
    '211a16 4c3326 956039 c58c54 fdd488 fff2c9',
    '16131e 462782 9b4de3 fc569a ffac61 fff3d9 31ded8 3974df',
    '080d13 424957 8d949f f5f6f8',
    '261b38 423f72 4978a5 73afbf f1dfce e89890 a34962 663355',
    '151610 3c4725 859244 d4dc87',
    '160f10 69222c b92e32 f56a23 ffc22b fff4bd',
    '191828 39354c 616087 929bb8 d6dad9 fff9ed 99576e d09d81 46787d 8fcda4',
]

PALETTE_NAMES = [
    'Sunset', 'Lagoon', 'Moss', 'Sepia', 'Arcade',
    'Silver', 'Twilight', 'Handheld', 'Ember', 'Slate',
]


def colors(i):
    return np.array([ImageColor.getrgb('#' + s) for s in RAMPS[i].split()])


def threshold(kind, w, h, scale, custom):
    tile = np.array([[0, 2], [3, 1]])
    if kind == 0:
        return 0
    if kind == 4:
        tile = np.asarray(Image.open(custom).convert('L'), dtype=float) / 255 - .5
    else:
        if kind == 3:
            tile = np.array([[0, 1], [1, 0]]) * .5 - .25
        else:
            seed = tile
            for _ in range(kind):
                tile = np.block([[4 * tile + n for n in row] for row in seed])
            tile = (tile + .5) / tile.size - .5
    return tile[(np.arange(h) // scale % len(tile))[:, None], np.arange(w) // scale % tile.shape[1]][:, :, None]


def quantize(im, cfg, palette=None, custom=None):
    width, height, soft, mode, count, r, g, b, preset, dither, strength, scale, small = cfg
    w = min(im.width, max(1, width))
    h = min(2048, im.height, max(1, height or round(im.height * w / im.width)))
    src = im.convert('RGBA')
    grid = src.resize((w, h), Image.Resampling.BOX if soft else Image.Resampling.NEAREST)
    rgba = np.asarray(grid)
    rgb = rgba[:, :, :3].astype(np.float32)
    noise = threshold(dither, w, h, max(1, scale), custom) * (strength / 100)
    if mode == 1:
        levels = 2. ** np.array([r, g, b]) - 1
        out = np.floor(rgb * levels / 255 + .5 + noise).clip(0, levels) * 255 / levels
    elif mode == 3:
        out = rgb
    else:
        if mode == 0:
            visible = rgb[rgba[:, :, 3] > 0].astype('uint8')
            if not len(visible):
                return grid if small else src
            sample = Image.fromarray(visible.reshape(-1, 1, 3))
            indexed = sample.quantize(colors=count, method=Image.Quantize.MEDIANCUT)
            pal = np.array(indexed.getpalette()).reshape(-1, 3)[np.unique(indexed)]
        elif preset < len(RAMPS):
            pal = colors(preset)
        else:
            lut = np.asarray(Image.open(palette).convert('RGBA'))
            n = len(lut)
            if n > 1 and lut.shape[1] == n * n:
                # Horizontal blue slices, green rows, red columns.
                ix = np.floor(rgb * (n - 1) / 255 + .5 + noise).clip(0, n - 1).astype(int)
                out = lut[ix[:, :, 1], ix[:, :, 2] * n + ix[:, :, 0], :3]
                pal = None
            else:
                pal = np.unique(lut[lut[:, :, 3] > 0, :3], axis=0)
                if not 1 <= len(pal) <= 256:
                    raise ValueError('Use 1–256 swatches or a horizontal cube LUT')
        if pal is not None:
            tree = cKDTree(pal)
            # Project onto the nearest pair for palette-preserving dithering.
            if len(pal) == 1:
                out = np.broadcast_to(pal[0], rgb.shape)
            else:
                ids = tree.query(rgb, k=2)[1]
                a = pal[ids[:, :, 0]].astype(float)
                delta = pal[ids[:, :, 1]] - a
                t = ((rgb - a) * delta).sum(2) / np.maximum(1, (delta ** 2).sum(2))
                out = a + delta * ((t[:, :, None] + noise) > .5)
    result = Image.fromarray(np.dstack((np.rint(out).clip(0, 255).astype('uint8'), rgba[:, :, 3])))
    return result if small else result.resize(src.size, Image.Resampling.NEAREST)
