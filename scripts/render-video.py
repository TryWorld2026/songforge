#!/usr/bin/env python3
"""songforge · 把一首歌渲染成 MP4 视频（播放器风格的可视化）。

数据来自 songforge 本身：标题、歌词、描述、plan（bpm / 调性 / 拍号）和时长取自
`songforge show --json`，音频用 `songforge export` 导出后由 ffmpeg 解码，封面取自曲库
里的 cover-*.png（没有就向运行中的服务要，再没有就用程序生成的底色）。

用法:
  python scripts/render-video.py <song>                    # 输出 <标题>.mp4 到当前目录
  python scripts/render-video.py <song> -o out.mp4
  python scripts/render-video.py <song> --still 12 -o frame.png     # 只出一帧静帧
  python scripts/render-video.py --bundle DIR -o out.mp4            # 离线：DIR 里有 audio.*、meta.json、cover.png

依赖: numpy、Pillow、ffmpeg（songforge 自带的 Python 环境里前两者都有）。
"""
from __future__ import annotations

import argparse
import colorsys
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

SR = 48000
WIN, HOP = 4096, 480
CJK = re.compile(r'[\u3000-\u9fff\uff00-\uffef]')
FONTS = pathlib.Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts'


def log(msg: str) -> None:
    print(msg, flush=True)


# ----------------------------------------------------------------- songforge
def songforge_exe() -> str:
    explicit = os.environ.get('SONGFORGE_EXE')
    if explicit and pathlib.Path(explicit).exists():
        return explicit
    for name in ('songforge', 'acemusic'):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit('找不到 songforge（也不在 PATH 里的 acemusic）')


def run_songforge(*args: str) -> str:
    out = subprocess.run([songforge_exe(), *args], capture_output=True, text=True, encoding='utf-8')
    if out.returncode != 0:
        raise SystemExit(f'songforge {" ".join(args)} 失败：{out.stderr.strip() or out.stdout.strip()}')
    return out.stdout


def decode_audio(path: pathlib.Path) -> np.ndarray:
    """返回立体声 float32，形状 (N, 2)。"""
    cmd = ['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-']
    out = subprocess.run(cmd, capture_output=True)
    if out.returncode != 0:
        raise SystemExit(f'ffmpeg 解码失败：{out.stderr.decode("utf-8", "replace").strip()}')
    return np.frombuffer(out.stdout, dtype=np.float32).reshape(-1, 2)


def load_from_songforge(ref: str, tmp: pathlib.Path) -> dict:
    meta = json.loads(run_songforge('show', ref, '--json'))
    audio_path = tmp / 'audio.flac'
    run_songforge('export', meta['id'], '-o', str(audio_path))
    cover = find_cover(meta['id'], tmp)
    return {'meta': meta, 'audio': decode_audio(audio_path), 'cover': cover}


def load_from_bundle(directory: pathlib.Path) -> dict:
    meta = json.loads((directory / 'meta.json').read_text(encoding='utf-8'))
    audio_file = next((p for p in directory.iterdir() if p.stem == 'audio'), None)
    if audio_file is None:
        raise SystemExit(f'{directory} 里没有 audio.*')
    cover_path = directory / 'cover.png'
    cover = Image.open(cover_path).convert('RGB') if cover_path.exists() else None
    return {'meta': meta, 'audio': decode_audio(audio_file), 'cover': cover}


def find_cover(song_id: str, tmp: pathlib.Path):
    """曲库里的 cover-*.png → 运行中的服务 → None。"""
    config = pathlib.Path(os.environ.get('XDG_CONFIG_HOME', pathlib.Path.home() / '.config')) / 'acemusic' / 'settings.json'
    if config.exists():
        try:
            audio_dir = pathlib.Path(json.loads(config.read_text(encoding='utf-8')).get('audio', ''))
            versions = audio_dir / 'versions' / song_id
            covers = sorted(versions.glob('cover-*.png'), key=lambda p: p.stat().st_mtime)
            if covers:
                return Image.open(covers[-1]).convert('RGB')
        except Exception:
            pass
    try:
        state = json.loads(run_songforge('ps', '--json'))
        host = state.get('host')
        if host:
            target = tmp / 'cover.png'
            urllib.request.urlretrieve(f'{host}/api/sessions/{song_id}/cover', target)
            return Image.open(target).convert('RGB')
    except Exception:
        pass
    return None


