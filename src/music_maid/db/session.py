from pathlib import Path
from sqlalchemy import create_engine, Engine, text
from sqlalchemy.orm import sessionmaker, Session

from music_maid.db.models import Base, Setting
from music_maid.config import DEFAULT_SETTINGS


def get_engine(db_path: Path) -> Engine:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{db_path}", echo=False)


def init_db(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    # Migrate existing DBs: add columns introduced after initial schema
    with engine.connect() as conn:
        for ddl in [
            "ALTER TABLE mb_matches ADD COLUMN release_year INTEGER",
            "ALTER TABLE mb_matches ADD COLUMN tags_json TEXT",
        ]:
            try:
                conn.execute(text(ddl))
                conn.commit()
            except Exception:
                pass  # column already exists — OperationalError is expected on re-runs
    with Session(engine) as session:
        for key, value in DEFAULT_SETTINGS.items():
            if not session.get(Setting, key):
                session.add(Setting(key=key, value=value))
        session.commit()


def get_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine)
