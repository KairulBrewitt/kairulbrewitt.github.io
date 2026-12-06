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


def green_key(frame: np.ndarray) -> np.ndarray:
    """0..1 'how green-screen is this pixel', soft at the edges so fingers and bezels blend."""
    f = frame.astype(np.int16)
    g_excess = f[..., 1] - np.maximum(f[..., 0], f[..., 2])
    return np.clip((g_excess - 40) / 50.0, 0, 1).astype(np.float32)


def _fit(ts: np.ndarray, vs: np.ndarray):
    """Robust line v = m*t + c (drop the worst third, then least squares)."""
    m, c = np.polyfit(ts, vs, 1)
    err = np.abs(vs - (m * ts + c))
    keep = err <= np.percentile(err, 66)
    if keep.sum() >= 4:
        m, c = np.polyfit(ts[keep], vs[keep], 1)
    return m, c


def measure_plate(frame: np.ndarray, min_area: float):
    """The plate's four corners (tl, tr, br, bl) as a flat array of 8, or None.

    Hands hold a phone by its lower half and its sides, so the side edges are fitted on the upper
    rows of the green and the top and bottom edges on its middle columns, away from the rounded
    corners; the four lines are intersected. A thumb over the screen does not move the quad."""
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, GREEN_LO, GREEN_HI)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask)
    if n < 2:
        return None
    k = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if stats[k, cv2.CC_STAT_AREA] < min_area:
        return None
    m = lab == k
    x, y, w, h = stats[k, :4]
    rows = np.arange(y + int(h * 0.12), y + int(h * 0.45))
    lx, rx, ry = [], [], []
    for r in rows:
        xs = np.flatnonzero(m[r])
        if xs.size:
            lx.append(xs[0]); rx.append(xs[-1]); ry.append(r)
    cols = np.arange(x + int(w * 0.25), x + int(w * 0.75))
    ty, by, cx = [], [], []
    for c in cols:
        ys = np.flatnonzero(m[:, c])
        if ys.size:
            ty.append(ys[0]); by.append(ys[-1]); cx.append(c)
    if len(ry) < 6 or len(cx) < 6:
        return None
    ry, cx = np.array(ry, float), np.array(cx, float)
    L, R = _fit(ry, np.array(lx, float)), _fit(ry, np.array(rx, float) + 1)
    T, B = _fit(cx, np.array(ty, float)), _fit(cx, np.array(by, float) + 1)

    def meet(v, hz):  # x = v.m*y + v.c ; y = hz.m*x + hz.c
        yy = (hz[0] * v[1] + hz[1]) / (1 - hz[0] * v[0])
        return [v[0] * yy + v[1], yy]
    q = np.array([meet(L, T), meet(R, T), meet(R, B), meet(L, B)], np.float64)
    return list(q.ravel())


def smooth_track(rows: list, sigma: float = 2.5) -> list:
    """Steady the corners: drop frames whose plate size jumps, fill gaps, Gaussian-smooth in time."""
    idx = [i for i, r in enumerate(rows) if r is not None]
    if not idx:
        return rows
    arr = np.array([rows[i] for i in idx], dtype=np.float64)
    areas = np.array([cv2.contourArea(a.reshape(4, 2).astype(np.float32)) for a in arr])
    ok = np.abs(areas / np.median(areas) - 1) < 0.08
    idx, arr = [i for i, o in zip(idx, ok) if o], arr[ok]
    full = np.zeros((len(rows), 8))
    for k in range(8):
        full[:, k] = np.interp(np.arange(len(rows)), idx, arr[:, k])
    xs = np.arange(-int(3 * sigma), int(3 * sigma) + 1)
    kern = np.exp(-xs ** 2 / (2 * sigma ** 2))
    kern /= kern.sum()
    pad = len(xs) // 2
    for k in range(8):
        full[:, k] = np.convolve(np.pad(full[:, k], pad, mode="edge"), kern, mode="valid")
    return [list(r) for r in full]


def rect_quad(r: list) -> np.ndarray:
    return np.array(r, np.float32).reshape(4, 2)


def prepare_screen(screen: np.ndarray, aspect: float, out_h: int) -> tuple[np.ndarray, np.ndarray]:
    """Fit the screenshot to the plate's aspect (w/h) by keeping the top and cropping the bottom,
    never stretching; resize near the size it will show at; give it rounded corners."""
    h, w = screen.shape[:2]
    want_h = int(round(w / aspect))
    if want_h <= h:
        screen = screen[:want_h]
    else:
        want_w = int(round(h * aspect))
        x0 = (w - want_w) // 2
        screen = screen[:, x0:x0 + want_w]
    th = max(64, int(out_h * 1.5))
    tw = int(round(th * aspect))
    screen = cv2.resize(screen, (tw, th), interpolation=cv2.INTER_AREA)
    alpha = np.zeros((th, tw), np.uint8)
    r = int(tw * 0.11)
    cv2.rectangle(alpha, (r, 0), (tw - 1 - r, th - 1), 255, -1)
    cv2.rectangle(alpha, (0, r), (tw - 1, th - 1 - r), 255, -1)
    for x, y in ((r, r), (tw - 1 - r, r), (r, th - 1 - r), (tw - 1 - r, th - 1 - r)):
        cv2.circle(alpha, (x, y), r, 255, -1, lineType=cv2.LINE_AA)
    return screen, alpha


