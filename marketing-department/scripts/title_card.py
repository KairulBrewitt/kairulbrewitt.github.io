#!/usr/bin/env python3
"""A plain title card to show on the phone when an app has no real screenshots yet.

    python3 scripts/title_card.py tabilog [out.png]

It is a card with the app name and its one-line promise, not a mock of the app's UI."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from screen_demo import INK, VERM, WASHI, font, wrap  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def main(app_id: str, out: str | None = None) -> None:
    app = json.loads((ROOT / "config" / "apps" / f"{app_id}.json").read_text())
    im = Image.new("RGB", (1080, 2400), WASHI)
    d = ImageDraw.Draw(im)
    f = font(170)
    d.text(((1080 - d.textlength(app["name"], font=f)) / 2, 880), app["name"], font=f, fill=INK)
    f2 = font(80)
    y = 1120
    for ln in wrap(d, app["oneLiner"], f2, 900):
        d.text(((1080 - d.textlength(ln, font=f2)) / 2, y), ln, font=f2, fill=VERM)
        y += 100
    path = Path(out or f"work/title-{app_id}.png")
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    print(path)


if __name__ == "__main__":
    main(*sys.argv[1:3])
