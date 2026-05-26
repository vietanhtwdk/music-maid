import json
import time

import musicbrainzngs
from rapidfuzz import fuzz

from music_maid.config import MB_USER_AGENT_APP, MB_USER_AGENT_VERSION, MB_USER_AGENT_CONTACT


class MusicBrainzService:
    def __init__(self, threshold: float = 0.65) -> None:
        musicbrainzngs.set_useragent(
            MB_USER_AGENT_APP, MB_USER_AGENT_VERSION, MB_USER_AGENT_CONTACT
        )
        musicbrainzngs.set_rate_limit(True, 1)
        self.threshold = threshold

    def find_recording_country(
        self, title: str, artists_json: str
    ) -> tuple[str | None, str | None, str | None, str | None, int | None, str | None, float, str]:
        """
        Returns (recording_id, artist_id, artist_name, country_code,
                 release_year, tags_json, confidence, match_status).
        """
        artists = json.loads(artists_json)
        artist_names = [a["name"] for a in artists if a.get("name")]

        best_recording_id = None
        best_artist_id = None
        best_artist_name = None
        best_confidence = 0.0
        best_release_year: int | None = None

        for artist_name in artist_names or [""]:
            recording_id, artist_id, artist_name_mb, confidence, release_year = (
                self._search_best_recording(title, artist_name)
            )
            if confidence > best_confidence:
                best_confidence = confidence
                best_recording_id = recording_id
                best_artist_id = artist_id
                best_artist_name = artist_name_mb
                best_release_year = release_year

        if best_confidence < self.threshold or not best_artist_id:
            return (
                best_recording_id, best_artist_id, best_artist_name,
                None, best_release_year, None, best_confidence, "unmatched",
            )

        country_code, tags_json = self._get_artist_country(best_artist_id)
        return (
            best_recording_id, best_artist_id, best_artist_name,
            country_code, best_release_year, tags_json, best_confidence, "matched",
        )

    def _search_best_recording(
        self, title: str, artist: str
    ) -> tuple[str | None, str | None, str | None, float, int | None]:
        try:
            result = musicbrainzngs.search_recordings(
                recording=title, artist=artist, limit=5
            )
        except musicbrainzngs.NetworkError:
            time.sleep(2)
            return None, None, None, 0.0, None
        except musicbrainzngs.ResponseError:
            return None, None, None, 0.0, None

        recordings = result.get("recording-list", [])
        best_id = None
        best_artist_id = None
        best_artist_name = None
        best_score = 0.0
        best_year: int | None = None

        for rec in recordings:
            mb_score = int(rec.get("ext:score", 0))
            if mb_score < 50:
                continue
            rec_title = rec.get("title", "")
            credits = rec.get("artist-credit", [])
            rec_artist = ""
            rec_artist_id = None
            for credit in credits:
                if isinstance(credit, dict) and "artist" in credit:
                    rec_artist = credit["artist"].get("name", "")
                    rec_artist_id = credit["artist"].get("id")
                    break

            title_ratio = fuzz.token_sort_ratio(title.lower(), rec_title.lower()) / 100.0
            artist_ratio = fuzz.token_sort_ratio(artist.lower(), rec_artist.lower()) / 100.0 if artist else 0.5
            confidence = (title_ratio + artist_ratio) / 2.0

            if confidence > best_score:
                best_score = confidence
                best_id = rec.get("id")
                best_artist_id = rec_artist_id
                best_artist_name = rec_artist
                raw_date = rec.get("first-release-date", "")
                best_year = int(raw_date[:4]) if raw_date and raw_date[:4].isdigit() else None

        return best_id, best_artist_id, best_artist_name, best_score, best_year

    def _get_artist_country(self, mb_artist_id: str) -> tuple[str | None, str | None]:
        try:
            result = musicbrainzngs.get_artist_by_id(
                mb_artist_id, includes=["area-rels", "tags"]
            )
        except (musicbrainzngs.NetworkError, musicbrainzngs.ResponseError):
            return None, None

        artist = result.get("artist", {})

        country_code = artist.get("country")
        if not country_code:
            area = artist.get("area", {})
            codes = area.get("iso-3166-1-code-list", [])
            if codes:
                country_code = codes[0]

        tag_list = artist.get("tag-list", [])
        tags = [t["name"] for t in tag_list if t.get("name")]
        tags_json = json.dumps(tags) if tags else None

        return country_code, tags_json
