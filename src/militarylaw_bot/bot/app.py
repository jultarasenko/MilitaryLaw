"""Application entry point: builds and runs the Telegram bot."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from pathlib import Path

from telegram import Bot, Update
from telegram.error import NetworkError
from telegram.ext import Application, ContextTypes, ConversationHandler, PicklePersistence

from militarylaw_bot.bot import command_stats, handlers, texts
from militarylaw_bot.bot.commands import register_commands
from militarylaw_bot.bot.global_session import bind_chat_data, expire_inactive_sessions
from militarylaw_bot.bot.middleware import UserTrackingHandler
from militarylaw_bot.bot.unified_conversation import end_conversations
from militarylaw_bot.bot.unified_keyboards import result_actions
from militarylaw_bot.bot.utils import get_data_path
from militarylaw_bot.config import Settings, load_settings
from militarylaw_bot.db import StatisticsTracker
from militarylaw_bot.db.migrate_users_json import LEGACY_DATA_DIR, migrate_users_json

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# Reduce noise from httpx
logging.getLogger("httpx").setLevel(logging.WARNING)


async def handle_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Log the error and, if a user was waiting for a reply, give them a way to carry on."""
    if isinstance(context.error, NetworkError):
        # Telegram polling hiccups (Bad Gateway etc.): the bot retries by itself
        logger.warning(f"Network error: {context.error}")
        return
    logger.error("Error while handling an update", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                texts.SOMETHING_WENT_WRONG, reply_markup=result_actions(), parse_mode="HTML"
            )
        except Exception:
            logger.exception("Could not send the error message to the user")


class SafePicklePersistence(PicklePersistence):
    """PicklePersistence with a private file, which starts afresh if it can't read the file.

    Only the owner may read the file: it holds users' answers next to their chat IDs.

    A state file written by another version of the bot (with classes that no longer exist)
    would otherwise stop the bot from starting. The file is kept next to it for inspection.
    """

    def _dump_singlefile(self) -> None:
        self.filepath.touch(mode=0o600)
        self.filepath.chmod(0o600)  # a file that existed before keeps its old mode otherwise
        super()._dump_singlefile()

    def _load_singlefile(self) -> None:
        try:
            super()._load_singlefile()
        except TypeError:
            stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
            aside = self.filepath.with_name(f"{self.filepath.name}.unreadable-{stamp}")
            self.filepath.rename(aside)
            aside.chmod(0o600)
            logger.warning(
                "Could not read conversation state, starting with an empty one. "
                f"The old file was moved to {aside}",
                exc_info=True,
            )
            super()._load_singlefile()


CLEANUP_INTERVAL_SECONDS = 60 * 60


def delete_inactive_answers(application: Application, conversation: ConversationHandler) -> None:
    """Delete the answers of users who have been away too long, also from the state file."""
    chat_ids = expire_inactive_sessions()
    if chat_ids:
        end_conversations(conversation, chat_ids)
        # The persistence only saves chats with new messages unless told otherwise
        application.mark_data_for_update_persistence(chat_ids=chat_ids)
        logger.info(f"Deleted the answers of {len(chat_ids)} inactive users")


def _schedule_cleanup(application: Application, conversation: ConversationHandler) -> None:
    """Run delete_inactive_answers on start and then every hour while the bot runs."""
    async def clean_up_regularly() -> None:
        while True:
            try:
                delete_inactive_answers(application, conversation)
            except Exception:
                logger.exception("Could not delete inactive answers; will try again")
            await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)

    task: asyncio.Task | None = None

    async def start(_: Application) -> None:
        nonlocal task
        task = asyncio.create_task(clean_up_regularly())

    async def stop(_: Application) -> None:
        if task:
            task.cancel()

    application.post_init = start
    application.post_stop = stop


def build_application(
    settings: Settings | None = None,
    *,
    stats_db_path: str | Path | None = None,
    legacy_data_dir: Path = LEGACY_DATA_DIR,
    bot: Bot | None = None,
) -> Application:
    """Build the bot. The keyword arguments let tests run it offline in a temporary folder."""
    logger.info("Building application...")
    settings = settings or load_settings()
    persistence = SafePicklePersistence(filepath=settings.persistence_path)

    builder = Application.builder().persistence(persistence).concurrent_updates(True)
    builder = builder.bot(bot) if bot else builder.token(settings.bot_token)
    application = builder.build()
    # Sessions are stored in chat_data, which the persistence saves across restarts
    bind_chat_data(application.chat_data)
    logger.info("✅ Application instance created")

    # Initialize statistics tracker (user IDs stored as HMAC hashes)
    stats_db_path = Path(stats_db_path or get_data_path("statistics.db"))
    stats_tracker = StatisticsTracker(db_path=stats_db_path, secret_key=settings.stats_secret_key)
    handlers.set_stats_tracker(stats_tracker)
    command_stats.set_stats_tracker(stats_tracker)
    logger.info(f"✅ Statistics tracker initialized: {stats_db_path}")

    # Users of the previous version, from its users.json (does nothing once done)
    try:
        logger.info(migrate_users_json(stats_tracker, stats_db_path.parent, legacy_data_dir))
    except Exception:
        logger.exception("Could not migrate users.json; will try again on the next start")

    # Add tracking handler first (group -1 runs before all others)
    application.add_handler(UserTrackingHandler(stats_tracker), group=-1)
    logger.info("✅ Tracking handler added")

    # Register all commands and handlers
    logger.info("About to register commands...")
    conversation = register_commands(application)
    _schedule_cleanup(application, conversation)
    application.add_error_handler(handle_error)
    logger.info("✅ Commands registered")

    return application


def main() -> None:
    settings = load_settings()
    application = build_application(settings)

    if settings.webhook_url:
        logger.info("Bot starting (webhook mode)...")
        application.run_webhook(
            listen="0.0.0.0",
            port=settings.webhook_port,
            url_path=settings.webhook_path,
            webhook_url=settings.webhook_url,
            secret_token=settings.webhook_secret,
            allowed_updates=Update.ALL_TYPES,
        )
    else:
        logger.info("Bot starting (polling mode)...")
        application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
