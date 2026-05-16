#!/usr/bin/env python3
"""YouTube → transcript. Tier 1: captions. Tier 2: Whisper fallback."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

OUT_ROOT = Path.home() / ".claude" / "downloads" / "transcripts"
PREVIEW_BYTES = 2048
LARGE_THRESHOLD = 100 * 1024

SPONSOR_PATTERNS = [
    r"(?i)this video is sponsored by[^.]*\.",
    r"(?i)today'?s video is brought to you by[^.]*\.",
    r"(?i)use code [A-Z0-9]+ for \d+% off[^.]*\.",
    r"(?i)check out the link in the description[^.]*\.",
    r"(?i)smash that like button[^.]*\.",
    r"(?i)don'?t forget to subscribe[^.]*\.",
]


def extract_video_id(url: str) -> str:
    u = urlparse(url)
    if u.hostname in ("youtu.be",):
        return u.path.lstrip("/").split("/")[0]
    if u.hostname and "youtube.com" in u.hostname:
        if u.path == "/watch":
            return parse_qs(u.query).get("v", [""])[0]
        if u.path.startswith("/shorts/") or u.path.startswith("/embed/"):
            return u.path.split("/")[2]
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url):
        return url
    raise ValueError(f"Could not extract video ID from: {url}")


def strip_sponsors(text: str) -> str:
    for p in SPONSOR_PATTERNS:
        text = re.sub(p, "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


YTDLP_CMD = [sys.executable, "-m", "yt_dlp"]


def fetch_metadata(url: str) -> dict:
    try:
        out = subprocess.run(
            YTDLP_CMD + ["--dump-single-json", "--skip-download", "--no-warnings", url],
            check=True, capture_output=True, text=True, encoding="utf-8",
        )
        info = json.loads(out.stdout)
        return {
            "title": info.get("title", ""),
            "channel": info.get("channel") or info.get("uploader", ""),
            "duration_sec": info.get("duration", 0),
            "url": url,
            "video_id": info.get("id", ""),
        }
    except subprocess.CalledProcessError as e:
        sys.stderr.write(f"yt-dlp metadata error: {e.stderr}\n")
        return {"title": "", "channel": "", "duration_sec": 0, "url": url, "video_id": ""}


def fmt_duration(sec: int) -> str:
    if not sec:
        return "?"
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_vtt_time(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ".")


def try_captions(video_id: str, lang_pref: list[str]) -> tuple[str, str, str] | None:
    """Returns (plain_text, vtt_text, language) or None."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        sys.stderr.write("youtube-transcript-api not installed. Run: pip install youtube-transcript-api\n")
        return None

    snippets = None
    used_lang = ""

    try:
        api = YouTubeTranscriptApi()
        fetched = api.fetch(video_id, languages=lang_pref)
        snippets = [(s.start, s.duration, s.text) for s in fetched]
        used_lang = getattr(fetched, "language_code", lang_pref[0])
    except Exception:
        try:
            data = YouTubeTranscriptApi.get_transcript(video_id, languages=lang_pref)
            snippets = [(d["start"], d["duration"], d["text"]) for d in data]
            used_lang = lang_pref[0]
        except Exception as e:
            sys.stderr.write(f"captions tier failed: {type(e).__name__}: {e}\n")
            return None

    if not snippets:
        return None

    plain = "\n".join(t for _, _, t in snippets if t.strip())
    vtt_lines = ["WEBVTT", ""]
    for start, dur, text in snippets:
        vtt_lines.append(f"{fmt_vtt_time(start)} --> {fmt_vtt_time(start + dur)}")
        vtt_lines.append(text)
        vtt_lines.append("")
    return strip_sponsors(plain), "\n".join(vtt_lines), used_lang


