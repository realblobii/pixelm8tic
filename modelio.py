"""Load and save texture images, OBJ/MTL models and glTF/GLB models."""
from __future__ import annotations

import base64
import io
import json
import struct
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote_to_bytes

import numpy as np
from PIL import Image

IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.bmp', '.tga', '.webp', '.tif', '.tiff'}
MODEL_EXTS = {'.obj', '.glb', '.gltf'}


@dataclass
class Texture:
    key: object
    label: str
    image: Image.Image


@dataclass
class Source:
    path: Path
    kind: str
    textures: list[Texture]
    metadata: dict = field(default_factory=dict)
    mesh_obj_text: str | None = None

    @property
    def has_mesh(self):
        return self.kind == 'obj' or bool(self.mesh_obj_text)


def _resolve_ci(base: Path, reference: str) -> Path | None:
    """Resolve a relative reference, falling back to case-insensitive matching."""
    reference = reference.strip().strip('"').replace('\\', '/')
    if not reference:
        return None
    path = Path(reference)
    if path.is_absolute():
        return path if path.is_file() else None
    current = base
    for part in path.parts:
        if part in ('', '.'):
            continue
        if part == '..':
            current = current.parent
            continue
        candidate = current / part
        if candidate.exists():
            current = candidate
            continue
        try:
            match = next((entry for entry in current.iterdir() if entry.name.lower() == part.lower()), None)
        except OSError:
            match = None
        if match is None:
            return None
        current = match
    return current.resolve() if current.is_file() else None


def _open_image_bytes(data: bytes) -> Image.Image:
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        return image.copy()


def _open_image_path(path: Path) -> Image.Image:
    with Image.open(path) as image:
        image.load()
        return image.copy()


def _data_uri(uri: str) -> bytes:
    header, payload = uri.split(',', 1)
    if ';base64' in header.lower():
        return base64.b64decode(payload)
    return unquote_to_bytes(payload)


# ---------------------------------------------------------------------------
# OBJ / MTL

_MAP_OPTIONS = {
    '-blendu': 1, '-blendv': 1, '-cc': 1, '-clamp': 1, '-imf': 1,
    '-mm': 2, '-texres': 1, '-bm': 1, '-boost': 1, '-type': 1,
}


def _map_kd_reference(value: str) -> str:
    tokens = value.split()
    i = 0
    while i < len(tokens) and tokens[i].lower() in _MAP_OPTIONS:
        option = tokens[i].lower()
        i += 1 + _MAP_OPTIONS[option]
    while i < len(tokens) and tokens[i].lower() in ('-o', '-s', '-t'):
        i += 1
        count = 0
        while i < len(tokens) and count < 3:
            try:
                float(tokens[i])
            except ValueError:
                break
            i += 1
            count += 1
    return ' '.join(tokens[i:]).strip().strip('"')


def _parse_obj(path: Path):
    lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    mtllibs, missing = [], []
    for line in lines:
        stripped = line.strip()
        if stripped.lower().startswith('mtllib '):
            value = stripped[7:].strip()
            found = _resolve_ci(path.parent, value)
            if found:
                mtllibs.append(found)
                continue
            for token in value.split():
                found = _resolve_ci(path.parent, token)
                if found:
                    mtllibs.append(found)
                else:
                    missing.append(token)
    return lines, mtllibs, missing


def _mtl_textures(mtl_path: Path):
    textures, missing = [], []
    for line in mtl_path.read_text(encoding='utf-8', errors='replace').splitlines():
        stripped = line.strip()
        if stripped.lower().startswith('map_kd'):
            reference = _map_kd_reference(stripped[6:].strip())
            texture = _resolve_ci(mtl_path.parent, reference)
            if texture:
                textures.append(texture)
            elif reference:
                missing.append(reference)
    return textures, missing


def _load_obj(path: Path) -> Source:
    _, mtllibs, missing = _parse_obj(path)
    if not mtllibs:
        extra = f" Missing: {', '.join(missing)}." if missing else ''
        raise ValueError('OBJ has no readable MTL material library.' + extra)
    textures = []
    seen = set()
    for mtl in mtllibs:
        refs, mtl_missing = _mtl_textures(mtl)
        missing.extend(mtl_missing)
        for texture in refs:
            if texture in seen:
                continue
            seen.add(texture)
            try:
                image = _open_image_path(texture)
            except Exception:
                missing.append(texture.name)
                continue
            textures.append(Texture(texture, texture.name, image))
    if not textures:
        extra = f" Missing: {', '.join(missing)}." if missing else ''
        raise ValueError('No base-color textures found. Expected map_Kd in the MTL file.' + extra)
    labels = [t.label for t in textures]
    for texture in textures:
        if labels.count(texture.label) > 1:
            texture.label = f"{texture.label} ({texture.key.parent.name})"
    return Source(path, 'obj', textures, {'missing': missing}, None)


