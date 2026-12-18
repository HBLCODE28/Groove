from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

AUDIO_EXTENSIONS = {".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac"}


def _norm_key(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = re.sub(r"\([^)]*\)", "", text)
    text = re.sub(r"\[[^]]*\]", "", text)
    text = re.sub(r"\b(feat|ft|with)\b.*$", "", text)
    text = re.sub(r"[^\w]+", "", text).replace("_", "")
    return text.strip()


def _clean_filename_stem(stem: str, artist_name: str = "") -> str:
    value = str(stem or "").strip()
    # Strip trailing duplicate counters like " (2)"
    value = re.sub(r"\s*\(\d+\)\s*$", "", value).strip()
    # Strip leading track numbers like "01 - ", "01. ", "1 - "
    value = re.sub(r"^\d{1,3}\s*[-._)]\s*", "", value).strip()
    # Strip leading "Artist - " prefix if present
    if artist_name and " - " in value:
        left, right = value.split(" - ", 1)
        left_k = _norm_key(left)
        art_k = _norm_key(artist_name.split(",")[0])
        if art_k and left_k and (left_k == art_k or left_k in art_k or art_k in left_k):
            value = right.strip()
    return value


def has_subtitles_for_audio(audio_path: Path) -> bool:
    """Return True if a non-empty .srt subtitle file already exists for this audio file."""
    candidates = (
        audio_path.parent / "Subtitles" / f"{audio_path.stem}.srt",
        audio_path.parent / f"{audio_path.stem}.srt",
    )
    for cand in candidates:
        try:
            if cand.is_file() and cand.stat().st_size > 0:
                return True
        except OSError:
            continue
    return False


@dataclass(slots=True)
class ArtistLocalLibrary:
    """Snapshot of audio files and album folders already present on disk for one artist."""

    artist_dir: Path | None = None
    track_keys: set[str] = field(default_factory=set)
    album_track_counts: dict[str, int] = field(default_factory=dict)
    track_paths: dict[str, list[Path]] = field(default_factory=dict)
    all_audio_paths: list[Path] = field(default_factory=list)

    def _matched_track_keys(self, title: str) -> list[str]:
        key = _norm_key(title)
        if not key:
            return []
        if key in self.track_keys:
            return [key]
        # Also match filenames truncated by safe_name (60-char limit)
        matches: list[str] = []
        for local_key in self.track_keys:
            if min(len(local_key), len(key)) >= 12 and (
                local_key.startswith(key) or key.startswith(local_key)
            ):
                matches.append(local_key)
        return matches

    def has_track(self, title: str) -> bool:
        return bool(self._matched_track_keys(title))

    def get_track_paths(self, title: str) -> list[Path]:
        paths: list[Path] = []
        seen: set[str] = set()
        for matched_key in self._matched_track_keys(title):
            for path in self.track_paths.get(matched_key, ()):
                norm = str(path).casefold()
                if norm not in seen:
                    seen.add(norm)
                    paths.append(path)
        return paths

    def missing_subtitle_paths_for_track(self, title: str) -> list[Path]:
        return [path for path in self.get_track_paths(title) if not has_subtitles_for_audio(path)]

    def all_missing_subtitle_paths(self) -> list[Path]:
        return [path for path in self.all_audio_paths if not has_subtitles_for_audio(path)]

    def album_status(self, album_title: str) -> tuple[bool, int]:
        key = _norm_key(album_title)
        if not key:
            return False, 0
        count = self.album_track_counts.get(key, 0)
        if count > 0:
            return True, count
        # Also match if folder name was truncated to 60 chars by safe_name
        for folder_key, folder_count in self.album_track_counts.items():
            if folder_count > 0 and (folder_key.startswith(key) or key.startswith(folder_key)):
                if min(len(folder_key), len(key)) >= 6:
                    return True, folder_count
        return False, 0


class LocalLibraryScanner:
    """Fast local scanner for the user's Music download folder."""

    @staticmethod
    def _find_artist_dir(download_folder: Path, artist_name: str) -> Path | None:
        root = Path(download_folder).expanduser()
        if not root.exists() or not root.is_dir():
            return None
        target_key = _norm_key(artist_name)
        if not target_key:
            return None

        # Fast path: direct match
        direct = root / artist_name.strip()
        if direct.exists() and direct.is_dir():
            return direct

        # Fallback: normalized case-insensitive folder match
        try:
            for child in root.iterdir():
                if child.is_dir() and _norm_key(child.name) == target_key:
                    return child
        except OSError:
            return None
        return None

    @classmethod
    def scan_artist(cls, download_folder: Path, artist_name: str) -> ArtistLocalLibrary:
        """Scan one artist's folder under download_folder and return owned tracks & albums."""
        artist_dir = cls._find_artist_dir(download_folder, artist_name)
        if artist_dir is None:
            return ArtistLocalLibrary()

        track_keys: set[str] = set()
        album_counts: dict[str, int] = {}
        track_paths: dict[str, list[Path]] = {}
        all_audio_paths: list[Path] = []

        try:
            for path in artist_dir.rglob("*"):
                if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
                    continue
                try:
                    if path.stat().st_size <= 0:
                        continue
                except OSError:
                    continue

                all_audio_paths.append(path)
                cleaned = _clean_filename_stem(path.stem, artist_name)
                key = _norm_key(cleaned)
                if key:
                    track_keys.add(key)
                    track_paths.setdefault(key, []).append(path)

                # Track album subfolder counts (excluding Singles / Covers)
                if path.parent != artist_dir:
                    rel_parts = path.relative_to(artist_dir).parts
                    if rel_parts:
                        sub_name = rel_parts[0]
                        if sub_name.strip().lower() not in {"singles", "covers"}:
                            sub_key = _norm_key(sub_name)
                            if sub_key:
                                album_counts[sub_key] = album_counts.get(sub_key, 0) + 1
        except OSError:
            pass

        return ArtistLocalLibrary(
            artist_dir=artist_dir,
            track_keys=track_keys,
            album_track_counts=album_counts,
            track_paths=track_paths,
            all_audio_paths=all_audio_paths,
        )
