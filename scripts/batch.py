#!/usr/bin/env python3
"""songforge · batch generation from a JSONL manifest.

One song per line:
  {"description":"solo piano, 72 BPM","duration":120,"seed":123,"name":"piano-01"}
  {"description":"synthwave","lyrics":"[Verse]\n...","duration":180,"name":"synth-01"}

Each song is saved as <out-dir>/<name>.flac plus a 320k <name>.mp3,
and one result object per song is appended to <out-dir>/results.jsonl.

Usage:
  python scripts/batch.py prompts.jsonl --out-dir D:\\AI\\music
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def find_exe(explicit: str | None) -> str:
    if explicit:
        return explicit
    for name in ("songforge", "acemusic"):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("songforge not found on PATH (and acemusic is not there either)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a JSONL list of songs with songforge.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out-dir", type=Path, default=Path("."))
    parser.add_argument("--results", type=Path, default=None)
    parser.add_argument("--duration", type=float, default=0.0)
    parser.add_argument("--no-share", action="store_true")
    parser.add_argument("--stop-on-error", action="store_true")
    parser.add_argument("--exe", default=None)
    args = parser.parse_args()

    exe = find_exe(args.exe)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    results = args.results or args.out_dir / "results.jsonl"
    results.write_text("", encoding="utf-8")

    items = 0
    ok = 0
    failed = 0
    for raw in args.manifest.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        items += 1
        name = f"track-{items:02d}"
        record = {
            "index": items,
            "name": name,
            "status": "error",
            "id": None,
            "description": None,
            "title": None,
            "seconds": None,
            "file": None,
            "share": None,
            "seed": None,
            "error": None,
        }
        lyrics_file = None
        try:
            item = json.loads(line)
            description = item.get("description") or item.get("caption") or item.get("prompt")
            if not description:
                raise ValueError("missing description / caption / prompt")
            name = str(item.get("name") or name)
            for bad in '\\/:*?"<>|':
                name = name.replace(bad, " ")
            name = name.strip() or f"track-{items:02d}"
            record["name"] = name
            record["description"] = description

            output = args.out_dir / f"{name}.flac"
            command = [exe, "run", description, "--json", "-o", str(output)]
            duration = float(item.get("duration") or args.duration or 0)
            if duration > 0:
                command += ["--duration", str(duration)]
            if item.get("seed") is not None:
                record["seed"] = int(item["seed"])
                command += ["--seed", str(item["seed"])]
            if args.no_share:
                command.append("--no-share")
            if item.get("lyrics"):
                lyrics_file = args.out_dir / f".lyrics-{name}.txt"
                lyrics_file.write_text(str(item["lyrics"]), encoding="utf-8")
                command += ["--lyrics-file", str(lyrics_file)]

            print(f"[{items}] {name} ...", flush=True)
            run = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
            if run.returncode != 0:
                detail = (run.stderr or run.stdout).strip().splitlines()
                raise RuntimeError(detail[-1] if detail else f"exit code {run.returncode}")
            result = json.loads(run.stdout)
            record.update(
                status="complete",
                id=result.get("id"),
                title=result.get("title"),
                seconds=result.get("seconds"),
                file=result.get("file"),
                share=result.get("share"),
                seed=result.get("seed"),
            )
            ok += 1
            print(f"     OK  {result.get('file')}", flush=True)
        except Exception as error:  # noqa: BLE001 - one bad line must not stop the batch
            record["error"] = str(error)
            failed += 1
            print(f"     ERROR  {error}", file=sys.stderr, flush=True)
        finally:
            if lyrics_file and lyrics_file.exists():
                lyrics_file.unlink(missing_ok=True)
        with results.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        if record["status"] == "error" and args.stop_on_error:
            break

    print(f"\n{ok} complete, {failed} failed")
    print(f"results: {results}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
