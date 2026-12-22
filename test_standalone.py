"""Checks for standalone processing and model/texture save/load."""
import io
import json
import struct
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

import modelio
import processor
from processor import Settings


def make_glb(path, image):
    png = io.BytesIO()
    image.save(png, format='PNG')
    png = png.getvalue()
    index = struct.pack('<3H', 0, 1, 2)
    positions = struct.pack('<9f', 0, 0, 0, 1, 0, 0, 1, 1, 0)
    uvs = struct.pack('<6f', 0, 0, 1, 0, 1, 1)
    parts = [index, positions, uvs, png]
    views, data, offset = [], bytearray(), 0
    for raw, target in zip(parts, (34963, 34962, 34962, None)):
        data.extend(raw)
        while len(data) % 4:
            data.append(0)
        view = {'buffer': 0, 'byteOffset': offset, 'byteLength': len(raw)}
        if target:
            view['target'] = target
        views.append(view)
        offset = len(data)
    doc = {
        'asset': {'version': '2.0'},
        'scene': 0,
        'scenes': [{'nodes': [0]}],
        'nodes': [{'name': 'Tri', 'mesh': 0}],
        'meshes': [{'name': 'Tri', 'primitives': [{
            'attributes': {'POSITION': 1, 'TEXCOORD_0': 2},
            'indices': 0, 'material': 0,
        }]}],
        'materials': [{'name': 'Mat', 'pbrMetallicRoughness': {
            'baseColorTexture': {'index': 0}
        }}],
        'textures': [{'source': 0}],
        'images': [{'bufferView': 3, 'mimeType': 'image/png'}],
        'accessors': [
            {'bufferView': 0, 'componentType': 5123, 'count': 3, 'type': 'SCALAR'},
            {'bufferView': 1, 'componentType': 5126, 'count': 3, 'type': 'VEC3',
             'min': [0, 0, 0], 'max': [1, 1, 0]},
            {'bufferView': 2, 'componentType': 5126, 'count': 3, 'type': 'VEC2'},
        ],
        'bufferViews': views,
        'buffers': [{'byteLength': len(data)}],
    }
    json_chunk = json.dumps(doc, separators=(',', ':')).encode()
    json_chunk += b' ' * ((-len(json_chunk)) % 4)
    bin_chunk = bytes(data) + b'\0' * ((-len(data)) % 4)
    total = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
    raw = bytearray(struct.pack('<4sII', b'glTF', 2, total))
    raw.extend(struct.pack('<II', len(json_chunk), 0x4E4F534A))
    raw.extend(json_chunk)
    raw.extend(struct.pack('<II', len(bin_chunk), 0x004E4942))
    raw.extend(bin_chunk)
    path.write_bytes(raw)


def test_glb_and_density():
    rng = np.random.default_rng(3)
    image = Image.fromarray(rng.integers(0, 256, (32, 32, 3), dtype='uint8'))
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        model = folder / 'tri.glb'
        make_glb(model, image)
        source = modelio.load_source(model)
        assert source.kind == 'glb'
        assert len(source.textures) == 1 and source.textures[0].label == 'Mat'
        assert source.mesh_obj_text and 'Tri' in source.mesh_obj_text

        settings = Settings(width=16, count=8)
        out, report = processor.render_texture(source.textures[0].image, settings)
        assert report is None and out.size == (32, 32)
        saved = modelio.save_results(source, {source.textures[0].key: out}, folder / 'tri_pixelated.glb')
        loaded = modelio.load_source(saved)
        assert loaded.textures[0].image.getpixel((4, 4)) == out.getpixel((4, 4))

        dense, report = processor.render_texture(
            source.textures[0].image,
            Settings(uniform_density=True, ppm=8, units=1, count=8),
            None, source.mesh_obj_text)
        assert dense.size == (32, 32)
        assert len(report.strip().splitlines()) == 2


def test_obj_copy():
    rng = np.random.default_rng(4)
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        Image.fromarray(rng.integers(0, 256, (32, 32, 3), dtype='uint8')).save(folder / 'base.png')
        (folder / 'model.mtl').write_text('newmtl Mat\nmap_Kd base.png\n')
        (folder / 'model.obj').write_text('''mtllib model.mtl
o Tri
v 0 0 0
v 1 0 0
v 1 1 0
vt 0 0
vt 1 0
vt 1 1
f 1/1 2/2 3/3
''')
        source = modelio.load_source(folder / 'model.obj')
        assert len(source.textures) == 1
        settings = Settings(width=16, count=4)
        out, report = processor.render_texture(
            source.textures[0].image, settings, source.path)
        assert report is None
        saved = modelio.save_results(source, {source.textures[0].key: out}, folder / 'copy.obj')
        mtl = (folder / 'copy.mtl').read_text()
        assert 'copy_base.png' in mtl and (folder / 'copy_base.png').is_file()
        assert 'mtllib copy.mtl' in saved.read_text()
        dense, report = processor.render_texture(
            source.textures[0].image,
            Settings(uniform_density=True, ppm=8, units=1, overrides='Tri=16', count=4),
            source.path)
        assert dense.size == (32, 32)
        assert '"Tri",0.5,0.5,16,16,16,16.0000,0' in report


if __name__ == '__main__':
    test_glb_and_density()
    test_obj_copy()
    print('Standalone checks passed')
