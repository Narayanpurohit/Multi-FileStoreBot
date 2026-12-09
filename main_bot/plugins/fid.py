from pyrogram import Client, filters
from pyrogram.types import Message

@Client.on_message(filters.command("fid") & filters.private)
async def file_id_lookup(client: Client, message: Message):
    target=message.reply_to_message
    if not target:
        await message.reply("<b>Reply to a photo, video, document or other media with /fid.</b>")
        return
    fields=[]
    for kind in ("photo","document","video","audio","voice","video_note","animation","sticker"):
        media=getattr(target,kind,None)
        if media:
            fields=[("Type",kind),("File ID",getattr(media,"file_id",None)),("Unique ID",getattr(media,"file_unique_id",None)),("DC ID",getattr(media,"dc_id",None))]
            break
    fields=[(k,v) for k,v in fields if v is not None]
    if not fields:
        await message.reply("<b>No supported media found.</b>")
        return
    await message.reply("\n".join(f"<b>{k}:</b> <code>{v}</code>" for k,v in fields),quote=True)
