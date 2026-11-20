# Groove

**Pick what you love.** A Windows desktop application for searching and downloading music as MP3 or videos as MP4.

## Features

- Search artists, albums, tracks, and videos before downloading.
- Review and remove items from the download queue.
- Separate MP3 and MP4 download flows.
- Album-cover handling and embedded cover art for MP3 files.
- Windows installer generation.

## Development

The application source is in `work_groove/`.

```bat
cd work_groove
run_dev.bat
```

## Build

```bat
build_exe.bat
build_installer.bat
```

`build_exe.bat` creates `dist\\Groove.exe`. `build_installer.bat` creates `installer\\GrooveSetup.exe` and requires Inno Setup 6 on the build computer.

## FFmpeg

For a self-contained installer, place `ffmpeg.exe` at `vendor\\ffmpeg\\bin\\ffmpeg.exe` before building. This binary must not be committed unless its licence permits redistribution.

## License

No license has been selected yet. Do not redistribute this project without the owner’s permission.
