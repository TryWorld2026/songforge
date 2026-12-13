#!/usr/bin/env python3
"""songforge · 视频渲染冒烟（CI 用，也可以在本地跑）。

用离线 bundle（合成音频 + 封面 + meta.json）跑 scripts/render-video.py，逐项核对：
视频编码、分辨率、帧率、音频编码与声道、时长、抽出来的帧不是空白、--still 能出图。
"""
import json
import pathlib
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

        failed = [name for name, ok in checks if not ok]
        for name, ok in checks:
            print(('ok    ' if ok else 'FAIL  ') + name)
        print(f'{len(checks) - len(failed)} passed, {len(failed)} failed')
        return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