# ---------------------------------------------------------------------------
# glTF / GLB


def _read_glb_parts(path: Path):
    raw = path.read_bytes()
    if len(raw) < 12 or raw[:4] != b'glTF':
        raise ValueError('Not a valid GLB file')
    version, total = struct.unpack_from('<II', raw, 4)
    if version != 2:
        raise ValueError(f'Unsupported GLB version {version}')
    json_bytes, bin_data = None, None
    offset = 12
    while offset + 8 <= len(raw):
        length, kind = struct.unpack_from('<II', raw, offset)
        offset += 8
        data = raw[offset:offset + length]
        offset += length
        if offset % 4:
            offset += 4 - offset % 4
        if kind == 0x4E4F534A:
            json_bytes = data
        elif kind == 0x004E4942:
            bin_data = data
    if json_bytes is None:
        raise ValueError('GLB has no JSON chunk')
    doc = json.loads(json_bytes.decode('utf-8').rstrip('\x00 '))
    return doc, bin_data or b''


def _load_gltf_doc(path: Path):
    if path.suffix.lower() == '.glb':
        return _read_glb_parts(path)
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
    except Exception as exc:
        raise ValueError(f'Cannot read glTF JSON: {exc}') from exc
    return doc, None


def _buffers_for(doc, path: Path, bin_data):
    buffers = []
    for index, buffer in enumerate(doc.get('buffers', [])):
        uri = buffer.get('uri')
        if uri is None:
            buffers.append(bin_data if index == 0 and bin_data is not None else b'')
        elif uri.startswith('data:'):
            buffers.append(_data_uri(uri))
        else:
            found = _resolve_ci(path.parent, uri)
            buffers.append(found.read_bytes() if found else b'')
    return buffers


def _image_bytes(doc, buffers, index, base: Path):
    image = doc['images'][index]
    if 'bufferView' in image:
        view = doc['bufferViews'][image['bufferView']]
        buffer = buffers[view.get('buffer', 0)]
        start = view.get('byteOffset', 0)
        return buffer[start:start + view['byteLength']]
    uri = image.get('uri')
    if uri:
        if uri.startswith('data:'):
            return _data_uri(uri)
        found = _resolve_ci(base, uri)
        if found:
            return found.read_bytes()
    return None


_COMPONENTS = {
    5120: ('<i1', 1), 5121: ('<u1', 1), 5122: ('<i2', 2),
    5123: ('<u2', 2), 5125: ('<u4', 4), 5126: ('<f4', 4),
}
_COUNTS = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT2': 4, 'MAT3': 9, 'MAT4': 16}


def _read_accessor(doc, buffers, index):
    accessor = doc['accessors'][index]
    count = int(accessor['count'])
    components = _COUNTS[accessor['type']]
    if 'bufferView' not in accessor:
        return np.zeros((count, components), dtype=float)
    dtype_name, size = _COMPONENTS[accessor['componentType']]
    dtype = np.dtype(dtype_name)
    view = doc['bufferViews'][accessor['bufferView']]
    buffer = buffers[view.get('buffer', 0)]
    base = view.get('byteOffset', 0) + accessor.get('byteOffset', 0)
    stride = view.get('byteStride') or components * size
    if stride == components * size:
        data = np.frombuffer(buffer, dtype=dtype, count=count * components, offset=base)
        array = data.reshape(count, components).astype(float)
    else:
        array = np.empty((count, components), dtype=float)
        for row in range(count):
            array[row] = np.frombuffer(buffer, dtype=dtype, count=components,
                                       offset=base + row * stride).astype(float)
    if accessor.get('normalized'):
        component = accessor['componentType']
        if component == 5121:
            array /= 255.0
        elif component == 5123:
            array /= 65535.0
        elif component == 5120:
            array = np.maximum(array / 127.0, -1.0)
        elif component == 5122:
            array = np.maximum(array / 32767.0, -1.0)
    return array


