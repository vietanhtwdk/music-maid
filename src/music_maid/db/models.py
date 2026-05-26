from datetime import datetime
from sqlalchemy import String, Integer, Float, DateTime, Text, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Song(Base):
    __tablename__ = "songs"

    video_id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    artists_json: Mapped[str] = mapped_column(Text, nullable=False)
    album: Mapped[str | None] = mapped_column(String, nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ytm_fetched_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    mb_match: Mapped["MBMatch | None"] = relationship(
        "MBMatch", back_populates="song", uselist=False
    )
    playlist_songs: Mapped[list["PlaylistSong"]] = relationship(
        "PlaylistSong", back_populates="song"
    )


class MBMatch(Base):
    __tablename__ = "mb_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    video_id: Mapped[str] = mapped_column(
        String, ForeignKey("songs.video_id"), nullable=False, unique=True
    )
    mb_recording_id: Mapped[str | None] = mapped_column(String, nullable=True)
    mb_artist_id: Mapped[str | None] = mapped_column(String, nullable=True)
    mb_artist_name: Mapped[str | None] = mapped_column(String, nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    country_name: Mapped[str | None] = mapped_column(String, nullable=True)
    match_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    match_status: Mapped[str] = mapped_column(String, nullable=False)
    matched_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    release_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tags_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    song: Mapped["Song"] = relationship("Song", back_populates="mb_match")


class Playlist(Base):
    __tablename__ = "playlists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    country_code: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    ytm_playlist_id: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    playlist_songs: Mapped[list["PlaylistSong"]] = relationship(
        "PlaylistSong", back_populates="playlist"
    )


class PlaylistSong(Base):
    __tablename__ = "playlist_songs"
    __table_args__ = (UniqueConstraint("playlist_id", "video_id"),)

    playlist_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("playlists.id"), primary_key=True
    )
    video_id: Mapped[str] = mapped_column(
        String, ForeignKey("songs.video_id"), primary_key=True
    )

    playlist: Mapped["Playlist"] = relationship("Playlist", back_populates="playlist_songs")
    song: Mapped["Song"] = relationship("Song", back_populates="playlist_songs")


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(String, nullable=False)
