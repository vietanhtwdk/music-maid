# music-maid Agent Guide

This guide is for AI agents connecting to the `music-maid` MCP server. It explains every available tool, common workflows, and how to write new grouping cases.

## Starting the MCP server

```bash
music-maid-mcp
```

Add to Claude Desktop (`~/.config/claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "music-maid": {
      "command": "music-maid-mcp"
    }
  }
}
```

Authentication must be done first via the CLI: `music-maid auth setup`.

---

## Available Tools

### `get_library_summary()`

Returns an overview of the local library. Call this first to understand the current state.

**Returns:** `{total_songs, matched, unmatched, pending_match, top_countries[]}`

**Requires:** Nothing (works on empty DB).

---

### `list_songs(artist?, country?, album?, unmatched_only?, limit?)`

Query songs from the local database with optional filters.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `artist` | string | — | Filter by artist name (partial, case-insensitive) |
| `country` | string | — | Filter by ISO 3166-1 alpha-2 code (e.g. `"US"`, `"VN"`) |
| `album` | string | — | Filter by album name (partial, case-insensitive) |
| `unmatched_only` | bool | `false` | Only return songs with no MusicBrainz match |
| `limit` | int | `100` | Max results |

**Returns:** `[{video_id, title, artist, album, country_code, country_name, match_status}]`

---

### `get_artists(min_songs?)`

List all artists in the library sorted by song count.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `min_songs` | int | `1` | Only return artists with at least this many songs |

**Returns:** `[{artist_name, song_count}]`

---

### `get_countries()`

List all countries represented in the library (requires MusicBrainz sync).

**Returns:** `[{country_code, country_name, flag, song_count}]`

---

### `create_playlist(title, description, video_ids, privacy?)`

Create a YouTube Music playlist from a list of video IDs.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `title` | string | — | Playlist title |
| `description` | string | — | Playlist description |
| `video_ids` | string[] | — | List of YouTube video IDs |
| `privacy` | string | `"PRIVATE"` | `PRIVATE`, `PUBLIC`, or `UNLISTED` |

**Returns:** `{playlist_id, title, songs_added}`

**Requires:** Authentication (`music-maid auth setup`).

---

### `sync_liked_songs(limit?, force?)`

Fetch liked songs from YouTube Music into the local database.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `limit` | int | — | Max songs to fetch (fetches all if omitted) |
| `force` | bool | `false` | Re-fetch and update even if song already exists |

**Returns:** `{new, updated, total}`

**Requires:** Authentication.

---

### `match_musicbrainz(limit?)`

Match unprocessed songs against MusicBrainz to resolve artist country, release year, and genre tags. Rate-limited to 1 request/second — expect ~1 minute per 60 songs.

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `limit` | int | `50` | Max songs to process in this call |

**Returns:** `{matched, unmatched, processed}`

Call repeatedly until `processed == 0` to fully match the library.

---

### `list_cases()`

List all available YAML grouping cases from the `cases/` directory.

**Returns:** `[{name, description, parameters}]`

---

### `run_case(case_name, options?)`

Execute a grouping case to create/update playlists automatically.

| Parameter | Type | Description |
| --- | --- | --- |
| `case_name` | string | Name of the case (matches YAML filename without `.yaml`) |
| `options` | object | Override `min_songs` (int) or `privacy` (string) |

**Returns:** `{case, playlists_created, playlists_updated, songs_added, groups_skipped}`

**Requires:** Authentication + liked-songs synced. Some cases also require MusicBrainz sync.

---

## Example Workflows

### Organize everything by country

```
1. sync_liked_songs()                    # fetch all liked songs
2. match_musicbrainz(limit=100)          # repeat until processed == 0
3. run_case("by_country")               # create country playlists
```

### Create artist playlists for artists with 3+ songs

```
1. get_artists(min_songs=3)             # preview what you'll get
2. run_case("by_artist", {"min_songs": 3})
```

### Explore and build a custom playlist

```
1. get_library_summary()                # understand the library
2. list_songs(country="JP", limit=50)  # find Japanese songs
3. create_playlist(
       title="🇯🇵 Japanese Favourites",
       description="...",
       video_ids=[...],                 # video_ids from step 2
   )
```

### Genre playlists from scratch

```
1. sync_liked_songs()
2. match_musicbrainz(limit=100)         # repeat — also fetches tags
3. run_case("by_genre")
```

### Decade playlists

```
1. match_musicbrainz(limit=100)         # fetches release_year from MB
2. run_case("by_decade")
```

---

## Writing a New YAML Case

Cases are YAML files in the `cases/` directory. No Python code needed.

### Step 1 — Copy the template

```bash
cp cases/_template.yaml cases/my_case.yaml
```

### Step 2 — Fill in the fields

```yaml
name: my_case          # must match filename without .yaml
version: "1.0"
description: "What this case does"
grouping:
  strategy: primary_artist   # see strategies below
  min_songs: 2
  max_playlists: 50
  playlist_title: "🎤 {key}"
  playlist_description: "Songs by {key}"
  privacy: PRIVATE
```

### Step 3 — Verify it loads

```bash
python -c "from music_maid.cases import list_cases; print(list_cases())"
# or via MCP:
list_cases()
```

### Step 4 — Run it

```bash
music-maid run-case my_case
# or via MCP:
run_case("my_case")
```

---

## YAML Schema Reference

### Top-level fields

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `name` | string | Yes | Must match filename (no `.yaml`) |
| `version` | string | No | Schema version, default `"1.0"` |
| `description` | string | No | Human-readable description |
| `grouping` | object | Yes | Grouping configuration |

### `grouping` fields

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `strategy` | string | — | **Required.** See strategies below |
| `tag_key` | string | — | Only for `strategy: tag`. Label to identify this case |
| `min_songs` | int | `1` | Skip groups with fewer songs than this |
| `max_playlists` | int | `100` | Cap on playlists created (largest groups first) |
| `playlist_title` | string | `"{key}"` | Title template. `{key}` = group value |
| `playlist_description` | string | `"Auto-generated by music-maid"` | Description template |
| `privacy` | string | `"PRIVATE"` | `PRIVATE`, `PUBLIC`, or `UNLISTED` |

### Strategies

| Strategy | Groups by | Requires |
| --- | --- | --- |
| `primary_artist` | First listed artist on each song | Liked-songs sync |
| `album` | Album name from YouTube Music | Liked-songs sync |
| `country` | Artist country from MusicBrainz | MusicBrainz sync |
| `decade` | Release decade (e.g. `1990s`) | MusicBrainz sync |
| `tag` | First MusicBrainz genre tag | MusicBrainz sync |

### `{key}` values by strategy

| Strategy | `{key}` example |
| --- | --- |
| `primary_artist` | `Radiohead` |
| `album` | `OK Computer` |
| `country` | `GB:United Kingdom` |
| `decade` | `1990s` |
| `tag` | `alternative rock` |
