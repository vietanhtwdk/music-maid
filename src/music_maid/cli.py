import json
from datetime import datetime, timezone, timedelta

import click
import pycountry
from sqlalchemy.orm import Session

from music_maid import config
from music_maid.config import ensure_dirs
from music_maid.db.models import MBMatch, Playlist, Setting, Song
from music_maid.db.session import get_engine, get_session_factory, init_db
from music_maid.services.musicbrainz import MusicBrainzService
from music_maid.services.playlist_sync import sync_playlists
from music_maid.services.ytmusic import YTMusicService
from music_maid.utils.console import print_error, print_info, print_success, print_warning


def _get_session() -> Session:
    engine = get_engine(config.DB_PATH)
    init_db(engine)
    factory = get_session_factory(engine)
    return factory()


def _get_setting(session: Session, key: str) -> str:
    row = session.get(Setting, key)
    return row.value if row else config.DEFAULT_SETTINGS.get(key, "")


def _require_auth() -> YTMusicService:
    if not config.OAUTH_TOKEN_FILE.exists():
        raise click.ClickException(
            "Not authenticated. Run 'music-maid auth setup' first."
        )
    return YTMusicService(config.OAUTH_TOKEN_FILE)


@click.group()
def main() -> None:
    """music-maid: organize YouTube Music liked songs by artist country."""
    ensure_dirs()


# ---------------------------------------------------------------------------
# auth
# ---------------------------------------------------------------------------

@main.group()
def auth() -> None:
    """Manage YouTube Music authentication."""


@auth.command("setup")
@click.option("--client-id", prompt="Google OAuth client ID", help="OAuth 2.0 client ID.")
@click.option("--client-secret", prompt="Google OAuth client secret", hide_input=True, help="OAuth 2.0 client secret.")
def auth_setup(client_id: str, client_secret: str) -> None:
    """Authenticate with YouTube Music via OAuth."""
    print_info("Starting OAuth flow. A browser window will open...")
    try:
        YTMusicService.run_oauth_setup(client_id, client_secret, config.OAUTH_TOKEN_FILE)
        print_success(f"Token saved to {config.OAUTH_TOKEN_FILE}")
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc


# ---------------------------------------------------------------------------
# sync
# ---------------------------------------------------------------------------

@main.group()
def sync() -> None:
    """Sync data from YouTube Music and MusicBrainz."""


@sync.command("liked-songs")
@click.option("--limit", default=None, type=int, help="Max songs to fetch (default: all).")
@click.option("--force-refresh", is_flag=True, help="Re-fetch even if recently synced.")
def sync_liked_songs(limit: int | None, force_refresh: bool) -> None:
    """Fetch liked songs from YouTube Music and cache them."""
    session = _get_session()
    interval_hours = float(_get_setting(session, "refresh_interval_hours"))

    if not force_refresh:
        newest = session.query(Song.ytm_fetched_at).order_by(Song.ytm_fetched_at.desc()).first()
        if newest:
            age = datetime.now(timezone.utc) - newest[0].replace(tzinfo=timezone.utc)
            if age < timedelta(hours=interval_hours):
                print_info(
                    f"Songs fetched {int(age.total_seconds() // 3600)}h ago "
                    f"(refresh interval: {interval_hours}h). Use --force-refresh to override."
                )
                session.close()
                return

    ytmusic = _require_auth()
    print_info("Fetching liked songs from YouTube Music...")
    tracks = ytmusic.fetch_liked_songs(limit=limit)
    print_info(f"Got {len(tracks)} track(s). Saving to database...")

    now = datetime.now(timezone.utc)
    new_count = updated_count = 0
    for t in tracks:
        existing = session.get(Song, t["video_id"])
        if existing:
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
    session.close()
    print_success(f"Done. {new_count} new, {updated_count} updated.")


@sync.command("musicbrainz")
@click.option("--only-unmatched", is_flag=True, help="Retry only previously unmatched songs.")
@click.option("--threshold", default=None, type=float, help="Match confidence threshold (0.0–1.0).")
def sync_musicbrainz(only_unmatched: bool, threshold: float | None) -> None:
    """Match songs against MusicBrainz to resolve artist countries."""
    session = _get_session()
    stored_threshold = float(_get_setting(session, "mb_match_threshold"))
    effective_threshold = threshold if threshold is not None else stored_threshold

    query = session.query(Song)
    if only_unmatched:
        matched_ids = {m.video_id for m in session.query(MBMatch.video_id).filter_by(match_status="matched")}
        songs = [s for s in query.all() if s.video_id not in matched_ids]
    else:
        already_ids = {m.video_id for m in session.query(MBMatch.video_id)}
        songs = [s for s in query.all() if s.video_id not in already_ids]

    if not songs:
        print_info("No songs to process.")
        session.close()
        return

    print_info(f"Matching {len(songs)} song(s) via MusicBrainz (1 req/sec)...")
    mb = MusicBrainzService(threshold=effective_threshold)
    matched = unmatched = 0
    now = datetime.now(timezone.utc)

    for i, song in enumerate(songs, 1):
        artists = json.loads(song.artists_json)
        artist_display = ", ".join(a["name"] for a in artists if a.get("name")) or "?"
        print_info(f"[{i}/{len(songs)}] {song.title} — {artist_display}")

        rec_id, artist_id, artist_name, country_code, release_year, tags_json, confidence, status = (
            mb.find_recording_country(song.title, song.artists_json)
        )

        country_name: str | None = None
        if country_code:
            c = pycountry.countries.get(alpha_2=country_code)
            country_name = c.name if c else country_code

        existing = session.query(MBMatch).filter_by(video_id=song.video_id).first()
        if existing:
            existing.mb_recording_id = rec_id
            existing.mb_artist_id = artist_id
            existing.mb_artist_name = artist_name
            existing.country_code = country_code
            existing.country_name = country_name
            existing.release_year = release_year
            existing.tags_json = tags_json
            existing.match_confidence = confidence
            existing.match_status = status
            existing.matched_at = now
        else:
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

        if status == "matched":
            matched += 1
            country_display = f"{country_code} ({country_name})" if country_code else "no country"
            print_success(f"  Matched — confidence {confidence:.2f} — {country_display}")
        else:
            unmatched += 1
            print_warning(f"  Unmatched — confidence {confidence:.2f}")

        session.commit()

    session.close()
    print_success(f"Done. {matched} matched, {unmatched} unmatched.")


