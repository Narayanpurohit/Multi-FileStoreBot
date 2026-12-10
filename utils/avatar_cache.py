"""Refresh Telegram bot profile photos for the Mini App."""
import logging
from pathlib import Path

log = logging.getLogger(__name__)
AVATAR_DIR = Path(__file__).resolve().parent.parent / "webapp" / "avatars"


async def cache_bot_avatar(client, bot_id: int, *, label: str = "bot") -> str | None:
    """Fetch the current bot chat photo; use initials when Telegram has no photo."""
    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    target = AVATAR_DIR / f"{label}_{int(bot_id)}.jpg"
    temp = AVATAR_DIR / f".{label}_{int(bot_id)}.download"
    try:
        file_id = None
        # get_chat().photo is Telegram's current profile photo for the bot itself.
        try:
            chat = await client.get_chat(int(bot_id))
            if chat.photo:
                file_id = chat.photo.big_file_id or chat.photo.small_file_id
        except Exception as exc:
            log.debug("get_chat profile photo lookup failed for %s: %s", bot_id, exc)

        # Fallback for Pyrogram versions/accounts exposing profile photos here.
        if not file_id:
            try:
                photos = await client.get_user_profile_photos(int(bot_id), limit=1)
                if photos.photos and photos.photos[0]:
                    file_id = photos.photos[0][-1].file_id
            except Exception as exc:
                log.debug("Profile-photo list fallback failed for %s: %s", bot_id, exc)

        if not file_id:
            target.unlink(missing_ok=True)
            log.info("No Telegram profile photo set for %s %s; UI will show initials", label, bot_id)
            return None

        temp.unlink(missing_ok=True)
        downloaded = await client.download_media(file_id, file_name=str(temp))
        downloaded_path = Path(downloaded) if downloaded else temp
        if not downloaded_path.exists() or downloaded_path.stat().st_size == 0:
            temp.unlink(missing_ok=True)
            log.warning("Telegram returned an empty profile photo for %s %s", label, bot_id)
            return str(target) if target.exists() else None
        downloaded_path.replace(target)
        log.info("Refreshed Telegram profile photo for %s %s", label, bot_id)
        return str(target)
    except Exception:
        log.exception("Could not refresh Telegram profile photo for %s %s", label, bot_id)
        temp.unlink(missing_ok=True)
        return str(target) if target.exists() else None