# ----------------------------------------------------------------- fonts / colours
def pick_font(text: str, size: int, weight: str = 'regular'):
    if CJK.search(text):
        for name in (('msyhbd.ttc', 'msyh.ttc') if weight != 'regular' else ('msyh.ttc',)):
            path = FONTS / name
            if path.exists():
                return ImageFont.truetype(str(path), size)
    for name in ({'regular': ('segoeui.ttf', 'DejaVuSans.ttf'),
                  'semibold': ('seguisb.ttf', 'DejaVuSans-Bold.ttf'),
                  'bold': ('segoeuib.ttf', 'DejaVuSans-Bold.ttf')}[weight]):
        path = FONTS / name
        if path.exists():
            return ImageFont.truetype(str(path), size)
        fallback = pathlib.Path('/usr/share/fonts/truetype/dejavu') / name
        if fallback.exists():
            return ImageFont.truetype(str(fallback), size)
    return ImageFont.load_default()


def rgb255(c) -> tuple:
    return tuple(int(max(0.0, min(1.0, float(v))) * 255) for v in c)


def mix(a, b, t: float) -> tuple:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def palette(cover: Image.Image) -> tuple:
    px = np.asarray(cover.resize((64, 64))).reshape(-1, 3).astype(float) / 255.0
    lum = px @ np.array([0.299, 0.587, 0.114])
    order = np.argsort(lum)
    primary = px[order[int(len(order) * 0.85):]].mean(axis=0)
    mid = px[order[int(len(order) * 0.35):int(len(order) * 0.75)]].mean(axis=0)
    base = px[order[:int(len(order) * 0.40)]].mean(axis=0)
    h, s, v = colorsys.rgb_to_hsv(*primary)
    primary = np.array(colorsys.hsv_to_rgb(h, min(s * 1.15, 0.9), max(v, 0.72)))
    h2, s2, v2 = colorsys.rgb_to_hsv(*mid)
    secondary = np.array(colorsys.hsv_to_rgb(h2, min(max(s2 * 1.35, 0.28), 0.85), max(v2, 0.62)))
    if float(np.abs(secondary - primary).sum()) < 0.22:
        secondary = np.array(colorsys.hsv_to_rgb((h + 0.12) % 1.0, max(s, 0.38), 0.74))
    return rgb255(primary), rgb255(secondary), rgb255(base)