@sync.command("playlists")
@click.option(
    "--privacy",
    type=click.Choice(["PUBLIC", "PRIVATE", "UNLISTED"], case_sensitive=False),
    default=None,
    help="Playlist privacy setting.",
)
def sync_playlists_cmd(privacy: str | None) -> None:
    """Create or update YouTube Music playlists grouped by country."""
    session = _get_session()
    effective_privacy = (privacy or _get_setting(session, "default_privacy")).upper()
    ytmusic = _require_auth()
    sync_playlists(session, ytmusic, privacy=effective_privacy)
    session.close()


@sync.command("all")
@click.option("--limit", default=None, type=int, help="Max songs to fetch.")
@click.option(
    "--privacy",
    type=click.Choice(["PUBLIC", "PRIVATE", "UNLISTED"], case_sensitive=False),
    default=None,
)
@click.pass_context
def sync_all(ctx: click.Context, limit: int | None, privacy: str | None) -> None:
    """Run liked-songs → musicbrainz → playlists in sequence."""
    ctx.invoke(sync_liked_songs, limit=limit, force_refresh=False)
    ctx.invoke(sync_musicbrainz, only_unmatched=False, threshold=None)
    ctx.invoke(sync_playlists_cmd, privacy=privacy)


# ---------------------------------------------------------------------------
# status
# ---------------------------------------------------------------------------

@main.command()
def status() -> None:
    """Show a summary of the local database."""
    from rich.table import Table
    from music_maid.utils.console import console
    from music_maid.utils.country_flags import format_country, UNKNOWN_LABEL

    session = _get_session()

    total_songs = session.query(Song).count()
    total_matched = session.query(MBMatch).filter_by(match_status="matched").count()
    total_unmatched = session.query(MBMatch).filter_by(match_status="unmatched").count()
    total_pending = total_songs - session.query(MBMatch).count()
    total_playlists = session.query(Playlist).count()

    console.print(f"\n[bold]Songs:[/bold] {total_songs} total | "
                  f"[green]{total_matched} matched[/green] | "
                  f"[yellow]{total_unmatched} unmatched[/yellow] | "
                  f"[cyan]{total_pending} pending[/cyan]")
    console.print(f"[bold]Playlists:[/bold] {total_playlists}\n")

    rows = (
        session.query(MBMatch.country_code, MBMatch.country_name)
        .filter_by(match_status="matched")
        .all()
    )
    counts: dict[str, tuple[str, int]] = {}
    for code, name in rows:
        key = code or "UNKNOWN"
        label = format_country(code, name or code) if code else UNKNOWN_LABEL
        prev_label, prev_count = counts.get(key, (label, 0))
        counts[key] = (prev_label, prev_count + 1)

    if counts:
        table = Table(title="Country Breakdown (top 15)", show_lines=False)
        table.add_column("Country", style="bold")
        table.add_column("Songs", justify="right")
        for label, count in sorted(counts.values(), key=lambda x: -x[1])[:15]:
            table.add_row(label, str(count))
        console.print(table)

    session.close()


# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------

@main.group("config")
def config_cmd() -> None:
    """Read or write settings."""


@config_cmd.command("get")
@click.argument("key", required=False)
def config_get(key: str | None) -> None:
    """Print one or all settings."""
    session = _get_session()
    if key:
        val = _get_setting(session, key)
        if val:
            print_info(f"{key} = {val}")
        else:
            print_warning(f"Unknown key: {key}")
    else:
        for row in session.query(Setting).all():
            print_info(f"{row.key} = {row.value}")
    session.close()


@config_cmd.command("set")
@click.argument("key")
@click.argument("value")
def config_set(key: str, value: str) -> None:
    """Set a configuration value."""
    valid_keys = set(config.DEFAULT_SETTINGS.keys())
    if key not in valid_keys:
        raise click.ClickException(f"Unknown key '{key}'. Valid keys: {', '.join(sorted(valid_keys))}")
    session = _get_session()
    row = session.get(Setting, key)
    if row:
        row.value = value
    else:
        session.add(Setting(key=key, value=value))
    session.commit()
    session.close()
    print_success(f"{key} = {value}")
