"""Add the Web App button to the existing protected /start menu at runtime."""
import importlib
import os

from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

MINIAPP_URL = os.environ.get("MINIAPP_URL", "https://panel.nkurl.online")


def install_manage_button(main_bot=None):
    # Keep the PyArmor-protected start plugin intact. The run.py integrity
    # check runs before this wrapper is installed.
    start_plugin = importlib.import_module("main_bot.plugins.start")
    original = getattr(start_plugin, "get_main_menu", None)
    if not callable(original):
        raise RuntimeError("Protected start plugin did not expose get_main_menu")
    if getattr(original, "_miniapp_wrapped", False):
        return

    def with_miniapp_button(*args, **kwargs):
        from config import CHANNEL_URL, SUPPORT_CHAT, ENABLE_CHANNEL_BUTTON, ENABLE_SUPPORT_BUTTON
        markup = original(*args, **kwargs)
        if not isinstance(markup, InlineKeyboardMarkup):
            return markup
        rows = []
        for row in markup.inline_keyboard:
            kept = []
            for button in row:
                label = (button.text or "").lower()
                target = str(getattr(button, "url", "") or "").lower()
                callback = str(getattr(button, "callback_data", "") or "").lower()
                if "my bots" in label or callback in ("my_bots", "mybots"):
                    continue
                if "developer" in label or "devloper" in label or "cantarella" in label or "cantarella" in target or "cantarellabots" in target:
                    continue
                kept.append(button)
            if kept:
                rows.append(kept)
        if not any(getattr(button, "web_app", None) and getattr(button.web_app, "url", None) == MINIAPP_URL for row in rows for button in row):
            rows.append([InlineKeyboardButton("⚙️ Manage My Bots", web_app=WebAppInfo(url=MINIAPP_URL))])
        if ENABLE_CHANNEL_BUTTON and CHANNEL_URL:
            url = CHANNEL_URL if CHANNEL_URL.startswith(("https://", "http://")) else "https://t.me/" + CHANNEL_URL.lstrip("@")
            rows.append([InlineKeyboardButton("📢 Channel", url=url)])
        if ENABLE_SUPPORT_BUTTON and SUPPORT_CHAT:
            url = SUPPORT_CHAT if SUPPORT_CHAT.startswith(("https://", "http://")) else "https://t.me/" + SUPPORT_CHAT.lstrip("@")
            rows.append([InlineKeyboardButton("💬 Support", url=url)])
        return InlineKeyboardMarkup(rows)

    with_miniapp_button._miniapp_wrapped = True
    start_plugin.get_main_menu = with_miniapp_button

    # Add the separate admin launch button only to messages sent to OWNER_ID.
    if main_bot is not None and not getattr(main_bot, "_admin_button_wrapped", False):
        from config import OWNER_ID
        for method_name in ("send_message", "send_photo", "edit_message_text", "edit_message_caption"):
            original_send = getattr(main_bot, method_name)
            async def owner_admin_button(*args, _original=original_send, _method=method_name, **kwargs):
                import config
                # Resolve the title marker at send-time so title edits take effect without restart.
                text_index = 1 if _method == "send_message" else 2
                def clean_branding(value):
                    if not isinstance(value, str): return value
                    value = value.replace("__BOT_TITLE__", config.MAIN_TITLE).replace("{{title}}", config.MAIN_TITLE)
                    lines = [line for line in value.splitlines() if "cantarella" not in line.lower() and "developed by" not in line.lower() and "developer credit" not in line.lower()]
                    value = "\n".join(lines)
                    value = value.replace("CANTARELLA FILESTORE", config.MAIN_TITLE).replace("Cantarella FileStore", config.MAIN_TITLE).replace("cantarella filestore", config.MAIN_TITLE)
                    return value
                for key in ("text", "caption"):
                    if isinstance(kwargs.get(key), str):
                        kwargs[key] = clean_branding(kwargs[key])
                if len(args) > text_index and isinstance(args[text_index], str):
                    args = list(args)
                    args[text_index] = clean_branding(args[text_index])
                    args = tuple(args)
                chat_id = kwargs.get("chat_id", args[0] if args else None)
                markup = kwargs.get("reply_markup")
                has_manage = isinstance(markup, InlineKeyboardMarkup) and any(getattr(b, "web_app", None) and getattr(b.web_app, "url", None) == MINIAPP_URL for row in markup.inline_keyboard for b in row)
                if chat_id == OWNER_ID and has_manage:
                    rows = [list(row) for row in markup.inline_keyboard]
                    if not any("Admin Dashboard" in (button.text or "") for row in rows for button in row):
                        rows.append([InlineKeyboardButton("🛡 Admin Dashboard", web_app=WebAppInfo(url=MINIAPP_URL))])
                    kwargs["reply_markup"] = InlineKeyboardMarkup(rows)
                return await _original(*args, **kwargs)
            setattr(main_bot, method_name, owner_admin_button)
        main_bot._admin_button_wrapped = True
