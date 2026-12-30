
import os
import html
import logging
import httpx

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

# SETTINGS
BOT_TOKEN = os.getenv("BOT_TOKEN")
SOUNDCLOUD_TOKEN = os.getenv("SOUNDCLOUD_TOKEN")

API_URL = "https://api.soundcloud.com"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def main_menu():
    return ReplyKeyboardMarkup(
        [
            ["🎧 Песни", "💿 Альбомы"],
            ["ℹ️ Помощь"],
        ],
        resize_keyboard=True,
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()

    await update.message.reply_text(
        "🎧 Добро пожаловать в WaveMusic!\n\n"
        "Здесь можно искать музыку SoundCloud.\n\n"
        "Выбери категорию:",
        reply_markup=main_menu(),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎵 WaveMusic — музыкальный поиск.\n\n"
        "Выбери песни или альбомы и напиши название.\n"
        "Бот покажет результаты и ссылки на SoundCloud.",
        reply_markup=main_menu(),
    )


async def search_soundcloud(query, category, offset=0):
    endpoint = (
        "/tracks" if category == "tracks"
        else "/playlists"
    )

    headers = {
        "Authorization": f"OAuth {SOUNDCLOUD_TOKEN}"
    }

    params = {
        "q": query,
        "limit": 5,
        "offset": offset,
    }

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            API_URL + endpoint,
            headers=headers,
            params=params,
        )

        response.raise_for_status()
        data = response.json()

    if isinstance(data, dict):
        return data.get("collection", [])

    return data if isinstance(data, list) else []


async def show_results(
    update,
    context,
    query,
    category,
    offset=0,
):
    message = update.effective_message

    try:
        results = await search_soundcloud(
            query,
            category,
            offset,
        )

    except Exception as error:
        logger.error("SoundCloud search error: %s", error)

        await message.reply_text(
            "⚠️ Не получилось выполнить поиск.\n"
            "Проверь доступ к SoundCloud API."
        )
        return

    if not results:
        await message.reply_text(
            "😕 Ничего не найдено. Попробуй другое название."
        )
        return

    for item in results:
        title = html.escape(item.get("title") or "Без названия")

        user = item.get("user") or {}
        artist = html.escape(
            user.get("username") or "Неизвестный исполнитель"
        )

        url = item.get("permalink_url")
        artwork = item.get("artwork_url")

        duration = item.get("duration", 0) or 0
        minutes = duration // 60000
        seconds = (duration // 1000) % 60

        caption = (
            f"🎵 <b>{title}</b>\n"
            f"👤 {artist}\n"
            f"⏱ {minutes}:{seconds:02d}"
        )

        buttons = []

        if url:
            buttons.append(
                InlineKeyboardButton(
                    "🔗 Открыть в SoundCloud",
                    url=url,
                )
            )

        keyboard = InlineKeyboardMarkup(
            [buttons] if buttons else []
        )

        if artwork:
            try:
                await message.reply_photo(
                    photo=artwork,
                    caption=caption,
                    parse_mode="HTML",
                    reply_markup=keyboard,
                )
                continue
            except Exception:
                logger.warning("Artwork unavailable")

        await message.reply_text(
            caption,
            parse_mode="HTML",
            reply_markup=keyboard,
        )

    navigation = []

    if offset > 0:
        navigation.append(
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="page:prev",
            )
        )

    navigation.append(
        InlineKeyboardButton(
            "➡️ Далее",
            callback_data="page:next",
        )
    )

    await message.reply_text(
        "📚 Страницы результатов:",
        reply_markup=InlineKeyboardMarkup([navigation]),
    )


async def handle_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    text = update.message.text.strip()

    if text == "ℹ️ Помощь":
        await help_command(update, context)
        return

    if text == "🎧 Песни":
        context.user_data["category"] = "tracks"
        await update.message.reply_text(
            "🎧 Напиши название песни или исполнителя:"
        )
        return

    if text == "💿 Альбомы":
        context.user_data["category"] = "playlists"
        await update.message.reply_text(
            "💿 Напиши название альбома:"
        )
        return

    category = context.user_data.get("category")

    if not category:
        await update.message.reply_text(
            "Сначала выбери «Песни» или «Альбомы».",
            reply_markup=main_menu(),
        )
        return

    context.user_data["query"] = text
    context.user_data["offset"] = 0

    await update.message.reply_text("🔎 Ищу в SoundCloud...")

    await show_results(
        update,
        context,
        text,
        category,
        0,
    )


async def pagination(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    await query.answer()

    action = query.data

    offset = context.user_data.get("offset", 0)

    if action == "page:next":
        offset += 5
    elif action == "page:prev":
        offset = max(0, offset - 5)
    else:
        return

    context.user_data["offset"] = offset

    await show_results(
        update,
        context,
        context.user_data.get("query", ""),
        context.user_data.get("category", "tracks"),
        offset,
    )


async def error_handler(update, context):
    logger.error(
        "Bot error: %s",
        context.error,
    )


def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing")

    if not SOUNDCLOUD_TOKEN:
        raise RuntimeError("SOUNDCLOUD_TOKEN is missing")

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))

    app.add_handler(
        CallbackQueryHandler(
            pagination,
            pattern=r"^page:"
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_text,
        )
    )

    app.add_error_handler(error_handler)

    print("WaveMusic started!")

    app.run_polling()


if __name__ == "__main__":
    main()
