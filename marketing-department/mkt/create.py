"""Phase 02a, Create: assets, ElevenLabs narration, captions, ffmpeg assembly, QA.

Video clips and motion graphics come from the Higgsfield MCP (driven by the
video-generator / motion-graphics agents) and are registered here as assets.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from . import http, store
from .config import ROOT, env
from .connectors import elevenlabs
from .util import out_dir

CLIP_KINDS = ("video_clip", "motion_graphic", "broll")
ASSET_KINDS = CLIP_KINDS + ("voiceover", "captions", "final_video", "thumbnail", "image", "music")


def rel(path) -> str:
    p = Path(path).resolve()
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


def resolve(path: str | None) -> Path | None:
    if not path:
        return None
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def asset_add(draft_id: int | None, kind: str, path: str | None = None, url: str | None = None,
              provider: str | None = None, meta=None) -> dict:
    if kind not in ASSET_KINDS:
        raise ValueError(f"kind must be one of {', '.join(ASSET_KINDS)}")
    if not (path or url):
        raise ValueError("an asset needs a path or a url")
    if path and not resolve(path).exists():
        raise FileNotFoundError(path)
    aid = store.insert("assets", draft_id=draft_id, kind=kind, path=rel(path) if path else None, url=url,
                       provider=provider, meta=meta or {})
    store.log("agent", "asset.add", f"asset:{aid}", kind=kind, draft=draft_id, provider=provider)
    return store.get("assets", aid)


def assets(draft_id: int | None = None, kind: str | None = None) -> list[dict]:
    sql, args = "SELECT * FROM assets WHERE 1=1", []
    if draft_id is not None:
        sql += " AND draft_id=?"
        args.append(draft_id)
    if kind:
        sql += " AND kind=?"
        args.append(kind)
    return store.rows(sql + " ORDER BY id", *args)


def latest_asset(draft_id: int, kind: str) -> dict | None:
    return store.one("SELECT * FROM assets WHERE draft_id=? AND kind=? ORDER BY id DESC LIMIT 1", draft_id, kind)


def local_file(asset: dict) -> Path:
    """The asset on disk, downloading it first if it only has a URL."""
    p = resolve(asset.get("path"))
    if p and p.exists():
        return p
    if not asset.get("url"):
        raise FileNotFoundError(f"asset {asset['id']} has no file and no url")
    ext = Path(asset["url"].split("?")[0]).suffix or ".mp4"
    dest = out_dir("downloads") / f"a{asset['id']}{ext}"
    if not dest.exists():
        http.download(asset["url"], dest)
    store.update("assets", asset["id"], path=rel(dest))
    return dest


# --- narration ---------------------------------------------------------------

def narration_parts(draft: dict, text: str | None = None) -> tuple[str, list[str]]:
    """Text to speak plus emphasis words. *word* marks a word to highlight in captions."""
    raw = text or (draft.get("meta") or {}).get("narration") or _strip_script(draft.get("body") or "")
    emphasis = [w.strip(".,!?;:").lower() for chunk in re.findall(r"\*([^*]+)\*", raw) for w in chunk.split()]
    return re.sub(r"\*([^*]+)\*", r"\1", raw).strip(), emphasis


def _strip_script(body: str) -> str:
    lines = []
    for line in body.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or re.match(r"^\[.*\]$", line):
            continue
        line = re.sub(r"^(VO|NARRATION|HOOK|CTA|BODY)\s*:\s*", "", line, flags=re.I)
        line = re.sub(r"\[[^\]]*\]", "", line).strip()
        if line:
            lines.append(line)
    return " ".join(lines)


def voiceover(draft_id: int, voice_id: str | None = None, text: str | None = None) -> dict:
    draft = store.get("drafts", draft_id)
    if not draft:
        raise KeyError(f"no draft {draft_id}")
    spoken, emphasis = narration_parts(draft, text)
    if not spoken:
        raise ValueError("nothing to narrate: set meta.narration on the draft or pass --text")
    audio, words = elevenlabs.tts(spoken, voice_id=voice_id)
    folder = out_dir("audio")
    mp3 = folder / f"d{draft_id}.mp3"
    mp3.write_bytes(audio)
    words_path = folder / f"d{draft_id}.words.json"
    words_path.write_text(json.dumps({"words": words, "emphasis": emphasis}))
    ass = folder / f"d{draft_id}.ass"
    captions_ass(words, ass, emphasis)
    duration = probe(mp3).get("duration")
    vo = asset_add(draft_id, "voiceover", path=str(mp3), provider="elevenlabs",
                   meta={"duration": duration, "words": rel(words_path), "voice_id": voice_id or env("ELEVENLABS_VOICE_ID")})
    cap = asset_add(draft_id, "captions", path=str(ass), provider="mkt", meta={"words": len(words)})
    return {"voiceover": vo, "captions": cap, "duration": duration}


# --- captions ------------------------------------------------------------------

YELLOW, WHITE = "&H0000B4F5&", "&H00FFFFFF&"


def _ts(seconds: float) -> str:
    cs = int(round(max(seconds, 0) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def caption_chunks(words: list, max_words: int = 3, max_seconds: float = 1.6) -> list[tuple[float, float, list[str]]]:
    chunks, cur, start = [], [], None
    for word, ws, we in words:
        if start is None:
            start = ws
        cur.append(word)
        ends_sentence = word[-1:] in ".!?,;:"
        if len(cur) >= max_words or ends_sentence or (we - start) >= max_seconds:
            chunks.append((start, we, cur))
            cur, start = [], None
    if cur:
        chunks.append((start, words[-1][2], cur))
    # hold each chunk until the next one starts so captions never flicker off mid-sentence
    return [(s, chunks[i + 1][0] if i + 1 < len(chunks) and chunks[i + 1][0] - e < 0.4 else e, ws)
            for i, (s, e, ws) in enumerate(chunks)]


def captions_ass(words: list, dest, emphasis: list[str] | None = None) -> Path:
    """Bold, centred, word-chunked captions with emphasis words in the brand yellow."""
    emphasis = set(emphasis or [])
    font = env("CAPTION_FONT", "Arial")
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{font},84,&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,-1,0,0,0,100,100,0,0,1,6,2,2,90,90,560,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for start, end, chunk in caption_chunks(words):
        styled = []
        for w in chunk:
            clean = w.replace("{", "(").replace("}", ")")
            if w.strip(".,!?;:").lower() in emphasis:
                styled.append(f"{{\\c{YELLOW}}}{clean}{{\\c{WHITE}}}")
            else:
                styled.append(clean)
        lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Caption,,0,0,0,,{{\\fad(40,0)}}{' '.join(styled)}")
    path = Path(dest)
    path.write_text(head + "\n".join(lines) + "\n")
    return path


# --- ffmpeg ----------------------------------------------------------------------

def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg is not installed (brew install ffmpeg / apt install ffmpeg)")
    return exe


def _run(args: list[str]) -> str:
    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{Path(args[0]).name} failed: {proc.stderr[-1500:]}")
    return proc.stdout + proc.stderr


def probe(path) -> dict:
    exe = shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("ffprobe is not installed")
    data = json.loads(_run([exe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)]))
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    return {"duration": round(float(data.get("format", {}).get("duration") or 0), 2),
            "width": video and video.get("width"), "height": video and video.get("height"),
            "has_audio": audio is not None, "size_bytes": int(data.get("format", {}).get("size") or 0)}


def _filter_path(path: Path) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def assemble(draft_id: int, music_asset_id: int | None = None, max_seconds: float | None = None) -> dict:
    """Clips (in meta.order) -> 1080x1920 30fps -> concat -> narration (+music) -> burned captions."""
    ff = _ffmpeg()
    clips = sorted((a for a in assets(draft_id) if a["kind"] in CLIP_KINDS),
                   key=lambda a: ((a.get("meta") or {}).get("order", 999), a["id"]))
    if not clips:
        raise ValueError(f"draft {draft_id} has no clips: generate them with Higgsfield and register with `mkt assets add`")
    work = out_dir("work", f"d{draft_id}")
    normalized = []
    for i, clip in enumerate(clips):
        src = local_file(clip)
        dst = work / f"c{i:02d}.mp4"
        trim = (clip.get("meta") or {}).get("seconds")
        _run([ff, "-y", "-v", "error", "-i", str(src), *(["-t", str(trim)] if trim else []),
              "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1",
              "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", str(dst)])
        normalized.append(dst)
    listing = work / "concat.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in normalized))
    joined = work / "joined.mp4"
    _run([ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(joined)])

    vo = latest_asset(draft_id, "voiceover")
    cap = latest_asset(draft_id, "captions")
    music = store.get("assets", music_asset_id) if music_asset_id else None
    if vo:
        duration = (vo.get("meta") or {}).get("duration") or probe(local_file(vo))["duration"]
    else:
        duration = probe(joined)["duration"]
    if max_seconds:
        duration = min(duration, max_seconds)

    final = out_dir("video") / f"d{draft_id}_final.mp4"
    args = [ff, "-y", "-v", "error", "-stream_loop", "-1", "-i", str(joined)]
    vf = f"subtitles='{_filter_path(local_file(cap))}'" if cap else "null"
    graph = f"[0:v]{vf}[v]"
    maps = ["-map", "[v]"]
    if vo:
        args += ["-i", str(local_file(vo))]
        loud = "loudnorm=I=-14:TP=-1.5:LRA=11"  # the level Reels/TikTok/Shorts normalise to
        if music:
            args += ["-stream_loop", "-1", "-i", str(local_file(music))]
            graph += f";[2:a]volume=0.15[m];[1:a][m]amix=inputs=2:duration=first:dropout_transition=0,volume=2,{loud}[a]"
        else:
            graph += f";[1:a]{loud}[a]"
        maps += ["-map", "[a]"]
    args += ["-filter_complex", graph, *maps, "-t", f"{duration:.2f}", "-c:v", "libx264", "-preset", "medium",
             "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30"]
    if vo:
        args += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    args += ["-movflags", "+faststart", str(final)]
    _run(args)
    info = probe(final)
    asset = asset_add(draft_id, "final_video", path=str(final), provider="ffmpeg",
                      meta={**info, "clips": [c["id"] for c in clips], "voiceover": vo and vo["id"],
                            "captions": cap and cap["id"], "music": music_asset_id})
    return {"asset": asset, "probe": info}


def loudness(path) -> float | None:
    out = _run([_ffmpeg(), "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"])
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", out)
    return float(found[-1]) if found else None


def qa(draft_id: int) -> dict:
    """Mechanical checks before a video can go to the approval desk."""
    issues, checks = [], {}
    final = latest_asset(draft_id, "final_video")
    if not final:
        return {"ok": False, "issues": ["no final video: run `mkt video assemble`"], "checks": {}}
    path = local_file(final)
    info = probe(path)
    checks.update(info)
    if not info["width"] or abs(info["width"] / info["height"] - 9 / 16) > 0.01:
        issues.append(f"aspect is {info['width']}x{info['height']}, needs 9:16")
    if info["height"] and info["height"] < 1280:
        issues.append(f"resolution {info['height']}p is low; aim for 1920")
    if not 3 <= info["duration"] <= 180:
        issues.append(f"duration {info['duration']}s is outside 3-180s")
    if info["duration"] > 90:
        issues.append(f"{info['duration']}s is long for short-form; under 60s performs best")
    if not info["has_audio"]:
        issues.append("no audio track")
    else:
        lufs = loudness(path)
        checks["lufs"] = lufs
        if lufs is not None and not -18 <= lufs <= -9:
            issues.append(f"loudness {lufs} LUFS; target about -14")
    if info["size_bytes"] > 250 * 1024 * 1024:
        issues.append("file is over 250 MB; Instagram may reject it")
    if not latest_asset(draft_id, "captions"):
        issues.append("no burned-in captions")
    return {"ok": not issues, "issues": issues, "checks": checks, "asset_id": final["id"]}
