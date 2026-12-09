from pyrogram import filters
from pyrogram.types import Message

async def file_id_lookup(client, message: Message):
    target = message.reply_to_message
    if not target:
        await message.reply("<b>Reply to a photo, video, document or other media with /fid.</b>")
        return
    fields = []
    for kind in ("photo", "document", "video", "audio", "voice", "video_note", "animation", "sticker"):
        media = getattr(target, kind, None)
        if media:
            fields = [
                ("Type", kind),
                ("File ID", getattr(media, "file_id", None)),
                ("Unique ID", getattr(media, "file_unique_id", None)),
                ("DC ID", getattr(media, "dc_id", None)),
            ]
            break
    fields = [(key, value) for key, value in fields if value is not None]
    if not fields:
        await message.reply("<b>Replied message has no supported Telegram media.</b>")
        return
    await message.reply("\n".join(f"<b>{key}:</b> <code>{value}</code>" for key, value in fields), quote=True)
