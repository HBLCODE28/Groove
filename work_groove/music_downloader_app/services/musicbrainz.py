from __future__ import annotations

import html
import logging
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urlparse

import requests
import wikipediaapi

from music_downloader_app.config import MUSICBRAINZ_BASE, SEARCH_RESULT_LIMIT, USER_AGENT

LOGGER = logging.getLogger(__name__)


class MusicMetadataService:
    """Fetch MusicBrainz and Wikipedia metadata."""

    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self._thread_local = threading.local()
        self._cache_lock = threading.Lock()
        self._mb_lock = threading.Lock()
        self._mb_last_call = 0.0
        self.wiki = wikipediaapi.Wikipedia(language="en", user_agent=USER_AGENT)
        self._artist_search_cache: dict[tuple[str, int], list[dict]] = {}
        self._deezer_artist_albums_cache: dict[str, list[dict]] = {}
        self._itunes_artist_albums_cache: dict[str, list[dict]] = {}
        self._external_cover_cache: dict[str, str] = {}
        self._wiki_cache: dict[str, dict | None] = {}

    def _get_session(self) -> requests.Session:
        sess = getattr(self._thread_local, "session", None)
        if sess is None:
            sess = requests.Session()
            sess.headers.update({"User-Agent": USER_AGENT})
            self._thread_local.session = sess
        return sess

    def _dedup_title(self, value: str) -> str:
        text = html.unescape(str(value or ""))
        text = re.sub(r"\s*[-–—]\s*(single|ep)\s*$", "", text, flags=re.IGNORECASE)
        text = re.sub(
            r"\s*[\(\[]\s*(feat\.?|ft\.?|with|single|ep|explicit|clean|deluxe|expanded|remaster(?:ed)?|official|audio|video|lyrics?|bonus|version|edit)[^)\]]*[\)\]]",
            " ",
            text,
            flags=re.IGNORECASE,
        )
        return self._normalize_search_text(text)

    def _dedup_artist(self, value: str) -> str:
        text = str(value or "")
        text = re.split(r"(?:,|\bfeat\.?\b|\bft\.?\b|&|×)", text, maxsplit=1, flags=re.IGNORECASE)[0]
        return self._normalize_search_text(text)

    def _normalize_search_text(self, value: str) -> str:
        text = html.unescape(str(value or ""))
        text = unicodedata.normalize("NFKD", text)
        text = "".join(ch for ch in text if not unicodedata.combining(ch))
        text = text.casefold()
        text = re.sub(r"[^\w]+", " ", text).replace("_", " ")
        return re.sub(r"\s+", " ", text).strip()

    def _escape_lucene(self, value: str) -> str:
        return re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r"\\\1", str(value or "").strip())

    def _name_match_score(self, candidate: str, query: str) -> int:
        cand_norm = self._normalize_search_text(candidate)
        query_norm = self._normalize_search_text(query)
        if not cand_norm or not query_norm:
            return 0
        if cand_norm == query_norm:
            return 120
        if cand_norm.startswith(query_norm) or query_norm.startswith(cand_norm):
            return 90
        if query_norm in cand_norm or cand_norm in query_norm:
            return 75
        query_words = {w for w in query_norm.split() if len(w) > 1} or set(query_norm.split())
        cand_words = {w for w in cand_norm.split() if len(w) > 1} or set(cand_norm.split())
        if query_words and cand_words:
            overlap = len(query_words & cand_words)
            ratio = overlap / max(len(query_words), 1)
            if ratio >= 0.75:
                return 65
            if ratio >= 0.5:
                return 45
        return 0

    def _mb_get(self, endpoint: str, params: dict | None = None, *, timeout: int = 12) -> dict:
        params = dict(params or {})
        params["fmt"] = "json"
        last_exc: Exception | None = None
        for attempt in range(3):
            with self._mb_lock:
                elapsed = time.monotonic() - self._mb_last_call
                if elapsed < 0.35:
                    time.sleep(0.35 - elapsed)
                self._mb_last_call = time.monotonic()
            try:
                response = self._get_session().get(
                    f"{MUSICBRAINZ_BASE}/{endpoint}",
                    params=params,
                    timeout=timeout,
                )
                if response.status_code in {429, 503} and attempt < 2:
                    time.sleep(1.0 + attempt * 0.6)
                    continue
                response.raise_for_status()
                return response.json()
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(0.8 + attempt * 0.5)
                    continue
                raise
        if last_exc is not None:
            raise last_exc
        return {}

    def _search_musicbrainz_artists(self, name: str, limit: int) -> list[dict]:
        escaped = self._escape_lucene(name)
        queries = [f'artist:"{escaped}"']
        relaxed = f"artist:({escaped}) OR alias:({escaped}) OR {escaped}"
        results: list[dict] = []
        seen_ids: set[str] = set()

        for index, query in enumerate((queries[0], relaxed)):
            if index == 1 and (
                len(results) >= 3
                or any(self._name_match_score(item.get("name", ""), name) >= 90 for item in results)
            ):
                break
            try:
                data = self._mb_get("artist", {"query": query, "limit": limit}, timeout=8)
            except Exception as exc:
                LOGGER.debug("MusicBrainz artist lookup failed for %s: %s", name, exc)
                break
            for item in data.get("artists", []) or []:
                artist_id = str(item.get("id") or "")
                if not artist_id or artist_id in seen_ids:
                    continue
                seen_ids.add(artist_id)
                enriched = dict(item)
                enriched["_source"] = "musicbrainz"
                results.append(enriched)
        return results

    def _search_deezer_artists(self, name: str, limit: int) -> list[dict]:
        try:
            response = self._get_session().get(
                "https://api.deezer.com/search/artist",
                params={"q": name, "limit": max(limit, 10)},
                timeout=6,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            LOGGER.debug("Deezer artist lookup failed for %s: %s", name, exc)
            return []

        results: list[dict] = []
        for item in payload.get("data", []) or []:
            artist_id = item.get("id")
            artist_name = str(item.get("name") or "").strip()
            if not artist_id or not artist_name:
                continue
            image_url = item.get("picture_xl") or item.get("picture_big") or item.get("picture_medium")
            results.append(
                {
                    "id": f"deezer:{artist_id}",
                    "name": artist_name,
                    "type": "Artist",
                    "_source": "deezer",
                    "_image_url": image_url if isinstance(image_url, str) and image_url else None,
                    "_fans": int(item.get("nb_fan") or 0),
                    "_album_count": int(item.get("nb_album") or 0),
                }
            )
        return results

    def _search_itunes_artists(self, name: str, limit: int) -> list[dict]:
        try:
            response = self._get_session().get(
                "https://itunes.apple.com/search",
                params={
                    "term": name,
                    "media": "music",
                    "entity": "musicArtist",
                    "limit": max(limit, 10),
                },
                timeout=6,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            LOGGER.debug("iTunes artist lookup failed for %s: %s", name, exc)
            return []

        results: list[dict] = []
        for item in payload.get("results", []) or []:
            artist_id = item.get("artistId")
            artist_name = str(item.get("artistName") or "").strip()
            if not artist_id or not artist_name:
                continue
            genre = str(item.get("primaryGenreName") or "").strip()
            results.append(
                {
                    "id": f"itunes:{artist_id}",
                    "name": artist_name,
                    "type": genre or "Artist",
                    "_source": "itunes",
                    "_genre": genre or None,
                }
            )
        return results

    def search_artist(self, name: str, limit: int = SEARCH_RESULT_LIMIT) -> list[dict]:
        """Search artists across MusicBrainz, Deezer, and Apple iTunes in parallel.

        Small and independent artists are often missing from MusicBrainz or have
        incomplete catalogs there. Merging Deezer and iTunes ensures indie and
        regional artists are still recognized and downloadable.
        """
        query = str(name or "").strip()
        if not query:
            return []

        cache_key = (self._normalize_search_text(query), limit)
        with self._cache_lock:
            cached = self._artist_search_cache.get(cache_key)
            if cached is not None:
                return [dict(item) for item in cached]

        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="groove-artist-search") as pool:
            f_mb = pool.submit(self._search_musicbrainz_artists, query, limit)
            f_dz = pool.submit(self._search_deezer_artists, query, limit)
            f_it = pool.submit(self._search_itunes_artists, query, limit)
            mb_artists = f_mb.result()
            deezer_artists = f_dz.result()
            itunes_artists = f_it.result()

        merged_by_key: dict[str, dict] = {}
        ordered_keys: list[str] = []

        def _merge_entry(entry: dict) -> None:
            artist_name = str(entry.get("name") or "").strip()
            norm = self._normalize_search_text(artist_name)
            if not norm:
                return
            source = entry.get("_source", "musicbrainz")
            if norm not in merged_by_key:
                merged_by_key[norm] = dict(entry)
                ordered_keys.append(norm)
                return

            existing = merged_by_key[norm]
            existing_source = existing.get("_source", "musicbrainz")
            if source == "deezer":
                if not existing.get("_fallback_deezer_id") and existing_source != "deezer":
                    existing["_fallback_deezer_id"] = entry["id"]
                if not existing.get("_image_url") and entry.get("_image_url"):
                    existing["_image_url"] = entry["_image_url"]
                if not existing.get("_fans") and entry.get("_fans"):
                    existing["_fans"] = entry["_fans"]
                if not existing.get("_album_count") and entry.get("_album_count"):
                    existing["_album_count"] = entry["_album_count"]
            elif source == "itunes":
                if not existing.get("_fallback_itunes_id") and existing_source != "itunes":
                    existing["_fallback_itunes_id"] = entry["id"]
                if not existing.get("_genre") and entry.get("_genre"):
                    existing["_genre"] = entry["_genre"]

        for group in (mb_artists, deezer_artists, itunes_artists):
            for entry in group:
                _merge_entry(entry)

        source_rank = {"musicbrainz": 3, "deezer": 2, "itunes": 1}

        def _rank_key(item: dict) -> tuple[int, int, int, int]:
            match = self._name_match_score(item.get("name", ""), query)
            has_fallback_or_catalog = 1 if (
                item.get("_album_count")
                or item.get("_fallback_deezer_id")
                or item.get("_fallback_itunes_id")
                or item.get("country")
            ) else 0
            return (
                match,
                has_fallback_or_catalog,
                source_rank.get(str(item.get("_source", "")), 0),
                int(item.get("_fans") or 0),
            )

        ranked = [merged_by_key[k] for k in ordered_keys]
        ranked.sort(key=_rank_key, reverse=True)
        final = ranked[:limit]
        with self._cache_lock:
            self._artist_search_cache[cache_key] = [dict(item) for item in final]
        return final

    def _search_deezer_albums(self, album: str, artist: str, limit: int) -> list[dict]:
        query = f'artist:"{artist}" album:"{album}"' if artist else album
        results: list[dict] = []
        seen: set[str] = set()
        for q in (query, f"{artist} {album}".strip()):
            try:
                response = self._get_session().get(
                    "https://api.deezer.com/search/album",
                    params={"q": q, "limit": max(limit, 10)},
                    timeout=8,
                )
                response.raise_for_status()
                payload = response.json()
            except Exception as exc:
                LOGGER.debug("Deezer album lookup failed for %s - %s: %s", artist, album, exc)
                continue
            for item in payload.get("data", []) or []:
                album_id = item.get("id")
                title = str(item.get("title") or "").strip()
                item_artist = str((item.get("artist") or {}).get("name") or artist).strip()
                if not album_id or not title:
                    continue
                if artist and self._name_match_score(item_artist, artist) < 45:
                    continue
                if self._name_match_score(title, album) < 45:
                    continue
                key = f"deezer:{album_id}"
                if key in seen:
                    continue
                seen.add(key)
                cover = item.get("cover_xl") or item.get("cover_big") or item.get("cover_medium")
                if isinstance(cover, str) and cover:
                    self._external_cover_cache[key] = cover
                record_type = str(item.get("record_type") or "album").lower()
                primary_type = "EP" if record_type == "ep" else ("Single" if record_type == "single" else "Album")
                results.append(
                    {
                        "id": key,
                        "title": title,
                        "first-release-date": str(item.get("release_date") or ""),
                        "primary-type": primary_type,
                        "_artist_name": item_artist,
                        "_cover_url": cover if isinstance(cover, str) and cover else None,
                        "_source": "deezer",
                    }
                )
            if results:
                break
        return results

    def _search_itunes_albums(self, album: str, artist: str, limit: int) -> list[dict]:
        term = f"{artist} {album}".strip()
        try:
            response = self._get_session().get(
                "https://itunes.apple.com/search",
                params={"term": term, "media": "music", "entity": "album", "limit": max(limit, 10)},
                timeout=8,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            LOGGER.debug("iTunes album lookup failed for %s - %s: %s", artist, album, exc)
            return []

        results: list[dict] = []
        for item in payload.get("results", []) or []:
            collection_id = item.get("collectionId")
            title = str(item.get("collectionName") or "").strip()
            item_artist = str(item.get("artistName") or artist).strip()
            if not collection_id or not title:
                continue
            if artist and self._name_match_score(item_artist, artist) < 45:
                continue
            if self._name_match_score(title, album) < 45:
                continue
            key = f"itunes:{collection_id}"
            artwork = item.get("artworkUrl100")
            cover = self._itunes_high_res_artwork_url(artwork) if isinstance(artwork, str) and artwork else None
            if cover:
                self._external_cover_cache[key] = cover
            release_date = str(item.get("releaseDate") or "")[:10]
            results.append(
                {
                    "id": key,
                    "title": title,
                    "first-release-date": release_date,
                    "primary-type": self._classify_itunes_collection_type(title, int(item.get("trackCount") or 0)),
                    "_artist_name": item_artist,
                    "_cover_url": cover,
                    "_track_count": int(item.get("trackCount") or 0),
                    "_source": "itunes",
                }
            )
        return results

    def search_album(
        self,
        album: str,
        artist: str,
        limit: int = SEARCH_RESULT_LIMIT,
    ) -> list[dict]:
        """Search album/EP release groups across MusicBrainz, Deezer, and iTunes."""
        album_q = str(album or "").strip()
        artist_q = str(artist or "").strip()
        if not album_q:
            return []

        def _search_mb_albums() -> list[dict]:
            mb_out: list[dict] = []
            escaped_album = self._escape_lucene(album_q)
            escaped_artist = self._escape_lucene(artist_q)
            mb_queries = [f'release:"{escaped_album}" AND artist:"{escaped_artist}"'] if artist_q else [f'release:"{escaped_album}"']
            if artist_q:
                mb_queries.append(f"release:({escaped_album}) AND artist:({escaped_artist})")
            seen_mb: set[str] = set()
            for idx, query in enumerate(mb_queries):
                if idx == 1 and mb_out:
                    break
                try:
                    data = self._mb_get("release-group", {"query": query, "limit": limit}, timeout=8)
                except Exception as exc:
                    LOGGER.debug("MusicBrainz album lookup failed for %s - %s: %s", artist_q, album_q, exc)
                    break
                for item in data.get("release-groups", []) or []:
                    rg_id = str(item.get("id") or "")
                    if not rg_id or rg_id in seen_mb:
                        continue
                    seen_mb.add(rg_id)
                    enriched = dict(item)
                    enriched["_source"] = "musicbrainz"
                    mb_out.append(enriched)
            return mb_out

        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="groove-album-search") as pool:
            f_mb = pool.submit(_search_mb_albums)
            f_dz = pool.submit(self._search_deezer_albums, album_q, artist_q, limit)
            f_it = pool.submit(self._search_itunes_albums, album_q, artist_q, limit)
            mb_results = f_mb.result()
            deezer_results = f_dz.result()
            itunes_results = f_it.result()

        merged: list[dict] = []
        seen_keys: set[tuple[str, str]] = set()
        for group in (mb_results, deezer_results, itunes_results):
            for item in group:
                title_norm = self._dedup_title(item.get("title", ""))
                artist_norm = self._dedup_artist(item.get("_artist_name") or artist_q)
                dedup_key = (title_norm, artist_norm)
                if not title_norm or dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                merged.append(item)

        merged.sort(
            key=lambda item: (
                self._name_match_score(item.get("title", ""), album_q),
                1 if item.get("_source") == "musicbrainz" else 0,
            ),
            reverse=True,
        )
        return merged[:limit]

    def _search_deezer_recordings(self, song: str, artist: str, limit: int) -> list[dict]:
        query = f'artist:"{artist}" track:"{song}"' if artist else song
        results: list[dict] = []
        seen: set[str] = set()
        for q in (query, f"{artist} {song}".strip()):
            try:
                response = self._get_session().get(
                    "https://api.deezer.com/search/track",
                    params={"q": q, "limit": max(limit, 10)},
                    timeout=8,
                )
                response.raise_for_status()
                payload = response.json()
            except Exception as exc:
                LOGGER.debug("Deezer track lookup failed for %s - %s: %s", artist, song, exc)
                continue
            for item in payload.get("data", []) or []:
                track_id = item.get("id")
                title = str(item.get("title") or "").strip()
                item_artist = str((item.get("artist") or {}).get("name") or artist).strip()
                if not track_id or not title:
                    continue
                if artist and self._name_match_score(item_artist, artist) < 45:
                    continue
                if self._name_match_score(title, song) < 45:
                    continue
                key = f"deezer:{track_id}"
                if key in seen:
                    continue
                seen.add(key)
                album_info = item.get("album") or {}
                album_id = album_info.get("id")
                cover = album_info.get("cover_xl") or album_info.get("cover_big") or album_info.get("cover_medium")
                if album_id and isinstance(cover, str) and cover:
                    self._external_cover_cache[f"deezer:{album_id}"] = cover
                duration_sec = item.get("duration")
                length_ms = int(duration_sec) * 1000 if isinstance(duration_sec, (int, float)) and duration_sec > 0 else None
                results.append(
                    {
                        "id": key,
                        "title": title,
                        "length": length_ms,
                        "artist-credit": [{"artist": {"name": item_artist}}],
                        "releases": [
                            {
                                "id": f"deezer:{album_id}" if album_id else None,
                                "title": album_info.get("title") or title,
                                "release-group": {"id": f"deezer:{album_id}" if album_id else None},
                            }
                        ],
                        "_cover_url": cover if isinstance(cover, str) and cover else None,
                        "_source": "deezer",
                    }
                )
            if results:
                break
        return results

    def _search_itunes_recordings(self, song: str, artist: str, limit: int) -> list[dict]:
        term = f"{artist} {song}".strip()
        try:
            response = self._get_session().get(
                "https://itunes.apple.com/search",
                params={"term": term, "media": "music", "entity": "song", "limit": max(limit, 10)},
                timeout=8,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            LOGGER.debug("iTunes song lookup failed for %s - %s: %s", artist, song, exc)
            return []

        results: list[dict] = []
        for item in payload.get("results", []) or []:
            track_id = item.get("trackId")
            title = str(item.get("trackName") or "").strip()
            item_artist = str(item.get("artistName") or artist).strip()
            if not track_id or not title:
                continue
            if artist and self._name_match_score(item_artist, artist) < 45:
                continue
            if self._name_match_score(title, song) < 45:
                continue
            collection_id = item.get("collectionId")
            artwork = item.get("artworkUrl100")
            cover = self._itunes_high_res_artwork_url(artwork) if isinstance(artwork, str) and artwork else None
            if collection_id and cover:
                self._external_cover_cache[f"itunes:{collection_id}"] = cover
            results.append(
                {
                    "id": f"itunes:{track_id}",
                    "title": title,
                    "length": item.get("trackTimeMillis"),
                    "artist-credit": [{"artist": {"name": item_artist}}],
                    "releases": [
                        {
                            "id": f"itunes:{collection_id}" if collection_id else None,
                            "title": item.get("collectionName") or title,
                            "date": str(item.get("releaseDate") or "")[:10],
                            "release-group": {"id": f"itunes:{collection_id}" if collection_id else None},
                        }
                    ],
                    "_cover_url": cover,
                    "_track_count": int(item.get("trackCount") or 0),
                    "_source": "itunes",
                }
            )
        return results

    def search_recording(
        self,
        song: str,
        artist: str,
        limit: int = SEARCH_RESULT_LIMIT,
    ) -> list[dict]:
        """Search recordings across MusicBrainz, Deezer, and iTunes."""
        song_q = str(song or "").strip()
        artist_q = str(artist or "").strip()
        if not song_q:
            return []

        def _search_mb_recordings() -> list[dict]:
            mb_out: list[dict] = []
            escaped_song = self._escape_lucene(song_q)
            escaped_artist = self._escape_lucene(artist_q)
            mb_queries = [f'recording:"{escaped_song}" AND artist:"{escaped_artist}"'] if artist_q else [f'recording:"{escaped_song}"']
            if artist_q:
                mb_queries.append(f"recording:({escaped_song}) AND artist:({escaped_artist})")
            seen_mb: set[str] = set()
            for idx, query in enumerate(mb_queries):
                if idx == 1 and mb_out:
                    break
                try:
                    data = self._mb_get(
                        "recording",
                        {
                            "query": query,
                            "inc": "releases+artist-credits",
                            "limit": limit,
                        },
                        timeout=8,
                    )
                except Exception as exc:
                    LOGGER.debug("MusicBrainz recording lookup failed for %s - %s: %s", artist_q, song_q, exc)
                    break
                for item in data.get("recordings", []) or []:
                    rec_id = str(item.get("id") or "")
                    if not rec_id or rec_id in seen_mb:
                        continue
                    seen_mb.add(rec_id)
                    enriched = dict(item)
                    enriched["_source"] = "musicbrainz"
                    mb_out.append(enriched)
            return mb_out

        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="groove-song-search") as pool:
            f_mb = pool.submit(_search_mb_recordings)
            f_dz = pool.submit(self._search_deezer_recordings, song_q, artist_q, limit)
            f_it = pool.submit(self._search_itunes_recordings, song_q, artist_q, limit)
            mb_results = f_mb.result()
            deezer_results = f_dz.result()
            itunes_results = f_it.result()

        merged: list[dict] = []
        seen_keys: set[tuple[str, str]] = set()
        for group in (mb_results, deezer_results, itunes_results):
            for item in group:
                title_norm = self._dedup_title(item.get("title", ""))
                credits = ", ".join(
                    credit["artist"]["name"]
                    for credit in item.get("artist-credit", [])
                    if isinstance(credit, dict) and isinstance(credit.get("artist"), dict) and credit["artist"].get("name")
                ) or artist_q
                artist_norm = self._dedup_artist(credits)
                dedup_key = (title_norm, artist_norm)
                if not title_norm or dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                merged.append(item)

        merged.sort(
            key=lambda item: (
                self._name_match_score(item.get("title", ""), song_q),
                1 if item.get("_source") == "musicbrainz" else 0,
            ),
            reverse=True,
        )
        return merged[:limit]

    def _classify_itunes_collection_type(self, title: str, track_count: int) -> str:
        lower = title.lower()
        if lower.endswith("- single") or (0 < track_count <= 3):
            return "Single"
        if lower.endswith("- ep") or (4 <= track_count <= 6):
            return "EP"
        return "Album"

    def _get_deezer_release_groups(self, deezer_artist_id: str, release_type: str) -> list[dict]:
        if deezer_artist_id not in self._deezer_artist_albums_cache:
            try:
                response = self._get_session().get(
                    f"https://api.deezer.com/artist/{deezer_artist_id}/albums",
                    params={"limit": 100},
                    timeout=12,
                )
                response.raise_for_status()
                payload = response.json()
                self._deezer_artist_albums_cache[deezer_artist_id] = list(payload.get("data", []) or [])
            except Exception as exc:
                LOGGER.debug("Deezer artist albums lookup failed for %s: %s", deezer_artist_id, exc)
                self._deezer_artist_albums_cache[deezer_artist_id] = []

        target = release_type.lower()
        results: list[dict] = []
        for item in self._deezer_artist_albums_cache.get(deezer_artist_id, []):
            record_type = str(item.get("record_type") or "album").lower()
            if record_type == "compile":
                continue
            mapped = "ep" if record_type == "ep" else ("single" if record_type == "single" else "album")
            if mapped != target:
                continue
            album_id = item.get("id")
            if not album_id:
                continue
            key = f"deezer:{album_id}"
            cover = item.get("cover_xl") or item.get("cover_big") or item.get("cover_medium")
            if isinstance(cover, str) and cover:
                self._external_cover_cache[key] = cover
            results.append(
                {
                    "id": key,
                    "title": str(item.get("title") or "Unknown"),
                    "first-release-date": str(item.get("release_date") or ""),
                    "primary-type": "EP" if mapped == "ep" else mapped.title(),
                    "secondary-types": [],
                    "_cover_url": cover if isinstance(cover, str) and cover else None,
                    "_track_count": int(item.get("nb_tracks") or 0),
                    "_source": "deezer",
                }
            )
        deduped: list[dict] = []
        seen_titles: set[str] = set()
        for item in sorted(results, key=lambda item: item.get("first-release-date", "")):
            key = self._dedup_title(item.get("title", ""))
            if key and key in seen_titles:
                continue
            if key:
                seen_titles.add(key)
            deduped.append(item)
        return deduped

    def _get_itunes_release_groups(self, itunes_artist_id: str, release_type: str) -> list[dict]:
        if itunes_artist_id not in self._itunes_artist_albums_cache:
            try:
                response = self._get_session().get(
                    "https://itunes.apple.com/lookup",
                    params={"id": itunes_artist_id, "entity": "album", "limit": 100},
                    timeout=12,
                )
                response.raise_for_status()
                payload = response.json()
                collections = [
                    item for item in (payload.get("results", []) or [])
                    if item.get("wrapperType") == "collection"
                ]
                self._itunes_artist_albums_cache[itunes_artist_id] = collections
            except Exception as exc:
                LOGGER.debug("iTunes artist albums lookup failed for %s: %s", itunes_artist_id, exc)
                self._itunes_artist_albums_cache[itunes_artist_id] = []

        target = release_type.lower()
        results: list[dict] = []
        for item in self._itunes_artist_albums_cache.get(itunes_artist_id, []):
            collection_id = item.get("collectionId")
            title = str(item.get("collectionName") or "").strip()
            if not collection_id or not title:
                continue
            primary_type = self._classify_itunes_collection_type(title, int(item.get("trackCount") or 0))
            if primary_type.lower() != target:
                continue
            key = f"itunes:{collection_id}"
            artwork = item.get("artworkUrl100")
            cover = self._itunes_high_res_artwork_url(artwork) if isinstance(artwork, str) and artwork else None
            if cover:
                self._external_cover_cache[key] = cover
            clean_title = re.sub(r"\s*-\s*(Single|EP)$", "", title, flags=re.IGNORECASE).strip() or title
            results.append(
                {
                    "id": key,
                    "title": clean_title,
                    "first-release-date": str(item.get("releaseDate") or "")[:10],
                    "primary-type": primary_type,
                    "secondary-types": [],
                    "_cover_url": cover,
                    "_track_count": int(item.get("trackCount") or 0),
                    "_source": "itunes",
                }
            )
        deduped: list[dict] = []
        seen_titles: set[str] = set()
        for item in sorted(results, key=lambda item: item.get("first-release-date", "")):
            key = self._dedup_title(item.get("title", ""))
            if key and key in seen_titles:
                continue
            if key:
                seen_titles.add(key)
            deduped.append(item)
        return deduped

    def get_release_groups_for_artist(
        self,
        artist_id: str,
        release_type: str,
        fallback_ids: list[str] | None = None,
    ) -> list[dict]:
        """Return all release groups for an artist from MusicBrainz, Deezer, or iTunes."""
        if not artist_id:
            return []
        if artist_id.startswith("deezer:"):
            return self._get_deezer_release_groups(artist_id.split(":", 1)[1], release_type)
        if artist_id.startswith("itunes:"):
            return self._get_itunes_release_groups(artist_id.split(":", 1)[1], release_type)
        if artist_id.startswith("youtube:"):
            return []

        results: list[dict] = []
        offset = 0
        try:
            while True:
                data = self._mb_get(
                    "release-group",
                    {
                        "artist": artist_id,
                        "type": release_type,
                        "limit": 100,
                        "offset": offset,
                    },
                )
                batch = data.get("release-groups", [])
                results.extend(batch)
                if len(batch) < 100:
                    break
                offset += 100
        except Exception as exc:
            LOGGER.debug("MusicBrainz release-group lookup failed for %s: %s", artist_id, exc)

        if not results and fallback_ids:
            for fallback_id in fallback_ids:
                if not fallback_id:
                    continue
                fallback_results = self.get_release_groups_for_artist(fallback_id, release_type)
                if fallback_results:
                    return fallback_results

        deduped: list[dict] = []
        seen_titles: set[str] = set()
        for item in sorted(results, key=lambda item: item.get("first-release-date", "")):
            key = self._dedup_title(item.get("title", ""))
            if key and key in seen_titles:
                continue
            if key:
                seen_titles.add(key)
            deduped.append(item)
        return deduped

    def _get_deezer_album_tracks(self, deezer_album_id: str) -> list[dict]:
        try:
            response = self._get_session().get(
                f"https://api.deezer.com/album/{deezer_album_id}",
                timeout=12,
            )
            response.raise_for_status()
            album_data = response.json()
        except Exception as exc:
            LOGGER.debug("Deezer album tracks lookup failed for %s: %s", deezer_album_id, exc)
            return []

        cover = album_data.get("cover_xl") or album_data.get("cover_big") or album_data.get("cover_medium")
        if isinstance(cover, str) and cover:
            self._external_cover_cache[f"deezer:{deezer_album_id}"] = cover

        raw_tracks = (album_data.get("tracks") or {}).get("data", []) or []
        album_artist = (album_data.get("artist") or {}).get("name")
        release_title = album_data.get("title")
        release_date = album_data.get("release_date")
        total_tracks = len(raw_tracks) or None

        tracks: list[dict] = []
        for idx, track in enumerate(raw_tracks, start=1):
            duration_sec = track.get("duration")
            length_ms = int(duration_sec) * 1000 if isinstance(duration_sec, (int, float)) and duration_sec > 0 else None
            track_artist = (track.get("artist") or {}).get("name") or album_artist
            tracks.append(
                {
                    "position": int(track.get("track_position") or idx),
                    "number": str(track.get("track_position") or idx),
                    "title": str(track.get("title") or "Unknown"),
                    "length_ms": length_ms,
                    "recording_id": None,
                    "recording_disambiguation": None,
                    "isrc": track.get("isrc"),
                    "track_artist": track_artist,
                    "track_artist_sort": track_artist,
                    "track_artist_id": None,
                    "release_id": None,
                    "release_group_id": f"deezer:{deezer_album_id}",
                    "release_title": release_title,
                    "release_date": release_date,
                    "release_country": None,
                    "release_status": "Official",
                    "release_packaging": None,
                    "release_quality": None,
                    "album_artist": album_artist,
                    "album_artist_sort": album_artist,
                    "album_artist_id": None,
                    "release_group_type": str(album_data.get("record_type") or "Album").title(),
                    "release_group_secondary_types": [],
                    "barcode": album_data.get("upc"),
                    "asin": None,
                    "language": None,
                    "script": None,
                    "labels": [album_data["label"]] if album_data.get("label") else [],
                    "catalog_numbers": [],
                    "medium_position": int(track.get("disk_number") or 1),
                    "medium_total": None,
                    "medium_title": None,
                    "medium_format": "Digital Media",
                    "total_tracks": total_tracks,
                }
            )
        return tracks

    def _get_itunes_album_tracks(self, itunes_collection_id: str) -> list[dict]:
        try:
            response = self._get_session().get(
                "https://itunes.apple.com/lookup",
                params={"id": itunes_collection_id, "entity": "song", "limit": 200},
                timeout=12,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            LOGGER.debug("iTunes album tracks lookup failed for %s: %s", itunes_collection_id, exc)
            return []

        results = payload.get("results", []) or []
        collection = next((item for item in results if item.get("wrapperType") == "collection"), {})
        raw_tracks = [item for item in results if item.get("wrapperType") == "track"]

        artwork = collection.get("artworkUrl100")
        if isinstance(artwork, str) and artwork:
            self._external_cover_cache[f"itunes:{itunes_collection_id}"] = self._itunes_high_res_artwork_url(artwork)

        album_artist = collection.get("artistName")
        release_title = collection.get("collectionName")
        release_date = str(collection.get("releaseDate") or "")[:10] or None
        total_tracks = len(raw_tracks) or None

        tracks: list[dict] = []
        for idx, track in enumerate(raw_tracks, start=1):
            position = int(track.get("trackNumber") or idx)
            track_artist = track.get("artistName") or album_artist
            tracks.append(
                {
                    "position": position,
                    "number": str(position),
                    "title": str(track.get("trackName") or "Unknown"),
                    "length_ms": track.get("trackTimeMillis"),
                    "recording_id": None,
                    "recording_disambiguation": None,
                    "isrc": None,
                    "track_artist": track_artist,
                    "track_artist_sort": track_artist,
                    "track_artist_id": None,
                    "release_id": None,
                    "release_group_id": f"itunes:{itunes_collection_id}",
                    "release_title": release_title,
                    "release_date": release_date,
                    "release_country": track.get("country"),
                    "release_status": "Official",
                    "release_packaging": None,
                    "release_quality": None,
                    "album_artist": album_artist,
                    "album_artist_sort": album_artist,
                    "album_artist_id": None,
                    "release_group_type": "Album",
                    "release_group_secondary_types": [],
                    "barcode": None,
                    "asin": None,
                    "language": None,
                    "script": None,
                    "labels": [],
                    "catalog_numbers": [],
                    "medium_position": int(track.get("discNumber") or 1),
                    "medium_total": track.get("discCount"),
                    "medium_title": None,
                    "medium_format": "Digital Media",
                    "total_tracks": total_tracks,
                }
            )
        return tracks

    def get_tracks_from_release_group(self, release_group_id: str) -> list[dict]:
        """Load track information for the first release in a release group.

        The returned rows include enough release/recording metadata for MP3 ID3
        tagging: track number, total track count, release date, MusicBrainz
        recording ID, release ID, country, label and barcode when MusicBrainz
        provides them. Missing fields are left empty instead of blocking the
        download.
        """
        if not release_group_id:
            return []
        if release_group_id.startswith("deezer:"):
            return self._get_deezer_album_tracks(release_group_id.split(":", 1)[1])
        if release_group_id.startswith("itunes:"):
            return self._get_itunes_album_tracks(release_group_id.split(":", 1)[1])
        if release_group_id.startswith("youtube:"):
            return []

        releases_data = self._mb_get(
            "release",
            {
                "release-group": release_group_id,
                "inc": "media+recordings+labels+artist-credits+release-groups+isrcs",
                "limit": 5,
            },
        )
        releases = releases_data.get("releases", []) or []
        if not releases:
            return []

        # Prefer a release that already includes media tracks inline (avoids a second MB request)
        release_data = None
        for candidate in releases:
            cand_media = candidate.get("media", []) or []
            if any(m.get("tracks") for m in cand_media):
                release_data = candidate
                break

        if release_data is None:
            release_id = releases[0]["id"]
            release_data = self._mb_get(
                f"release/{release_id}",
                {"inc": "media+recordings+labels+artist-credits+release-groups+isrcs"},
            )
        else:
            release_id = release_data.get("id") or releases[0]["id"]

        label_names: list[str] = []
        catalog_numbers: list[str] = []
        for label_info in release_data.get("label-info", []) or []:
            label = label_info.get("label") or {}
            name = label.get("name")
            if name and name not in label_names:
                label_names.append(name)
            catalog_number = label_info.get("catalog-number")
            if catalog_number and catalog_number not in catalog_numbers:
                catalog_numbers.append(catalog_number)

        def credit_names(credits: list[dict] | None) -> str | None:
            names: list[str] = []
            for credit in credits or []:
                artist = credit.get("artist") or {}
                name = artist.get("name")
                if name:
                    names.append(name)
            return ", ".join(names) if names else None

        def credit_sort_names(credits: list[dict] | None) -> str | None:
            names: list[str] = []
            for credit in credits or []:
                artist = credit.get("artist") or {}
                name = artist.get("sort-name") or artist.get("name")
                if name:
                    names.append(name)
            return ", ".join(names) if names else None

        def first_artist_id(credits: list[dict] | None) -> str | None:
            for credit in credits or []:
                artist = credit.get("artist") or {}
                if artist.get("id"):
                    return artist.get("id")
            return None

        release_artist_credit = release_data.get("artist-credit") or []
        release_group = release_data.get("release-group") or {}
        text_representation = release_data.get("text-representation") or {}
        media = release_data.get("media", []) or []

        total_tracks = 0
        for medium in media:
            total_tracks += len(medium.get("tracks", []) or [])

        tracks: list[dict] = []

        for medium in release_data.get("media", []) or []:
            medium_position = medium.get("position")
            medium_title = medium.get("title")
            for track in medium.get("tracks", []) or []:
                recording = track.get("recording", {}) or {}
                length_ms = recording.get("length") or track.get("length")
                try:
                    position = int(track.get("position", len(tracks) + 1))
                except Exception:
                    position = len(tracks) + 1
                recording_credit = recording.get("artist-credit") or track.get("artist-credit") or release_artist_credit
                tracks.append(
                    {
                        "position": position,
                        "number": track.get("number") or str(position),
                        "title": track.get("title", recording.get("title", "Unknown")),
                        "length_ms": length_ms,
                        "recording_id": recording.get("id"),
                        "recording_disambiguation": recording.get("disambiguation"),
                        "isrc": (recording.get("isrcs") or [None])[0],
                        "track_artist": credit_names(recording_credit),
                        "track_artist_sort": credit_sort_names(recording_credit),
                        "track_artist_id": first_artist_id(recording_credit),
                        "release_id": release_id,
                        "release_group_id": release_group_id,
                        "release_title": release_data.get("title"),
                        "release_date": release_data.get("date"),
                        "release_country": release_data.get("country"),
                        "release_status": release_data.get("status"),
                        "release_packaging": release_data.get("packaging"),
                        "release_quality": release_data.get("quality"),
                        "album_artist": credit_names(release_artist_credit),
                        "album_artist_sort": credit_sort_names(release_artist_credit),
                        "album_artist_id": first_artist_id(release_artist_credit),
                        "release_group_type": release_group.get("primary-type"),
                        "release_group_secondary_types": release_group.get("secondary-types") or [],
                        "barcode": release_data.get("barcode"),
                        "asin": release_data.get("asin"),
                        "language": text_representation.get("language"),
                        "script": text_representation.get("script"),
                        "labels": label_names,
                        "catalog_numbers": catalog_numbers,
                        "medium_position": medium_position,
                        "medium_total": len(media) or None,
                        "medium_title": medium_title,
                        "medium_format": medium.get("format"),
                        "total_tracks": total_tracks or None,
                    }
                )
        return tracks

    def get_tracks_for_album(
        self,
        release_group_id: str | None,
        *,
        album_title: str = "",
        artist_name: str = "",
    ) -> list[dict]:
        """Load tracks for an album with automatic Deezer and iTunes fallbacks."""
        tracks: list[dict] = []
        if release_group_id:
            try:
                tracks = self.get_tracks_from_release_group(release_group_id)
            except Exception as exc:
                LOGGER.warning("Primary album track lookup failed for %s: %s", release_group_id, exc)
                tracks = []
        if tracks:
            return tracks

        title_q = str(album_title or "").strip()
        artist_q = str(artist_name or "").strip()
        if not title_q:
            return []

        # Fallback 1: Deezer album search -> tracks
        try:
            for item in self._search_deezer_albums(title_q, artist_q, limit=5):
                dz_id = str(item.get("id") or "")
                if dz_id.startswith("deezer:"):
                    tracks = self._get_deezer_album_tracks(dz_id.split(":", 1)[1])
                    if tracks:
                        return tracks
        except Exception as exc:
            LOGGER.debug("Deezer album fallback failed for %s - %s: %s", artist_q, title_q, exc)

        # Fallback 2: iTunes album search -> tracks
        try:
            for item in self._search_itunes_albums(title_q, artist_q, limit=5):
                it_id = str(item.get("id") or "")
                if it_id.startswith("itunes:"):
                    tracks = self._get_itunes_album_tracks(it_id.split(":", 1)[1])
                    if tracks:
                        return tracks
        except Exception as exc:
            LOGGER.debug("iTunes album fallback failed for %s - %s: %s", artist_q, title_q, exc)

        return []

    def get_cover_url(self, release_group_id: str) -> str | None:
        """Return a front-cover image URL for a release group.

        Cover Art Archive does not always expose artwork through the simple
        /release-group/<id>/front redirect. This method checks several stable
        endpoints: direct release-group image redirects, release-group JSON, and
        then the individual releases inside the group.
        """
        if not release_group_id:
            return None
        cached = self._external_cover_cache.get(release_group_id)
        if cached:
            return cached
        if release_group_id.startswith("deezer:"):
            album_id = release_group_id.split(":", 1)[1]
            try:
                response = self.session.get(f"https://api.deezer.com/album/{album_id}", timeout=15)
                if response.status_code == 200:
                    data = response.json()
                    cover = data.get("cover_xl") or data.get("cover_big") or data.get("cover_medium")
                    if isinstance(cover, str) and cover:
                        self._external_cover_cache[release_group_id] = cover
                        return cover
            except Exception as exc:
                LOGGER.debug("Deezer cover lookup failed for %s: %s", release_group_id, exc)
            return None
        if release_group_id.startswith("itunes:"):
            collection_id = release_group_id.split(":", 1)[1]
            try:
                response = self.session.get(
                    "https://itunes.apple.com/lookup",
                    params={"id": collection_id},
                    timeout=15,
                )
                if response.status_code == 200:
                    items = response.json().get("results", []) or []
                    if items:
                        artwork = items[0].get("artworkUrl100")
                        if isinstance(artwork, str) and artwork:
                            cover = self._itunes_high_res_artwork_url(artwork)
                            self._external_cover_cache[release_group_id] = cover
                            return cover
            except Exception as exc:
                LOGGER.debug("iTunes cover lookup failed for %s: %s", release_group_id, exc)
            return None
        if release_group_id.startswith("youtube:"):
            return None

        direct = self._cover_art_direct_url(f"release-group/{release_group_id}")
        if direct:
            return direct

        json_cover = self._cover_art_json_url(f"release-group/{release_group_id}")
        if json_cover:
            return json_cover

        try:
            releases_data = self._mb_get(
                "release",
                {
                    "release-group": release_group_id,
                    "limit": 12,
                },
            )
            releases = releases_data.get("releases", []) or []
            # Prefer official releases first, because bootlegs and promos often
            # have missing or misleading artwork.
            releases.sort(key=lambda item: 0 if item.get("status") == "Official" else 1)
            for release in releases[:12]:
                release_id = release.get("id")
                if not release_id:
                    continue
                release_cover = self.get_cover_url_for_release(release_id)
                if release_cover:
                    return release_cover
        except Exception as exc:
            LOGGER.debug("Release cover fallback failed for %s: %s", release_group_id, exc)
        return None

    def get_cover_url_for_release(self, release_id: str) -> str | None:
        """Return a front-cover image URL for a specific release."""
        return (
            self._cover_art_direct_url(f"release/{release_id}")
            or self._cover_art_json_url(f"release/{release_id}")
        )

    def _cover_art_direct_url(self, endpoint: str) -> str | None:
        for suffix in ("front-1200", "front-500", "front"):
            try:
                response = self.session.get(
                    f"https://coverartarchive.org/{endpoint}/{suffix}",
                    allow_redirects=True,
                    timeout=30,
                )
                content_type = response.headers.get("Content-Type", "").lower()
                if response.status_code == 200 and ("image" in content_type or response.url):
                    return response.url
            except Exception as exc:
                LOGGER.debug("Cover art direct lookup failed for %s/%s: %s", endpoint, suffix, exc)
        return None

    def _cover_art_json_url(self, endpoint: str) -> str | None:
        try:
            response = self.session.get(
                f"https://coverartarchive.org/{endpoint}",
                timeout=30,
            )
            if response.status_code != 200:
                return None
            payload = response.json()
            images = payload.get("images", []) or []
            if not images:
                return None

            def _image_score(image: dict) -> int:
                score = 0
                if image.get("front"):
                    score += 100
                if image.get("approved"):
                    score += 20
                if "Front" in (image.get("types") or []):
                    score += 20
                return score

            for image in sorted(images, key=_image_score, reverse=True):
                url = self._best_cover_url_from_image(image)
                if url:
                    return url
        except Exception as exc:
            LOGGER.debug("Cover art JSON lookup failed for %s: %s", endpoint, exc)
        return None

    def _best_cover_url_from_image(self, image: dict) -> str | None:
        thumbnails = image.get("thumbnails") or {}
        if isinstance(thumbnails, dict):
            for key in ("1200", "large", "500", "250", "small"):
                url = thumbnails.get(key)
                if url:
                    return url
        url = image.get("image")
        return url if isinstance(url, str) and url else None

    def get_album_cover_url(
        self,
        album_title: str,
        artist_name: str,
        release_group_id: str | None = None,
    ) -> str | None:
        """Return the best available album cover URL from reliable direct-image sources.

        The previous Google Images HTML scraping path often returned unusable or
        wrong artwork. This method uses sources that return direct artwork URLs
        with structured album and artist metadata: Cover Art Archive, Apple/iTunes
        Search API, and Deezer.
        """
        album = album_title.strip()
        artist = artist_name.strip()
        if not album:
            return None

        lookups = []
        if release_group_id:
            lookups.append(("coverartarchive", lambda: self.get_cover_url(release_group_id)))
        lookups.extend([
            ("itunes", lambda: self.get_itunes_album_cover_url(album, artist)),
            ("deezer", lambda: self.get_deezer_album_cover_url(album, artist)),
        ])

        for source_name, lookup in lookups:
            try:
                url = lookup()
                if url:
                    LOGGER.info("Album cover found via %s for %s - %s", source_name, artist, album)
                    return url
            except Exception as exc:
                LOGGER.debug("Album cover lookup via %s failed for %s - %s: %s", source_name, artist, album, exc)
        LOGGER.info("No album cover found for %s - %s", artist, album)
        return None

    def get_itunes_album_cover_url(self, album_title: str, artist_name: str) -> str | None:
        """Find album artwork through Apple's public iTunes Search API."""
        album = album_title.strip()
        artist = artist_name.strip()
        if not album:
            return None

        candidates: list[tuple[int, str]] = []
        terms = [f"{artist} {album}".strip(), album]
        countries = ("US", "GB", "IL", "CA", "AU")
        for term in terms:
            for country in countries:
                try:
                    response = self.session.get(
                        "https://itunes.apple.com/search",
                        params={
                            "term": term,
                            "media": "music",
                            "entity": "album",
                            "limit": 25,
                            "country": country,
                        },
                        timeout=20,
                    )
                    response.raise_for_status()
                    payload = response.json()
                    for result in payload.get("results", []) or []:
                        url = result.get("artworkUrl100")
                        if not isinstance(url, str) or not url:
                            continue
                        score = self._score_album_match(
                            result.get("collectionName", ""),
                            result.get("artistName", ""),
                            album,
                            artist,
                        )
                        if score <= 0:
                            continue
                        high_res = self._itunes_high_res_artwork_url(url)
                        candidates.append((score, high_res))
                except Exception as exc:
                    LOGGER.debug("iTunes cover lookup failed for %s - %s in %s: %s", artist, album, country, exc)

        for _score, url in sorted(candidates, key=lambda item: item[0], reverse=True):
            if self._validate_cover_image_url(url):
                return url
        return None

    def get_deezer_album_cover_url(self, album_title: str, artist_name: str) -> str | None:
        """Find album artwork through Deezer's public album search endpoint."""
        album = album_title.strip()
        artist = artist_name.strip()
        if not album:
            return None

        queries = [
            f'artist:"{artist}" album:"{album}"'.strip(),
            f"{artist} {album}".strip(),
            album,
        ]
        candidates: list[tuple[int, str]] = []
        for query in queries:
            try:
                response = self.session.get(
                    "https://api.deezer.com/search/album",
                    params={"q": query, "limit": 25},
                    timeout=20,
                )
                response.raise_for_status()
                payload = response.json()
                for result in payload.get("data", []) or []:
                    url = result.get("cover_xl") or result.get("cover_big") or result.get("cover_medium")
                    if not isinstance(url, str) or not url:
                        continue
                    result_artist = (result.get("artist") or {}).get("name", "")
                    score = self._score_album_match(
                        result.get("title", ""),
                        result_artist,
                        album,
                        artist,
                    )
                    if score <= 0:
                        continue
                    candidates.append((score, url))
            except Exception as exc:
                LOGGER.debug("Deezer cover lookup failed for %s - %s: %s", artist, album, exc)

        for _score, url in sorted(candidates, key=lambda item: item[0], reverse=True):
            if self._validate_cover_image_url(url):
                return url
        return None

    def _itunes_high_res_artwork_url(self, url: str) -> str:
        """Convert the 100x100 iTunes artwork URL to a larger cover URL."""
        return re.sub(r"/\d+x\d+bb\.(jpg|jpeg|png)$", r"/1200x1200bb.\1", url, flags=re.IGNORECASE)

    def _score_album_match(
        self,
        result_album: str,
        result_artist: str,
        target_album: str,
        target_artist: str,
    ) -> int:
        """Score an external artwork search result.

        The result is intentionally strict. Earlier versions accepted an exact
        album title even when the artist did not match. That can select another
        artist's album with the same name, for example a result named "Are You
        Alright?" that is not by Lovejoy. For iTunes and Deezer, if the source
        provides an artist name and the user supplied an artist, the artist must
        match before any artwork can be accepted.
        """
        album_norm = self._normalize_cover_text(target_album)
        artist_norm = self._normalize_cover_text(target_artist.split(",")[0])
        result_album_norm = self._normalize_cover_text(str(result_album))
        result_artist_norm = self._normalize_cover_text(str(result_artist))
        if not album_norm or not result_album_norm:
            return 0

        album_score = 0
        if result_album_norm == album_norm:
            album_score = 120
        elif album_norm in result_album_norm or result_album_norm in album_norm:
            # Accept suffixes like "Are You Alright? - EP", but do not accept
            # weak word-overlap matches for short/common album titles. A weak
            # match is how wrong covers can be accepted for albums with generic
            # names.
            album_score = 85
        else:
            return 0

        if album_score < 85:
            return 0

        artist_score = 0
        if artist_norm:
            if not result_artist_norm:
                return 0
            if result_artist_norm == artist_norm:
                artist_score = 100
            elif artist_norm in result_artist_norm or result_artist_norm in artist_norm:
                artist_score = 75
            else:
                artist_words = {word for word in artist_norm.split() if len(word) > 1}
                result_artist_words = {word for word in result_artist_norm.split() if len(word) > 1}
                overlap = len(artist_words & result_artist_words)
                if artist_words and overlap / max(len(artist_words), 1) >= 0.75:
                    artist_score = 55
            if artist_score < 75:
                return 0

        bad_words = ("karaoke", "tribute", "cover", "remix", "instrumental", "soundtrack")
        if any(word in result_album_norm for word in bad_words) and not any(word in album_norm for word in bad_words):
            return 0
        return album_score + artist_score

    def _normalize_cover_text(self, value: str) -> str:
        value = html.unescape(str(value or ""))
        value = unicodedata.normalize("NFKD", value)
        value = "".join(ch for ch in value if not unicodedata.combining(ch)).casefold()
        value = re.sub(r"\b(deluxe|expanded|remastered|anniversary|edition|explicit|clean|bonus tracks?)\b", " ", value)
        value = re.sub(r"[^\w]+", " ", value).replace("_", " ")
        return re.sub(r"\s+", " ", value).strip()


    def get_google_album_cover_url(self, album_title: str, artist_name: str) -> str | None:
        """Find a likely album cover through Google Images.

        This is used only for album-level artwork. It deliberately avoids YouTube
        thumbnails so one track thumbnail cannot become the cover for the whole
        album. Google does not provide a stable free unauthenticated Images API,
        so this method uses the public image-search page on a best-effort basis.
        If Google blocks or changes the page, the caller falls back to the normal
        MusicBrainz/Cover Art Archive flow.
        """
        album = album_title.strip()
        artist = artist_name.strip()
        if not album:
            return None

        query = f'{artist} {album} album cover'.strip()
        try:
            response = self.session.get(
                "https://www.google.com/search",
                params={"tbm": "isch", "q": query, "safe": "active", "hl": "en"},
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/124.0 Safari/537.36"
                    ),
                    "Accept-Language": "en-US,en;q=0.9",
                },
                timeout=20,
            )
            if response.status_code != 200:
                LOGGER.debug("Google cover lookup returned HTTP %s for %s", response.status_code, query)
                return None

            for candidate in self._extract_google_image_candidates(response.text):
                if not self._looks_like_album_cover_candidate(candidate):
                    continue
                if self._validate_cover_image_url(candidate):
                    return candidate
        except Exception as exc:
            LOGGER.debug("Google cover lookup failed for %s: %s", query, exc)
        return None

    def _extract_google_image_candidates(self, page_text: str) -> list[str]:
        """Extract external image URLs from a Google Images result page."""
        text = html.unescape(page_text)
        text = (
            text.replace("\\u003d", "=")
            .replace("\\u0026", "&")
            .replace("\\/", "/")
        )

        patterns = [
            r'\["(https?://[^"\\]+?)",\d{2,5},\d{2,5}\]',
            r'"ou":"(https?://[^"\\]+?)"',
            r'(https?://[^"\\<> ]+?\.(?:jpg|jpeg|png|webp)(?:\?[^"\\<> ]*)?)',
        ]

        urls: list[str] = []
        seen: set[str] = set()
        for pattern in patterns:
            for match in re.finditer(pattern, text, flags=re.IGNORECASE):
                url = match.group(1)
                url = url.replace("\\u003d", "=").replace("\\u0026", "&").replace("&amp;", "&")
                if url not in seen:
                    seen.add(url)
                    urls.append(url)
        return urls

    def _looks_like_album_cover_candidate(self, url: str) -> bool:
        """Reject Google thumbnails, icons, logos, and non-image-looking URLs."""
        try:
            parsed = urlparse(url)
            host = parsed.netloc.lower()
            path = parsed.path.lower()
        except Exception:
            return False

        blocked_hosts = (
            "google.",
            "gstatic.com",
            "googleusercontent.com",
            "youtube.com",
            "ytimg.com",
            "ggpht.com",
        )
        if any(blocked in host for blocked in blocked_hosts):
            return False
        if any(token in path for token in ("logo", "sprite", "icon", "avatar", "profile")):
            return False
        if path.endswith(".svg") or ".svg" in path:
            return False
        return url.startswith("http://") or url.startswith("https://")

    def _validate_cover_image_url(self, url: str) -> bool:
        """Check that a URL downloads as a square-ish usable image."""
        try:
            response = self.session.get(
                url,
                timeout=20,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/124.0 Safari/537.36"
                    ),
                    "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
                    "Referer": "https://www.google.com/",
                },
            )
            response.raise_for_status()
            content = response.content
            if len(content) < 4_000:
                return False

            from io import BytesIO
            from PIL import Image

            with Image.open(BytesIO(content)) as image:
                width, height = image.size
                if width < 250 or height < 250:
                    return False
                ratio = width / height if height else 99
                return 0.75 <= ratio <= 1.35
        except Exception as exc:
            LOGGER.debug("Google cover candidate rejected %s: %s", url, exc)
            return False

    def _looks_like_music_wikipedia(self, data: dict) -> bool:
        if not isinstance(data, dict):
            return False
        if str(data.get("type") or "").lower() == "disambiguation":
            return False
        text = f"{data.get('description') or ''} {data.get('extract') or ''}".lower()
        if not text.strip():
            return False
        music_keywords = (
            "singer", "rapper", "musician", "band", "songwriter", "musical",
            "album", "albums", "record", "records", "music", "vocalist",
            "guitarist", "drummer", "bassist", "pianist", "composer", "dj",
            "producer", "hip hop", "hip-hop", "rock", "pop", "jazz", "r&b",
            "indie", "folk", "metal", "punk", "electronic", "discography",
            "recording artist", "duo", "trio", "quartet", "orchestra",
        )
        return any(word in text for word in music_keywords)

    def _get_music_wikipedia_data(self, title: str) -> dict | None:
        clean_title = str(title or "").strip()
        if not clean_title:
            return None
        cache_key = clean_title.lower()
        if cache_key in self._wiki_cache:
            return self._wiki_cache[cache_key]

        candidates = [
            f"{clean_title} (musician)",
            f"{clean_title} (singer)",
            f"{clean_title} (rapper)",
            f"{clean_title} (band)",
            f"{clean_title} (musical group)",
            f"{clean_title} (DJ)",
            clean_title,
        ]
        seen: set[str] = set()
        for candidate in candidates:
            if candidate.lower() in seen:
                continue
            seen.add(candidate.lower())
            page_name = quote(candidate.replace(" ", "_"), safe="")
            try:
                response = self.session.get(
                    f"https://en.wikipedia.org/api/rest_v1/page/summary/{page_name}",
                    timeout=10,
                )
                if response.status_code != 200:
                    continue
                data = response.json()
                if self._looks_like_music_wikipedia(data):
                    self._wiki_cache[cache_key] = data
                    return data
            except Exception as exc:
                LOGGER.debug("Wikipedia summary lookup failed for %s: %s", candidate, exc)

        self._wiki_cache[cache_key] = None
        return None

    def get_wikipedia_image_url(self, title: str) -> str | None:
        """Return a music-verified Wikipedia/Wikimedia thumbnail for an artist or band."""
        data = self._get_music_wikipedia_data(title)
        if not data:
            return None
        for key in ("thumbnail", "originalimage"):
            image = data.get(key) or {}
            source = image.get("source")
            if source:
                return source
        return None

    def get_wikipedia_summary(self, title: str) -> str:
        """Return a short music-verified Wikipedia summary for the requested artist."""
        data = self._get_music_wikipedia_data(title)
        if not data:
            return "No description available."
        summary = str(data.get("extract") or "").strip()
        if not summary:
            return "No description available."
        return summary[:320] + ("..." if len(summary) > 320 else "")

