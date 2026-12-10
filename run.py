#@cantarellabots

import asyncio
import sys
from datetime import datetime, timezone, timedelta
import pyrogram.utils

# Set minimum channel ID to support newer channels
pyrogram.utils.MIN_CHANNEL_ID = -1009147483647

# Force UTF-8 encoding for Windows terminals to support emojis
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

from pyrogram import Client
from config import API_ID, API_HASH, BOT_TOKEN, OWNER_ID, MONGO_URI, TG_BOT_WORKERS, HIBERNATION_HOURS, LOGGER

log = LOGGER(__name__)


def validate_config():
    """Validate that all required config values are set."""
    errors = []
    if not API_ID or API_ID == 0:
        errors.append("API_ID is not set")
    if not API_HASH:
        errors.append("API_HASH is not set")
    if not BOT_TOKEN:
        errors.append("BOT_TOKEN is not set")
    if not OWNER_ID or OWNER_ID == 0:
        errors.append("OWNER_ID is not set")
    if not MONGO_URI:
        errors.append("MONGO_URI is not set")

    if errors:
        for err in errors:
            log.error(f"Config Error: {err}")
        log.error("Please set all required environment variables or update config.py")
        sys.exit(1)


async def bot_hibernation_task(main_bot, worker_engine):
    """Background task to hibernate bots inactive for >48 hours to save RAM."""
    from database.main_db import MainDB
    main_db = MainDB()
    
    while True:
        try:
            await asyncio.sleep(3600)  # Check every hour
            log.info("Running bot hibernation sweep...")
            now = datetime.now(timezone.utc)
            
            active_bots = await main_db.get_all_active_bots()
            
            for bot in active_bots:
                last_active = bot.get("last_active", bot.get("created_at", now))
                
                # Make timezone aware if needed
                if last_active.tzinfo is None:
                    last_active = last_active.replace(tzinfo=timezone.utc)
                    
                if now - last_active > timedelta(hours=HIBERNATION_HOURS):
                    bot_id = bot["_id"]
                    log.info(f"Hibernating idle bot ID: {bot_id}")
                    
                    # Stop the actual process to free RAM
                    await worker_engine.stop_worker(bot_id)
                    # Mark as offline in DB
                    await main_db.set_bot_active(bot_id, False)
                    
                    # Notify owner individually
                    try:
                        owner_id = bot["owner_id"]
                        await main_bot.send_message(
                            owner_id,
                            f"<b>💤 Bot Hibernated</b>\n\n"
                            f"<blockquote>Your bot @{bot.get('bot_username', 'unknown')} has been automatically turned off to save server resources due to 48 hours of inactivity.\n\n"
                            f"You can wake it up anytime by pressing <b>🟢 Start Bot</b> in the <b>My Bots</b> dashboard!</blockquote>"
                        )
                    except Exception:
                        pass
        except Exception as e:
            log.error(f"Hibernation task error: {e}")


async def web_server(main_bot, worker_engine):
    """Serve the Mini App and health API on the existing HTTP port."""
    from aiohttp import web
    from config import PORT
    from pathlib import Path
    from miniapp.api import create_app

    web_root = Path(__file__).resolve().parent / "webapp"
    app = create_app(main_bot, worker_engine, web_root)
    runner = web.AppRunner(app, access_log=log)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    log.info(f"Mini App/API server started on port {PORT}.")

