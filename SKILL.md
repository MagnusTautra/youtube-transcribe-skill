---
name: "YouTube Transcribe"
description: "Transcribe and summarize YouTube videos so Claude can read and learn from them. Use when the user shares a youtube.com or youtu.be URL and wants a transcript, summary, or to extract lessons/implementation notes from a video. Also triggers on phrases like 'transcribe this video', 'summarize this youtube', 'what does this video say', or 'turn this video into notes'."
---

# YouTube Transcribe

## What This Skill Does

Given a YouTube URL, produces a clean transcript Claude can read. Two-tier strategy:

1. **Fast path — captions** (~2 sec): tries `youtube-transcript-api` for built-in or auto-generated captions in `en`, `en-US`, then any available language.
2. **Fallback — Whisper** (~1–10 min depending on length/model): if captions are missing or disabled, downloads audio via `yt-dlp` and transcribes locally with `openai-whisper`.

Output goes to `~/.claude/downloads/transcripts/<video-id>/` with `transcript.txt`, `transcript.vtt` (timestamped), and `metadata.json`. The skill prints a short metadata block; Claude then `Read`s the transcript and summarizes per the user's intent.

## Prerequisites (one-time install)

```bash
pip install youtube-transcript-api yt-dlp openai-whisper
# ffmpeg — pick your platform:
#   macOS:    brew install ffmpeg
#   Linux:    sudo apt install ffmpeg
#   Windows:  winget install Gyan.FFmpeg
```

`ffmpeg` is required for the Whisper tier (audio decode). Captions tier needs neither `ffmpeg` nor `whisper`.

## Quick Start

```bash
python ~/.claude/skills/youtube-transcribe/transcribe.py "https://youtu.be/<id>"
```

Output:
```
✓ source: captions (en)
  title: How to Build a Habit Loop
  channel: Nir Eyal
  duration: 12:34
  language: en
  output: ~/.claude/downloads/transcripts/<id>/transcript.txt
  size: 18 KB

[transcript preview or full content if <100KB]
```

## Options

```bash
# Force Whisper (skip captions tier — useful when captions are wrong)
python transcribe.py <url> --whisper

# Larger Whisper model (slower, more accurate)
python transcribe.py <url> --whisper --model small      # ~250MB
python transcribe.py <url> --whisper --model medium     # ~770MB

# Specific language preference
python transcribe.py <url> --lang no                    # Norwegian first
```

## How Claude Should Use This

1. When the user shares a YouTube URL with intent to learn/summarize, run the script.
2. If `size < 100KB`, the script prints the full transcript inline — read it and summarize per the summary template below.
3. If `size >= 100KB`, use `Read` on the printed `output` path. Use `offset` + `limit` to read in chunks.
4. After summarizing, if the user wants to *implement* something from the video, propose concrete next steps tied to their current project.

## Summary Template (how Claude should structure the readback)

Default to this structure; customize as you prefer:

- **3-sentence TL;DR** — what the video is actually about
- **5–7 key insights** as bullets — only the non-obvious takeaways
- **What to apply** — concrete next steps for the user's current project

Alternative templates you can paste in instead:

- *Cornell-style:* main notes column + cue/keyword column + one-paragraph summary
- *Argument-first:* core claim → evidence → counterarguments → where it applies to your work

## Failure Modes

| Error | Cause | Fix |
|---|---|---|
| `Subtitles disabled` | Creator turned off captions and auto-captions failed | Re-run with `--whisper` |
| `Video unavailable` | Private, deleted, or age-gated | Sign-in required — yt-dlp can't fetch without cookies |
| `Region locked` | Geo-restriction | Use a VPN or different network |
| `ffmpeg not found` | Whisper tier needs ffmpeg | Run `winget install Gyan.FFmpeg`, restart shell |
| `model download slow` | First Whisper run downloads model weights | One-time, ~1–5 min depending on model size |

## Output Files

```
~/.claude/downloads/transcripts/<video-id>/
├── transcript.txt     # plain text, sponsor segments stripped
├── transcript.vtt     # timestamped (WebVTT) — useful for citing timecodes
└── metadata.json      # title, channel, duration, language, source, url
```

## Files in this skill

- `SKILL.md` (this file) — instructions Claude reads
- `transcribe.py` — the entrypoint script
