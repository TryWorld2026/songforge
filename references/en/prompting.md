# Writing prompts

The model reads exactly two pieces of text: the **description** (caption) and the **lyrics**. It first writes a plan (tempo, key, duration, language), then writes the score and the music from that plan.

## Description formula

> style + instruments + vocals (or instrumental) + mood and energy + production texture + BPM

In order of influence:

1. **Be specific about style**: "honky tonk", "synthwave", "metalcore", "bossa nova" are far more useful than "rock" or "electronic"
2. **Vocals**: gender, register, delivery ("soft female vocal", "male tenor, belted chorus", "breathy whisper"); for instrumental write "instrumental" and leave the lyrics empty
3. **Instruments**: name the ones carrying the main line ("fingerpicked acoustic guitar, upright bass, brushed drums")
4. **Mood and arc**: "builds to a powerful final chorus"
5. **Production**: "lo-fi", "clean modern drums", "wide spacious mix", "vinyl crackle"
6. **Tempo**: "96 BPM" or "slow ballad tempo"

Length: 30–600 characters, median around 350. One or two concrete sentences beat a long paragraph of adjectives.

**Do not**: write artist names (the model learned sound descriptions, not names); write contradictory combinations ("slow high-energy dance track").

## Put the structure into the description

The model plans its own sections, but you can state the arc in the description and it makes a visible difference:

```
... Opens with ticking hats and a rising sweep, drops into a heavy half-time groove,
metallic breakdown, then a double-time climax
```

## Lyrics

Section tags, and each section can carry an arrangement note:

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

Common tags: `[Intro]` `[Verse 1]` `[Pre-Chorus]` `[Chorus]` `[Post-Chorus]` `[Bridge]` `[Breakdown]` `[Instrumental Break]` `[Guitar Solo]` `[Interlude]` `[Final Chorus]` `[Outro]`

- What follows the dash is the most direct way to control a section
- A section with a tag but no words becomes `[Instrumental]`
- Description and lyrics together are limited to 4096 characters

## Language

Descriptions are safest in English (the training data is mostly English); lyrics use the target language. All 30 languages are supported.

## Parameters override text

Text is only a hint; parameters are hard constraints:

| Parameter | What it does |
|---|---|
| `--duration N` | Target seconds; above 600 it is treated as 600 |
| `--seed N` | Reproduce; the same seed is not guaranteed to match across backends or precisions |
| `--abc` | Write an ABC score first and then generate, so the score can be edited |
| `--score-format midi\|musicxml` | Score export format |
| `--cover SONG\|FILE` | Keep an existing song's melody and chords, change style and vocals |

## Batch variants

Same description, different seeds: the style stays, the melody changes:

```sh
for s in 1 2 3 4; do
  songforge run "$DESC" --duration 120 --seed $s -o "take-$s.flac"
done
```

The service is serial: several runs queue up and do not fight over VRAM.

## Partial redo

```sh
songforge retake <song-id> --at 60    # keep the first 60 seconds, rewrite the rest
```

It saves time compared with regenerating the whole song, and it is easier to keep the parts you like.

## Output format

`--format` supports `flac` / `mp3` / `wav`; by default it follows the extension of `-o`, otherwise flac.

| Use | Format | Notes |
|---|---|---|
| Master / archive / later transcoding | flac | Lossless, 48 kHz stereo |
| Sending to someone, chat apps, email | mp3 320k | About 7 MB for 3 minutes, audibly almost identical |
| Further editing / importing into a DAW | wav | Uncompressed, largest |

Recommended flow: **generate flac first, then transcode to mp3 from the flac**, so you have both the master and the share copy and you control the bitrate. Generating mp3 directly saves one transcode but leaves you without a lossless backup.

Tagging (so other players show a title instead of a file name):

```sh
ffmpeg -i track.flac -c:a libmp3lame -b:a 320k -id3v2_version 3 \
  -metadata title="Title" -metadata artist="Artist" track.mp3
```

## 200 built-in examples

```sh
songforge examples                    # all of them
songforge examples --language ja      # by language
songforge examples --style jazz       # by style
songforge run --example 042 -o demo.flac
```

These examples are the caption style used in training and are the best reference for writing prompts.
