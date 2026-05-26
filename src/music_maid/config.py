from pathlib import Path
import platformdirs

APP_NAME = "music-maid"

CONFIG_DIR = Path(platformdirs.user_config_dir(APP_NAME))
DATA_DIR = Path(platformdirs.user_data_dir(APP_NAME))

OAUTH_TOKEN_FILE = CONFIG_DIR / "oauth_token.json"
DB_PATH = DATA_DIR / "music_maid.db"

MB_USER_AGENT_APP = "music-maid"
MB_USER_AGENT_VERSION = "0.1.0"
MB_USER_AGENT_CONTACT = "https://github.com/vietanhtwdk/music-maid"

DEFAULT_SETTINGS = {
    "refresh_interval_hours": "24",
    "mb_match_threshold": "0.65",
    "default_privacy": "PRIVATE",
}


def ensure_dirs() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