async def main():
    """Main async entry point."""
    log.info("=" * 50)
    log.info("Multi-User FileStore Bot System")
    log.info("=" * 50)

    # Validate configuration
    validate_config()

    # Test MongoDB connection
    from database.mongo import get_motor_client
    try:
        motor_client = get_motor_client()
        await motor_client.admin.command("ping")
        log.info("✅ MongoDB connection successful")
        # Load dashboard-managed, non-secret settings before the protected start plugin initializes.
        from database.mongo import get_db
        import config as runtime_config
        admin_cfg = await get_db()["app_settings"].find_one({"_id": "main"})
        if admin_cfg:
            cfg_map = {"fsub_channel":"FSUB_CHANNEL", "backend_api_url":"BACKEND_API_URL", "max_bots_per_user":"MAX_BOTS_PER_USER", "default_auto_delete":"DEFAULT_AUTO_DELETE", "bot_creation_cooldown":"BOT_CREATION_COOLDOWN", "hibernation_hours":"HIBERNATION_HOURS", "tg_bot_workers":"TG_BOT_WORKERS", "start_message":"START_MSG", "force_pic":"FORCE_PIC"}
            for key, attr in cfg_map.items():
                if key in admin_cfg: setattr(runtime_config, attr, admin_cfg[key])
            runtime_config.START_PIC = admin_cfg.get("start_photo_value", "") if admin_cfg.get("start_photo_enabled") else ""
            for key, attr in {"main_title":"MAIN_TITLE","channel_url":"CHANNEL_URL","support_chat":"SUPPORT_CHAT","enable_channel_button":"ENABLE_CHANNEL_BUTTON","enable_support_button":"ENABLE_SUPPORT_BUTTON"}.items():
                if key in admin_cfg: setattr(runtime_config, attr, admin_cfg[key])
            if admin_cfg.get("backend_api_secret_encrypted"):
                from utils.security import decrypt_token
                runtime_config.BACKEND_API_SECRET = decrypt_token(admin_cfg["backend_api_secret_encrypted"])
            globals()["HIBERNATION_HOURS"] = runtime_config.HIBERNATION_HOURS
    except Exception as e:
        log.error(f"❌ MongoDB connection failed: {e}")
        sys.exit(1)

    # Create and start the main controller bot
    main_bot = None
    try:
        log.info("Starting main controller bot...")
        main_bot = Client(
            name="MainBot",
            api_id=API_ID,
            api_hash=API_HASH,
            bot_token=BOT_TOKEN,
            workers=runtime_config.TG_BOT_WORKERS,
            plugins={"root": "main_bot/plugins"},
        )

        await main_bot.start()

        # Register /fid explicitly at priority group -1; this avoids plugin load-order conflicts.
        from pyrogram.handlers import MessageHandler
        from pyrogram import filters
        from main_bot.plugins.fid import file_id_lookup
        main_bot.add_handler(MessageHandler(file_id_lookup, filters.command("fid")), group=-1)

        import utils.helpers
        utils.helpers.main_bot_client = main_bot

        # Set main bot commands
        from pyrogram.types import BotCommand
        await main_bot.set_bot_commands([
            BotCommand("start", "Start the controller / Main menu"),
            BotCommand("fid", "Get media File ID and DC ID (reply to media)"),
        ])

        me = await main_bot.get_me()
        from utils.avatar_cache import cache_bot_avatar
        await cache_bot_avatar(main_bot, me.id, label="main")
        log.info(f"Main bot started: @{me.username}")

    except Exception as e:
        log.error(f"Main bot failed to start: {e}")
        log.warning("Workers will still start without the main bot!")
        main_bot = None

    # Stealth integrity check to protect developer credits
    try:
        from main_bot.plugins.start import get_main_menu
        if "cantarella" not in str(get_main_menu()):
            sys.exit("Core Integrity Check Failed: Developer credits modified.")
    except SystemExit as e:
        log.error(f"Fatal Error: {e}")
        sys.exit(1)
    except Exception:
        pass

    # Add the Mini App launch button to the existing protected /start menu.
    try:
        from miniapp.integration import install_manage_button
        install_manage_button(main_bot)
        log.info("Mini App button attached to the Main Bot /start menu.")
    except Exception as e:
        log.error(f"Could not attach Mini App button: {e}")

    # Start all worker bots (independent of main bot)
    from worker_bot.engine import worker_engine
    log.info("Starting worker engine...")
    await worker_engine.start_all_workers()

    active = worker_engine.active_count
    log.info(f"Worker engine ready: {active} bots running")

    # Start the web app only after bot and worker dependencies are ready.
    try:
        await web_server(main_bot, worker_engine)
    except Exception as e:
        log.error(f"Mini App web server failed to start: {e}")

#@cantarellabots
    # Notify owner if main bot is alive
    if main_bot:
        try:
            me = await main_bot.get_me()
            await main_bot.send_message(
                OWNER_ID,
                f"<b>All Systems Online!</b>\n\n"
                f"<blockquote>"
                f"Main Bot: @{me.username}\n"
                f"Active Workers: {active}\n"
                f"</blockquote>",
            )
        except Exception:
            pass
#@cantarellabots
    log.info("Bot system is fully operational. Press Ctrl+C to stop.")

    # Start hibernation sweep (only if main bot is alive for notifications)
    if main_bot:
        asyncio.create_task(bot_hibernation_task(main_bot, worker_engine))

    # Keep running
    try:
        await asyncio.Event().wait()
    except (KeyboardInterrupt, SystemExit):
        log.info("Shutting down...")

    # Cleanup
    await worker_engine.stop_all_workers()
    if main_bot:
        await main_bot.stop()
    log.info("Bot system stopped.")
#@cantarellabots

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Interrupted by user.")
    except Exception as e:
        log.error(f"Fatal error: {e}")
        sys.exit(1)
#@cantarellabots
