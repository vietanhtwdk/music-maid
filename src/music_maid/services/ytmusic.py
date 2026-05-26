import json
from pathlib import Path

from ytmusicapi import YTMusic


class YTMusicService:
    def __init__(self, oauth_token_path: Path) -> None:
        self._token_path = oauth_token_path
        self._client = YTMusic(str(oauth_token_path))

    def fetch_liked_songs(self, limit: int | None = None) -> list[dict]:
        raw = self._client.get_liked_songs(limit=limit or 10000)
        tracks = raw.get("tracks", [])
        result = []
        for t in tracks:
            video_id = t.get("videoId")
            if not video_id:
                continue
            artists = [
                {"name": a.get("name", ""), "id": a.get("id")}
                for a in (t.get("artists") or [])
            ]
            result.append({
                "video_id": video_id,
                "title": t.get("title", ""),
                "artists_json": json.dumps(artists),
                "album": (t.get("album") or {}).get("name"),
                "duration_seconds": t.get("duration_seconds"),
            })
        return result

    def get_existing_playlists(self) -> dict[str, str]:
        playlists = self._client.get_library_playlists(limit=100)
        return {p["title"]: p["playlistId"] for p in playlists}

    def create_country_playlist(self, title: str, description: str, privacy: str = "PRIVATE") -> str:
        playlist_id = self._client.create_playlist(title, description, privacy_status=privacy)
        return playlist_id

    def add_songs_to_playlist(self, playlist_id: str, video_ids: list[str]) -> None:
        for i in range(0, len(video_ids), 50):
            batch = video_ids[i:i + 50]
            self._client.add_playlist_items(playlist_id, batch, duplicates=False)

    @staticmethod
    def run_oauth_setup(client_id: str, client_secret: str, token_path: Path) -> None:
        """
        Runs the interactive OAuth flow and saves the token file.
        Requires a Google Cloud OAuth 2.0 client ID/secret with the YouTube Data API v3 enabled.
        """
        token_path.parent.mkdir(parents=True, exist_ok=True)
        YTMusic.setup_oauth(
            filepath=str(token_path),
            client_id=client_id,
            client_secret=client_secret,
            open_browser=True,
        )
