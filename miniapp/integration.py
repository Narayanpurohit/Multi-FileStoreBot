"""Add the Web App button to the existing protected /start menu at runtime."""
import importlib
import os

from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

MINIAPP_URL = os.environ.get("MINIAPP_URL", "https://panel.nkurl.online")


def install_manage_button():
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
