# youtube-transcribe — a Claude Code skill

Transcribe and summarize any YouTube video so Claude can read and learn from it.

Two-tier strategy:

1. **Captions tier** (~2 sec) — `youtube-transcript-api` for built-in or auto-generated captions
2. **Whisper tier** (~1–10 min) — falls back to local `openai-whisper` if captions are missing

Most YouTube-transcript tools pick one tier; this picks the cheap one first and falls back automatically.

## Install

```bash
# Clone into your skills directory
git clone https://github.com/MagnusTautra/youtube-transcribe-skill ~/.claude/skills/youtube-transcribe

# Install Python deps
pip install youtube-transcript-api yt-dlp openai-whisper

# ffmpeg (Whisper tier only):
#   macOS:    brew install ffmpeg
#   Linux:    sudo apt install ffmpeg
#   Windows:  winget install Gyan.FFmpeg
```

That's it — Claude Code auto-loads any skill in `~/.claude/skills/<name>/SKILL.md`.

## Usage

Drop a YouTube URL in your Claude Code chat:

> "Summarize this — https://youtu.be/dQw4w9WgXcQ"

Claude triggers the skill, runs `transcribe.py`, reads the resulting transcript, and produces a structured summary.

Direct CLI:

```bash
python transcribe.py "https://youtu.be/<id>"
python transcribe.py "<url>" --whisper            # force Whisper tier
python transcribe.py "<url>" --whisper --model medium
python transcribe.py "<url>" --lang no            # prefer Norwegian captions
```

Output: `~/.claude/downloads/transcripts/<video-id>/` with `transcript.txt`, `transcript.vtt`, `metadata.json`.

See [SKILL.md](./SKILL.md) for the full skill spec.

## License

MIT
