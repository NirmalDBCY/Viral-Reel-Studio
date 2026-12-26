# Viral Reel Studio

An AI-assisted video creation and editing toolkit built with Python.

## Project Structure

- `Scripts/` - Video analysis, planning, audio processing and rendering tools.
- `Assets/` - Fonts, images, music and visual assets.
- `Raw-Footage/` - Original video and image files.
- `Style-Reference/` - Reference videos and creative materials.
- `.agents/skills/` - Antigravity project skills and workflows.
- `requirements.txt` - Python dependencies.

## Requirements

- Python 3.14
- FFmpeg and FFprobe
- Git LFS

## Setup on Ubuntu

Install FFmpeg:

```bash
sudo apt update
sudo apt install ffmpeg


```

Activate the existing Python environment:

```bash
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## Important Notes

- Generated videos in `Export/` are excluded from Git.
- Python virtual environments and temporary caches are excluded.
- Large media files are managed using Git LFS.
- Keep API keys and private credentials out of Git.
- Preserve the existing project structure, scripts, assets and workflows.

## Project Purpose

This repository preserves the existing Viral Reel Studio project for development in Google Antigravity.
