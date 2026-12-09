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
        markup = original(*args, **kwargs)
        if not isinstance(markup, InlineKeyboardMarkup):
            return markup
        rows = [list(row) for row in markup.inline_keyboard]
        if any(
            getattr(button, "web_app", None)
            and getattr(button.web_app, "url", None) == MINIAPP_URL
            for row in rows for button in row
        ):
            return markup
        rows.append([
            InlineKeyboardButton(
                "⚙️ Manage My Bots",
                web_app=WebAppInfo(url=MINIAPP_URL),
            )
        ])
        return InlineKeyboardMarkup(rows)

    with_miniapp_button._miniapp_wrapped = True
    start_plugin.get_main_menu = with_miniapp_button

    # Add the separate admin launch button only to messages sent to OWNER_ID.
    if main_bot is not None and not getattr(main_bot, "_admin_button_wrapped", False):
        from config import OWNER_ID
        for method_name in ("send_message", "send_photo"):
            original_send = getattr(main_bot, method_name)
            async def owner_admin_button(*args, _original=original_send, **kwargs):
                chat_id = kwargs.get("chat_id", args[0] if args else None)
                markup = kwargs.get("reply_markup")
                if chat_id == OWNER_ID and isinstance(markup, InlineKeyboardMarkup):
                    rows = [list(row) for row in markup.inline_keyboard]
                    if not any("Admin Dashboard" in (button.text or "") for row in rows for button in row):
                        rows.append([InlineKeyboardButton("🛡 Admin Dashboard", web_app=WebAppInfo(url=MINIAPP_URL))])
                    kwargs["reply_markup"] = InlineKeyboardMarkup(rows)
                return await _original(*args, **kwargs)
            setattr(main_bot, method_name, owner_admin_button)
        main_bot._admin_button_wrapped = True
