import json
import pycountry
from datetime import datetime, timezone
from typing import Any

from mcp.server.fastmcp import FastMCP

from music_maid import config
from music_maid import cases as case_runner
from music_maid.config import ensure_dirs
from music_maid.db.models import MBMatch, Playlist, PlaylistSong, Song
from music_maid.db.session import get_engine, get_session_factory, init_db
from music_maid.services.musicbrainz import MusicBrainzService
from music_maid.services.ytmusic import YTMusicService
from music_maid.utils.country_flags import UNKNOWN_CODE, code_to_flag

mcp = FastMCP("music-maid")


def _get_session():
    engine = get_engine(config.DB_PATH)
    init_db(engine)
    return get_session_factory(engine)()


def _require_ytmusic() -> YTMusicService:
    if not config.OAUTH_TOKEN_FILE.exists():
        raise RuntimeError("Not authenticated. Run 'music-maid auth setup' first.")
    return YTMusicService(config.OAUTH_TOKEN_FILE)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@mcp.tool()
def get_library_summary() -> dict:
    """Return total songs, matched/unmatched counts, and top 10 countries."""
    session = _get_session()
    try:
        total = session.query(Song).count()
        matched = session.query(MBMatch).filter_by(match_status="matched").count()
        unmatched = session.query(MBMatch).filter_by(match_status="unmatched").count()
        pending = total - session.query(MBMatch).count()

        rows = (
            session.query(MBMatch.country_code, MBMatch.country_name)
            .filter_by(match_status="matched")
            .all()
        )
        counts: dict[str, dict] = {}
        for code, name in rows:
            key = code or UNKNOWN_CODE
            if key not in counts:
                counts[key] = {
                    "country_code": key,
                    "country_name": name or "Unknown",
                    "flag": code_to_flag(code) if code and len(code) == 2 else "?",
                    "song_count": 0,
                }
            counts[key]["song_count"] += 1

        top_countries = sorted(counts.values(), key=lambda x: -x["song_count"])[:10]
        return {
            "total_songs": total,
            "matched": matched,
            "unmatched": unmatched,
            "pending_match": pending,
            "top_countries": top_countries,
        }
    finally:
        session.close()


@mcp.tool()
def list_songs(
    artist: str | None = None,
    country: str | None = None,
    album: str | None = None,
    unmatched_only: bool = False,
    limit: int = 100,
) -> list[dict]:
    """List songs with optional filters. Returns video_id, title, artist, album, country, match_status."""
    session = _get_session()
    try:
        query = session.query(Song).outerjoin(MBMatch, MBMatch.video_id == Song.video_id)
        if unmatched_only:
            query = query.filter(MBMatch.match_status == "unmatched")
        if album:
            query = query.filter(Song.album.ilike(f"%{album}%"))
        if country:
            query = query.filter(MBMatch.country_code == country.upper())
        if artist:
            query = query.filter(Song.artists_json.ilike(f"%{artist}%"))

        result = []
        for s in query.limit(limit).all():
            artists = json.loads(s.artists_json)
            mb = s.mb_match
            result.append({
                "video_id": s.video_id,
                "title": s.title,
                "artist": artists[0]["name"] if artists else "",
                "album": s.album,
                "country_code": mb.country_code if mb else None,
                "country_name": mb.country_name if mb else None,
                "match_status": mb.match_status if mb else "pending",
            })
        return result
    finally:
        session.close()


@mcp.tool()
def get_artists(min_songs: int = 1) -> list[dict]:
    """Return all artists with their song count, sorted descending. Use min_songs to filter."""
    session = _get_session()
    try:
        counts: dict[str, int] = {}
        for (artists_json,) in session.query(Song.artists_json).all():
            try:
                artists = json.loads(artists_json)
                name = artists[0]["name"] if artists else "Unknown"
            except Exception:
                name = "Unknown"
            counts[name] = counts.get(name, 0) + 1
        return [
            {"artist_name": name, "song_count": count}
            for name, count in sorted(counts.items(), key=lambda x: -x[1])
            if count >= min_songs
        ]
    finally:
        session.close()


@mcp.tool()
def get_countries() -> list[dict]:
    """Return all countries with song counts, sorted descending. Requires MusicBrainz sync."""
    session = _get_session()
    try:
        rows = (
            session.query(MBMatch.country_code, MBMatch.country_name)
            .filter_by(match_status="matched")
            .all()
        )
        counts: dict[str, dict] = {}
        for code, name in rows:
            key = code or UNKNOWN_CODE
            if key not in counts:
                counts[key] = {
                    "country_code": key,
                    "country_name": name or "Unknown",
                    "flag": code_to_flag(code) if code and len(code) == 2 else "?",
                    "song_count": 0,
                }
            counts[key]["song_count"] += 1
        return sorted(counts.values(), key=lambda x: -x["song_count"])
    finally:
        session.close()


