#!/usr/bin/env python3
"""songforge · 视频渲染冒烟（CI 用，也可以在本地跑）。

用离线 bundle（合成音频 + 封面 + meta.json）跑 scripts/render-video.py，逐项核对：
视频编码、分辨率、帧率、音频编码与声道、时长、抽出来的帧不是空白、--still 能出图。
"""
import json
import pathlib
import runpy
import subprocess
import sys
import tempfile
import wave

import numpy as np
from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parent.parent
RENDERER = ROOT / 'scripts' / 'render-video.py'


def make_bundle(directory: pathlib.Path) -> None:
    sr = 48000
    t = np.arange(int(sr * 2.0)) / sr
    stereo = np.stack([0.3 * np.sin(2 * np.pi * 220 * t),
                       0.3 * np.sin(2 * np.pi * 330 * t)], axis=1).astype(np.float32)
    with wave.open(str(directory / 'audio.wav'), 'wb') as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes((stereo * 32767).astype('<i2').tobytes())
    cover = Image.new('RGB', (384, 384), (20, 22, 40))
    ImageDraw.Draw(cover).ellipse([90, 90, 294, 294], fill=(230, 210, 190))
    cover.save(directory / 'cover.png')
    (directory / 'meta.json').write_text(json.dumps({
        'id': 'smoke',
        'title': 'smoke test',
        'seconds': 2.0,
        'lyrics': '',
        'caption': 'a short test tone',
        'plan': {'bpm': 120, 'keyscale': 'C major', 'timesignature': '4',
                 'duration': 2, 'caption': 'a short test tone'},
    }), encoding='utf-8')


def ffprobe(path: pathlib.Path) -> dict:
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def ring_bars(frame, center, radius):
    """外圈指纹环的柱子数：沿一圈取亮度做傅里叶变换，主频就是柱子数。"""
    angles = np.linspace(0, 2 * np.pi, 1440, endpoint=False)
    xs = np.round(center[0] + radius * np.cos(angles)).astype(int)
    ys = np.round(center[1] + radius * np.sin(angles)).astype(int)
    profile = frame[ys, xs].max(axis=1).astype(float)
    return int(np.argmax(np.abs(np.fft.rfft(profile - profile.mean()))[1:220]) + 1)


def icon_tapers_inward(frame, x0, x1, y0, y1, inward):
    """切歌键的三角应该尖朝外：去掉外侧的竖条后，靠屏幕中心那半边比外侧那半边亮。"""
    columns = (frame[y0:y1, x0:x1].max(axis=2) > 110).sum(axis=0)
    bright = [i for i, count in enumerate(columns) if count > 0]
    if len(bright) < 8:
        return False
    full = max(columns[i] for i in bright)
    triangle = [i for i in bright if columns[i] < 0.85 * full] or bright
    half = len(triangle) // 2
    outer, inner = (triangle[:half], triangle[half:]) if inward > 0 else (triangle[half:], triangle[:half])
    return sum(columns[i] for i in inner) > sum(columns[i] for i in outer)


