# Groove

**Pick what you love.** A Windows desktop application built with Python and PySide6 for searching, queueing, and downloading music as MP3 or videos as MP4.

## Features

- **Modern desktop media shell:** Persistent left sidebar, top search header with pill filters (`Artists`, `Albums`, `Songs`, `Videos`), and a persistent bottom download activity bar with dark and light themes.
- **Multi-source music search:** Recognizes mainstream and independent/small artists across MusicBrainz, Deezer, Apple iTunes, and YouTube fallback, with content-specific Artist cards, Album artwork grids, and compact Song lists.
- **YouTube video grid:** Responsive 16:9 video cards with duration overlays, channel info, and view counts, queued as MP4 files.
- **Download review & queue manager:** Track-level review dialog, cover/unreleased release confirmation, in-place progress updates, pause/resume/cancel controls, and local download history.
- **Separate MP3 & MP4 flows:** Downloads audio tracks as MP3 or videos as MP4 using `yt-dlp` and `FFmpeg`.
- **Automatic artwork & tagging:** Fetches album cover art and embeds artwork and ID3 metadata into downloaded MP3 files.
- **Customizable settings:** Grouped Appearance, Audio, Video, and Storage settings saved locally.
- **Windows packaging:** Includes scripts to bundle a standalone `.exe` (PyInstaller) and a Windows installer (Inno Setup 6).

## Tech Stack

| Component | Technology |
| --- | --- |
| Desktop UI | Python, PySide6 (Qt) |
| Media downloading | `yt-dlp`, FFmpeg |
| Metadata & cover art | `mutagen`, `Pillow`, `requests`, `wikipedia-api` |
| Packaging | PyInstaller, Inno Setup 6 |

## Project Structure

```text
.
└── work_groove/
    ├── main.py                      # Application entry point
    ├── requirements.txt             # Python dependencies
    ├── music_downloader_app/
    │   ├── app.py / qt_app.py       # Application bootstrap & Qt window
    │   ├── config.py / models.py    # Configuration and data models
    │   ├── services/                # YouTube, MusicBrainz/Deezer/iTunes, downloads, history, settings
    │   ├── qt_ui/                   # PySide6 theme, SVG icons, thumbnail cache, components, pages, dialogs
    │   └── ui/                      # Legacy Tkinter modules
    ├── assets/                      # Application icons
    ├── installer/Groove.iss         # Inno Setup installer script
    ├── vendor/ffmpeg/bin/           # Place ffmpeg.exe here for bundled builds
    ├── run_dev.bat                  # Local development launcher
    ├── build_exe.bat                # Standalone executable build script
    └── build_installer.bat          # Windows installer build script
```

## Getting Started (Windows)

### Prerequisites

- Windows 10 or Windows 11
- Python 3.10+
- `ffmpeg.exe` (available on `PATH` for development, or placed in `work_groove/vendor/ffmpeg/bin/ffmpeg.exe` for bundled builds)

### Run in Development

```bat
cd work_groove
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
run_dev.bat
```

## Building for Distribution

From `work_groove/`:

```bat
build_exe.bat
build_installer.bat
```

- `build_exe.bat` builds the standalone executable at `dist\Groove.exe`.
- `build_installer.bat` creates `installer\GrooveSetup.exe` and requires **Inno Setup 6** installed on the build machine.

### Bundling FFmpeg

To produce a self-contained installer, place `ffmpeg.exe` at:

```text
work_groove/vendor/ffmpeg/bin/ffmpeg.exe
```

Do not commit the FFmpeg binary to the repository unless its license terms permit redistribution.

## Additional Documentation

- Hebrew app guide: [`work_groove/README_HE.md`](work_groove/README_HE.md)
- Hebrew installer guide: [`work_groove/README_INSTALLER_HE.md`](work_groove/README_INSTALLER_HE.md)

## License

No license has been selected yet. All rights reserved — do not redistribute this project without the owner's permission.