def fallback_cover(audio: np.ndarray) -> Image.Image:
    """没有封面时用音频包络画一张，不留空白。"""
    size = 384
    img = Image.new('RGB', (size, size), (18, 18, 24))
    d = ImageDraw.Draw(img, 'RGBA')
    n = 96
    seg = max(len(audio) // n, 1)
    vals = [float(np.sqrt(np.mean(np.square(audio[i * seg:(i + 1) * seg])))) for i in range(n)]
    top = max(vals) or 1.0
    for i, v in enumerate(vals):
        ang = 2 * math.pi * i / n - math.pi / 2
        r0, r1 = size * 0.28, size * 0.28 + size * 0.2 * (v / top)
        d.line([size / 2 + r0 * math.cos(ang), size / 2 + r0 * math.sin(ang),
                size / 2 + r1 * math.cos(ang), size / 2 + r1 * math.sin(ang)], fill=(200, 190, 180, 230), width=3)
    return img


# ----------------------------------------------------------------- renderer
class Renderer:
    def __init__(self, meta: dict, audio: np.ndarray, cover, size=(1920, 1080), fps=30, title_card=2.5):
        self.meta = meta
        self.stereo = audio                      # 编码用，保留立体声
        self.audio = audio.mean(axis=1)          # 分析用，单声道
        self.dur = len(self.audio) / SR
        self.peak = float(np.max(np.abs(audio))) or 1.0
        self.W, self.H = size
        self.fps = fps
        self.title_card = title_card
        self.cover = cover if cover is not None else fallback_cover(audio)
        self.P, self.S, self.B = palette(self.cover)
        plan = meta.get('plan') or {}
        self.bpm = float(plan.get('bpm') or 0) or 0.0
        self.title = meta.get('title') or 'songforge'
        key, meter = plan.get('keyscale'), plan.get('timesignature')
        parts = ['songforge'] + [p for p in (key, f'{meter}/4' if meter else None,
                                             f'{int(self.bpm)} BPM' if self.bpm else None) if p]
        self.subtitle = ' · '.join(parts)
        self.caption = plan.get('caption') or meta.get('caption') or ''
        self.lyrics, self.lyric_sections = [], []
        section = ''
        for raw_line in (meta.get('lyrics') or '').splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith('[') and line.endswith(']'):
                section = line[1:-1].split(' - ')[0].strip()
                continue
            self.lyrics.append(line)
            self.lyric_sections.append(section)
        self._build_static()

    # ---------- helpers ----------
    def envelope(self, n: int) -> list:
        seg = max(len(self.audio) // n, 1)
        vals = [float(np.sqrt(np.mean(np.square(self.audio[i * seg:(i + 1) * seg])))) for i in range(n)]
        top = max(vals) or 1.0
        return [v / top for v in vals]

    def spectra(self, t: float, layers: int, step: int) -> np.ndarray:
        """最近 layers 帧的频谱，每 step 帧取一层，最新的在最前。"""
        idx = int(t * SR / HOP)
        first = max(idx - (layers - 1) * step, 0)
        start = first * HOP
        need = (layers - 1) * step * HOP + WIN
        chunk = self.audio[start:start + need]
        if len(chunk) < need:
            chunk = np.pad(chunk, (0, need - len(chunk)))
        view = np.lib.stride_tricks.sliding_window_view(chunk, WIN)[::HOP]
        picks = view[::step][:layers]
        return np.abs(np.fft.rfft(picks * np.hanning(WIN), axis=1))[::-1]

    # ---------- static layers ----------
    def _build_static(self) -> None:
        W, H = self.W, self.H
        self.freqs = np.fft.rfftfreq(WIN, 1 / SR)
        self.xs = np.geomspace(50.0, 16000.0, 320)
        bg = self.cover.resize((H, H)).crop((0, 0, W, H)).filter(ImageFilter.GaussianBlur(140))
        img = Image.eval(bg, lambda v: int(v * 0.30)).convert('RGB')
        amb = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(amb).ellipse([W * 0.47, -H * 0.24, W * 1.22, H * 0.59], fill=self.S + (52,))
        amb = amb.filter(ImageFilter.GaussianBlur(170))
        img.paste(amb, (0, 0), amb)
        self.backdrop = img.copy()
        self.amb_small = amb.resize((W // 8, H // 8), Image.BILINEAR)
        d = ImageDraw.Draw(img, 'RGBA')
        WHITE = (255, 255, 255)
        self.WHITE = WHITE
        self.f_cap = pick_font('NOW PLAYING', 16, 'semibold')
        self.f_label = pick_font('Spectrum', 20, 'semibold')
        self.f_small = pick_font('Lyrics', 16)
        self.f_tiny = pick_font('63', 13)
        self.f_sub = pick_font('songforge', 20)

        # logo：字标固定，波形标每帧跟着当前频谱跳动
        scale = W / 1920
        self.logo_env = self.envelope(14)
        self.logo_y, self.logo_right = int(44 * scale), W - int(96 * scale)
        self._draw_logo(d, self.logo_y, scale, x_right=self.logo_right, bars=False)

        # 左栏：封面、指纹、标题、控件
        CS = int(520 * scale)
        CX0, CY0 = int(96 * scale), int(132 * scale)
        d.text((CX0 + 4, CY0 - 34), 'NOW PLAYING', font=self.f_cap, fill=WHITE + (120,))
        shadow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle([CX0, CY0 + 18, CX0 + CS, CY0 + CS + 18],
                                                 radius=int(40 * scale), fill=(0, 0, 0, 190))
        blurred = shadow.filter(ImageFilter.GaussianBlur(26))
        img.paste(blurred, (0, 0), blurred)
        mask = Image.new('L', (CS, CS), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, CS - 1, CS - 1], radius=int(40 * scale), fill=255)
        img.paste(self.cover.resize((CS, CS), Image.LANCZOS), (CX0, CY0), mask)
        self.CS, self.CX0, self.CY0, self.cover_mask = CS, CX0, CY0, mask
        self.cover_big = self.cover.resize((int(CS * 1.06), int(CS * 1.06)), Image.LANCZOS)
        glow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(glow).rounded_rectangle([CX0 - 12, CY0 - 12, CX0 + CS + 12, CY0 + CS + 12],
                                               radius=int(52 * scale), fill=self.P + (150,))
        self.cover_glow = glow.filter(ImageFilter.GaussianBlur(46)).resize((W // 4, H // 4), Image.BILINEAR)
        self.amb_box = (int(W * 0.35), 0, W, int(H * 0.72))
        self.glow_box = (max(CX0 - 70, 0), max(CY0 - 70, 0), min(CX0 + CS + 70, W), min(CY0 + CS + 70, H))
        d = ImageDraw.Draw(img, 'RGBA')
        self.ring = (CX0 + CS - int(54 * scale), CY0 + CS - int(54 * scale), int(82 * scale))
        self.ring_env = self.envelope(96)
        ty = CY0 + CS + int(36 * scale)
        d.text((CX0 + 2, ty), self.title, font=pick_font(self.title, int(46 * scale), 'semibold'), fill=WHITE + (245,))
        ty += int(58 * scale)
        d.text((CX0 + 4, ty + 4), self.subtitle, font=self.f_sub, fill=WHITE + (150,))
        ccx, ccy = CX0 + CS // 2, ty + int(96 * scale)
        self.ccx, self.ccy, self.scale = ccx, ccy, scale  # 播放控件每帧重画（随节拍脉动）

        # 右栏卡片
        self.RX0, self.RX1 = int(680 * scale), W - int(96 * scale)
        self.SY0, self.SY1 = int(132 * scale), int(646 * scale)
        self.LY0, self.LY1 = int(674 * scale), int(918 * scale)
        self.card(d, self.RX0, self.SY0, self.RX1, self.SY1, 'Spectrum')
        self.card(d, self.RX0, self.LY0, self.RX1, self.LY1, 'Lyrics' if self.lyrics else 'About')
        self.px0, self.px1 = self.RX0 + int(40 * scale), self.RX1 - int(120 * scale)
        self.py1 = self.SY1 - int(46 * scale)
        for f, label in ((63, '63'), (250, '250'), (1000, '1K'), (4000, '4K')):
            x = self.px0 + (math.log(f / 50.0) / math.log(16000.0 / 50.0)) * (self.px1 - self.px0)
            d.text((x - d.textlength(label, font=self.f_tiny) / 2, self.py1 + int(12 * scale)),
                   label, font=self.f_tiny, fill=WHITE + (70,))

        # 进度条：已播放 / 未播放两张图，每帧按播放头拼
        self.BX0, self.BX1 = int(180 * scale), W - int(180 * scale)
        self.BY0, self.BY1 = int(968 * scale), int(1024 * scale)
        cols = self.BX1 - self.BX0
        slice_len = max(len(self.audio) / cols, 1)
        played = Image.new('RGBA', (cols, self.BY1 - self.BY0), (0, 0, 0, 0))
        unplayed = Image.new('RGBA', (cols, self.BY1 - self.BY0), (0, 0, 0, 0))
        pd, ud = ImageDraw.Draw(played, 'RGBA'), ImageDraw.Draw(unplayed, 'RGBA')
        mid = (self.BY1 - self.BY0) / 2
        for c in range(cols):
            a, b = int(c * slice_len), int((c + 1) * slice_len)
            h = (float(np.max(np.abs(self.audio[a:b]))) if b > a else 0.0) / self.peak * mid * 0.92
            pd.line([c, mid - h, c, mid + h], fill=mix(self.P, self.S, c / cols) + (235,), width=1)
            ud.line([c, mid - h, c, mid + h], fill=self.S + (70,), width=1)
        self.bar_played, self.bar_unplayed = played, unplayed

        self.base = img
        self.title_img = self._title_card()

    def card(self, d, x0, y0, x1, y1, caption):
        d.rounded_rectangle([x0, y0, x1, y1], radius=32, fill=(255, 255, 255, 14), outline=(255, 255, 255, 26))
        d.text((x0 + 28, y0 + 20), caption, font=self.f_label, fill=self.WHITE + (170,))

    def _paste_layer(self, img, small, box, factor):
        """把小图按 factor 调亮后，放大贴到 box 区域（只处理可见范围，省时间）。"""
        layer = small.copy()
        layer.putalpha(layer.getchannel('A').point(lambda v: int(min(255, v * factor))))
        x0, y0, x1, y1 = box
        sx, sy = small.size[0] / self.W, small.size[1] / self.H
        crop = layer.crop((int(x0 * sx), int(y0 * sy),
                           min(int(x1 * sx) + 1, small.size[0]), min(int(y1 * sy) + 1, small.size[1])))
        layer = crop.resize((x1 - x0, y1 - y0), Image.BILINEAR)
        img.paste(layer, (x0, y0), layer)

    def _draw_ring(self, d, t: float, newest: np.ndarray, level: float) -> None:
        """指纹环：整首歌的包络画成一圈；随播放进度旋转（当前时间在正上方），
        柱子长度跟着当前频谱和电平跳动。"""
        cx, cy, r = self.ring
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(14, 14, 18, 215))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255, 40))
        n = len(self.ring_env)
        bands = np.interp(self.xs, self.freqs, newest)
        live = np.interp(np.linspace(0, len(bands) - 1, n), np.arange(len(bands)), bands)
        live = live / (float(live.max()) + 1e-9)
        r0 = r * 0.56
        for i in range(n):
            ang = 2 * math.pi * (i / n - t / self.dur) - math.pi / 2
            length = (0.55 * self.ring_env[i] + 0.45 * live[i]) * (0.75 + 0.5 * level)
            r1 = r0 + r * 0.36 * min(length, 1.3)
            d.line([cx + r0 * math.cos(ang), cy + r0 * math.sin(ang),
                    cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)],
                   fill=mix(self.P, self.S, i / n) + (240,), width=3)
        d.ellipse([cx - 5, cy - r0 - 10, cx + 5, cy - r0], fill=(255, 255, 255, 230))

    def _draw_logo(self, d, y, scale=1.0, x_right=None, center=False, bars=True, live=None, level=0.0):
        font = pick_font('songforge', int(58 * scale), 'bold')
        bars_w, gap, n = 104 * scale, 7 * scale, 14
        width = d.textlength('songforge', font=font) + 26 * scale + bars_w
        x0 = (self.W - width) / 2 if center else x_right - width
        if bars:
            for i, e in enumerate(self.logo_env):
                h = (0.25 + 0.75 * e) * 62 * scale
                if live is not None:
                    h = min(h * (0.55 + 0.9 * live[i] + 0.25 * level), 86 * scale)
                bx = x0 + i * gap
                d.rounded_rectangle([bx, y + 31 * scale - h / 2, bx + 4 * scale, y + 31 * scale + h / 2],
                                    radius=2, fill=mix(self.P, self.S, i / (n - 1)) + (255,))
        d.text((x0 + bars_w + 26 * scale, y + 31 * scale), 'songforge', font=font,
               fill=(255, 255, 255, 255), anchor='lm')

    def _title_card(self) -> Image.Image:
        W, H = self.W, self.H
        scale = W / 1920
        img = self.backdrop.copy()
        d = ImageDraw.Draw(img, 'RGBA')
        TS = int(560 * scale)
        x0, y0 = (W - TS) // 2, int(150 * scale)
        shadow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle([x0, y0 + 18, x0 + TS, y0 + TS + 18],
                                                 radius=int(48 * scale), fill=(0, 0, 0, 190))
        blurred = shadow.filter(ImageFilter.GaussianBlur(26))
        img.paste(blurred, (0, 0), blurred)
        mask = Image.new('L', (TS, TS), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, TS - 1, TS - 1], radius=int(48 * scale), fill=255)
        img.paste(self.cover.resize((TS, TS), Image.LANCZOS), (x0, y0), mask)
        d = ImageDraw.Draw(img, 'RGBA')
        d.text((W / 2, y0 + TS + int(78 * scale)), self.title,
               font=pick_font(self.title, int(68 * scale), 'semibold'), fill=(255, 255, 255, 250), anchor='mm')
        d.text((W / 2, y0 + TS + int(138 * scale)), self.subtitle,
               font=pick_font(self.subtitle, int(24 * scale)), fill=(255, 255, 255, 150), anchor='mm')
        self._draw_logo(d, H - int(120 * scale), scale * 0.8, center=True)
        return img

    # ---------- per frame ----------
    def frame(self, t: float) -> Image.Image:
        if self.title_card and t < self.title_card:
            fade = 0.5
            if t < self.title_card - fade:
                return self.title_img
            alpha = (self.title_card - t) / fade
            return Image.blend(self.base, self.title_img, alpha)
        return self._main_frame(t)

    def _main_frame(self, t: float) -> Image.Image:
        img = self.base.copy()
        d = ImageDraw.Draw(img, 'RGBA')
        W = self.W
        scale = W / 1920
        WHITE = self.WHITE
        beat = 0.0
        if self.bpm:
            beat = math.exp(-6.0 * ((t * self.bpm / 60.0) % 1.0))

        seg = self.audio[int(t * SR):int((t + 0.05) * SR)]
        level_db = 20 * math.log10(float(np.sqrt(np.mean(seg ** 2))) + 1e-9) if len(seg) else -90.0
        frac = max(0.0, min(1.0, (level_db + 60) / 60))
        newest = self.spectra(t, 1, 1)[0]
        bands = np.interp(self.xs, self.freqs, newest)
        live14 = np.interp(np.linspace(0, len(bands) - 1, 14), np.arange(len(bands)), bands)
        live14 = live14 / (float(live14.max()) + 1e-9)

        # 背景氛围随电平呼吸、封面光晕随电平（都只放大贴可见区域，省时间）
        self._paste_layer(img, self.amb_small, self.amb_box, 0.35 + 1.3 * frac)
        self._paste_layer(img, self.cover_glow, self.glow_box, 0.3 + 1.0 * frac)
        # 封面：光晕随电平，封面随节拍轻微缩放
        size = int(self.CS * (1.0 + 0.016 * beat))
        centre = self.cover_big.size[0] // 2
        box = (centre - size // 2, centre - size // 2, centre - size // 2 + size, centre - size // 2 + size)
        img.paste(self.cover_big.crop(box).resize((self.CS, self.CS), Image.BILINEAR),
                  (self.CX0, self.CY0), self.cover_mask)
        d = ImageDraw.Draw(img, 'RGBA')
        # logo 波形标跟着当前频谱跳动
        self._draw_logo(d, self.logo_y, scale, x_right=self.logo_right, live=live14, level=frac)
        # 播放按钮随节拍脉动
        r = int(44 * scale * (1.0 + 0.06 * beat))
        d.ellipse([self.ccx - r, self.ccy - r, self.ccx + r, self.ccy + r], fill=self.P + (255,))
        d.rounded_rectangle([self.ccx - int(13 * scale), self.ccy - int(16 * scale),
                             self.ccx - int(4 * scale), self.ccy + int(16 * scale)], radius=3, fill=(20, 20, 22, 255))
        d.rounded_rectangle([self.ccx + int(4 * scale), self.ccy - int(16 * scale),
                             self.ccx + int(13 * scale), self.ccy + int(16 * scale)], radius=3, fill=(20, 20, 22, 255))
        side = int(150 + 70 * beat)
        for sgn in (-1, 1):
            x = self.ccx + sgn * int(112 * scale)
            d.polygon([(x + sgn * int(12 * scale), self.ccy - int(13 * scale)),
                       (x + sgn * int(12 * scale), self.ccy + int(13 * scale)),
                       (x - sgn * int(8 * scale), self.ccy)], fill=WHITE + (side,))
            d.rounded_rectangle([x + sgn * int(16 * scale) - 2, self.ccy - int(13 * scale),
                                 x + sgn * int(16 * scale) + 2, self.ccy + int(13 * scale)],
                                radius=2, fill=WHITE + (side,))
        # 卡片边框随电平变亮
        edge = int(26 + 40 * frac)
        d.rounded_rectangle([self.RX0, self.SY0, self.RX1, self.SY1], radius=32, outline=WHITE + (edge,))
        d.rounded_rectangle([self.RX0, self.LY0, self.RX1, self.LY1], radius=32, outline=WHITE + (edge,))

        # 频谱
        layers, step = 16, 7
        spec = self.spectra(t, layers, step)
        cx = (self.px0 + self.px1) / 2
        front = None
        for k in range(layers - 1, -1, -1):
            vals = np.interp(self.xs, self.freqs, spec[k])
            db = np.convolve(np.clip((20 * np.log10(vals + 1e-9) + 60) / 60, 0, 1), np.ones(5) / 5, mode='same')
            pts = [(cx + (x - cx) * (1 - k * 0.008), self.py1 - 10 * scale - k * 13 * scale - v * 190 * scale)
                   for x, v in zip(np.linspace(self.px0, self.px1, len(self.xs)), db)]
            if k == 0:
                front = pts
            d.line(pts, fill=WHITE + (max(int(150 - k * 8), 24),), width=1)
        grad = Image.new('RGBA', img.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(grad)
        for x in range(self.px0, self.px1 + 1, 4):
            gd.line([x, self.py1 + 12, x, self.py1 - int(320 * scale)],
                    fill=mix(self.P, self.S, (x - self.px0) / (self.px1 - self.px0)) + (255,), width=4)
        area = Image.new('L', img.size, 0)
        ImageDraw.Draw(area).polygon(front + [(self.px1, self.py1 + 10), (self.px0, self.py1 + 10)], fill=255)
        # 向下渐隐：光晕贴着最前那条线往下 150 px，铺到卡片底部就淡出，不留色块
        ramp = Image.new('L', img.size, 0)
        rd = ImageDraw.Draw(ramp)
        top = min(p[1] for p in front)
        bottom = self.py1 + 12
        band = min(int(150 * scale), max(bottom - top, 1))
        steps = 40
        for i in range(steps):
            y0 = top + band * i / steps
            y1 = top + band * (i + 1) / steps
            rd.rectangle([0, y0, img.size[0], y1], fill=int(115 * (1 - i / steps) ** 1.5))
        fill_layer = Image.new('RGBA', img.size, (0, 0, 0, 0))
        fill_layer.paste(grad, (0, 0), ImageChops.multiply(area, ramp))
        img.paste(fill_layer, (0, 0), fill_layer)
        for i in range(len(front) - 1):
            col = mix(self.P, self.S, i / (len(front) - 1))
            d.line([front[i], front[i + 1]], fill=col + (70,), width=int(9 + 3 * beat))
            d.line([front[i], front[i + 1]], fill=col + (255,), width=3)

        # 电平
        seg = self.audio[int(t * SR):int((t + 0.05) * SR)]
        level_db = 20 * math.log10(float(np.sqrt(np.mean(seg ** 2))) + 1e-9) if len(seg) else -90.0
        mx, my0, my1 = self.RX1 - int(62 * scale), self.SY0 + int(84 * scale), self.SY1 - int(66 * scale)
        frac = max(0.0, min(1.0, (level_db + 60) / 60))
        d.rounded_rectangle([mx, my0, mx + 10, my1], radius=5, fill=(255, 255, 255, 30))
        d.rounded_rectangle([mx, my1 - (my1 - my0) * frac, mx + 10, my1], radius=5, fill=self.P + (235,))
        d.text((mx - 14, my1 + 10), f'{level_db:.1f} dB', font=self.f_tiny, fill=WHITE + (90,))
        self._draw_ring(d, t, spec[0], frac)

        # 歌词 / About
        if self.lyrics:
            weights = [max(len(l), 4) for l in self.lyrics]
            total = float(sum(weights))
            starts, acc = [], 0.0
            for w in weights:
                starts.append(acc / total * self.dur)
                acc += w
            ends = starts[1:] + [self.dur]
            current = max(i for i, s in enumerate(starts) if s <= t)
            span = max(ends[current] - starts[current], 1e-6)
            progress = min(max((t - starts[current]) / span, 0.0), 1.0)
            since = t - starts[current]
            ease = min(max(since / 0.35, 0.0), 1.0)
            ease = ease * ease * (3 - 2 * ease)

            section = self.lyric_sections[current]
            if section:
                f_sec = pick_font(section, int(14 * scale), 'semibold')
                sw = d.textlength(section, font=f_sec)
                d.rounded_rectangle([self.RX1 - 40 - sw - 26, self.LY0 + 18, self.RX1 - 40, self.LY0 + 46],
                                    radius=14, fill=(255, 255, 255, 18))
                fresh = current == 0 or self.lyric_sections[current - 1] == section
                d.text((self.RX1 - 40 - sw - 13, self.LY0 + 23), section, font=f_sec,
                       fill=self.P + (235 if fresh else int(235 * (0.35 + 0.65 * ease)),))

            cy = (self.LY0 + self.LY1) // 2 + int(4 * scale) + int((1 - ease) * 20 * scale)
            for offset in (-2, -1, 1, 2):
                i = current + offset
                if 0 <= i < len(self.lyrics):
                    y = cy + offset * int(60 * scale) + int((1 - ease) * 26 * scale)
                    if self.LY0 + 58 < y < self.LY1 - 30:
                        alpha = int((105 if abs(offset) == 1 else 55) * (0.45 + 0.55 * ease))
                        d.text((self.RX0 + 36, y), self.lyrics[i],
                               font=pick_font(self.lyrics[i], int(22 * scale)), fill=WHITE + (alpha,))

            line = self.lyrics[current]
            f_now = pick_font(line, int(38 * scale), 'semibold')
            width = int(d.textlength(line, font=f_now)) + 12
            height = int(56 * scale)
            base = Image.new('RGBA', (width, height), (0, 0, 0, 0))
            ImageDraw.Draw(base).text((0, 0), line, font=f_now,
                                      fill=(255, 255, 255, int(105 * (0.5 + 0.5 * ease))))
            bright = Image.new('RGBA', (width, height), (0, 0, 0, 0))
            ImageDraw.Draw(bright).text((0, 0), line, font=f_now,
                                        fill=(255, 255, 255, int(255 * (0.45 + 0.55 * ease))))
            filled = int(width * progress)
            if filled > 0:
                base.paste(bright.crop((0, 0, filled, height)), (0, 0))
            glow_src = Image.new('RGBA', (width, height), (0, 0, 0, 0))
            ImageDraw.Draw(glow_src).text((0, 0), line, font=f_now, fill=self.P + (130,))
            glow = glow_src.filter(ImageFilter.GaussianBlur(12))
            img.paste(glow, (self.RX0 + 36, cy), glow)
            img.paste(base, (self.RX0 + 36, cy), base)
            d = ImageDraw.Draw(img, 'RGBA')
            d.rounded_rectangle([self.RX0 + 22, cy + 6, self.RX0 + 25, cy + int(46 * scale)],
                                radius=2, fill=(255, 255, 255, 40))
            done = int((46 * scale - 6) * progress)
            if done > 0:
                d.rounded_rectangle([self.RX0 + 22, cy + 6, self.RX0 + 25, cy + 6 + done],
                                    radius=2, fill=self.P + (255,))
        else:
            words = self.caption.split()
            lines, line = [], ''
            for word in words:
                trial = (line + ' ' + word).strip()
                if d.textlength(trial, font=self.f_sub) <= self.RX1 - self.RX0 - 64:
                    line = trial
                else:
                    lines.append(line)
                    line = word
            if line:
                lines.append(line)
            ly = self.LY0 + int(64 * scale)
            for text in lines[:3]:
                d.text((self.RX0 + 32, ly), text, font=self.f_sub, fill=WHITE + (170,))
                ly += int(30 * scale)
            chips = ['Instrumental']
            plan = self.meta.get('plan') or {}
            for value in (plan.get('keyscale'), f"{plan.get('timesignature')}/4" if plan.get('timesignature') else None,
                          f"{int(self.bpm)} BPM" if self.bpm else None, f'0:{int(self.dur):02d}'):
                if value:
                    chips.append(value)
            chip_x = self.RX0 + 32
            for chip in chips:
                w = d.textlength(chip, font=self.f_small)
                d.rounded_rectangle([chip_x, self.LY1 - 62, chip_x + w + 28, self.LY1 - 28], radius=17,
                                    fill=(255, 255, 255, 20))
                d.text((chip_x + 14, self.LY1 - 56), chip, font=self.f_small, fill=self.P + (245,))
                chip_x += w + 40

        # 进度条
        cols = self.BX1 - self.BX0
        played_cols = int(min(max(t / self.dur, 0.0), 1.0) * cols)
        if played_cols > 0:
            img.paste(self.bar_played.crop((0, 0, played_cols, self.BY1 - self.BY0)), (self.BX0, self.BY0),
                      self.bar_played.crop((0, 0, played_cols, self.BY1 - self.BY0)))
        if played_cols < cols:
            rest = self.bar_unplayed.crop((played_cols, 0, cols, self.BY1 - self.BY0))
            img.paste(rest, (self.BX0 + played_cols, self.BY0), rest)
        d = ImageDraw.Draw(img, 'RGBA')
        knob = int(9 + 2 * beat)
        kx, ky = self.BX0 + played_cols, (self.BY0 + self.BY1) / 2
        d.ellipse([kx - knob - 9, ky - knob - 9, kx + knob + 9, ky + knob + 9], fill=self.P + (int(50 + 90 * beat),))
        d.ellipse([kx - knob, ky - knob, kx + knob, ky + knob], fill=WHITE + (255,))
        d.text((int(96 * scale), self.BY0 + 14), f'00:{int(t):02d}', font=self.f_sub, fill=WHITE + (170,))
        total_txt = f'00:{int(self.dur):02d}'
        d.text((W - int(96 * scale) - d.textlength(total_txt, font=self.f_sub), self.BY0 + 14),
               total_txt, font=self.f_sub, fill=WHITE + (170,))
        return img


# ----------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description='把一首歌渲染成 MP4 视频')
    ap.add_argument('song', nargs='?', help='歌曲 ID、前缀或完整标题')
    ap.add_argument('--bundle', type=pathlib.Path, help='离线目录：audio.*、meta.json、cover.png')
    ap.add_argument('-o', '--output', type=pathlib.Path)
    ap.add_argument('--fps', type=int, default=30)
    ap.add_argument('--size', default='1920x1080')
    ap.add_argument('--title-card', type=float, default=2.5, help='开头标题卡秒数，0 关闭')
    ap.add_argument('--still', type=float, help='只渲染这一秒的静帧')
    ap.add_argument('--start', type=float, default=0.0)
    ap.add_argument('--end', type=float)
    ap.add_argument('--crf', type=int, default=18)
    ap.add_argument('--preset', default='medium')
    args = ap.parse_args()

    if not args.song and not args.bundle:
        ap.error('需要 <song> 或 --bundle')
    if shutil.which('ffmpeg') is None:
        raise SystemExit('需要 ffmpeg 在 PATH 里')

    width, height = (int(v) for v in args.size.lower().split('x'))
    with tempfile.TemporaryDirectory(prefix='songforge-video-') as tmp_name:
        tmp = pathlib.Path(tmp_name)
        data = load_from_bundle(args.bundle) if args.bundle else load_from_songforge(args.song, tmp)
        renderer = Renderer(data['meta'], data['audio'], data['cover'], (width, height), args.fps, args.title_card)
        log(f"《{renderer.title}》 {renderer.dur:.1f}s · 调色 primary{renderer.P} secondary{renderer.S} · "
            f"{'歌词' if renderer.lyrics else '器乐'}")

        if args.still is not None:
            out = args.output or pathlib.Path('frame.png')
            renderer.frame(args.still).save(out)
            log(f'静帧 -> {out}')
            return 0

        out = args.output or pathlib.Path(re.sub(r'[\\/:*?"<>|]', ' ', renderer.title).strip() + '.mp4')
        start = max(args.start, 0.0)
        end = min(args.end if args.end is not None else renderer.dur, renderer.dur)
        total = max(int(round((end - start) * args.fps)), 1)
        audio_path = tmp / 'render-audio.wav'
        clip = renderer.stereo[int(start * SR):int(end * SR)]
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', '-',
                        '-c:a', 'pcm_s16le', str(audio_path)],
                       input=clip.astype(np.float32).tobytes(), check=True)
        cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{width}x{height}',
               '-r', str(args.fps), '-i', '-', '-i', str(audio_path),
               '-c:v', 'libx264', '-preset', args.preset, '-crf', str(args.crf), '-pix_fmt', 'yuv420p',
               '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(out)]
        encoder = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for i in range(total):
            t = start + i / args.fps
            encoder.stdin.write(renderer.frame(t).tobytes())
            if i % (args.fps * 10) == 0:
                log(f'  {i}/{total} 帧')
        encoder.stdin.close()
        if encoder.wait() != 0:
            raise SystemExit('ffmpeg 编码失败')
        log(f'完成 -> {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
