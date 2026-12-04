#!/usr/bin/env python3
"""Put the REAL app screen onto the phone in a generated video, add on-screen text, add the end card.

    python3 scripts/screen_composite.py work/composite-<id>.json

Generated lifestyle clips are made with the phone screen as a flat bright green plate (see the
lifestyle-video-director). This finds that green quad in every frame, warps the real screenshot onto
it (so fingers over the screen stay in front), then lays text and an end card over the result.

{
  "in": "work/clips/planner-v2.mp4",
  "out": "out/lifestyle-12.mp4",
  "screens": [{"from": 6.0, "to": 11.0, "image": "assets/tabiplanner/month.png"}],
  "texts": [{"from": 0.0, "to": 3.0, "text": "Mountain station. Zero bars."}],
  "app_name": "TabiPlanner",                      # shown small at the top of every frame
  "end": {"title": "TabiPlanner", "line": "Free on Google Play", "small": "Android. No account.",
          "icon": "assets/tabiplanner/icon.png", "seconds": 2.5},
  "label": "Scenes generated, app screens real"   # small, bottom-left, whole video
}

Every generated video must show or mention the app: the build fails if `screens` finds no green plate
AND there is no `app_name`. Needs opencv-python-headless, numpy, Pillow and ffmpeg.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

try:
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover
    sys.exit("screen_composite needs: pip install opencv-python-headless numpy pillow")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from screen_demo import FPS, H, INK, VERM, W, WASHI, end_frames, font, wrap  # noqa: E402

GREEN_LO, GREEN_HI = (40, 90, 90), (85, 255, 255)


def probe(path: str) -> tuple[int, int, float]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    s = json.loads(out)["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return int(s["width"]), int(s["height"]), float(num) / float(den)


def order(pts: np.ndarray) -> np.ndarray:
    """Corners as top-left, top-right, bottom-right, bottom-left."""
    s, d = pts.sum(1), np.diff(pts, axis=1).ravel()
    return np.array([pts[s.argmin()], pts[d.argmin()], pts[s.argmax()], pts[d.argmax()]], dtype=np.float32)


def find_plate(frame: np.ndarray, min_area: float):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, GREEN_LO, GREEN_HI)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, mask
    c = max(contours, key=cv2.contourArea)
    if cv2.contourArea(c) < min_area:
        return None, mask
    # the plate faces the camera, so the smallest rotated rectangle round the green is the screen
    quad = order(cv2.boxPoints(cv2.minAreaRect(c)).astype(np.float32))
    centre = quad.mean(0)
    return (centre + (quad - centre) * 1.03).astype(np.float32), mask


def paste_screen(frame: np.ndarray, screen: np.ndarray, quad: np.ndarray, mask: np.ndarray) -> np.ndarray:
    # a margin in the screen's own background colour, so the plate's rounded corners never clip the UI
    pad = int(screen.shape[1] * 0.04)
    screen = cv2.copyMakeBorder(screen, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=screen[2, 2].tolist())
    h, w = screen.shape[:2]
    # fit the screenshot to the plate's aspect by cropping from the top (status bar end), never stretching
    qw = (np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])) / 2
    qh = (np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1])) / 2
    want_h = int(w * qh / qw)
    if want_h < h:
        screen = screen[:want_h]
    else:
        want_w = int(h * qw / qh)
        x0 = (w - want_w) // 2
        screen = screen[:, max(0, x0):x0 + want_w]
    h, w = screen.shape[:2]
    src = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
    M = cv2.getPerspectiveTransform(src, quad)
    warped = cv2.warpPerspective(screen, M, (frame.shape[1], frame.shape[0]), flags=cv2.INTER_AREA)
    quad_mask = np.zeros(mask.shape, np.uint8)
    cv2.fillConvexPoly(quad_mask, quad.astype(np.int32), 255)
    # green pixels inside the screen quad get the app; anything not green (a thumb) stays in front
    keep = cv2.bitwise_and(cv2.dilate(mask, np.ones((5, 5), np.uint8)), quad_mask)
    alpha = cv2.GaussianBlur(keep, (5, 5), 0).astype(np.float32)[..., None] / 255.0
    out = (warped * alpha + frame * (1 - alpha)).astype(np.uint8)
    return out


def overlay_layer(texts_now: list[str], app_name: str | None, label: str | None) -> Image.Image:
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if app_name:
        f = font(40)
        tw = d.textlength(app_name, font=f)
        d.rounded_rectangle((W / 2 - tw / 2 - 26, 70, W / 2 + tw / 2 + 26, 136), 33, fill=WASHI + (235,))
        d.text((W / 2 - tw / 2, 80), app_name, font=f, fill=INK)
    y = 200
    for text in texts_now:
        f = font(76)
        for ln in wrap(d, text, f, W - 160)[:3]:
            tw = d.textlength(ln, font=f)
            d.rounded_rectangle((W / 2 - tw / 2 - 24, y - 10, W / 2 + tw / 2 + 24, y + 92), 18, fill=INK + (215,))
            d.text((W / 2 - tw / 2, y), ln, font=f, fill=WASHI)
            y += 112
    if label:
        f = font(30)
        d.text((40, H - 300), label, font=f, fill=(255, 255, 255, 200), stroke_width=2, stroke_fill=(0, 0, 0, 160))
    return layer


def main(spec_path: str) -> None:
    spec = json.loads(Path(spec_path).read_text())
    base = Path(spec.get("base", "."))
    src = str(base / spec["in"])
    out = Path(spec["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    sw, sh, fps = probe(src)
    screens = [(s["from"], s["to"], cv2.imread(str(base / s["image"]))) for s in spec.get("screens", [])]
    for _, _, img in screens:
        if img is None:
            sys.exit("a screen image could not be read")
    texts = spec.get("texts", [])
    app_name, label = spec.get("app_name"), spec.get("label")

    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                           stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-i", src, "-map", "0:v", "-map", "1:a?",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium",
                            "-c:a", "aac", "-af", "apad", "-shortest", "-movflags", "+faststart", str(out)],
                           stdin=subprocess.PIPE)
    frame_bytes = sw * sh * 3
    n_in, n_out, plates = 0, 0, 0
    min_area = sw * sh * 0.01
    cache = {}
    while True:
        raw = dec.stdout.read(frame_bytes)
        if len(raw) < frame_bytes:
            break
        t = n_in / fps
        n_in += 1
        frame = np.frombuffer(raw, np.uint8).reshape(sh, sw, 3).copy()
        for start, end, img in screens:
            if start <= t < end:
                quad, mask = find_plate(frame, min_area)
                if quad is not None:
                    frame = paste_screen(frame, img, quad, mask)
                    plates += 1
                break
        # cover-fit to 1080x1920
        scale = max(W / sw, H / sh)
        rs = cv2.resize(frame, (int(sw * scale + 0.5), int(sh * scale + 0.5)), interpolation=cv2.INTER_CUBIC)
        y0, x0 = (rs.shape[0] - H) // 2, (rs.shape[1] - W) // 2
        rs = rs[y0:y0 + H, x0:x0 + W]
        img = Image.fromarray(cv2.cvtColor(rs, cv2.COLOR_BGR2RGB)).convert("RGBA")
        now = tuple(x["text"] for x in texts if x["from"] <= t < x["to"])
        if now not in cache:
            cache[now] = overlay_layer(list(now), app_name, label)
        img.alpha_composite(cache[now])
        rgb = img.convert("RGB")
        # resample 24 -> 30 fps by repeating frames on schedule
        target = int(round((t + 1 / fps) * FPS))
        while n_out < target:
            enc.stdin.write(rgb.tobytes())
            n_out += 1
    dec.wait()
    end = spec.get("end")
    if end:
        for fr in end_frames(end, base, end.get("icon"), end.get("seconds", 2.5)):
            enc.stdin.write(fr.tobytes())
            n_out += 1
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("ffmpeg failed")
    if screens and plates == 0 and not app_name:
        sys.exit("no green plate found and no app name: this video would not show or mention the app")
    print(json.dumps({"out": str(out), "seconds": round(n_out / FPS, 2), "frames_with_app_screen": plates}))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
