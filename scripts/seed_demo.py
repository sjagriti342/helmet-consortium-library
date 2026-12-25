"""Seed demo catalog, Sierra records, and Helmet branches."""

from helmet_ils.config import AppConfig
from helmet_ils.database import Database


def main() -> None:
    cfg = AppConfig.from_env()
    db = Database(cfg.db_path)
    result = db.seed_demo_data()
    print(f"Database initialized at {cfg.db_path}: {result}")


if __name__ == "__main__":
    main()
