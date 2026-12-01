# Hi-Res Music Studio

**Made by Umang Sattawan**

A lightweight, low-RAM web studio and REST API for fetching lossless music (FLAC 24-bit/16-bit, ALAC, AAC, MP3) with instant poster preview, live ETA, color-coded console logs, and auto-cleaning cache.

## Features
- **PC + Mobile Responsive Studio UI** (2-column bento on desktop, locked app sheet on mobile)
- **Instant Track Preview** (`/api/preview`) using oEmbed + OpenGraph
- **Manual Quality Selector**: FLAC 24-bit, FLAC 16-bit, ALAC 24-bit, ALAC 16-bit, Best Source, AAC, MP3 320k
- **Low-RAM Engine**: Single-job semaphore, bounded logs, `MALLOC_ARENA_MAX=2`, and `gc.collect()` (runs comfortably on 250–512 MB RAM)
- **Live Server Health** (`/api/health`): Real-time CPU% and RAM usage
- **Zero Permanent Storage**: Files are deleted automatically right after download (or after 10 minutes)

## Quick Start
```bash
pip install -r requirements.txt
python main.py
```
Make sure `ffmpeg` is installed on your system.

## Credits
Built on top of the [Antra](https://github.com/anandprtp/Antra) lossless resolution engine.
