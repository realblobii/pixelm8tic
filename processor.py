"""Pixelm8tic settings and preview/export rendering."""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import density
import helper


@dataclass
class Settings:
    uniform_density: bool = False
    ppm: float = 24.0
    units: float = 1.0
    overrides: str = ''
    width: int = 128
    height: int = 128
    square: bool = True
    soft: int = 0
    mode: int = 0
    count: int = 32
    red: int = 5
    green: int = 5
    blue: int = 5
    preset: int = 0
    custom_palette: str = ''
    dither: int = 1
    strength: int = 20
    scale: int = 1
    custom_dither: str = ''
    small: bool = False


def cfg(settings: Settings):
    height = 0 if settings.square else int(settings.height)
    return [
        int(settings.width), height, int(settings.soft), int(settings.mode),
        int(settings.count), int(settings.red), int(settings.green), int(settings.blue),
        int(settings.preset), int(settings.dither), int(settings.strength),
        int(settings.scale), int(settings.small),
    ]


def _palette(settings: Settings):
    if settings.mode == 2 and settings.preset >= len(helper.RAMPS):
        if not settings.custom_palette:
            raise ValueError('Choose a custom palette PNG or cube LUT')
        path = Path(settings.custom_palette)
        if not path.is_file():
            raise ValueError('Custom palette file not found')
        return path
    return None


def _dither(settings: Settings):
    if settings.dither == 4:
        if not settings.custom_dither:
            raise ValueError('Choose a custom dither pattern image')
        path = Path(settings.custom_dither)
        if not path.is_file():
            raise ValueError('Custom dither file not found')
        return path
    return None


def validate(settings: Settings):
    if settings.uniform_density and (settings.ppm <= 0 or settings.units <= 0):
        raise ValueError('Check pixels/m and units/m')
    if not settings.uniform_density and settings.width < 1:
        raise ValueError('Columns must be at least 1')
    if not settings.uniform_density and not settings.square and settings.height < 1:
        raise ValueError('Rows must be at least 1')
    _palette(settings)
    _dither(settings)
    if settings.uniform_density:
        density.parse_overrides(settings.overrides)


def render_texture(image, settings: Settings, mesh_path=None, mesh_text=None):
    """Process one image with the given settings. Returns (image, csv_report_or_None)."""
    validate(settings)
    config = cfg(settings)
    palette = _palette(settings)
    dither = _dither(settings)
    if not settings.uniform_density:
        return helper.quantize(image, config, palette, dither), None
    if mesh_path is not None:
        with open(mesh_path, encoding='utf-8', errors='replace') as stream:
            return density.render_texture(
                image, stream, config, helper.quantize,
                settings.ppm, settings.units, settings.overrides, palette, dither)
    if mesh_text is not None:
        return density.render_texture(
            image, io.StringIO(mesh_text), config, helper.quantize,
            settings.ppm, settings.units, settings.overrides, palette, dither)
    raise ValueError('Load an OBJ/GLB model or pick an OBJ mesh for uniform density')