def paste_screen(frame: np.ndarray, screen: np.ndarray, salpha: np.ndarray, quad: np.ndarray,
                 rng: np.random.Generator) -> np.ndarray:
    h, w = screen.shape[:2]
    src = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
    M = cv2.getPerspectiveTransform(src, quad)
    size = (frame.shape[1], frame.shape[0])
    warped = cv2.warpPerspective(screen, M, size, flags=cv2.INTER_LINEAR).astype(np.float32)
    shape_a = cv2.warpPerspective(salpha, M, size, flags=cv2.INTER_LINEAR).astype(np.float32) / 255.0
    # match the footage: a touch soft, a little dimmer than paper-white, glass lifts the blacks,
    # a faint diagonal reflection and the clip's own grain
    warped = cv2.GaussianBlur(warped, (0, 0), 0.8)
    x0, y0 = quad[:, 0].min(), quad[:, 1].min()
    x1, y1 = quad[:, 0].max(), quad[:, 1].max()
    ring = frame[int(max(0, y0 - 40)):int(min(size[1], y1 + 40)), int(max(0, x0 - 40)):int(min(size[0], x1 + 40))]
    tint = ring.reshape(-1, 3).mean(0) if ring.size else np.array([128, 128, 128])
    warped = warped * 0.86 + 10 + (tint - tint.mean()) * 0.10
    yy, xx = np.mgrid[0:size[1], 0:size[0]].astype(np.float32)
    diag = ((xx - x0) / max(1, x1 - x0) + (yy - y0) / max(1, y1 - y0)) / 2
    warped += (np.clip(1 - np.abs(diag - 0.3) / 0.18, 0, 1) * 10)[..., None]
    warped += rng.normal(0, 2.5, warped.shape).astype(np.float32)
    # where the plate is green the app shows; fingers over it (not green) stay in front, softly
    key = green_key(frame)
    key = cv2.GaussianBlur(cv2.morphologyEx(key, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)), (0, 0), 1.0)
    alpha = (np.minimum(key, 1.0) * shape_a)[..., None]
    out = warped * alpha + frame.astype(np.float32) * (1 - alpha)
    return np.clip(out, 0, 255).astype(np.uint8)


def despill(frame: np.ndarray) -> np.ndarray:
    """Take the green glow of the plate off hands and edges."""
    f = frame.astype(np.int16)
    m = np.maximum(f[..., 0], f[..., 2])
    f[..., 1] = np.minimum(f[..., 1], m + 6)
    return f.astype(np.uint8)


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

    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(fps), "-i", "-", "-i", src, "-map", "0:v", "-map", "1:a?",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium",
                            "-c:a", "aac", "-af", "apad", "-shortest", "-movflags", "+faststart", str(out)],
                           stdin=subprocess.PIPE)
    frame_bytes = sw * sh * 3
    min_area = sw * sh * 0.01

    def frames():
        d = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                             stdout=subprocess.PIPE)
        i = 0
        while True:
            raw = d.stdout.read(frame_bytes)
            if len(raw) < frame_bytes:
                break
            yield i, np.frombuffer(raw, np.uint8).reshape(sh, sw, 3).copy()
            i += 1
        d.wait()

    def window_of(t: float):
        for k, (start, end, _) in enumerate(screens):
            if start <= t < end:
                return k
        return None

    # pass 1: measure the plate in every frame of each screen window, then steady the track
    raw_rows: dict[int, list] = {}
    for i, frame in frames():
        k = window_of(i / fps)
        if k is not None:
            raw_rows.setdefault(k, []).append((i, measure_plate(frame, min_area)))
    track: dict[int, np.ndarray] = {}
    prepared: dict[int, tuple] = {}
    for k, rows in raw_rows.items():
        sm = smooth_track([r for _, r in rows])
        good = [r for _, r in rows if r is not None]
        if not good:
            continue
        qs = [rect_quad(r) for r in good]
        aspect = float(np.median([np.linalg.norm(q[1] - q[0]) / np.linalg.norm(q[3] - q[0]) for q in qs]))
        prepared[k] = prepare_screen(screens[k][2], aspect, int(np.median([np.linalg.norm(q[3] - q[0]) for q in qs])))
        for (i, r), s_ in zip(rows, sm):
            # keep frames where the plate really is on screen (the track only fills short gaps)
            track[i] = rect_quad(s_)

    rng = np.random.default_rng(7)
    n_out, plates = 0, 0
    cache = {}
    for n_in, frame in frames():
        t = n_in / fps
        k = window_of(t)
        if k is not None and k in prepared and n_in in track:
            scr, sa = prepared[k]
            frame = paste_screen(frame, scr, sa, track[n_in], rng)
            frame = despill(frame)
            plates += 1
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
        enc.stdin.write(img.convert("RGB").tobytes())
        n_out += 1
    end = spec.get("end")
    if end:
        for fr in end_frames(end, base, end.get("icon"), end.get("seconds", 2.5) * fps / FPS):
            enc.stdin.write(fr.tobytes())
            n_out += 1
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("ffmpeg failed")
    if screens and plates == 0 and not app_name:
        sys.exit("no green plate found and no app name: this video would not show or mention the app")
    print(json.dumps({"out": str(out), "seconds": round(n_out / fps, 2), "frames_with_app_screen": plates}))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
