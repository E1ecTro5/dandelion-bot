import os

from Models.callbacks import ConfirmAction
from Utils import audio_configurator
from aiogram import Router
from aiogram.types import Message, CallbackQuery, FSInputFile
from aiogram.filters import Command

from Models.main_models import Album, Track
from Utils.bot_functions import try_get_audio, identify_downloaded_audio, track_from_audio, try_get_tags, \
    try_get_album_cover, prepare_download_id, generate_answer_card, generate_fallback_answer
from Utils.download_manager import dm_instance

# create router to pass in the main.py
router = Router()

@router.message(Command("dlp"))
async def dlp_handler(message: Message):
    audio_file, msg = await try_get_audio(message) # get the audio file
    if audio_file is None: return await message.answer("NONE AUDIO FILE")   # delete this later
    if msg is None: return await message.answer("NONE MESSAGE")             # delete this later
    msg, msg_text = await identify_downloaded_audio(msg, audio_file) # parses AudioFile to Track
    track_file = await track_from_audio(audio_file) # Track() from AudioFile()

    # get the tags and cover
    try:
        track, album = await try_get_tags(msg, msg_text, audio_file) # name speaks for itself
        album_cover = await try_get_album_cover(msg, msg_text, album) # name speaks for itself

        # creates download_id in the memory ; need for multiple downloads
        effective_track = track or track_file # make sure it works even if tags has not been found
        download_id = await prepare_download_id(audio_file, effective_track, album, album_cover)

        if track is None: return await generate_fallback_answer(msg, track_file, download_id) # just in case

        # card with audio details (with tags and cover) ; keyboard with answers
        await generate_answer_card(msg, album, track, album_cover, download_id)

    except Exception as e:
        await message.answer(f"Error during download: {e}")

@router.callback_query(ConfirmAction.filter())
async def process_confirm_callback(query: CallbackQuery, callback_data: ConfirmAction):
    await query.answer()

    download_id = callback_data.download_id
    data = dm_instance.get_and_pop(download_id)

    if not data:
        await query.message.answer("Download session is outdated or file has not been found.")
        return

    file_path = data["file_path"]
    track: Track | None = data["track"]
    album: Album | None = data["album"]
    cover_url: str | None = data["cover_url"]

    try:
        if callback_data.action == "cancel":
            await query.message.delete()
            await query.message.answer("Download cancelled.")
            return

        # update msg
        status_suffix = "\n\nApplying tags..." if callback_data.action == "apply" else "\n\nSkipped."
        if query.message.photo: await query.message.edit_caption(caption=f"{query.message.caption}{status_suffix}")
        else: await query.message.edit_text(text=f"{query.message.text}{status_suffix}")

        if callback_data.action == "apply":
            if album is not None:
                try:
                    await audio_configurator.apply_tags(file_path, track, album, cover_url)
                except Exception as e:
                    await query.message.answer(f"Error while applying tags: {e}")
            elif track is not None:
                try:
                    await audio_configurator.apply_tags(file_path, track)
                except Exception as e:
                    await query.message.answer(f"Error while applying tags for TRACK ONLY: {e}")
        if callback_data.action == "anyway":
            try:
                await audio_configurator.apply_basic(file_path, track)
            except Exception as e:
                await query.message.answer(f"Error while applying tags: {e}")
        if os.path.exists(file_path):
            audio_file = FSInputFile(file_path)
            await query.message.answer_audio(audio_file)
            os.remove(file_path)
        else:
            await query.message.answer("File has not been found on server.")
    finally:
        if os.path.exists(file_path):
            os.remove(file_path)