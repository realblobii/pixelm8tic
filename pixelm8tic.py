#!/usr/bin/env python3
"""Pixelm8tic: a small cross-platform texture pixelator with live preview."""
from __future__ import annotations

import argparse
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

import helper
import modelio
import processor

COLOR_MODES = ['Generated palette', 'Per channel', 'Palette', 'Original colors']
SAMPLING = ['Nearest', 'Nearest softer']
PATTERNS = ['Off', 'Bayer 4x4', 'Bayer 8x8', 'Checker', 'Custom pattern…']
PALETTES = helper.PALETTE_NAMES + ['Custom palette…']
IMAGE_TYPES = [
    ('Texture images', '*.png *.jpg *.jpeg *.bmp *.tga *.webp *.tif *.tiff'),
    ('All files', '*.*'),
]
MODEL_TYPES = [
    ('3D models', '*.obj *.glb *.gltf'),
    ('OBJ + MTL', '*.obj'),
    ('glTF binary', '*.glb'),
    ('All files', '*.*'),
]


class Preview(tk.Canvas):
    def __init__(self, master, smooth=False, **kwargs):
        super().__init__(master, background='#1c1e22', highlightthickness=1,
                         highlightbackground='#3a3e45', **kwargs)
        self.smooth = smooth
        self.image = None
        self.photo = None
        self.bind('<Configure>', self.redraw)

    def set_image(self, image):
        self.image = image
        self.redraw()

    def redraw(self, _event=None):
        self.delete('all')
        width, height = self.winfo_width(), self.winfo_height()
        if self.image is None or width < 4 or height < 4:
            return
        margin = 10
        image = self.image
        if image.mode not in ('RGB', 'RGBA', 'L'):
            image = image.convert('RGBA')
        scale = min((width - margin * 2) / image.width,
                    (height - margin * 2) / image.height)
        new_width = max(1, min(width - margin * 2, round(image.width * scale)))
        new_height = max(1, min(height - margin * 2, round(image.height * scale)))
        resample = (Image.Resampling.LANCZOS
                    if self.smooth or scale < 1 else Image.Resampling.NEAREST)
        shown = image.resize((new_width, new_height), resample)
        if shown.mode not in ('RGB', 'RGBA'):
            shown = shown.convert('RGBA')
        self.photo = ImageTk.PhotoImage(shown)
        self.create_image(width // 2, height // 2, image=self.photo, anchor='center')


class SliderControl(ttk.Frame):
    def __init__(self, parent, label, variable, low, high, suffix=''):
        super().__init__(parent)
        self.variable = variable
        self.suffix = suffix
        top = ttk.Frame(self)
        top.pack(fill='x')
        ttk.Label(top, text=label).pack(side='left')
        self.spin = ttk.Spinbox(top, from_=low, to=high, increment=1,
                                textvariable=variable, width=6)
        self.spin.pack(side='right')
        self.scale = ttk.Scale(self, from_=low, to=high, orient='horizontal',
                               variable=variable, command=self._changed)
        self.scale.pack(fill='x', pady=(2, 0))
        variable.trace_add('write', self._changed)

    def _changed(self, *_args):
        pass

    def set_enabled(self, enabled):
        state = 'normal' if enabled else 'disabled'
        self.scale.configure(state=state)
        self.spin.configure(state=state)


class App(tk.Tk):
    def __init__(self, initial_path=None):
        super().__init__()
        self.title('Pixelm8tic')
        self.geometry('1160x740')
        self.minsize(860, 560)

        self.source = None
        self.selected_texture_index = 0
        self.extra_mesh_path = None
        self.result_image = None
        self.report = None
        self._loading = False
        self._worker = None
        self._queue = queue.Queue()
        self._version = 0
        self._rendered_version = -1
        self._pending = False
        self._polling = False
        self._debounce = None

        self._create_variables()
        self._build_ui()
        self._refresh_controls()
        self.protocol('WM_DELETE_WINDOW', self._on_close)
        if initial_path:
            self.after(120, lambda: self.load_source(initial_path))

    # ---------------------------------------------------------------- variables
    def _create_variables(self):
        self.uniform_var = tk.BooleanVar(value=False)
        self.ppm_var = tk.StringVar(value='24')
        self.units_var = tk.StringVar(value='1')
        self.overrides_var = tk.StringVar(value='')
        self.width_var = tk.IntVar(value=128)
        self.height_var = tk.IntVar(value=128)
        self.square_var = tk.BooleanVar(value=True)
        self.soft_var = tk.StringVar(value=SAMPLING[0])
        self.mode_var = tk.StringVar(value=COLOR_MODES[0])
        self.count_var = tk.IntVar(value=32)
        self.red_var = tk.IntVar(value=5)
        self.green_var = tk.IntVar(value=5)
        self.blue_var = tk.IntVar(value=5)
        self.palette_var = tk.StringVar(value=PALETTES[0])
        self.dither_var = tk.StringVar(value=PATTERNS[1])
        self.strength_var = tk.IntVar(value=20)
        self.scale_var = tk.IntVar(value=1)
        self.small_var = tk.BooleanVar(value=False)
        self.custom_palette_var = tk.StringVar(value='')
        self.custom_dither_var = tk.StringVar(value='')
        self.texture_var = tk.StringVar(value='')
        self.source_info_var = tk.StringVar(value='No file open')
        self.mesh_info_var = tk.StringVar(value='No mesh loaded')
        self.status_var = tk.StringVar(value='Open a texture or model to begin.')

    def _build_ui(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self._build_toolbar()

        # Scrollable settings panel on the left.
        left = ttk.Frame(self, padding=(8, 8, 4, 8))
        left.grid(row=1, column=0, sticky='nsew')
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        canvas = tk.Canvas(left, highlightthickness=0, width=360)
        scrollbar = ttk.Scrollbar(left, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.grid(row=0, column=0, sticky='nsew')
        scrollbar.grid(row=0, column=1, sticky='ns')
        self.controls = ttk.Frame(canvas, padding=(0, 0, 8, 0))
        window = canvas.create_window((0, 0), window=self.controls, anchor='nw')
        self.controls.bind('<Configure>',
                           lambda _e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',
                    lambda e: canvas.itemconfigure(window, width=e.width))
        canvas.bind_all('<MouseWheel>', lambda e: self._on_mousewheel(canvas, e))

        self._build_source_section()
        self._build_density_section()
        self._build_grid_section()
        self._build_color_section()
        self._build_dither_section()
        self._build_action_section()

        # Preview and status on the right.
        right = ttk.Frame(self, padding=(4, 8, 8, 8))
        right.grid(row=1, column=1, sticky='nsew')
        right.columnconfigure(0, weight=1)
        right.columnconfigure(1, weight=1)
        right.rowconfigure(1, weight=1)
        ttk.Label(right, textvariable=self.source_info_var).grid(
            row=0, column=0, columnspan=2, sticky='w', pady=(0, 6))
        original_frame = ttk.LabelFrame(right, text='Original', padding=4)
        original_frame.grid(row=1, column=0, sticky='nsew', padx=(0, 4))
        original_frame.rowconfigure(0, weight=1)
        original_frame.columnconfigure(0, weight=1)
        self.original_preview = Preview(original_frame, smooth=True)
        self.original_preview.grid(row=0, column=0, sticky='nsew')
        result_frame = ttk.LabelFrame(right, text='Pixelated preview', padding=4)
        result_frame.grid(row=1, column=1, sticky='nsew', padx=(4, 0))
        result_frame.rowconfigure(0, weight=1)
        result_frame.columnconfigure(0, weight=1)
        self.result_preview = Preview(result_frame, smooth=False)
        self.result_preview.grid(row=0, column=0, sticky='nsew')
        self.status_label = ttk.Label(right, textvariable=self.status_var,
                                      wraplength=760, justify='left')
        self.status_label.grid(row=2, column=0, columnspan=2, sticky='w', pady=(6, 0))

        # Trace every setting to refresh the live preview.
        for var in (
            self.uniform_var, self.ppm_var, self.units_var, self.overrides_var,
            self.width_var, self.height_var, self.square_var, self.soft_var,
            self.mode_var, self.count_var, self.red_var, self.green_var,
            self.blue_var, self.palette_var, self.dither_var, self.strength_var,
            self.scale_var, self.small_var, self.custom_palette_var,
            self.custom_dither_var,
        ):
            var.trace_add('write', self._on_control_change)

    def _on_mousewheel(self, canvas, event):
        if getattr(event, 'num', None) == 4:
            canvas.yview_scroll(-1, 'units')
        elif getattr(event, 'num', None) == 5:
            canvas.yview_scroll(1, 'units')
        elif event.delta:
            canvas.yview_scroll(-1 if event.delta > 0 else 1, 'units')

    def _build_toolbar(self):
        bar = ttk.Frame(self, padding=(8, 8, 8, 0))
        bar.grid(row=0, column=0, columnspan=2, sticky='ew')
        ttk.Button(bar, text='Open Texture…', command=self.open_texture).pack(side='left')
        ttk.Button(bar, text='Open Model…', command=self.open_model).pack(side='left', padx=(6, 0))
        ttk.Separator(bar, orient='vertical').pack(side='left', fill='y', padx=10)
        ttk.Button(bar, text='Save Pixelated Copy…', command=self.save_copy).pack(side='left')
        ttk.Label(bar, text='Accepts PNG/JPG textures, OBJ+MTL or GLB/glTF models'
                  ).pack(side='right')

    # --------------------------------------------------------------- left panels
    def _build_source_section(self):
        section = ttk.LabelFrame(self.controls, text='Source', padding=8)
        section.pack(fill='x', pady=(0, 8))
        row = ttk.Frame(section)
        row.pack(fill='x')
        ttk.Button(row, text='Open Texture…', command=self.open_texture).pack(side='left')
        ttk.Button(row, text='Open Model…', command=self.open_model).pack(side='left', padx=(6, 0))
        self.texture_row = ttk.Frame(section)
        self.texture_row.pack(fill='x', pady=(6, 0))
        ttk.Label(self.texture_row, text='Base texture').pack(side='left')
        self.texture_combo = ttk.Combobox(self.texture_row, textvariable=self.texture_var,
                                          state='readonly', width=20)
        self.texture_combo.pack(side='right')
        self.texture_combo.bind('<<ComboboxSelected>>', self._texture_selected)
        mesh_row = ttk.Frame(section)
        mesh_row.pack(fill='x', pady=(6, 0))
        ttk.Button(mesh_row, text='Pick OBJ Mesh…', command=self.pick_mesh).pack(side='left')
        ttk.Button(mesh_row, text='Clear', width=6, command=self.clear_mesh).pack(side='left', padx=(4, 0))
        ttk.Label(section, textvariable=self.mesh_info_var, wraplength=320).pack(
            anchor='w', pady=(4, 0))

    def _build_density_section(self):
        section = ttk.LabelFrame(self.controls, text='Uniform texel density', padding=8)
        section.pack(fill='x', pady=(0, 8))
        ttk.Checkbutton(section, text='Use mesh + UV area per island',
                        variable=self.uniform_var).pack(anchor='w')
        self.uniform_widgets = []
        row = ttk.Frame(section)
        row.pack(fill='x', pady=(4, 0))
        ttk.Label(row, text='Pixels / m').pack(side='left')
        ppm_entry = ttk.Entry(row, textvariable=self.ppm_var, width=8)
        ppm_entry.pack(side='left', padx=(6, 12))
        ttk.Label(row, text='Units / m').pack(side='left')
        units_entry = ttk.Entry(row, textvariable=self.units_var, width=8)
        units_entry.pack(side='left', padx=(6, 0))
        self.uniform_widgets.extend([ppm_entry, units_entry])
        overrides_row = ttk.Frame(section)
        overrides_row.pack(fill='x', pady=(6, 0))
        ttk.Label(overrides_row, text='Overrides').pack(anchor='w')
        overrides_entry = ttk.Entry(overrides_row, textvariable=self.overrides_var)
        overrides_entry.pack(fill='x', pady=(2, 0))
        ttk.Label(overrides_row, text='Object name = px/m, e.g. Chest=32;Lock=16',
                  wraplength=320).pack(anchor='w')
        self.uniform_widgets.append(overrides_entry)

    def _build_grid_section(self):
        section = ttk.LabelFrame(self.controls, text='Grid', padding=8)
        section.pack(fill='x', pady=(0, 8))
        self.grid_widgets = []
        columns = SliderControl(section, 'Columns', self.width_var, 1, 2048)
        columns.pack(fill='x')
        self.grid_widgets.append(columns)
        square = ttk.Checkbutton(section, text='Square pixels (auto rows)',
                                 variable=self.square_var)
        square.pack(anchor='w', pady=(4, 0))
        self.grid_widgets.append(square)
        rows = SliderControl(section, 'Rows', self.height_var, 1, 2048)
        rows.pack(fill='x')
        self.rows_control = rows
        self.grid_widgets.append(rows)

    def _build_color_section(self):
        section = ttk.LabelFrame(self.controls, text='Color', padding=8)
        section.pack(fill='x', pady=(0, 8))
        row = ttk.Frame(section)
        row.pack(fill='x')
        ttk.Label(row, text='Sampling').pack(side='left')
        sampling = ttk.Combobox(row, textvariable=self.soft_var, values=SAMPLING,
                                state='readonly', width=18)
        sampling.pack(side='right')
        mode_row = ttk.Frame(section)
        mode_row.pack(fill='x', pady=(6, 0))
        ttk.Label(mode_row, text='Color mode').pack(side='left')
        modes = ttk.Combobox(mode_row, textvariable=self.mode_var, values=COLOR_MODES,
                             state='readonly', width=18)
        modes.pack(side='right')
        self.color_options = ttk.Frame(section)
        self.color_options.pack(fill='x', pady=(4, 0))

        self.count_row = ttk.Frame(self.color_options)
        self.count_control = SliderControl(self.count_row, 'Colors', self.count_var, 2, 256)
        self.count_control.pack(fill='x')

        self.bits_row = ttk.Frame(self.color_options)
        self.bits_controls = []
        for label, var in (('Red bits', self.red_var), ('Green bits', self.green_var),
                           ('Blue bits', self.blue_var)):
            control = SliderControl(self.bits_row, label, var, 1, 8)
            control.pack(fill='x')
            self.bits_controls.append(control)

        self.palette_row = ttk.Frame(self.color_options)
        palette_top = ttk.Frame(self.palette_row)
        palette_top.pack(fill='x')
        ttk.Label(palette_top, text='Palette').pack(side='left')
        palette_combo = ttk.Combobox(palette_top, textvariable=self.palette_var,
                                     values=PALETTES, state='readonly', width=18)
        palette_combo.pack(side='right')
        self.palette_custom_row = ttk.Frame(self.palette_row)
        palette_custom = ttk.Frame(self.palette_custom_row)
        palette_custom.pack(fill='x', pady=(4, 0))
        ttk.Button(palette_custom, text='Choose palette…',
                   command=self.choose_palette).pack(side='left')
        ttk.Label(self.palette_custom_row, textvariable=self.custom_palette_var,
                  wraplength=300).pack(anchor='w', pady=(2, 0))
        ttk.Label(self.palette_row,
                  text='PNG swatches or square cube LUT (red across, green down).',
                  wraplength=320).pack(anchor='w', pady=(4, 0))

    def _build_dither_section(self):
        section = ttk.LabelFrame(self.controls, text='Dither', padding=8)
        section.pack(fill='x', pady=(0, 8))
        row = ttk.Frame(section)
        row.pack(fill='x')
        ttk.Label(row, text='Pattern').pack(side='left')
        dither = ttk.Combobox(row, textvariable=self.dither_var, values=PATTERNS,
                              state='readonly', width=18)
        dither.pack(side='right')
        self.dither_options = ttk.Frame(section)
        self.dither_options.pack(fill='x', pady=(4, 0))
        self.strength_control = SliderControl(self.dither_options, 'Blend %',
                                              self.strength_var, 0, 100)
        self.strength_control.pack(fill='x')
        self.scale_control = SliderControl(self.dither_options, 'Scale',
                                           self.scale_var, 1, 8)
        self.scale_control.pack(fill='x')
        self.dither_custom_row = ttk.Frame(self.dither_options)
        ttk.Button(self.dither_custom_row, text='Choose pattern…',
                   command=self.choose_dither).pack(side='left')
        ttk.Label(self.dither_custom_row, textvariable=self.custom_dither_var,
                  wraplength=300).pack(anchor='w', pady=(2, 0))

    def _build_action_section(self):
        section = ttk.LabelFrame(self.controls, text='Output', padding=8)
        section.pack(fill='x', pady=(0, 8))
        self.small_check = ttk.Checkbutton(
            section, text='Save at grid size (otherwise expand to source size)',
            variable=self.small_var)
        self.small_check.pack(anchor='w')
        row = ttk.Frame(section)
        row.pack(fill='x', pady=(8, 0))
        ttk.Button(row, text='Reset Defaults', command=self.reset_defaults).pack(side='left')
        ttk.Button(row, text='Save Pixelated Copy…', command=self.save_copy).pack(side='right')

    # --------------------------------------------------------------- state helpers
    def _refresh_controls(self):
        if not hasattr(self, 'dither_options'):
            return
        uniform = self.uniform_var.get()
        for widget in self.uniform_widgets:
            widget.configure(state='normal' if uniform else 'disabled')
        for widget in self.grid_widgets:
            for child in [widget, *widget.winfo_children()]:
                try:
                    child.configure(state='normal' if not uniform else 'disabled')
                except tk.TclError:
                    pass
        self.rows_control.set_enabled(not uniform and not self.square_var.get())
        self.small_check.configure(state='normal' if not uniform else 'disabled')

        mode = self._mode_index()
        for frame in (self.count_row, self.bits_row, self.palette_row):
            frame.pack_forget()
        if mode == 0:
            self.count_row.pack(fill='x')
        elif mode == 1:
            self.bits_row.pack(fill='x')
        elif mode == 2:
            self.palette_row.pack(fill='x')
            if self._palette_index() == len(helper.RAMPS):
                self.palette_custom_row.pack(fill='x')
            else:
                self.palette_custom_row.pack_forget()

        dither = self._dither_index()
        if dither == 0:
            self.dither_options.pack_forget()
        else:
            self.dither_options.pack(fill='x', pady=(4, 0))
            if dither == 4:
                self.dither_custom_row.pack(fill='x', pady=(4, 0))
            else:
                self.dither_custom_row.pack_forget()

    def _mode_index(self):
        try:
            return COLOR_MODES.index(self.mode_var.get())
        except ValueError:
            return 0

    def _palette_index(self):
        try:
            return PALETTES.index(self.palette_var.get())
        except ValueError:
            return 0

    def _dither_index(self):
        try:
            return PATTERNS.index(self.dither_var.get())
        except ValueError:
            return 0

    def _soft_index(self):
        try:
            return SAMPLING.index(self.soft_var.get())
        except ValueError:
            return 0

    def _read_settings(self):
        try:
            ppm = float(self.ppm_var.get())
            units = float(self.units_var.get())
        except (ValueError, tk.TclError):
            raise ValueError('Pixels/m and Units/m must be numbers')
        if not (ppm > 0 and units > 0):
            raise ValueError('Pixels/m and Units/m must be positive')
        try:
            width = int(self.width_var.get())
            height = int(self.height_var.get())
            count = int(self.count_var.get())
            red = int(self.red_var.get())
            green = int(self.green_var.get())
            blue = int(self.blue_var.get())
            strength = int(self.strength_var.get())
            scale = int(self.scale_var.get())
        except (ValueError, tk.TclError):
            raise ValueError('Grid, palette and dither values must be integers')
        mode = self._mode_index()
        preset = self._palette_index()
        if mode == 2 and preset >= len(helper.RAMPS) and not self.custom_palette_var.get():
            raise ValueError('Choose a custom palette PNG or cube LUT')
        if self._dither_index() == 4 and not self.custom_dither_var.get():
            raise ValueError('Choose a custom dither pattern image')
        return processor.Settings(
            uniform_density=bool(self.uniform_var.get()),
            ppm=ppm, units=units, overrides=self.overrides_var.get(),
            width=width, height=height, square=bool(self.square_var.get()),
            soft=self._soft_index(), mode=mode, count=count,
            red=red, green=green, blue=blue, preset=preset,
            custom_palette=self.custom_palette_var.get(),
            dither=self._dither_index(), strength=strength, scale=scale,
            custom_dither=self.custom_dither_var.get(),
            small=bool(self.small_var.get()),
        )

    def _set_status(self, text, error=False):
        self.status_var.set(text)
        self.status_label.configure(foreground='#b3261e' if error else '')

    def _on_control_change(self, *_args):
        if self._loading:
            return
        self._refresh_controls()
        if self.source is None:
            return
        self._version += 1
        if self._debounce is not None:
            self.after_cancel(self._debounce)
        self._debounce = self.after(200, self._start_preview)

    def _texture_selected(self, _event=None):
        if self.source is None:
            return
        label = self.texture_var.get()
        for index, texture in enumerate(self.source.textures):
            if texture.label == label:
                self.selected_texture_index = index
                break
        self.original_preview.set_image(self.source.textures[self.selected_texture_index].image)
        self.result_image = None
        self.result_preview.set_image(None)
        self._on_control_change()

    # --------------------------------------------------------------- file loading
    def open_texture(self):
        path = filedialog.askopenfilename(title='Open texture', filetypes=IMAGE_TYPES)
        if path:
            self.load_source(path)

    def open_model(self):
        path = filedialog.askopenfilename(title='Open model', filetypes=MODEL_TYPES)
        if path:
            self.load_source(path)

    def pick_mesh(self):
        path = filedialog.askopenfilename(title='Choose OBJ mesh for density',
                                          filetypes=[('OBJ mesh', '*.obj'), ('All files', '*.*')])
        if not path:
            return
        self.extra_mesh_path = Path(path).resolve()
        self._update_source_info()
        self._on_control_change()

    def clear_mesh(self):
        self.extra_mesh_path = None
        self._update_source_info()
        self._on_control_change()

    def load_source(self, path):
        try:
            source = modelio.load_source(path)
        except Exception as exc:
            messagebox.showerror('Pixelm8tic', str(exc))
            return
        self.source = source
        self.selected_texture_index = 0
        self.extra_mesh_path = None
        self.result_image = None
        self.report = None
        self.result_preview.set_image(None)

        labels = [texture.label for texture in source.textures]
        self.texture_combo.configure(values=labels)
        self.texture_var.set(labels[0])
        if len(labels) > 1:
            self.texture_row.pack(fill='x', pady=(6, 0))
        else:
            self.texture_row.pack_forget()
        self.original_preview.set_image(source.textures[0].image)
        self._update_source_info()
        self._refresh_controls()
        self._set_status('Rendering preview…')
        if self._debounce is not None:
            self.after_cancel(self._debounce)
            self._debounce = None
        self._version += 1
        self._pending = False
        self._start_preview()

    def _update_source_info(self):
        if self.source is None:
            self.source_info_var.set('No file open')
            self.mesh_info_var.set('No mesh loaded')
            return
        source = self.source
        selected = source.textures[self.selected_texture_index]
        info = f'{source.path.name}  •  {selected.label}  •  {selected.image.width} × {selected.image.height}'
        if len(source.textures) > 1:
            info += f'  •  {len(source.textures)} base-color textures'
        if source.metadata.get('missing'):
            info += f"  •  missing: {', '.join(source.metadata['missing'][:3])}"
        self.source_info_var.set(info)
        if source.kind == 'obj':
            self.mesh_info_var.set(f'Mesh: {source.path.name} (from model)')
        elif source.kind in ('glb', 'gltf'):
            if source.mesh_obj_text:
                self.mesh_info_var.set(f'Mesh: {source.path.name} (from model)')
            else:
                self.mesh_info_var.set(f"Mesh unavailable: {source.metadata.get('mesh_error') or 'no geometry'}")
        elif self.extra_mesh_path is not None:
            self.mesh_info_var.set(f'Mesh: {self.extra_mesh_path.name}')
        else:
            self.mesh_info_var.set('Mesh: none selected (optional for image textures)')

    def _mesh_for_render(self):
        if self.source is None:
            return None, None
        if self.source.kind == 'obj':
            return self.source.path, None
        if self.source.kind in ('glb', 'gltf'):
            if not self.source.mesh_obj_text:
                raise ValueError('This model has no usable UV mesh. Turn off uniform density.')
            return None, self.source.mesh_obj_text
        if self.extra_mesh_path is not None:
            return self.extra_mesh_path, None
        return None, None

    def choose_palette(self):
        path = filedialog.askopenfilename(
            title='Choose palette PNG or cube LUT',
            filetypes=[('Image / LUT', '*.png *.jpg *.jpeg *.bmp *.webp'), ('All files', '*.*')])
        if path:
            self.custom_palette_var.set(path)

    def choose_dither(self):
        path = filedialog.askopenfilename(
            title='Choose dither pattern image',
            filetypes=[('Images', '*.png *.jpg *.jpeg *.bmp *.tga *.webp *.tif *.tiff'),
                       ('All files', '*.*')])
        if path:
            self.custom_dither_var.set(path)

    def reset_defaults(self):
        defaults = processor.Settings()
        self._loading = True
        try:
            self.uniform_var.set(defaults.uniform_density)
            self.ppm_var.set(str(defaults.ppm))
            self.units_var.set(str(defaults.units))
            self.overrides_var.set(defaults.overrides)
            self.width_var.set(defaults.width)
            self.height_var.set(defaults.height)
            self.square_var.set(defaults.square)
            self.soft_var.set(SAMPLING[defaults.soft])
            self.mode_var.set(COLOR_MODES[defaults.mode])
            self.count_var.set(defaults.count)
            self.red_var.set(defaults.red)
            self.green_var.set(defaults.green)
            self.blue_var.set(defaults.blue)
            self.palette_var.set(PALETTES[defaults.preset])
            self.dither_var.set(PATTERNS[defaults.dither])
            self.strength_var.set(defaults.strength)
            self.scale_var.set(defaults.scale)
            self.small_var.set(defaults.small)
            self.custom_palette_var.set('')
            self.custom_dither_var.set('')
        finally:
            self._loading = False
        self._refresh_controls()
        self._on_control_change()

    # --------------------------------------------------------------- preview worker
    def _start_preview(self):
        self._debounce = None
        if self.source is None:
            return
        if self._worker is not None and self._worker.is_alive():
            self._pending = True
            return
        try:
            settings = self._read_settings()
            mesh_path, mesh_text = self._mesh_for_render()
        except Exception as exc:
            self.result_image = None
            self.result_preview.set_image(None)
            self._set_status(str(exc), error=True)
            return
        image = self.source.textures[self.selected_texture_index].image
        version = self._version
        self._pending = False
        self._rendered_version = version
        self._set_status('Rendering preview…')
        results = self._queue

        def work():
            try:
                result, report = processor.render_texture(image, settings, mesh_path, mesh_text)
                results.put((version, result, report, None))
            except Exception as exc:
                results.put((version, None, None, str(exc)))

        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()
        if not self._polling:
            self._polling = True
            self.after(30, self._poll_preview)

    def _poll_preview(self):
        while True:
            try:
                version, image, report, error = self._queue.get_nowait()
            except queue.Empty:
                break
            if version != self._version:
                continue
            if error is not None:
                self.result_image = None
                self.report = None
                self.result_preview.set_image(None)
                self._set_status(error, error=True)
            else:
                self.result_image = image
                self.report = report
                self.result_preview.set_image(image)
                message = f'Preview: {image.width} × {image.height} px'
                if report:
                    lines = [line for line in report.strip().splitlines()[1:] if line.strip()]
                    message += f'  •  {len(lines)} UV islands processed'
                self._set_status(message)
        if self._worker is not None and self._worker.is_alive():
            self.after(30, self._poll_preview)
            return
        self._worker = None
        self._polling = False
        if self._pending or (self.source is not None and self._rendered_version != self._version):
            self._pending = False
            self._start_preview()

    # --------------------------------------------------------------- saving
    def save_copy(self):
        if self.source is None:
            messagebox.showinfo('Pixelm8tic', 'Open a texture or model first.')
            return
        try:
            settings = self._read_settings()
            processor.validate(settings)
            mesh_path, mesh_text = self._mesh_for_render()
        except Exception as exc:
            messagebox.showerror('Pixelm8tic', str(exc))
            return
        source = self.source
        suffix = source.path.suffix.lower()
        if source.kind == 'image':
            initial = f'{source.path.stem}_pixelated.png'
            filetypes = [('PNG image', '*.png')]
            default_ext = '.png'
        else:
            initial = f'{source.path.stem}_pixelated{suffix}'
            filetypes = [('Model', f'*{suffix}')]
            default_ext = suffix
        path = filedialog.asksaveasfilename(
            title='Save pixelated copy', initialdir=str(source.path.parent),
            initialfile=initial, defaultextension=default_ext, filetypes=filetypes)
        if not path:
            return
        out_path = Path(path)
        try:
            self.config(cursor='watch')
            self._set_status('Rendering and saving…')
            self.update_idletasks()
            results = {}
            for texture in source.textures:
                image, _report = processor.render_texture(texture.image, settings, mesh_path, mesh_text)
                results[texture.key] = image
            saved = modelio.save_results(source, results, out_path)
        except Exception as exc:
            self._set_status(str(exc), error=True)
            messagebox.showerror('Pixelm8tic', str(exc))
            return
        finally:
            self.config(cursor='')
        self._set_status(f'Saved {saved}')
        messagebox.showinfo('Pixelm8tic', f'Saved pixelated copy to:\n{saved}')

    def _on_close(self):
        self.destroy()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Pixelm8tic texture pixelator')
    parser.add_argument('file', nargs='?', help='Texture image, OBJ or GLB/glTF model to open')
    args = parser.parse_args(argv)
    app = App(args.file)
    app.mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main())
