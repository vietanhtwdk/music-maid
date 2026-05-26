from datetime import datetime, timezone

from sqlalchemy.orm import Session

from music_maid.db.models import MBMatch, Playlist, PlaylistSong, Song
from music_maid.services.ytmusic import YTMusicService
from music_maid.utils.console import print_info, print_success, print_warning
from music_maid.utils.country_flags import UNKNOWN_CODE, UNKNOWN_LABEL, format_country


def _get_country_groups(session: Session) -> dict[str, tuple[str, list[str]]]:
    """Returns {country_code: (display_title, [video_ids])}."""
    rows = (
        session.query(MBMatch.country_code, MBMatch.country_name, Song.video_id)
        .join(Song, Song.video_id == MBMatch.video_id)
        .filter(MBMatch.match_status.in_(["matched", "unmatched"]))
        .all()
    )
    groups: dict[str, tuple[str, list[str]]] = {}
    for country_code, country_name, video_id in rows:
        code = country_code or UNKNOWN_CODE
        if code == UNKNOWN_CODE:
            title = UNKNOWN_LABEL
        else:
            title = format_country(code, country_name or code)
        if code not in groups:
            groups[code] = (title, [])
        groups[code][1].append(video_id)
    return groups


def sync_playlists(session: Session, ytmusic: YTMusicService, privacy: str = "PRIVATE") -> None:
    groups = _get_country_groups(session)
    if not groups:
        print_warning("No matched songs found. Run 'sync musicbrainz' first.")
        return

    print_info(f"Found {len(groups)} country group(s) to sync.")

    for country_code, (title, video_ids) in groups.items():
        playlist = session.query(Playlist).filter_by(country_code=country_code).first()

        if playlist is None:
            print_info(f"Creating playlist: {title}")
            ytm_id = ytmusic.create_country_playlist(
                title=title,
                description=f"Auto-managed by music-maid — {title}",
                privacy=privacy,
            )
            playlist = Playlist(
                country_code=country_code,
                ytm_playlist_id=ytm_id,
                title=title,
                last_synced_at=datetime.now(timezone.utc),
            )
            session.add(playlist)
            session.flush()

        already_added = {
            ps.video_id
            for ps in session.query(PlaylistSong).filter_by(playlist_id=playlist.id).all()
        }
        new_ids = [v for v in video_ids if v not in already_added]

        if new_ids:
            print_info(f"Adding {len(new_ids)} song(s) to '{title}'.")
            ytmusic.add_songs_to_playlist(playlist.ytm_playlist_id, new_ids)
            for vid in new_ids:
                session.add(PlaylistSong(playlist_id=playlist.id, video_id=vid))
        else:
            print_info(f"'{title}' is up to date ({len(video_ids)} song(s)).")

        playlist.last_synced_at = datetime.now(timezone.utc)

    session.commit()
    print_success("Playlist sync complete.")