def check_visuals(checks, bundle):
    render = runpy.run_path(str(RENDERER))['Renderer']
    meta = {'title': 'Echo', 'lyrics': '[Verse]\nStay\n[Chorus]\nAgain'}
    cover = Image.open(bundle / 'cover.png').convert('RGB')
    time = np.arange(48000 * 3) / 48000

    def player(freq, bpm=120, art=None, plan=None):
        tone = (0.25 * np.sin(2 * np.pi * freq * time)).astype(np.float32)
        info = dict(meta, plan=dict(plan or {'bpm': bpm}, keyscale='C major', timesignature='4'))
        return render(info, np.column_stack((tone, tone)), art or cover, (960, 540), title_card=0,
                      line_times=[0.5, 2.0])

    bass = player(160)
    first = np.asarray(bass.frame(1.5))
    treble = np.asarray(player(3200).frame(1.5))
    for side, area in [('left', slice(0, 260)), ('right', slice(700, 960))]:
        diff = np.abs(first[100:305, area].astype(int) - treble[100:305, area])
        checks.append((f'{side} sound field reacts to spectrum at equal loudness',
                       np.count_nonzero(diff.max(axis=2) > 5) > 100))
    later = np.asarray(bass.frame(2.4))
    checks.append(('lyrics change below the record', not np.array_equal(first[380:420], later[380:420])))
    checks.append(('seeking back keeps the same frame', np.array_equal(first, np.asarray(bass.frame(1.5)))))

    # 不同音乐要不同适配：同一段声音，速度不同，环的柱子数不同
    slow, fast = player(160, bpm=60), player(160, bpm=180)
    center = (slow.ring_cx, slow.ring_cy)
    radius = slow.ring_r * 0.70
    slow_bars, fast_bars = ring_bars(np.asarray(slow.frame(1.5)), center, radius), \
        ring_bars(np.asarray(fast.frame(1.5)), center, radius)
    checks.append((f'ring bar count follows tempo (60 bpm -> {slow_bars}, 180 bpm -> {fast_bars})',
                   fast_bars > slow_bars * 1.5))

    # 背景要铺满整帧：纯色封面时左右两侧一样亮，不是左边有封面、右边只有一团光
    teal = Image.new('RGB', (384, 384), (12, 130, 140))
    field = np.asarray(player(160, art=teal).frame(1.5)).astype(int)
    sides = [float(field[150:300, area].mean()) for area in (slice(10, 150), slice(810, 950))]
    checks.append((f'backdrop fills the frame evenly (luma {sides[0]:.1f} / {sides[1]:.1f})',
                   min(sides) / max(sides) > 0.7))

    # 圆封面跟着封面的主体裁：主体在左上或右下，圆心都应该是亮的
    crops = []
    for cx, cy in ((96, 96), (288, 288)):
        art = Image.new('RGB', (384, 384), (18, 20, 34))
        ImageDraw.Draw(art).ellipse([cx - 44, cy - 44, cx + 44, cy + 44], fill=(240, 228, 210))
        frame = np.asarray(player(160, art=art).frame(1.5)).astype(int)
        crops.append(float(frame[bass.ring_cy - 14:bass.ring_cy + 14, bass.ring_cx - 14:bass.ring_cx + 14].mean()))
    checks.append((f'round cover crops onto the subject (centre luma {crops[0]:.0f} / {crops[1]:.0f})',
                   min(crops) > 110))

    # 切歌键的三角尖朝外
    checks.append(('previous icon points outward', icon_tapers_inward(first, 400, 452, 428, 458, +1)))
    checks.append(('next icon points outward', icon_tapers_inward(first, 508, 560, 428, 458, -1)))


def main() -> int:
    with tempfile.TemporaryDirectory(prefix='songforge-render-smoke-') as tmp_name:
        tmp = pathlib.Path(tmp_name)
        bundle = tmp / 'bundle'
        bundle.mkdir()
        make_bundle(bundle)

        out = tmp / 'out.mp4'
        run = subprocess.run([sys.executable, str(RENDERER), '--bundle', str(bundle), '-o', str(out),
                              '--title-card', '0.5'], capture_output=True, text=True)
        if run.returncode != 0:
            print(run.stdout)
            print(run.stderr, file=sys.stderr)
            return 1

        info = ffprobe(out)
        video = next(s for s in info['streams'] if s['codec_type'] == 'video')
        audio = next(s for s in info['streams'] if s['codec_type'] == 'audio')
        checks = [
            ('video h264', video['codec_name'] == 'h264'),
            ('1920x1080', (video['width'], video['height']) == (1920, 1080)),
            ('30 fps', video['r_frame_rate'] == '30/1'),
            ('audio aac stereo', audio['codec_name'] == 'aac' and audio['channels'] == 2),
            ('duration about 2s', abs(float(info['format']['duration']) - 2.0) < 0.2),
        ]

        frame = tmp / 'frame.png'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', '1.2', '-i', str(out), '-frames:v', '1',
                        str(frame)], check=True)
        pixels = np.asarray(Image.open(frame).convert('RGB')).astype(int)
        checks.append(('frame is not blank', float(pixels.std()) > 8))

        still = tmp / 'still.png'
        still_run = subprocess.run([sys.executable, str(RENDERER), '--bundle', str(bundle), '--still', '1.0',
                                    '-o', str(still)], capture_output=True, text=True)
        checks.append(('still rendered', still_run.returncode == 0 and still.exists()))

        check_visuals(checks, bundle)
        failed = [name for name, ok in checks if not ok]
        for name, ok in checks:
            print(('ok    ' if ok else 'FAIL  ') + name)
        print(f'{len(checks) - len(failed)} passed, {len(failed)} failed')
        return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