@mcp.tool()
def create_playlist(
    title: str,
    description: str,
    video_ids: list[str],
    privacy: str = "PRIVATE",
) -> dict:
    """Create a YouTube Music playlist with the given songs. Returns playlist_id and songs_added count."""
    ytmusic = _require_ytmusic()
    session = _get_session()
    try:
        ytm_id = ytmusic.create_country_playlist(title, description, privacy=privacy.upper())
        ytmusic.add_songs_to_playlist(ytm_id, video_ids)

        playlist = Playlist(
            country_code=f"manual:{title[:240]}",
            ytm_playlist_id=ytm_id,
            title=title,
            last_synced_at=datetime.now(timezone.utc),
        )
        session.add(playlist)
        session.flush()
        for vid in video_ids:
            session.add(PlaylistSong(playlist_id=playlist.id, video_id=vid))
        session.commit()
        return {"playlist_id": ytm_id, "title": title, "songs_added": len(video_ids)}
    finally:
        session.close()


@mcp.tool()
def sync_liked_songs(limit: int | None = None, force: bool = False) -> dict:
    """Fetch liked songs from YouTube Music into the local DB. Returns new/updated/total counts."""
    ensure_dirs()
    ytmusic = _require_ytmusic()
    session = _get_session()
    try:
        tracks = ytmusic.fetch_liked_songs(limit=limit)
        now = datetime.now(timezone.utc)
        new_count = updated_count = 0
        for t in tracks:
            existing = session.get(Song, t["video_id"])
            if existing:
                if force:
                    existing.title = t["title"]
                    existing.artists_json = t["artists_json"]
                    existing.album = t["album"]
                    existing.duration_seconds = t["duration_seconds"]
                    existing.ytm_fetched_at = now
                    updated_count += 1
            else:
                session.add(Song(
                    video_id=t["video_id"],
                    title=t["title"],
                    artists_json=t["artists_json"],
                    album=t["album"],
                    duration_seconds=t["duration_seconds"],
                    ytm_fetched_at=now,
                ))
                new_count += 1
        session.commit()
        return {"new": new_count, "updated": updated_count, "total": len(tracks)}
    finally:
        session.close()


@mcp.tool()
def match_musicbrainz(limit: int = 50) -> dict:
    """Match up to N unprocessed songs against MusicBrainz. Returns matched/unmatched/processed counts."""
    session = _get_session()
    try:
        already_ids = {m.video_id for m in session.query(MBMatch.video_id)}
        songs = session.query(Song).filter(~Song.video_id.in_(already_ids)).limit(limit).all()
        if not songs:
            return {"matched": 0, "unmatched": 0, "processed": 0}

        mb = MusicBrainzService()
        matched = unmatched = 0
        now = datetime.now(timezone.utc)

        for song in songs:
            rec_id, artist_id, artist_name, country_code, release_year, tags_json, confidence, status = (
                mb.find_recording_country(song.title, song.artists_json)
            )
            country_name = None
            if country_code:
                c = pycountry.countries.get(alpha_2=country_code)
                country_name = c.name if c else country_code

            session.add(MBMatch(
                video_id=song.video_id,
                mb_recording_id=rec_id,
                mb_artist_id=artist_id,
                mb_artist_name=artist_name,
                country_code=country_code,
                country_name=country_name,
                release_year=release_year,
                tags_json=tags_json,
                match_confidence=confidence,
                match_status=status,
                matched_at=now,
            ))
            matched += status == "matched"
            unmatched += status != "matched"
            session.commit()

        return {"matched": matched, "unmatched": unmatched, "processed": len(songs)}
    finally:
        session.close()


@mcp.tool()
def list_cases() -> list[dict]:
    """List all available YAML grouping cases from the cases/ directory."""
    return case_runner.list_cases()


@mcp.tool()
def run_case(case_name: str, options: dict[str, Any] | None = None) -> dict:
    """
    Execute a pluggable grouping case by name to create/update playlists.
    Options can override: min_songs (int), privacy (str).
    Use list_cases() to see available cases.
    """
    ytmusic = _require_ytmusic()
    session = _get_session()
    try:
        return case_runner.run_case(case_name, session, ytmusic, options or {})
    finally:
        session.close()


def main() -> None:
    ensure_dirs()
    mcp.run()
