# 提示词写法

模型读到的就是两段文字：**描述**（caption）和**歌词**。它先写一份计划（速度、调性、时长、语言），然后按计划写乐谱、写音乐。

## 描述公式

> 风格 + 乐器 + 人声（或 instrumental）+ 情绪能量 + 制作质感 + BPM

按影响力排序：

1. **风格要具体**："honky tonk"、"synthwave"、"metalcore"、"bossa nova" 比 "rock"、"electronic" 有用得多
2. **人声**：性别、音区、唱法（"soft female vocal"、"male tenor, belted chorus"、"breathy whisper"）；纯器乐写 "instrumental" 并留空歌词
3. **乐器**：点出扛主线的（"fingerpicked acoustic guitar, upright bass, brushed drums"）
4. **情绪与走向**："builds to a powerful final chorus"
5. **制作**："lo-fi"、"clean modern drums"、"wide spacious mix"、"vinyl crackle"
6. **速度**："96 BPM" 或 "slow ballad tempo"

长度：30–600 字符，中位数 350 左右。一两句具体的比一大段形容词有用。

**不要**：写艺人名字（模型学的是声音描述，不是名字）；写自相矛盾的组合（"slow high-energy dance track"）。

## 结构要写进描述

模型自己会规划段落，但你可以在描述里指定走向，效果明显：

```
... Opens with ticking hats and a rising sweep, drops into a heavy half-time groove,
metallic breakdown, then a double-time climax
```

## 歌词

段落标签 + 每段可以带编排注释：

```
[Intro - Driving Piano Rhythm, Clean Drums]
Hey hey hey hey

[Verse 1 - Male Lead, Tight Bass, Piano Comping]
今天就要出发
鼓点已经敲响

[Pre-Chorus - Guitar Accents, Snare Build]
不用想太多 也不必解释

[Chorus - Full Band, Confident Male Vocals, Bright Guitars]
今天就要出发 让步伐来回答

[Guitar Solo - Electric Guitar, Punch Drums]

[Outro - Piano Fades Out]
```

常用标签：`[Intro]` `[Verse 1]` `[Pre-Chorus]` `[Chorus]` `[Post-Chorus]` `[Bridge]` `[Breakdown]` `[Instrumental Break]` `[Guitar Solo]` `[Interlude]` `[Final Chorus]` `[Outro]`

- 破折号后面写编排，是控制段落最直接的手段
- 只有标签没有词的歌词会变成 `[Instrumental]`
- 描述 + 歌词合计上限 4096 字符

## 语言

描述用英文最稳（训练数据以英文为主），歌词用目标语言。30 种语言都支持。

## 参数覆盖文本

文字只是提示，参数才是硬约束：

| 参数 | 作用 |
|---|---|
| `--duration N` | 目标秒数，>600 按 600 |
| `--seed N` | 复现；同 seed 不同后端/精度不保证一致 |
| `--abc` | 先写 ABC 乐谱再生成，能改谱 |
| `--score-format midi\|musicxml` | 导出乐谱格式 |
| `--cover SONG\|FILE` | 用已有歌的旋律和和弦，换风格/人声 |

## 批量出变体

同一条描述换 seed，风格不变、旋律不同：

```sh
for s in 1 2 3 4; do
  songforge run "$DESC" --duration 120 --seed $s -o "take-$s.flac"
done
```

服务是串行的，多个 run 会排队，不会抢显存。

## 局部重做

```sh
songforge retake <song-id> --at 60    # 保留前 60 秒，重写后面
```

比整首重来省时间，也更容易保住满意的部分。

## 输出格式

`--format` 支持 `flac` / `mp3` / `wav`，默认跟随 `-o` 的扩展名，否则 flac。

| 用途 | 格式 | 说明 |
|---|---|---|
| 母版 / 存档 / 以后还要转码 | flac | 无损，48 kHz 立体声 |
| 发给别人听、微信/邮件 | mp3 320k | 3 分钟约 7 MB，听感几乎无差 |
| 二次编辑 / 导入 DAW | wav | 未压缩，体积最大 |

推荐流程：**先生成 flac，再从 flac 转 mp3**，这样母版和分享版都有，且转码码率自己说了算。直接生成 mp3 会少一次转码，但没有无损备份。

打标签（别人播放器里显示歌名而不是文件名）：

```sh
ffmpeg -i track.flac -c:a libmp3lame -b:a 320k -id3v2_version 3 \
  -metadata title="歌名" -metadata artist="作者" track.mp3
```

## 200 个内置示例

```sh
songforge examples                    # 全部
songforge examples --language ja      # 按语言
songforge examples --style jazz       # 按风格
songforge run --example 042 -o demo.flac
```

这些示例就是训练时的 caption 风格，是写提示词最好的参照。
