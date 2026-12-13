#!/usr/bin/env python3
"""songforge · 把一首歌渲染成 MP4 视频（播放器风格的可视化）。

数据来自 songforge 本身：标题、歌词、描述、plan（bpm / 调性 / 拍号）和时长取自
`songforge show --json`，音频用 `songforge export` 导出后由 ffmpeg 解码，封面取自曲库
里的 cover-*.png（没有就向运行中的服务要，再没有就用程序生成的底色）。

用法:
  python scripts/render-video.py <song>                    # 输出 <标题>.mp4 到当前目录
  python scripts/render-video.py <song> -o out.mp4
  python scripts/render-video.py <song> --still 12 -o frame.png     # 只出一帧静帧
  python scripts/render-video.py <song> --export-lrc out.lrc        # 导出估算的歌词时间，手改后用 --lrc
  python scripts/render-video.py <song> --lrc out.lrc -o out.mp4    # 按 LRC 里的时间对齐字幕
  python scripts/render-video.py --bundle DIR -o out.mp4            # 离线：DIR 里有 audio.*、meta.json、cover.png

引擎不提供逐行歌词时间：曲库目录里有 lyrics.lrc（或用 --lrc 指定）就按它对齐，否则按字数估算。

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


def version_dir(song_id: str):
    """曲库里这首歌的目录：settings.json 的 audio 目录下的 versions/<id>。"""
    config = pathlib.Path(os.environ.get('XDG_CONFIG_HOME', pathlib.Path.home() / '.config')) / 'acemusic' / 'settings.json'
    if not config.exists() or not song_id:
        return None
    try:
        audio_dir = pathlib.Path(json.loads(config.read_text(encoding='utf-8')).get('audio', ''))
    except Exception:
        return None
    return audio_dir / 'versions' / song_id


def find_cover(song_id: str, tmp: pathlib.Path):
    """曲库里的 cover-*.png → 运行中的服务 → None。"""
    versions = version_dir(song_id)
    if versions is not None:
        try:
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


# ----------------------------------------------------------------- lyrics / LRC
def parse_lyrics(raw: str):
    """歌词文本 → (逐行歌词, 每行所属段落)。[段落] 行只记段落，不算歌词行。"""
    lines, sections, section = [], [], ''
    for raw_line in (raw or '').splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith('[') and line.endswith(']'):
            section = line[1:-1].split(' - ')[0].strip()
            continue
        lines.append(line)
        sections.append(section)
    return lines, sections


LRC_LINE = re.compile(r'\[(\d+):(\d+(?:[.:]\d+)?)\](.*)')
LRC_OFFSET = re.compile(r'\[offset:\s*([+-]?\d+)\]', re.I)


def parse_lrc(text: str) -> list:
    """读 LRC：返回 [(秒, 歌词)]，按时间排序；跳过标签行、段落行和空行。"""
    offset, out = 0.0, []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        tag = LRC_OFFSET.match(line)
        if tag:
            offset = int(tag.group(1)) / 1000.0
            continue
        hit = LRC_LINE.match(line)
        if not hit:
            continue
        body = hit.group(3).strip()
        if not body or (body.startswith('[') and body.endswith(']')):
            continue
        seconds = int(hit.group(1)) * 60 + float(hit.group(2).replace(':', '.'))
        out.append((max(seconds - offset, 0.0), body))
    return sorted(out)


def format_lrc(title: str, lines: list, starts: list) -> str:
    rows = [f'[ti:{title}]']
    for line, start in zip(lines, starts):
        rows.append(f'[{int(start // 60):02d}:{start % 60:05.2f}]{line}')
    return '\n'.join(rows) + '\n'


# ----------------------------------------------------------------- fonts / colours
_FONT_CACHE: dict = {}


def pick_font(text: str, size: int, weight: str = 'regular'):
    key = (bool(CJK.search(text)), int(size), weight)
    font = _FONT_CACHE.get(key)
    if font is None:
        font = _FONT_CACHE[key] = _load_font(key[0], int(size), weight)
    return font


def _load_font(cjk: bool, size: int, weight: str):
    if cjk:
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


class ScaledDraw:
    """把按 1× 坐标写的绘制调用放大 ss 倍画到超采样画布上（抗锯齿用）。"""

    def __init__(self, draw: ImageDraw.ImageDraw, ss: int, ox: int, oy: int):
        self._d, self._ss, self._ox, self._oy = draw, ss, ox, oy

    def _pt(self, p):
        return ((p[0] - self._ox) * self._ss, (p[1] - self._oy) * self._ss)

    def _seq(self, xy):
        if isinstance(xy[0], (tuple, list)):
            return [self._pt(p) for p in xy]
        return [self._pt((xy[i], xy[i + 1])) for i in range(0, len(xy) - 1, 2)]

    def _box(self, box):
        x0, y0 = self._pt((box[0], box[1]))
        x1, y1 = self._pt((box[2], box[3]))
        return [x0, y0, x1, y1]

    def line(self, xy, fill=None, width=1):
        self._d.line(self._seq(xy), fill=fill, width=max(1, int(round(width * self._ss))))

    def polygon(self, xy, fill=None):
        self._d.polygon(self._seq(xy), fill=fill)

    def ellipse(self, box, fill=None, outline=None, width=1):
        self._d.ellipse(self._box(box), fill=fill, outline=outline, width=max(1, int(round(width * self._ss))))

    def rounded_rectangle(self, box, radius=0, fill=None, outline=None, width=1):
        self._d.rounded_rectangle(self._box(box), radius=int(radius * self._ss), fill=fill, outline=outline,
                                  width=max(1, int(round(width * self._ss))))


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
    def __init__(self, meta: dict, audio: np.ndarray, cover, size=(1920, 1080), fps=30, title_card=2.5,
                 ss=2, bloom=True, line_times=None):
        self.meta = meta
        self.stereo = audio                      # 编码用，保留立体声
        self.audio = audio.mean(axis=1)          # 分析用，单声道
        self.dur = len(self.audio) / SR
        self.peak = float(np.max(np.abs(audio))) or 1.0
        self.W, self.H = size
        self.fps = fps
        self.title_card = title_card
        self.ss = max(1, int(ss))                # 动态矢量层的超采样倍数
        self.bloom = bloom
        self._now_cache, self._pill_cache, self._text_cache = {}, {}, {}
        self._starts = None
        self._line_times = list(line_times) if line_times else None
        self.fade = min(0.5, self.title_card * 0.35)            # 标题卡最后这段把大封面缩进环心
        self.intro_t0 = max(self.title_card - self.fade, 0.0)   # 形变一开始就入场，不再等标题卡结束
        self.intro_dur = 1.0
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
        self.lyrics, self.lyric_sections = parse_lyrics(meta.get('lyrics'))
        self.freqs = np.fft.rfftfreq(WIN, 1 / SR)
        self.xs = np.geomspace(50.0, 16000.0, 320)
        self._plan_traits()
        self._plan_intensity()
        self._build_static()

    # ---------- 这首歌自己的参数 ----------
    def _plan_traits(self) -> None:
        """从这首歌的数据推出画面参数，不同的歌画面不一样：
        速度决定声纹环的柱子数和粗细，亮度决定背景波纹的密度和柱子高光，
        封面的主体位置决定圆封面裁哪里。"""
        bpm = self.bpm or 120.0
        self.bars = int(min(max(round(bpm * 0.75), 48), 160))
        self.bar_width = 5.0 if bpm < 90 else (4.0 if bpm < 140 else 3.0)

        mags, step = [], max(len(self.audio) // 24, 1)
        for start in range(0, max(len(self.audio) - WIN, 1), step):
            chunk = self.audio[start:start + WIN]
            if len(chunk) == WIN:
                mags.append(np.abs(np.fft.rfft(chunk * np.hanning(WIN))))
        spec = np.mean(mags, axis=0) if mags else np.zeros(len(self.freqs))
        band = (self.freqs >= 80) & (self.freqs <= 8000)
        power = spec[band] ** 2                       # 按能量算质心：低频重的歌偏暗，亮的歌偏亮
        centroid = float((self.freqs[band] * power).sum() / (power.sum() + 1e-9))
        self.brightness = min(max(math.log2(max(centroid, 80.0) / 80.0) / math.log2(100.0), 0.0), 1.0)
        self.field_lines = int(round(8 + 18 * self.brightness))
        self.highlight = 0.12 + 0.5 * self.brightness

        small = np.asarray(self.cover.resize((64, 64))).astype(np.float32) / 255.0
        lum = small @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        weight = np.abs(lum - lum.mean()) + small.max(axis=2) - small.min(axis=2)
        weight = np.clip(weight - np.percentile(weight, 60), 0.0, None)
        if float(weight.sum()) > 0:
            grid = np.mgrid[0:64, 0:64].astype(np.float32)
            focus = (float((grid[1] * weight).sum() / weight.sum()) / 63.0,
                     float((grid[0] * weight).sum() / weight.sum()) / 63.0)
        else:
            focus = (0.5, 0.5)
        self.cover_focus = (min(max(focus[0], 0.0), 1.0), min(max(focus[1], 0.0), 1.0))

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

    # ---------- 歌词时间 ----------
    def _line_starts(self) -> list:
        """每行歌词的开始时间：有 LRC 就用 LRC，否则按字数摊到整首歌上（只是估算）。"""
        if self._starts is None:
            if self._line_times is not None:
                self._starts = self._line_times
            else:
                weights = [max(len(line), 4) for line in self.lyrics]
                total = float(sum(weights)) or 1.0
                starts, acc = [], 0.0
                for w in weights:
                    starts.append(acc / total * self.dur)
                    acc += w
                self._starts = starts
        return self._starts

    # ---------- 段落强度 ----------
    def _plan_intensity(self) -> None:
        """段落强度：有歌词时按段落标签（副歌最强、主歌次之、前奏间奏最弱），
        没有歌词时按能量。段与段之间在 _intensity 里平滑过渡。"""
        levels = {'chorus': 1.0, 'hook': 1.0, 'refrain': 1.0, '副歌': 1.0, '高潮': 1.0,
                  'verse': 0.65, '主歌': 0.65, 'bridge': 0.6, '桥段': 0.6,
                  'intro': 0.45, 'outro': 0.45, 'interlude': 0.45, 'instrumental': 0.5,
                  '前奏': 0.45, '尾奏': 0.45, '间奏': 0.45, '器乐': 0.5}
        self._points, self._energy = [], None
        if not self.lyrics:
            cells = max(int(self.dur * 2), 1)          # 0.5 秒一格
            env = np.array(self.envelope(cells))
            self._energy = np.convolve(env, np.ones(6) / 6, mode='same')
            return
        for start, label in zip(self._line_starts(), self.lyric_sections):
            low = label.lower()
            if any(key in low for key in ('pre-chorus', 'prechorus', '预副歌')):   # 先认预副歌，否则会被副歌盖住
                level = 0.8
            else:
                level = next((value for key, value in levels.items() if key in low), 0.65)
            if not self._points or self._points[-1][1] != level:
                self._points.append((start, level))
        if self._points and self._points[0][0] > 0.5:
            self._points.insert(0, (0.0, 0.45))        # 第一句之前算前奏

    def _intensity(self, t: float):
        """返回 (强度 0..1, 换段时的脉冲 0..1)。"""
        if self._energy is not None:
            pos = min(max(t * 2.0, 0.0), len(self._energy) - 1.001)
            i = int(pos)
            value = self._energy[i] + (self._energy[i + 1] - self._energy[i]) * (pos - i)
            return min(0.45 + 0.55 * float(value), 1.0), 0.0
        idx = 0
        for i, (start, _) in enumerate(self._points):
            if t >= start:
                idx = i
        start, level = self._points[idx]
        prev = self._points[idx - 1][1] if idx > 0 else level
        blend = min(max((t - start) / 0.6, 0.0), 1.0)
        blend = blend * blend * (3 - 2 * blend)
        pulse = math.exp(-(t - start) / 0.45) if idx > 0 else 0.0
        return prev + (level - prev) * blend, pulse

    # ---------- static layers ----------
    def _build_static(self) -> None:
        W, H = self.W, self.H
        scale = W / 1920
        self.scale = scale
        # 背景：把封面放大到铺满整帧再模糊（按高度缩放会在右侧缺一块）
        ratio = max(W / self.cover.width, H / self.cover.height)
        big = self.cover.resize((math.ceil(self.cover.width * ratio), math.ceil(self.cover.height * ratio)),
                                Image.LANCZOS)
        left, top = (big.width - W) // 2, (big.height - H) // 2
        bg = big.crop((left, top, left + W, top + H)).filter(ImageFilter.GaussianBlur(140))
        img = Image.eval(bg, lambda v: int(v * 0.42)).convert('RGB')
        amb = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(amb).ellipse([W * 0.47, -H * 0.24, W * 1.22, H * 0.59], fill=self.S + (52,))
        amb = amb.filter(ImageFilter.GaussianBlur(170))
        img.paste(amb, (0, 0), amb)
        img = self._grade(img)
        self.backdrop = img.copy()
        self.amb_small = amb.resize((W // 8, H // 8), Image.BILINEAR)
        d = ImageDraw.Draw(img, 'RGBA')
        WHITE = (255, 255, 255)
        self.WHITE = WHITE
        self.f_small = pick_font('Lyrics', max(int(16 * scale), 9))
        self.f_sub = pick_font('songforge', max(int(20 * scale), 11))

        # logo：字标固定，波形标每帧跟着当前频谱跳动
        self.logo_env = self.envelope(14)
        self.logo_y, self.logo_right = int(44 * scale), W - int(96 * scale)
        _, logo_x0, logo_bars_w, _, _ = self._logo_geom(scale, x_right=self.logo_right)
        self.logo_box = (int(logo_x0) - 4, self.logo_y - int(16 * scale),
                         int(logo_x0 + logo_bars_w) + 8, self.logo_y + int(78 * scale))
        self._draw_logo(d, self.logo_y, scale, x_right=self.logo_right, bars=False)

        # 环形声纹的几何：圆心、半径；标题、副标题、说明文字在它下面居中（每帧贴，入场时滑入）
        self.ring_cx, self.ring_cy, self.ring_r = W // 2, int(385 * scale), int(235 * scale)
        self.ring_env = self.envelope(96)
        self.title_rows = [(self._text_img(self.title, max(int(46 * scale), 18), 'semibold'), int(684 * scale), 245),
                           (self._text_img(self.subtitle, max(int(19 * scale), 11)), int(724 * scale), 150)]
        if not self.lyrics and self.caption:
            note = self.caption
            limit = W - int(240 * scale)
            while len(note) > 4 and pick_font(note, max(int(18 * scale), 9)).getlength(note) > limit:
                note = note[:-1]
            if note != self.caption:
                note = note[:-1] + '…'
            self.title_rows.append((self._text_img(note, max(int(18 * scale), 9)), int(786 * scale), 120))

        # 圆封面：窗口跟着封面的主体走，主体越靠边窗口越小，窗口外用边缘像素补
        side = int(self.ring_r * 0.84)
        self.cover_morph = int(560 * scale) / side      # 标题卡上的大封面缩成环心里的圆封面
        size = self.cover.size[0]
        reach = max(abs(self.cover_focus[0] - 0.5), abs(self.cover_focus[1] - 0.5))
        window = int(2 * max(min(0.42, 0.5 - reach), 0.22) * size)
        pad = size // 2
        canvas = Image.fromarray(np.pad(np.asarray(self.cover), ((pad, pad), (pad, pad), (0, 0)), mode='edge'))
        cx, cy = int(self.cover_focus[0] * size + pad - window / 2), int(self.cover_focus[1] * size + pad - window / 2)
        cmask = Image.new('L', (side * 4, side * 4), 0)
        ImageDraw.Draw(cmask).ellipse([0, 0, side * 4 - 1, side * 4 - 1], fill=255)
        self.cover_round = canvas.crop((cx, cy, cx + window, cy + window)).resize((side, side), Image.LANCZOS)
        self.cover_round = self.cover_round.convert('RGBA')
        self.cover_round.putalpha(cmask.resize((side, side), Image.BOX))
        halo = Image.new('RGBA', (int(side * 2.4), int(side * 2.4)), (0, 0, 0, 0))
        ImageDraw.Draw(halo).ellipse([side * 0.45, side * 0.45, side * 1.95, side * 1.95], fill=self.P + (150,))
        self.cover_halo = halo.filter(ImageFilter.GaussianBlur(side * 0.2))

        # 环底：中心深、边缘透的径向渐变，环像浮在暗处，而不是贴在一块黑盘上
        span = int(self.ring_r * 2.2)
        yy, xx = np.mgrid[0:span, 0:span].astype(np.float32)
        dist = np.sqrt((xx - span / 2) ** 2 + (yy - span / 2) ** 2) / (self.ring_r * 1.05)
        self.ring_disc = Image.new('RGBA', (span, span), (8, 8, 12, 0))
        self.ring_disc.putalpha(Image.fromarray((np.clip(1.0 - dist, 0.0, 1.0) ** 0.8 * 200).astype(np.uint8)))

        # 背景波纹的遮罩：环附近、上下边缘和文字区淡出，不抢前景
        yy, xx = np.mgrid[0:H // 2, 0:W // 2].astype(np.float32)
        cx, cy, r = self.ring_cx / 2, self.ring_cy / 2, self.ring_r / 2
        radial = np.clip((np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) - r * 1.08) / (r * 0.45), 0.0, 1.0)
        edges = np.clip(np.minimum(yy, H // 2 - yy) / (H * 0.09), 0.0, 1.0)
        zone = np.clip(np.maximum(np.abs(xx - W / 4) / (W * 0.17), np.abs(yy - H * 0.3675) / (H * 0.085)) - 1.0,
                       0.0, 1.0)
        self.field_mask = Image.fromarray((radial * edges * (0.2 + 0.8 * zone) * 255).astype(np.uint8))

        shadow = Image.new('RGBA', (int(160 * scale), int(160 * scale)), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).ellipse([int(30 * scale), int(42 * scale), int(130 * scale), int(142 * scale)],
                                       fill=(0, 0, 0, 150))
        self.button_shadow = shadow.filter(ImageFilter.GaussianBlur(14 * scale))

        self.particle_sprites = {}
        for size in range(3, 10):
            n = size * 4 + 1
            yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
            dist = np.sqrt((xx - n // 2) ** 2 + (yy - n // 2) ** 2) / (size * 2)
            sprite = Image.new('RGBA', (n, n), mix(self.P, self.WHITE, 0.55) + (0,))
            sprite.putalpha(Image.fromarray((np.clip(1.0 - dist, 0.0, 1.0) ** 2 * 255).astype(np.uint8)))
            self.particle_sprites[size] = sprite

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

        self.vignette = self._vignette()
        self.base = img
        self.title_img = self._title_card()

    # ---------- static helpers ----------
    def _grade(self, img: Image.Image) -> Image.Image:
        """背景调色：暗部偏冷、亮部偏主色；整体略微提亮，不把暗部压成纯黑。"""
        arr = np.asarray(img).astype(np.float32) / 255.0
        lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        shadow = np.array(self.S, dtype=np.float32) / 255.0 * 0.35
        light = np.array(self.P, dtype=np.float32) / 255.0 * 0.55
        tint = shadow * (1.0 - lum)[..., None] + light * lum[..., None]
        arr = arr * 0.82 + tint * 0.18
        arr = np.clip(arr * 1.05 + 0.012, 0.0, 1.0)
        return Image.fromarray((arr * 255.0).astype(np.uint8))

    def _vector_layer(self, w, h, draw_fn, ss=4):
        """静态矢量层：按 ss 倍画再缩回 1×，边缘是抗锯齿的。"""
        layer = Image.new('RGBA', (w * ss, h * ss), (0, 0, 0, 0))
        draw_fn(ScaledDraw(ImageDraw.Draw(layer, 'RGBA'), ss, 0, 0))
        return layer.resize((w, h), Image.BOX)

    def _vignette(self):
        """四角压暗加底部一条渐暗，叠在每一帧最上面。"""
        W, H = self.W, self.H
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        nx, ny = (xx - W / 2) / (W / 2), (yy - H / 2) / (H / 2)
        r = np.sqrt(nx * nx * 0.85 + ny * ny)
        alpha = np.clip((r - 0.72) / 0.60, 0.0, 1.0) ** 1.8 * 110.0
        bottom = np.clip((yy - H * 0.86) / (H * 0.14), 0.0, 1.0) ** 1.5 * 60.0
        layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        layer.putalpha(Image.fromarray(np.maximum(alpha, bottom).astype(np.uint8)))
        return layer

    # ---------- per-frame helpers ----------
    def _layer(self, box):
        """按 box 开一张超采样的透明画布，坐标仍用整帧的 1× 像素。"""
        x0, y0, x1, y1 = box
        layer = Image.new('RGBA', ((x1 - x0) * self.ss, (y1 - y0) * self.ss), (0, 0, 0, 0))
        return layer, ScaledDraw(ImageDraw.Draw(layer, 'RGBA'), self.ss, x0, y0)

    def _flush(self, img, layer, box):
        x0, y0, x1, y1 = box
        if self.ss > 1:
            layer = layer.resize((x1 - x0, y1 - y0), Image.BOX)
        img.paste(layer, (x0, y0), layer)

    def _text_img(self, text, size, weight='regular'):
        """居中排好的单行文字图（白字，按 size 缓存）。"""
        key = (text, size, weight)
        hit = self._text_cache.get(key)
        if hit is None:
            font = pick_font(text, size, weight)
            w, h = int(font.getlength(text)) + 8, int(size * 1.6)
            img = Image.new('RGBA', (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(img).text((w // 2, h // 2), text, font=font, fill=(255, 255, 255, 255), anchor='mm')
            hit = self._text_cache[key] = img
        return hit

    def _now_line(self, line, size):
        """当前行：暗的整行、亮的整行、彩色辉光三张图，按 size 缓存。"""
        key = (line, size)
        hit = self._now_cache.get(key)
        if hit is None:
            font = pick_font(line, size, 'semibold')
            h = int(size * 1.5)
            dim = Image.new('RGBA', (int(font.getlength(line)) + 12, h), (0, 0, 0, 0))
            ImageDraw.Draw(dim).text((0, h // 2), line, font=font, fill=(255, 255, 255, 105), anchor='lm')
            bright = Image.new('RGBA', dim.size, (0, 0, 0, 0))
            ImageDraw.Draw(bright).text((0, h // 2), line, font=font, fill=(255, 255, 255, 255), anchor='lm')
            src = Image.new('RGBA', dim.size, (0, 0, 0, 0))
            ImageDraw.Draw(src).text((0, h // 2), line, font=font, fill=self.P + (130,), anchor='lm')
            hit = self._now_cache[key] = (dim, bright, src.filter(ImageFilter.GaussianBlur(12)))
        return hit

    def _pill(self, section):
        hit = self._pill_cache.get(section)
        if hit is None:
            scale = self.scale
            font = pick_font(section, max(int(14 * scale), 9), 'semibold')
            w, h = int(font.getlength(section)) + int(26 * scale), int(28 * scale)
            layer = self._vector_layer(w, h, lambda ld: ld.rounded_rectangle(
                [0, 0, w, h], radius=int(14 * scale), fill=(255, 255, 255, 18)))
            ImageDraw.Draw(layer, 'RGBA').text((int(13 * scale), h // 2), section, font=font,
                                               fill=self.P + (235,), anchor='lm')
            hit = self._pill_cache[section] = layer
        return hit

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

    def _logo_geom(self, scale, x_right=None, center=False):
        font = pick_font('songforge', int(58 * scale), 'bold')
        bars_w, gap = 104 * scale, 7 * scale
        width = font.getlength('songforge') + 26 * scale + bars_w
        x0 = (self.W - width) / 2 if center else x_right - width
        return font, x0, bars_w, gap, width

    def _draw_logo(self, d, y, scale=1.0, x_right=None, center=False, bars=True, text=True, live=None, level=0.0):
        font, x0, bars_w, gap, _ = self._logo_geom(scale, x_right, center)
        n = len(self.logo_env)
        if bars:
            for i, e in enumerate(self.logo_env):
                h = (0.25 + 0.75 * e) * 62 * scale
                if live is not None:
                    h = min(h * (0.55 + 0.9 * live[i] + 0.25 * level), 86 * scale)
                bx = x0 + i * gap
                d.rounded_rectangle([bx, y + 31 * scale - h / 2, bx + 4 * scale, y + 31 * scale + h / 2],
                                    radius=2, fill=mix(self.P, self.S, i / (n - 1)) + (255,))
        if text:
            d.text((x0 + bars_w + 26 * scale, y + 31 * scale), 'songforge', font=font,
                   fill=(255, 255, 255, 255), anchor='lm')

    def _title_card(self) -> Image.Image:
        W, H = self.W, self.H
        scale = W / 1920
        img = self.backdrop.copy()
        d = ImageDraw.Draw(img, 'RGBA')
        TS = int(560 * scale)
        x0, y0 = (W - TS) // 2, int(150 * scale)
        self.title_cover_cy = y0 + TS // 2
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
        img.paste(self.vignette, (0, 0), self.vignette)
        return img

    # ---------- per frame ----------
    def frame(self, t: float) -> Image.Image:
        if self.title_card and t < self.title_card:
            if t < self.title_card - self.fade:
                return self.title_img
            p = (t - (self.title_card - self.fade)) / self.fade
            p = p * p * (3 - 2 * p)
            # 标题卡上的大封面缩成环心里的圆封面
            main = self._main_frame(t, cover_scale=1.0 + (self.cover_morph - 1.0) * (1.0 - p),
                                    cover_dy=int((self.title_cover_cy - self.ring_cy) * (1.0 - p)))
            return Image.blend(main, self.title_img, 1.0 - p)
        return self._main_frame(t)

    # ---------- per frame ----------
    def _frame_state(self, t: float) -> dict:
        """这一帧共用的量：节拍、电平、当前频谱、段落强度。"""
        beat = math.exp(-6.0 * ((t * self.bpm / 60.0) % 1.0)) if self.bpm else 0.0
        seg = self.audio[int(t * SR):int((t + 0.05) * SR)]
        level_db = 20 * math.log10(float(np.sqrt(np.mean(seg ** 2))) + 1e-9) if len(seg) else -90.0
        frac = max(0.0, min(1.0, (level_db + 60) / 60))
        bands = np.interp(self.xs, self.freqs, self.spectra(t, 1, 1)[0])
        live14 = np.interp(np.linspace(0, len(bands) - 1, 14), np.arange(len(bands)), bands)
        intensity, boost = self._intensity(t)
        return {'beat': beat, 'level_db': level_db, 'frac': frac, 'bands': bands,
                'live14': live14 / (float(live14.max()) + 1e-9), 'intensity': intensity, 'boost': boost,
                'drive': min(0.4 * frac + 0.6 * intensity, 1.0)}

    def _ambience(self, img, st, boost=1.0):
        """背景那团光随电平呼吸。"""
        self._paste_layer(img, self.amb_small, (0, 0, self.W, self.H), (0.35 + 1.3 * st['frac']) * boost)

    def _logo_bars(self, img, st):
        layer, ld = self._layer(self.logo_box)
        self._draw_logo(ld, self.logo_y, self.scale, x_right=self.logo_right, text=False,
                        live=st['live14'], level=st['frac'])
        self._flush(img, layer, self.logo_box)

    def _controls(self, img, st, cx, cy, alpha=1.0):
        """播放控件：按钮随节拍脉动；切歌键的三角尖朝外。"""
        scale, beat = self.scale, st['beat']
        if alpha > 0.05:
            shadow = self.button_shadow
            img.paste(shadow, (int(cx - shadow.size[0] / 2), int(cy - shadow.size[1] / 2)),
                      shadow.getchannel('A').point(lambda v: int(v * alpha)))
        cbox = (int(cx - 150 * scale), int(cy - 60 * scale), int(cx + 150 * scale), int(cy + 60 * scale))
        layer, ld = self._layer(cbox)
        r = 44 * scale * (1.0 + 0.06 * beat)
        ld.ellipse([cx - r, cy - r, cx + r, cy + r], fill=self.P + (255,))
        ld.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255, 46))
        ld.rounded_rectangle([cx - 13 * scale, cy - 16 * scale, cx - 4 * scale, cy + 16 * scale],
                             radius=3, fill=(20, 20, 22, 255))
        ld.rounded_rectangle([cx + 4 * scale, cy - 16 * scale, cx + 13 * scale, cy + 16 * scale],
                             radius=3, fill=(20, 20, 22, 255))
        side = int(150 + 70 * beat)
        for sgn in (-1, 1):
            x = cx + sgn * 112 * scale
            ld.polygon([(x - sgn * 2 * scale, cy - 13 * scale), (x - sgn * 2 * scale, cy + 13 * scale),
                        (x + sgn * 12 * scale, cy)], fill=self.WHITE + (side,))
            ld.rounded_rectangle([x + sgn * 16 * scale - 2, cy - 13 * scale,
                                  x + sgn * 16 * scale + 2, cy + 13 * scale], radius=2, fill=self.WHITE + (side,))
        if alpha < 0.999:
            layer.putalpha(layer.getchannel('A').point(lambda v: int(v * alpha)))
        self._flush(img, layer, cbox)

    def _lyric_state(self, t):
        starts = self._line_starts()
        if self._line_times is not None:        # LRC 没写行尾：最后一行按中位行长收尾
            gaps = [b - a for a, b in zip(starts, starts[1:])]
            ends = starts[1:] + [min(self.dur, starts[-1] + (float(np.median(gaps)) if gaps else 4.0))]
        else:
            ends = starts[1:] + [self.dur]
        current = max((i for i, s in enumerate(starts) if s <= t), default=0)
        span = max(ends[current] - starts[current], 1e-6)
        progress = min(max((t - starts[current]) / span, 0.0), 1.0)
        ease = min(max((t - starts[current]) / 0.35, 0.0), 1.0)
        ease = ease * ease * (3 - 2 * ease)
        section = self.lyric_sections[current]
        return current, progress, ease, section, current == 0 or self.lyric_sections[current - 1] == section

    def _lyrics_block(self, img, t, cy, size_now, k=1.0):
        """歌词：当前行居中逐字点亮；段落标签放在环的上方。k 是入场进度。"""
        if k < 0.02:
            return
        scale = self.scale
        current, progress, ease, section, fresh = self._lyric_state(t)
        if section:
            pill = self._pill(section)
            fade = k * (1.0 if fresh else 0.35 + 0.65 * ease)
            img.paste(pill, (self.W // 2 - pill.size[0] // 2, self.ring_cy - self.ring_r - int(52 * scale)),
                      pill.getchannel('A').point(lambda v: int(v * fade)))
        line = self.lyrics[current]
        size = size_now
        while size > 20 and pick_font(line, size, 'semibold').getlength(line) > self.W - int(240 * scale):
            size -= 2
        dim, bright, glow = self._now_line(line, size)
        width, height = dim.size
        px = self.W // 2 - width // 2
        dy = int((1.0 - ease) * 16 * scale)          # 换行时从下方滑入
        cur = dim.copy()
        cur.putalpha(dim.getchannel('A').point(lambda v: int(v * (0.5 + 0.5 * ease))))
        filled = int(width * progress)
        if filled > 0:
            lit = bright.crop((0, 0, filled, height))
            lit.putalpha(lit.getchannel('A').point(lambda v: int(v * (0.45 + 0.55 * ease))))
            cur.paste(lit, (0, 0), lit)
        if k < 0.999:
            cur.putalpha(cur.getchannel('A').point(lambda v: int(v * k)))
        flash = k * (1.0 + 1.2 * (1.0 - ease))      # 刚出现时辉光更亮
        img.paste(glow, (px, cy - height // 2 + dy),
                  glow.getchannel('A').point(lambda v: min(255, int(v * flash))))
        img.paste(cur, (px, cy - height // 2 + dy), cur)

    def _ring_sculpture(self, img, t, st, k=1.0, cover_scale=1.0, cover_dy=0):
        """环形声纹：圆封面外一圈整首歌的指纹（柱子数和粗细跟速度走），再外一圈随频谱起伏的波纹环。
        k 是入场进度。"""
        cx, cy, R = self.ring_cx, self.ring_cy + cover_dy, self.ring_r
        grow = min(k, 1.0)
        if grow > 0.02:                             # 环底：中心深、边缘透
            disc = self.ring_disc
            if grow < 0.999:
                side = max(int(disc.size[0] * grow), 2)
                disc = disc.resize((side, side), Image.BILINEAR)
            img.paste(disc, (int(cx - disc.size[0] / 2), int(cy - disc.size[1] / 2)), disc)
        box = (int(cx - R - 12), int(cy - R - 12), int(cx + R + 12), int(cy + R + 12))
        layer, ld = self._layer(box)
        ld.ellipse([cx - R, cy - R, cx + R, cy + R], outline=(255, 255, 255, int(26 * grow)))

        n = self.bars
        env = np.interp(np.linspace(0.0, 1.0, n), np.linspace(0.0, 1.0, len(self.ring_env)), self.ring_env)
        live = np.interp(np.linspace(0, len(st['bands']) - 1, n), np.arange(len(st['bands'])), st['bands'])
        live = live / (float(live.max()) + 1e-9)
        r0 = R * 0.60
        width = self.bar_width * self.scale
        cap = width / 2
        for i in range(n):
            ang = 2 * math.pi * (i / n - t / self.dur) - math.pi / 2
            length = (0.55 * env[i] + 0.45 * live[i]) * (0.35 + 1.0 * st['drive']) + 0.3 * st['boost']
            reach = R * (0.26 + 0.12 * st['intensity']) * min(length, 1.45) * k
            if reach < 1.5:
                continue
            cos, sin = math.cos(ang), math.sin(ang)
            x0, y0, x1, y1 = cx + r0 * cos, cy + r0 * sin, cx + (r0 + reach) * cos, cy + (r0 + reach) * sin
            base = mix(self.P, self.S, i / n)
            alpha = int(120 + 135 * st['intensity'])
            ld.line([x0, y0, x1, y1], fill=base + (alpha,), width=width)
            ld.ellipse([x1 - cap, y1 - cap, x1 + cap, y1 + cap], fill=base + (alpha,))     # 圆头
            inner = r0 + reach * 0.42                                                          # 内端更亮
            ld.line([x0, y0, cx + inner * cos, cy + inner * sin],
                    fill=mix(base, self.WHITE, self.highlight) + (235,), width=max(width - 1.5, 1))
        ld.ellipse([cx - 9, cy - r0 - 16, cx + 9, cy - r0 + 2], fill=self.WHITE + (int(60 * grow),))
        ld.ellipse([cx - 4, cy - r0 - 11, cx + 4, cy - r0 - 3], fill=self.WHITE + (int(235 * grow),))

        m = 240                                   # 波纹环：半径跟着实时频谱起伏
        wave = np.interp(np.linspace(0, len(st['bands']) - 1, m), np.arange(len(st['bands'])), st['bands'])
        wave = np.convolve(np.concatenate((wave[-10:], wave, wave[:10])), np.ones(21) / 21, mode='valid')
        wave = wave / (float(wave.max()) + 1e-9)
        ri = R * 0.50
        pts = []
        for i in range(m + 1):
            ang = 2 * math.pi * i / m - math.pi / 2
            r1 = ri + R * 0.055 * wave[i % m] * (0.5 + 0.9 * st['intensity']) * k
            pts.append((cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)))
        ld.line(pts, fill=mix(self.S, self.WHITE, 0.35) + (int(70 * grow),), width=7)
        ld.line(pts, fill=mix(self.P, self.WHITE, 0.6) + (int(230 * grow),), width=2)
        self._flush(img, layer, box)

        # 封面：外圈一层随电平的光晕，封面随节拍轻微呼吸
        halo = self.cover_halo
        hk = (0.2 + 0.8 * st['drive']) * grow
        if hk > 0.02:
            img.paste(halo, (int(cx - halo.size[0] / 2), int(cy - halo.size[1] / 2)),
                      halo.getchannel('A').point(lambda v: int(v * hk)))
        side = max(int(self.cover_round.size[0] * cover_scale * (1.0 + 0.02 * st['beat'])), 2)
        cover = self.cover_round
        if side != cover.size[0]:
            cover = cover.resize((side, side), Image.BILINEAR)
        img.paste(cover, (int(cx - side / 2), int(cy - side / 2)), cover)

    def _sound_field(self, img, t, st):
        """背景波纹：每条线跟一个频段走，低音动下面的线，高音动上面的线；线数跟这首歌的亮度走。"""
        W, H = self.W, self.H
        w, h = W // 2, H // 2
        layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer, 'RGBA')
        n = self.field_lines
        top = float(st['bands'].max()) + 1e-9
        xs = np.arange(-20, w + 21, 12)
        for i in range(n):
            amp = min(float(st['bands'][int((len(st['bands']) - 1) * i / max(n - 1, 1))]) / top, 1.0)
            y0 = h * (0.90 - 0.78 * i / max(n - 1, 1))
            ys = y0 + np.sin(xs / w * (2.2 + 0.5 * i) + t * (0.5 + 0.1 * i) + i * 1.7) * (6.0 + 34.0 * amp) * self.scale
            d.line(list(zip(xs.tolist(), ys.tolist())),
                   fill=mix(self.P, self.S, i / max(n - 1, 1)) + (int(16 + 46 * amp),), width=2)
        layer.putalpha(ImageChops.multiply(layer.getchannel('A'), self.field_mask))
        field = layer.resize((W, H), Image.BILINEAR)
        img.paste(field, (0, 0), field)

    def _particles(self, img, t, st):
        """鼓点触发的光点：从环的外沿向外飘散并淡出。位置由节拍序号决定，任意一帧都能独立算出来。"""
        if not self.bpm or st['intensity'] <= 0.02:
            return
        scale = self.scale
        beat_len, life = 60.0 / self.bpm, 1.5
        cx, cy, R = self.ring_cx, self.ring_cy, self.ring_r
        for b in range(max(int((t - life) / beat_len), 0), int(t / beat_len) + 1):
            age = t - b * beat_len
            if age < 0.0 or age > life:
                continue
            fade = (1.0 - age / life) ** 1.6
            for j in range(3 + int(4 * st['intensity'])):
                seed = b * 131 + j * 17 + 7
                ang = 2 * math.pi * ((seed * 0.6180339887) % 1.0)
                speed = (40 + 110 * ((seed * 0.3819660113) % 1.0)) * scale
                r = R * 1.04 + speed * age
                sprite = self.particle_sprites[3 + int(6 * ((seed * 0.7548776662) % 1.0))]
                alpha = fade * (0.35 + 0.65 * st['intensity'])
                x, y = cx + r * math.cos(ang), cy + r * math.sin(ang)
                img.paste(sprite, (int(x - sprite.size[0] / 2), int(y - sprite.size[1] / 2)),
                          sprite.getchannel('A').point(lambda v, a=alpha: int(v * a)))

    def _titles(self, img, k):
        """标题、副标题、说明文字：入场时从下方滑入并淡入。"""
        for text_img, y, alpha in self.title_rows:
            a = int(alpha * k)
            if a <= 0:
                continue
            dy = int((1.0 - k) * 18 * self.scale)
            img.paste(text_img, (self.W // 2 - text_img.size[0] // 2, y - text_img.size[1] // 2 + dy),
                      text_img.getchannel('A').point(lambda v, a=a: int(v * a / 255)))

    def _progress(self, img, t, st):
        """底部进度条：波形已播部分上色，播放头带光晕。"""
        scale, beat = self.scale, st['beat']
        cols = self.BX1 - self.BX0
        played_cols = int(min(max(t / self.dur, 0.0), 1.0) * cols)
        if played_cols > 0:
            part = self.bar_played.crop((0, 0, played_cols, self.BY1 - self.BY0))
            img.paste(part, (self.BX0, self.BY0), part)
        if played_cols < cols:
            rest = self.bar_unplayed.crop((played_cols, 0, cols, self.BY1 - self.BY0))
            img.paste(rest, (self.BX0 + played_cols, self.BY0), rest)
        kx, ky = self.BX0 + played_cols, (self.BY0 + self.BY1) / 2
        knob = 9 + 2 * beat
        kbox = (int(kx - 32 * scale), int(ky - 32 * scale), int(kx + 32 * scale), int(ky + 32 * scale))
        layer, ld = self._layer(kbox)
        for i in range(4, 0, -1):                   # 播放头的拖尾
            tx = kx - i * 7 * scale
            if tx > self.BX0:
                size = knob * (1.0 - 0.12 * i)
                ld.ellipse([tx - size, ky - size, tx + size, ky + size],
                           fill=self.WHITE + (int(70 * (1 - i / 5) * (0.4 + 0.6 * st['drive'])),))
        ld.ellipse([kx - knob - 9, ky - knob - 9, kx + knob + 9, ky + knob + 9], fill=self.P + (int(50 + 90 * beat),))
        ld.ellipse([kx - knob, ky - knob, kx + knob, ky + knob], fill=self.WHITE + (255,))
        self._flush(img, layer, kbox)
        d = ImageDraw.Draw(img, 'RGBA')
        d.text((int(96 * scale), self.BY0 + int(14 * scale)), f'00:{int(t):02d}', font=self.f_sub,
               fill=self.WHITE + (170,))
        total_txt = f'00:{int(self.dur):02d}'
        d.text((self.W - int(96 * scale) - d.textlength(total_txt, font=self.f_sub), self.BY0 + int(14 * scale)),
               total_txt, font=self.f_sub, fill=self.WHITE + (170,))

    def _intro(self, t: float) -> dict:
        """入场：标题卡淡出后，环从中心展开（带一点回弹），文字滑入，控件淡入。"""
        base = (t - self.intro_t0) / self.intro_dur

        def seg(a, b):
            return min(max((base - a) / (b - a), 0.0), 1.0)

        def out(x):
            return 1.0 - (1.0 - x) ** 3

        def back(x):
            c = 1.70158
            return 1.0 + (c + 1.0) * (x - 1.0) ** 3 + c * (x - 1.0) ** 2

        return {'ring': back(seg(0.0, 0.7)), 'text': out(seg(0.3, 0.85)), 'controls': out(seg(0.45, 1.0)),
                'lyrics': out(seg(0.55, 1.0))}

    def _main_frame(self, t: float, cover_scale: float = 1.0, cover_dy: int = 0) -> Image.Image:
        st = self._frame_state(t)
        k = self._intro(t)
        img = self.base.copy()
        self._ambience(img, st, boost=1.1)
        self._sound_field(img, t, st)
        self._logo_bars(img, st)
        self._ring_sculpture(img, t, st, k['ring'], cover_scale, cover_dy)
        self._particles(img, t, st)
        self._titles(img, k['text'])
        if self.lyrics and t >= self._line_starts()[0] - 0.2:
            self._lyrics_block(img, t, int(786 * self.scale), max(int(46 * self.scale), 18), k['lyrics'])
        self._controls(img, st, self.W // 2, int(880 * self.scale), k['controls'])
        self._progress(img, t, st)
        # 辉光：只取亮部，在 1/4 分辨率上模糊后叠回去；副歌更亮
        if self.bloom:
            small = img.resize((self.W // 4, self.H // 4), Image.BILINEAR)
            small = small.point(lambda v: min(255, max(0, (v - 160) * 2)))
            small = small.filter(ImageFilter.GaussianBlur(6)).point(
                lambda v: int(v * (0.20 + 0.22 * st['intensity'])))
            img = ImageChops.screen(img, small.resize((self.W, self.H), Image.BILINEAR))
        img.paste(self.vignette, (0, 0), self.vignette)
        return img


# ----------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description='把一首歌渲染成 MP4 视频')
    ap.add_argument('song', nargs='?', help='歌曲 ID、前缀或完整标题')
    ap.add_argument('--bundle', type=pathlib.Path, help='离线目录：audio.*、meta.json、cover.png')
    ap.add_argument('-o', '--output', type=pathlib.Path)
    ap.add_argument('--fps', type=int, default=30)
    ap.add_argument('--size', default='1920x1080')
    ap.add_argument('--title-card', type=float, default=1.0, help='开头标题卡秒数，0 关闭')
    ap.add_argument('--still', type=float, help='只渲染这一秒的静帧')
    ap.add_argument('--start', type=float, default=0.0)
    ap.add_argument('--end', type=float)
    ap.add_argument('--crf', type=int, default=18)
    ap.add_argument('--preset', default='medium')
    ap.add_argument('--draft', action='store_true', help='预览档：1280x720、15 fps、veryfast，不做超采样和辉光')
    ap.add_argument('--grain', type=int, default=2, help='颗粒强度 0-100，0 关闭（预览档默认关闭）')
    ap.add_argument('--lrc', type=pathlib.Path, help='LRC 歌词时间文件；不给就在曲库目录找 lyrics.lrc')
    ap.add_argument('--export-lrc', type=pathlib.Path, help='把当前的歌词时间写成 LRC（估算值，可手改）')
    args = ap.parse_args()

    if not args.song and not args.bundle:
        ap.error('需要 <song> 或 --bundle')
    if shutil.which('ffmpeg') is None:
        raise SystemExit('需要 ffmpeg 在 PATH 里')

    width, height = (int(v) for v in args.size.lower().split('x'))
    ss, bloom = 2, True
    if args.draft:
        if args.size == '1920x1080':
            width, height = 1280, 720
        if args.fps == 30:
            args.fps = 15
        args.preset = 'veryfast'
        ss, bloom = 1, False
    with tempfile.TemporaryDirectory(prefix='songforge-video-') as tmp_name:
        tmp = pathlib.Path(tmp_name)
        data = load_from_bundle(args.bundle) if args.bundle else load_from_songforge(args.song, tmp)

        # 歌词时间：引擎不给逐行时间戳，有 LRC 就用 LRC，没有就按字数估算
        lines, _ = parse_lyrics(data['meta'].get('lyrics'))
        lrc_path = args.lrc
        if lrc_path is None:
            base = args.bundle if args.bundle else version_dir(data['meta'].get('id', ''))
            if base is not None and (base / 'lyrics.lrc').exists():
                lrc_path = base / 'lyrics.lrc'
        line_times = None
        if lrc_path is not None:
            entries = parse_lrc(lrc_path.read_text(encoding='utf-8'))
            if len(entries) != len(lines):
                raise SystemExit(f'{lrc_path} 里有 {len(entries)} 行歌词，曲库里有 {len(lines)} 行，对不上')
            line_times = [seconds for seconds, _ in entries]

        renderer = Renderer(data['meta'], data['audio'], data['cover'], (width, height), args.fps, args.title_card,
                            ss=ss, bloom=bloom, line_times=line_times)
        timing = '' if not renderer.lyrics else (' · 歌词时间：估算（按字数摊开）' if line_times is None
                                              else f' · 歌词时间：{lrc_path}')
        log(f"《{renderer.title}》 {renderer.dur:.1f}s · 调色 primary{renderer.P} secondary{renderer.S} · "
            f"{'歌词' if renderer.lyrics else '器乐'}{timing}")

        if args.export_lrc is not None:
            if not renderer.lyrics:
                raise SystemExit('这首歌没有歌词，没有可导出的 LRC')
            args.export_lrc.write_text(format_lrc(renderer.title, renderer.lyrics, renderer._line_starts()),
                                       encoding='utf-8')
            log(f'LRC -> {args.export_lrc}')
            return 0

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
               '-r', str(args.fps), '-i', '-', '-i', str(audio_path)]
        if not args.draft and args.grain > 0:
            cmd += ['-vf', f'noise=alls={args.grain}:allf=t']   # 轻微颗粒，顺带压掉暗部渐变的色带
        cmd += ['-c:v', 'libx264', '-preset', args.preset, '-crf', str(args.crf), '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(out)]
        encoder = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for i in range(total):
                t = start + i / args.fps
                encoder.stdin.write(renderer.frame(t).tobytes())
                if i % (args.fps * 10) == 0:
                    log(f'  {i}/{total} 帧')
        finally:                                  # 出错也要把编码器收掉，不然临时目录在 Windows 上被锁住
            encoder.stdin.close()
            code = encoder.wait()
        if code != 0:
            raise SystemExit('ffmpeg 编码失败')
        log(f'完成 -> {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
