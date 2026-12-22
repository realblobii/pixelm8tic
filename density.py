"""Area-based pixel density for OBJ meshes, in model coordinates."""
from collections import defaultdict
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt


def _islands(lines, source):
    vertices, uv, names, groups = [], [], [], []
    for line in lines:
        if line.startswith('o '):
            names.append(line[2:].strip())
            groups.append([])
        elif line.startswith('v '):
            vertices.append(tuple(map(float, line.split()[1:4])))
        elif line.startswith('vt '):
            u, v = map(float, line.split()[1:3])
            uv.append((u, 1 - v))
        elif line.startswith('f '):
            if not groups:
                names.append('Mesh')
                groups.append([])
            face = [tuple(int(v) - 1 for v in pair.split('/')[:2]) for pair in line.split()[1:]]
            if len(face) != 3 or any(len(p) != 2 or min(p) < 0 for p in face):
                raise ValueError('Need triangulated OBJ with UVs')
            groups[-1].append(face)
    if not len(vertices) or not len(uv):
        raise ValueError('Mesh has no vertices or UVs')
    xyz, st = np.asarray(vertices), np.asarray(uv)
    if st.min() < -.0001 or st.max() > 1.0001:
        raise ValueError('Use one unwrapped UV tile in 0–1')
    for number, faces in enumerate(groups, 1):
        if not faces:
            continue
        # Join triangles only across edges shared in both position and UV.
        parent = list(range(len(faces)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        edges = {}
        for i, face in enumerate(faces):
            for a, b in zip(face, face[1:] + face[:1]):
                edge = (a, b) if a < b else (b, a)
                other = edges.setdefault(edge, i)
                parent[find(i)] = find(other)
        chunks = defaultdict(list)
        for i in range(len(faces)):
            chunks[find(i)].append(i)
        ids = np.asarray(faces)
        triangles = xyz[ids[:, :, 0]]
        a, b, c = triangles.transpose(1, 0, 2)
        area = np.linalg.norm(np.cross(b - a, c - a), axis=1) * .5
        tex = st[ids[:, :, 1]]
        a, b, c = tex.transpose(1, 0, 2)
        uvarea = np.abs(np.linalg.det(np.stack([b - a, c - a], axis=1))) * .5
        for indices in chunks.values():
            size = area[indices].sum()
            coverage = uvarea[indices].sum()
            if size > 1e-12 and coverage > 1e-12:
                yield number, names[number - 1], tex[indices], size, coverage


def islands(path):
    if hasattr(path, 'read'):
        yield from _islands(path, 'mesh')
        return
    path = Path(path)
    if not path.is_file():
        raise ValueError('Select an OBJ mesh to use uniform density')
    with path.open(encoding='utf8', errors='replace') as src:
        yield from _islands(src, path)


def parse_overrides(text):
    result = {}
    for entry in (text or '').split(';'):
        if not entry.strip():
            continue
        name, sep, value = entry.rpartition('=')
        if not sep or not name.strip() or not value.strip().isdigit() or not 1 <= int(value) <= 8192:
            raise ValueError('Use overrides like Metal=64;Lock=16')
        result[name.strip()] = int(value)
    return result


def overrides(job):
    return parse_overrides((job / 'overrides').read_text())


def render_texture(im, obj, cfg, quantize, ppm, units, overrides='', palette=None, dither=None, materials=None):
    """Pixelate one atlas using UV island density. Returns (image, csv_report)."""
    if ppm <= 0 or units <= 0:
        raise ValueError('Check pixels/m and units/m')
    manual = parse_overrides(overrides) if isinstance(overrides, str) else dict(overrides or {})
    mats = {int(k): manual[name] for k, name in (materials or {}).items() if name in manual}
    W, H = im.size
    src = im.convert('RGBA')
    out = src.copy()
    used = np.zeros((H, W), bool)
    stats = ['object,area_m2,uv_area,target_ppm,grid_w,grid_h,actual_ppm,overlap_pixels']
    for number, name, tri, area, uvarea in islands(obj):
        target = manual.get(name, mats.get(number, mats.get(0, ppm)))
        # For a unit UV square, N^2 * UV area = target^2 * physical area.
        meters2 = area / (units * units)
        N = target * np.sqrt(meters2 / uvarea)
        lo, hi = tri.min(axis=(0, 1)), tri.max(axis=(0, 1))
        # OBJ UVs come from signed 16-bit values. Snap near-integer bounds
        # within the packing tolerance to avoid adding a spurious row/column.
        bounds = np.array([lo, hi]) * [W, H]
        rounded = np.rint(bounds)
        bounds = np.where(abs(bounds - rounded) < np.array([W, H]) / 32767 + .00001, rounded, bounds)
        x, y = np.maximum(0, np.floor(bounds[0]).astype(int))
        r, b = np.minimum([W, H], np.ceil(bounds[1]).astype(int))
        if r <= x or b <= y:
            continue
        grid = np.clip(np.rint((hi - lo) * N).astype(int), 1, [min(2048, r - x), min(2048, b - y)])
        mask = Image.new('L', (r - x, b - y))
        pen = ImageDraw.Draw(mask)
        for face in tri * [W, H] - [x, y]:
            pen.polygon(face.flatten().tolist(), fill=255)
        inside = np.asarray(mask) > 0
        prev = used[y:b, x:r]
        overlap = int(np.count_nonzero(prev & inside))
        # First island owns shared texels. Keep a report for stacked UVs.
        write = inside & ~prev
        actual = np.sqrt(grid[0] * grid[1] * uvarea / np.prod(hi - lo) / meters2)
        stats.append(f'"{name.replace(chr(34), chr(34) * 2)}",{meters2:.7g},{uvarea:.7g},{target:g},{grid[0]},{grid[1]},{actual:.4f},{overlap}')
        if not write.any():
            continue
        tile = src.crop((x, y, r, b))
        # Extend nearest island pixels so resampling never picks up adjacent UVs.
        if not inside.all():
            idx = distance_transform_edt(~inside, return_distances=False, return_indices=True)
            tile = Image.fromarray(np.asarray(tile)[tuple(idx)])
        local = [*grid, *cfg[2:-1], 0]
        filtered = quantize(tile, local, palette, dither)
        out.paste(filtered, (int(x), int(y)), Image.fromarray(write))
        prev |= inside
    if not used.any():
        raise ValueError('No usable UV islands')
    return out, '\n'.join(stats) + '\n'


def render(im, job, cfg, quantize, palette, dither):
    ppm, units = map(float, (job / 'density').read_text().split())
    mats = {}
    for f in sorted(job.glob('mat-*'), key=lambda p: int(p.name[4:])):
        index, name = f.read_text().split(' ', 1)
        mats[int(index)] = name
    return render_texture(im, job / 'model.obj', cfg, quantize, ppm, units,
                          (job / 'overrides').read_text(), palette, dither, mats)