def _node_matrix(node):
    if 'matrix' in node:
        return np.array(node['matrix'], dtype=float).reshape((4, 4), order='F')
    matrix = np.eye(4)
    if 'scale' in node:
        matrix = np.diag([*node['scale'], 1.0]) @ matrix
    if 'rotation' in node:
        x, y, z, w = node['rotation']
        length = x * x + y * y + z * z + w * w
        s = 2.0 / length if length else 0.0
        rotation = np.array([
            [1 - s * (y * y + z * z), s * (x * y - w * z), s * (x * z + w * y), 0],
            [s * (x * y + w * z), 1 - s * (x * x + z * z), s * (y * z - w * x), 0],
            [s * (x * z - w * y), s * (y * z + w * x), 1 - s * (x * x + y * y), 0],
            [0, 0, 0, 1],
        ])
        matrix = rotation @ matrix
    if 'translation' in node:
        translation = np.eye(4)
        translation[:3, 3] = node['translation']
        matrix = translation @ matrix
    return matrix


def _gltf_mesh_obj(doc, buffers):
    lines = []
    vertex_count = 0
    uv_count = 0
    geometry = False
    nodes = doc.get('nodes', [])
    meshes = doc.get('meshes', [])

    def emit_mesh(mesh_index, matrix, node_name, primitives):
        nonlocal vertex_count, uv_count, geometry
        mesh = meshes[mesh_index]
        name = node_name or mesh.get('name') or f'Mesh{mesh_index + 1}'
        for primitive in mesh.get('primitives', []):
            mode = primitive.get('mode', 4)
            attributes = primitive.get('attributes', {})
            if 'POSITION' not in attributes or 'TEXCOORD_0' not in attributes:
                continue
            if mode not in (4, 5, 6):
                continue
            positions = _read_accessor(doc, buffers, attributes['POSITION'])
            uvs = _read_accessor(doc, buffers, attributes['TEXCOORD_0'])
            if 'indices' in primitive:
                indices = _read_accessor(doc, buffers, primitive['indices']).reshape(-1).astype(int)
            else:
                indices = np.arange(len(positions))
            if mode == 4:
                if len(indices) < 3:
                    continue
                triangles = indices[:len(indices) // 3 * 3].reshape(-1, 3)
            elif mode == 5:
                triangles = np.array([[indices[i], indices[i + 1], indices[i + 2]]
                                      for i in range(len(indices) - 2)], dtype=int)
            else:
                triangles = np.array([[indices[0], indices[i], indices[i + 1]]
                                      for i in range(1, len(indices) - 1)], dtype=int)
            if not len(triangles):
                continue
            homogeneous = np.c_[positions, np.ones(len(positions))] @ matrix.T
            world = homogeneous[:, :3]
            base_v, base_vt = vertex_count, uv_count
            lines.append(f'o {name}')
            for x, y, z in world:
                lines.append(f'v {x:.10g} {y:.10g} {z:.10g}')
            # Some exporters offset UVs into another integer tile. Move them
            # back into 0-1 so density.py can grid them.
            shift = np.floor(uvs[:, :2].min(axis=0))
            for u, v in uvs[:, :2] - shift:
                # glTF UVs start at the top-left. OBJ stores bottom-left.
                lines.append(f'vt {u:.10g} {1 - v:.10g}')
            vertex_count += len(positions)
            uv_count += len(uvs)
            for a, b, c in triangles:
                lines.append(f'f {base_v + int(a) + 1}/{base_vt + int(a) + 1} '
                             f'{base_v + int(b) + 1}/{base_vt + int(b) + 1} '
                             f'{base_v + int(c) + 1}/{base_vt + int(c) + 1}')
            geometry = True

    visited = set()

    def visit(index, parent):
        if index in visited or not 0 <= index < len(nodes):
            return
        visited.add(index)
        node = nodes[index]
        matrix = parent @ _node_matrix(node)
        if 'mesh' in node and 0 <= node['mesh'] < len(meshes):
            emit_mesh(node['mesh'], matrix, node.get('name'), node.get('primitives'))
        for child in node.get('children', []):
            visit(child, matrix)

    scenes = doc.get('scenes')
    if scenes:
        scene_index = doc.get('scene', 0)
        roots = scenes[scene_index].get('nodes', []) if 0 <= scene_index < len(scenes) else []
    else:
        roots = []
    if not roots:
        children = {child for node in nodes for child in node.get('children', [])}
        roots = [i for i in range(len(nodes)) if i not in children]
    for root in roots:
        visit(root, np.eye(4))
    if not geometry:
        raise ValueError('No triangulated mesh with UVs found')
    return '\n'.join(lines) + '\n'


def _load_gltf(path: Path) -> Source:
    doc, bin_data = _load_gltf_doc(path)
    buffers = _buffers_for(doc, path, bin_data)
    images = doc.get('images', [])
    textures = doc.get('textures', [])
    materials = doc.get('materials', [])
    wanted, labels = [], {}

    def add(source_index, label):
        if not isinstance(source_index, int) or not 0 <= source_index < len(images):
            return
        if source_index not in wanted:
            wanted.append(source_index)
            labels[source_index] = label or f'Texture {source_index + 1}'
        elif label and labels[source_index].startswith('Texture '):
            labels[source_index] = label

    for material in materials:
        name = material.get('name') or 'Material'
        pbr = material.get('pbrMetallicRoughness') or {}
        base = pbr.get('baseColorTexture')
        if base and isinstance(base.get('index'), int) and base['index'] < len(textures):
            texture = textures[base['index']]
            source_index = texture.get('source')
            if source_index is None:
                source_index = (texture.get('extensions', {}).get('KHR_texture_basisu') or {}).get('source')
            add(source_index, name)
    if not wanted:
        wanted = list(range(len(images)))

    found = []
    missing = []
    for index in wanted:
        raw = _image_bytes(doc, buffers, index, path.parent)
        if raw is None:
            missing.append(f'Texture {index + 1}')
            continue
        try:
            image = _open_image_bytes(raw)
        except Exception:
            missing.append(f'Texture {index + 1}')
            continue
        found.append(Texture(index, labels.get(index, f'Texture {index + 1}'), image))
    if not found:
        raise ValueError('No readable textures found in the model')
    counts = {}
    for texture in found:
        counts[texture.label] = counts.get(texture.label, 0) + 1
    for texture in found:
        if counts[texture.label] > 1:
            texture.label = f'{texture.label} #{texture.key + 1}'

    mesh_text = None
    mesh_error = None
    try:
        mesh_text = _gltf_mesh_obj(doc, buffers)
    except Exception as exc:
        mesh_error = str(exc)
    return Source(path, path.suffix.lower().lstrip('.'), found,
                  {'missing': missing, 'mesh_error': mesh_error}, mesh_text)


def load_source(path) -> Source:
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError(f'File not found: {path}')
    suffix = path.suffix.lower()
    if suffix == '.obj':
        return _load_obj(path)
    if suffix in ('.glb', '.gltf'):
        return _load_gltf(path)
    if suffix in IMAGE_EXTS:
        try:
            image = _open_image_path(path)
        except Exception as exc:
            raise ValueError(f'Cannot read image: {exc}') from exc
        return Source(path, 'image', [Texture(path, path.name, image)])
    raise ValueError(f'Unsupported file type: {suffix or "(none)"}')


# ---------------------------------------------------------------------------
# Saving


def _write_glb(source_path: Path, images, out_path: Path):
    doc, bin_data = _read_glb_parts(source_path)
    buffers = doc.setdefault('buffers', [])
    if not buffers:
        buffers.append({'byteLength': 0})
    if 'uri' in buffers[0]:
        # Move an external buffer into the BIN chunk before appending images.
        found = _resolve_ci(source_path.parent, buffers[0].pop('uri'))
        bin_out = bytearray(found.read_bytes() if found else b'')
    else:
        bin_out = bytearray(bin_data or b'')
    doc.setdefault('bufferViews', [])
    for index, image in images.items():
        index = int(index)
        buffer = io.BytesIO()
        image.save(buffer, format='PNG')
        png = buffer.getvalue()
        if len(bin_out) % 4:
            bin_out.extend(b'\0' * (4 - len(bin_out) % 4))
        offset = len(bin_out)
        bin_out.extend(png)
        doc['bufferViews'].append({'buffer': 0, 'byteOffset': offset, 'byteLength': len(png)})
        entry = doc['images'][index]
        entry.pop('uri', None)
        entry['bufferView'] = len(doc['bufferViews']) - 1
        entry['mimeType'] = 'image/png'
    buffers[0]['byteLength'] = len(bin_out)
    json_raw = json.dumps(doc, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    json_chunk = json_raw + b' ' * ((-len(json_raw)) % 4)
    bin_chunk = bytes(bin_out) + b'\0' * ((-len(bin_out)) % 4)
    total = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
    output = bytearray(struct.pack('<4sII', b'glTF', 2, total))
    output.extend(struct.pack('<II', len(json_chunk), 0x4E4F534A))
    output.extend(json_chunk)
    output.extend(struct.pack('<II', len(bin_chunk), 0x004E4942))
    output.extend(bin_chunk)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(output)


def _write_gltf(source_path: Path, images, out_path: Path):
    doc = json.loads(source_path.read_text(encoding='utf-8'))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    for buffer in doc.get('buffers', []):
        uri = buffer.get('uri')
        if uri and not uri.startswith('data:'):
            found = _resolve_ci(source_path.parent, uri)
            if found:
                name = Path(uri).name
                target = out_path.parent / name
                if target.resolve() != found.resolve():
                    target.write_bytes(found.read_bytes())
                buffer['uri'] = name
    for index, image in images.items():
        index = int(index)
        name = f'{out_path.stem}_{index}.png'
        image.save(out_path.parent / name, format='PNG')
        entry = doc['images'][index]
        entry.pop('bufferView', None)
        entry.pop('mimeType', None)
        entry['uri'] = name
    out_path.write_text(json.dumps(doc, separators=(',', ':')), encoding='utf-8')


def _write_obj(source_path: Path, images, out_path: Path):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines, mtllibs, _ = _parse_obj(source_path)
    texture_names = {}
    reserved = set()
    for key, image in images.items():
        source_texture = Path(key)
        base = f'{out_path.stem}_{source_texture.stem}'
        name = base + '.png'
        suffix = 2
        while name.lower() in reserved or (out_path.parent / name).resolve() == source_texture.resolve():
            name = f'{base}_{suffix}.png'
            suffix += 1
        reserved.add(name.lower())
        image.save(out_path.parent / name, format='PNG')
        texture_names[source_texture.resolve()] = name

    out_mtls = []
    for number, mtl in enumerate(mtllibs):
        if len(mtllibs) == 1:
            out_mtl = out_path.with_suffix('.mtl')
        else:
            out_mtl = out_path.with_name(f'{out_path.stem}_{number + 1}.mtl')
        new_lines = []
        for line in mtl.read_text(encoding='utf-8', errors='replace').splitlines():
            stripped = line.strip()
            if stripped.lower().startswith('map_kd'):
                reference = _map_kd_reference(stripped[6:].strip())
                texture = _resolve_ci(mtl.parent, reference)
                if texture and texture.resolve() in texture_names:
                    line = f'map_Kd {texture_names[texture.resolve()]}'
            new_lines.append(line)
        out_mtl.write_text('\n'.join(new_lines) + '\n', encoding='utf-8')
        out_mtls.append(out_mtl.name)

    replaced = False
    obj_lines = []
    for line in lines:
        if line.strip().lower().startswith('mtllib '):
            if not replaced:
                obj_lines.append('mtllib ' + ' '.join(out_mtls))
                replaced = True
            continue
        obj_lines.append(line)
    if out_mtls and not replaced:
        obj_lines.insert(1, 'mtllib ' + ' '.join(out_mtls))
    out_path.write_text('\n'.join(obj_lines) + '\n', encoding='utf-8')


def save_results(source: Source, images, out_path) -> Path:
    """Save processed images for a source to out_path. Keeps original files intact."""
    out_path = Path(out_path)
    if out_path.resolve() == source.path.resolve():
        raise ValueError('Choose a different file name to keep the original intact')
    if source.kind == 'image':
        out_path.parent.mkdir(parents=True, exist_ok=True)
        next(iter(images.values())).save(out_path)
        return out_path
    if source.kind == 'obj':
        _write_obj(source.path, images, out_path)
        return out_path
    if source.kind == 'glb':
        _write_glb(source.path, images, out_path)
        return out_path
    if source.kind == 'gltf':
        _write_gltf(source.path, images, out_path)
        return out_path
    raise ValueError(f'Cannot save source type {source.kind}')