def try_whisper(url: str, video_id: str, out_dir: Path, model: str) -> tuple[str, str, str] | None:
    """Returns (plain_text, vtt_text, language) or None."""
    audio_path = out_dir / f"{video_id}.mp3"
    try:
        subprocess.run(
            YTDLP_CMD + ["-x", "--audio-format", "mp3", "--no-warnings",
             "-o", str(out_dir / f"{video_id}.%(ext)s"), url],
            check=True, capture_output=True, text=True, encoding="utf-8",
        )
    except subprocess.CalledProcessError as e:
        sys.stderr.write(f"yt-dlp audio download failed:\n{e.stderr}\n")
        return None

    if not audio_path.exists():
        sys.stderr.write(f"audio file missing: {audio_path}\n")
        return None

    try:
        import whisper
    except ImportError:
        sys.stderr.write("openai-whisper not installed. Run: pip install openai-whisper\n")
        return None

    sys.stderr.write(f"transcribing with whisper ({model}) — this can take a while...\n")
    w_model = whisper.load_model(model)
    result = w_model.transcribe(str(audio_path), verbose=False)

    try:
        audio_path.unlink()
    except OSError:
        pass

    plain_parts = []
    vtt_lines = ["WEBVTT", ""]
    for seg in result.get("segments", []):
        plain_parts.append(seg["text"].strip())
        vtt_lines.append(f"{fmt_vtt_time(seg['start'])} --> {fmt_vtt_time(seg['end'])}")
        vtt_lines.append(seg["text"].strip())
        vtt_lines.append("")
    plain = "\n".join(p for p in plain_parts if p)
    return strip_sponsors(plain), "\n".join(vtt_lines), result.get("language", "?")


def emit_report(meta: dict, source: str, lang: str, out_path: Path, plain: str) -> None:
    size = out_path.stat().st_size
    size_str = f"{size // 1024} KB" if size >= 1024 else f"{size} B"

    print(f"✓ source: {source} ({lang})")
    print(f"  title: {meta.get('title', '?')}")
    print(f"  channel: {meta.get('channel', '?')}")
    print(f"  duration: {fmt_duration(meta.get('duration_sec', 0))}")
    print(f"  language: {lang}")
    print(f"  output: {out_path}")
    print(f"  size: {size_str}")
    print()

    if size < LARGE_THRESHOLD:
        print(plain)
    else:
        print("--- preview (first 2KB) ---")
        print(plain[:PREVIEW_BYTES])
        print("\n--- preview (last 2KB) ---")
        print(plain[-PREVIEW_BYTES:])
        print(f"\n[Transcript >100KB. Use Read on {out_path} with offset/limit.]")


def main() -> int:
    p = argparse.ArgumentParser(description="Transcribe a YouTube video.")
    p.add_argument("url")
    p.add_argument("--whisper", action="store_true", help="Skip captions, force Whisper")
    p.add_argument("--model", default="base", choices=["tiny", "base", "small", "medium", "large"])
    p.add_argument("--lang", default="en", help="Preferred caption language (default: en)")
    args = p.parse_args()

    try:
        video_id = extract_video_id(args.url)
    except ValueError as e:
        sys.stderr.write(f"error: {e}\n")
        return 2

    out_dir = OUT_ROOT / video_id
    out_dir.mkdir(parents=True, exist_ok=True)

    meta = fetch_metadata(args.url)
    if not meta["video_id"]:
        meta["video_id"] = video_id

    lang_pref = [args.lang, "en", "en-US"] if args.lang != "en" else ["en", "en-US"]

    result = None
    source = ""
    if not args.whisper:
        result = try_captions(video_id, lang_pref)
        if result:
            source = "captions"
    if not result:
        result = try_whisper(args.url, video_id, out_dir, args.model)
        if result:
            source = "whisper"

    if not result:
        sys.stderr.write("\nBoth tiers failed. Common causes: private/age-gated/region-locked video, or missing dependencies (yt-dlp, ffmpeg, openai-whisper).\n")
        return 1

    plain, vtt, lang = result
    txt_path = out_dir / "transcript.txt"
    vtt_path = out_dir / "transcript.vtt"
    meta_path = out_dir / "metadata.json"

    txt_path.write_text(plain, encoding="utf-8")
    vtt_path.write_text(vtt, encoding="utf-8")
    meta["language"] = lang
    meta["source"] = source
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    emit_report(meta, source, lang, txt_path, plain)
    return 0


if __name__ == "__main__":
    sys.exit(main())
