# music-maid

Automatically organizes your YouTube Music liked songs into country-based playlists using MusicBrainz metadata.

## How it works

1. Fetches your liked songs from YouTube Music
2. Matches each song against MusicBrainz to identify the artist's country of origin
3. Creates YouTube Music playlists grouped by country (e.g. "🇻🇳 Vietnam", "🇺🇸 United States")
4. Caches everything locally in SQLite — re-runs only add new songs

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- A Google Cloud project with the **YouTube Data API v3** enabled and an OAuth 2.0 client ID (Desktop app type)

## Installation

```bash
git clone https://github.com/vietanhtwdk/music-maid
cd music-maid
uv venv && uv pip install -e .
```

Or install as a tool:

```bash
uv tool install .
```

## Usage

### 1. Authenticate

Get your OAuth 2.0 client ID and secret from [Google Cloud Console](https://console.cloud.google.com/):

- Enable YouTube Data API v3
- Create credentials → OAuth 2.0 Client ID → Desktop app

```bash
music-maid auth setup
# Enter client ID and secret when prompted — a browser window opens for Google sign-in
```

### 2. Sync liked songs

```bash
music-maid sync liked-songs                  # fetch all liked songs
music-maid sync liked-songs --limit 50       # test with 50 songs
music-maid sync liked-songs --force-refresh  # re-fetch even if recently synced
```

### 3. Match via MusicBrainz

Slow by design: MusicBrainz allows 1 request/second (~20 songs/min).

```bash
music-maid sync musicbrainz                    # process all unprocessed songs
music-maid sync musicbrainz --only-unmatched   # retry previously unmatched only
music-maid sync musicbrainz --threshold 0.7    # stricter matching confidence
```

### 4. Create playlists

```bash
music-maid sync playlists                  # PRIVATE by default
music-maid sync playlists --privacy PUBLIC
```

Unmatched songs are placed in a "❓ Unknown" playlist.

### 5. Run everything at once

```bash
music-maid sync all
music-maid sync all --limit 100 --privacy PRIVATE
```

### Check status

```bash
music-maid status
```

### Configure

```bash
music-maid config get                              # show all settings
music-maid config set refresh_interval_hours 48
music-maid config set mb_match_threshold 0.7
music-maid config set default_privacy PUBLIC
```

| Key | Default | Description |
| --- | --- | --- |
| `refresh_interval_hours` | `24` | Hours before liked-songs re-fetch is allowed |
| `mb_match_threshold` | `0.65` | Minimum confidence (0–1) to accept a MusicBrainz match |
| `default_privacy` | `PRIVATE` | Playlist privacy: `PUBLIC`, `PRIVATE`, or `UNLISTED` |

## Data storage

- Token: `~/.config/music-maid/oauth_token.json`
- Database: `~/.local/share/music-maid/music_maid.db`
