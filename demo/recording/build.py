"""Join the recorded clips into the next demo video version (see demo/README.md).

    uv run --no-project --with imageio-ffmpeg==0.5.1 python -I demo/recording/build.py [PREFIX NAME]

Reads demo/recording/clips/c1.webm ... c5.webm and writes
demo/videos/<YYYY-MM-DD>_v<N>.mp4 (N = the highest existing version + 1).
With PREFIX and NAME (e.g. `g global-search`), reads <PREFIX>1.webm ... and writes
demo/videos/<YYYY-MM-DD>_<NAME>_v<N>.mp4, versioned apart from the main demo.

What it fixes on the way (learned the hard way):
- Blank frames (a page still loading at a cut) are dropped.
- Each clip is cut by an exact frame count. The bundled ffmpeg (4.2) pads a trimmed or
  sped-up stream with a frozen last frame up to the original length otherwise.
- A clip can be sped up (SPEED) to keep the whole video under TARGET_SECONDS.
"""
# ruff: noqa: S603  (runs the bundled ffmpeg with our own arguments)

import datetime as dt
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg

HERE = Path(__file__).resolve().parent
CLIPS = HERE / "clips"
VIDEOS = HERE.parent / "videos"
FPS = 30
SPEED = {"c1": 1.14}  # playback speed per clip (1.0 = as recorded)
TARGET_SECONDS = 120
MAX_STILL_TAIL = 3 * FPS  # keep at most 3 s of an unchanged picture at a clip's end
FF = imageio_ffmpeg.get_ffmpeg_exe()
W, H = 64, 36  # thumbnail size for frame checks


def run(*args: str) -> bytes:
    return subprocess.run(
        [FF, "-loglevel", "error", "-y", *args], check=True, capture_output=True
    ).stdout


def seconds(path: Path) -> float:
    """Real length, from decoding (container durations of browser recordings are rough)."""
    err = subprocess.run(
        [FF, "-i", str(path), "-f", "null", "-"], capture_output=True, text=True
    ).stderr
    h, m, s = re.findall(r"time=(\d+):(\d+):([\d.]+)", err)[-1]
    return int(h) * 3600 + int(m) * 60 + float(s)


def normalise(src: Path, dst: Path, speed: float) -> None:
    """Constant 30 fps, sped up if asked, as a lossless-enough intermediate. Capped at
    the sped-up frame count, or ffmpeg pads it back to the original length."""
    count = round(seconds(src) / speed * FPS)
    run(
        "-i",
        str(src),
        "-vf",
        f"setpts=PTS/{speed},fps={FPS},format=yuv420p",
        "-frames:v",
        str(count),
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "14",
        str(dst),
    )


def frames(path: Path) -> list[bytes]:
    data = subprocess.run(
        [
            FF,
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-vf",
            f"scale={W}:{H}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ],
        check=True,
        capture_output=True,
    ).stdout
    n = W * H
    return [data[i : i + n] for i in range(0, len(data), n)]


def keep_list(thumbs: list[bytes]) -> list[int]:
    """Frame numbers to keep: not blank, and no long frozen tail."""
    keep = [i for i, f in enumerate(thumbs) if statistics.pstdev(f) >= 3]
    tail = 0
    while tail + 1 < len(keep) and thumbs[keep[-1 - tail]] == thumbs[keep[-2 - tail]]:
        tail += 1
    if tail > MAX_STILL_TAIL:
        keep = keep[: len(keep) - (tail - MAX_STILL_TAIL)]
    return keep


def cut(src: Path, keep: list[int], dst: Path) -> None:
    """Keep only the listed frames (as ranges), renumbered without gaps."""
    ranges, start = [], keep[0]
    for a, b in zip(keep, [*keep[1:], None], strict=True):
        if b != a + 1:
            ranges.append(f"between(n,{start},{a})")
            start = b
    script = Path(dst.with_suffix(".filter"))
    script.write_text(f"select='{'+'.join(ranges)}',setpts=N/{FPS}/TB")
    run(
        "-i",
        str(src),
        "-filter_script:v",
        str(script),
        "-frames:v",
        str(len(keep)),
        "-r",
        str(FPS),
        "-c:v",
        "libx264",
        "-preset",
        "slow",
        "-crf",
        "20",
        str(dst),
    )


def next_path(name: str = "") -> Path:
    """The next version of the main demo (name "") or of a named video."""
    VIDEOS.mkdir(parents=True, exist_ok=True)
    tag = f"_{name}" if name else ""
    pattern = re.compile(rf"^\d{{4}}-\d{{2}}-\d{{2}}{re.escape(tag)}_v(\d+)\.mp4$")
    found = (pattern.match(p.name) for p in VIDEOS.glob("*.mp4"))
    versions = [int(m.group(1)) for m in found if m]
    return VIDEOS / f"{dt.date.today().isoformat()}{tag}_v{max(versions, default=0) + 1}.mp4"


def main() -> None:
    prefix, name = (sys.argv[1], sys.argv[2]) if len(sys.argv) == 3 else ("c", "")
    clips = sorted(CLIPS.glob(f"{prefix}[0-9].webm"))
    if not clips:
        sys.exit(f"No {prefix}*.webm clips in {CLIPS}: record them first")
    out = next_path(name)
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for clip in clips:
            norm = Path(tmp) / f"{clip.stem}.norm.mp4"
            normalise(clip, norm, SPEED.get(clip.stem, 1.0))
            thumbs = frames(norm)
            keep = keep_list(thumbs)
            part = Path(tmp) / f"{clip.stem}.mp4"
            cut(norm, keep, part)
            print(
                f"{clip.name}: {len(thumbs) / FPS:5.1f}s -> {len(keep) / FPS:5.1f}s "
                f"({len(thumbs) - len(keep)} frames dropped)"
            )
            parts.append(part)
        inputs = [a for p in parts for a in ("-i", str(p))]
        joined = "".join(f"[{i}:v]" for i in range(len(parts)))
        run(
            *inputs,
            "-filter_complex",
            f"{joined}concat=n={len(parts)}:v=1:a=0[out]",
            "-map",
            "[out]",
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-crf",
            "20",
            "-movflags",
            "+faststart",
            str(out),
        )
    total = len(frames(out)) / FPS
    print(f"\n{out.relative_to(HERE.parents[1])}: {total:.1f}s")
    if total > TARGET_SECONDS:
        print(f"Longer than {TARGET_SECONDS}s: raise SPEED for a clip or shorten its pauses.")


if __name__ == "__main__":
    main()
