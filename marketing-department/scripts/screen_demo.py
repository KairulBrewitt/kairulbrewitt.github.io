#!/usr/bin/env python3
"""Build a 9:16 how-to video from REAL app screenshots.

    python3 scripts/screen_demo.py work/demo-<id>.json

The storyboard JSON:
{
  "out": "out/demo-12.mp4",
  "icon": "assets/tabiplanner/icon.png",           # optional, shown on the end card
  "beats": [
    {"screen": "assets/tabiplanner/booking.png", "text": "Paste the booking email", "seconds": 3.5,
     "focus": [0.5, 0.35]},                         # optional: point to drift toward (0-1, 0-1)
    ...
  ],
  "end": {"title": "TabiPlanner", "line": "Free on Google Play", "small": "Android"}
}

Each beat puts the screenshot in a phone frame on the brand background, drifts slowly toward its
focus point, and shows the step text in the top safe area (the bottom of a reel belongs to the
platform's buttons and caption). It never draws, edits or invents app UI: screens go in as they are.
Needs Pillow and ffmpeg. Output is 1080x1920, 30 fps, H.264, with a silent stereo track so platforms
accept it (add music in the app you post from, or with `mkt video assemble`).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:  # pragma: no cover
    sys.exit("screen_demo needs Pillow: pip install pillow")

W, H, FPS = 1080, 1920, 30
WASHI, INK, SOFT, VERM = (246, 241, 231), (20, 31, 53), (85, 96, 120), (226, 74, 43)
FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/inter/Inter-Bold.otf",
    "/usr/share/fonts/truetype/inter/Inter-Bold.ttf",
    "/Library/Fonts/Inter-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
]


def font(size: int):
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def wrap(draw, text, fnt, width):
    words, lines, line = text.split(), [], ""
    for w in words:
        trial = (line + " " + w).strip()
        if draw.textlength(trial, font=fnt) <= width:
            line = trial
        else:
            lines.append(line)
            line = w
    if line:
        lines.append(line)
    return lines


def phone(screen: Image.Image, height: int) -> Image.Image:
    """The real screenshot inside a plain dark bezel with rounded corners and a soft shadow."""
    pad, radius = int(height * 0.018), int(height * 0.06)
    sw = int(screen.width * (height - 2 * pad) / screen.height)
    shot = screen.convert("RGB").resize((sw, height - 2 * pad), Image.LANCZOS)
    body = Image.new("RGBA", (sw + 2 * pad, height), (0, 0, 0, 0))
    ImageDraw.Draw(body).rounded_rectangle((0, 0, body.width - 1, body.height - 1), radius, fill=(14, 22, 38, 255))
    mask = Image.new("L", shot.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, shot.width - 1, shot.height - 1), radius - pad, fill=255)
    body.paste(shot, (pad, pad), mask)
    shadow = Image.new("RGBA", (body.width + 120, body.height + 120), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((60, 80, 60 + body.width, 80 + body.height), radius, fill=(20, 31, 53, 70))
    shadow = shadow.filter(ImageFilter.GaussianBlur(28))
    shadow.alpha_composite(body, (60, 60))
    return shadow


def text_layer(text: str, color=INK, size=78) -> Image.Image:
    layer = Image.new("RGBA", (W, 420), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    fnt = font(size)
    lines = wrap(d, text, fnt, W - 160)[:3]
    y = 150
    for ln in lines:
        d.text(((W - d.textlength(ln, font=fnt)) / 2, y), ln, font=fnt, fill=color)
        y += int(size * 1.18)
    return layer


def beat_frames(beat: dict, base: Path):
    screen = Image.open(base / beat["screen"])
    ph = phone(screen, 1380)
    words = text_layer(beat.get("text", ""))
    n = max(1, int(round(float(beat.get("seconds", 3)) * FPS)))
    fx, fy = beat.get("focus", [0.5, 0.45])
    for i in range(n):
        t = i / max(1, n - 1)
        ease = t * t * (3 - 2 * t)
        scale = 1.0 + 0.06 * ease
        p = ph.resize((int(ph.width * scale), int(ph.height * scale)), Image.BILINEAR)
        x = (W - p.width) / 2 - (fx - 0.5) * p.width * 0.08 * ease
        y = 470 - (fy - 0.5) * p.height * 0.06 * ease
        frame = Image.new("RGBA", (W, H), WASHI + (255,))
        frame.alpha_composite(p, (int(x), int(y)))
        alpha = min(1.0, i / 6)
        if alpha < 1:
            w2 = words.copy()
            w2.putalpha(w2.getchannel("A").point(lambda a: int(a * alpha)))
            frame.alpha_composite(w2, (0, 0))
        else:
            frame.alpha_composite(words, (0, 0))
        yield frame.convert("RGB")


def end_frames(end: dict, base: Path, icon: str | None, seconds: float = 2.5):
    card = Image.new("RGBA", (W, H), INK + (255,))
    d = ImageDraw.Draw(card)
    y = 640
    if icon and (base / icon).exists():
        ic = Image.open(base / icon).convert("RGBA").resize((260, 260), Image.LANCZOS)
        m = Image.new("L", ic.size, 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, 259, 259), 58, fill=255)
        card.paste(ic, ((W - 260) // 2, y - 330), m)
    for txt, size, col in ((end.get("title", ""), 104, WASHI), (end.get("line", ""), 64, VERM), (end.get("small", ""), 46, (169, 176, 192))):
        if not txt:
            continue
        f = font(size)
        d.text(((W - d.textlength(txt, font=f)) / 2, y), txt, font=f, fill=col)
        y += int(size * 1.5)
    frame = card.convert("RGB")
    for _ in range(int(seconds * FPS)):
        yield frame


def main(path: str) -> None:
    spec_path = Path(path)
    spec = json.loads(spec_path.read_text())
    base = Path(spec.get("base", "."))
    out = Path(spec.get("out", "out/screen-demo.mp4"))
    out.parent.mkdir(parents=True, exist_ok=True)
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is not on PATH")
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "20", "-c:a", "aac",
           "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    frames = 0
    for beat in spec["beats"]:
        for fr in beat_frames(beat, base):
            proc.stdin.write(fr.tobytes())
            frames += 1
    if spec.get("end"):
        for fr in end_frames(spec["end"], base, spec.get("icon")):
            proc.stdin.write(fr.tobytes())
            frames += 1
    proc.stdin.close()
    if proc.wait() != 0:
        sys.exit("ffmpeg failed")
    print(json.dumps({"out": str(out), "seconds": round(frames / FPS, 2), "frames": frames}))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
