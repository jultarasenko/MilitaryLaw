"""Move user IDs from the previous version's users.json into statistics.db.

The previous version kept its data in the Docker volume `bot-data`. docker-compose.yml mounts
that volume read-only at /app/legacy-data, and the bot runs this migration on every start:
it imports the users once, then writes a marker file and does nothing on later starts.

A users.json in the data folder itself is deleted once every user is confirmed to be in the
database; the read-only copy in the old volume is left as it is.

It can also be run by hand; then it fails if there is nothing to migrate:

Locally:  python -m militarylaw_bot.db.migrate_users_json
Docker:   docker compose exec bot python -m militarylaw_bot.db.migrate_users_json
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from militarylaw_bot.db.statistics import StatisticsTracker

LEGACY_DATA_DIR = Path("/app/legacy-data")
MARKER_NAME = "users_json_migrated"


class MigrationError(RuntimeError):
    """Some users from users.json are not in the database after the import."""


def find_users_json(data_dir: Path, legacy_data_dir: Path) -> Path | None:
    for folder in (data_dir, legacy_data_dir):
        path = folder / "users.json"
        if path.is_file():
            return path
    return None


def migrate_users_json(
    tracker: StatisticsTracker, data_dir: Path, legacy_data_dir: Path = LEGACY_DATA_DIR
) -> str:
    """Import users.json if it hasn't been imported yet; return what happened, for the log."""
    marker = data_dir / MARKER_NAME
    if marker.exists():
        return f"users.json already migrated ({marker.read_text().strip()})"

    json_path = find_users_json(data_dir, legacy_data_dir)
    if json_path is None:
        return f"No users.json in {data_dir} or {legacy_data_dir}, nothing to migrate"

    with open(json_path) as f:
        user_ids = {int(uid) for uid in json.load(f).get("user_ids", [])}

    added = tracker.import_users(user_ids)
    missing = [uid for uid in user_ids if not tracker.has_user(uid)]
    if missing:
        raise MigrationError(f"{len(missing)} users missing after import, {json_path} kept")

    summary = (
        f"{len(user_ids)} users from {json_path} "
        f"({added} new, {len(user_ids) - added} already present), "
        f"{datetime.now(UTC).date().isoformat()}"
    )
    marker.write_text(summary + "\n")
    if json_path.parent == data_dir:
        json_path.unlink()
        summary += f"; deleted {json_path}"
    return f"Migrated {summary}"


def main() -> int:
    from militarylaw_bot.bot.utils import get_data_path
    from militarylaw_bot.config import load_settings

    db_path = get_data_path("statistics.db")
    data_dir = db_path.parent
    if not (data_dir / MARKER_NAME).exists() and not find_users_json(data_dir, LEGACY_DATA_DIR):
        print(f"ERROR: no users.json in {data_dir} or {LEGACY_DATA_DIR}")
        return 1

    tracker = StatisticsTracker(db_path, load_settings().stats_secret_key)
    try:
        print(migrate_users_json(tracker, data_dir))
    except MigrationError as exc:
        print(f"ERROR: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
