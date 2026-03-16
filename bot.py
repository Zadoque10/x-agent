#!/usr/bin/env python3
"""Telegram bot para aprovar posts antes de publicar no X."""

import os
import logging
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
from poster import generate_post, post_tweet, post_thread, parse_thread, STYLES

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
log = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ALLOWED_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

pending_posts: dict[int, dict] = {}

# Aguardando imagem para um post específico
waiting_image: dict[int, int] = {}  # chat_id -> post_id


def is_authorized(chat_id: int) -> bool:
    if not ALLOWED_CHAT_ID:
        return True
    return str(chat_id) == str(ALLOWED_CHAT_ID)


def is_thread(text: str) -> bool:
    return "1/" in text[:20]


def build_approval_keyboard(post_id: int, has_image: bool = False) -> InlineKeyboardMarkup:
    img_btn = InlineKeyboardButton("🖼 Remover imagem" if has_image else "🖼 Adicionar imagem", callback_data=f"img:{post_id}")
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Aprovar e postar", callback_data=f"approve:{post_id}"),
            InlineKeyboardButton("🔄 Regenerar", callback_data=f"regen:{post_id}"),
        ],
        [
            img_btn,
            InlineKeyboardButton("❌ Descartar", callback_data=f"discard:{post_id}"),
        ],
    ])


def format_preview(text: str, style: str, source: str = None) -> str:
    label = f"Post via {source}" if source else f"Post ({style})"
    is_t = is_thread(text)
    tipo = "🧵 Thread" if is_t else "📝 Tweet"
    char_info = "" if is_t else f"\n_{len(text)}/280 caracteres_"
    return f"{tipo} *{label}:*\n\n{text}{char_info}"


async def send_for_approval(msg, post_id: int, data: dict):
    pending_posts[post_id] = data
    preview = format_preview(data["text"], data["style"], data.get("source"))
    has_image = bool(data.get("image_path"))
    await msg.edit_text(
        preview, parse_mode="Markdown",
        reply_markup=build_approval_keyboard(post_id, has_image)
    )


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    styles_list = "\n".join([f"  `{k}` — {v}" for k, v in STYLES.items()])
    await update.message.reply_text(
        "*🤖 X Agent*\n\n"
        "*Comandos:*\n"
        "`/gerar` — post aleatório\n"
        "`/gerar [tema]` — tema específico\n"
        "`/gerar [tema] [estilo]` — com estilo\n"
        "`/newsletter [estilo]` — usa newsletters do Gmail\n\n"
        f"*Estilos disponíveis:*\n{styles_list}",
        parse_mode="Markdown"
    )


async def cmd_gerar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if not is_authorized(chat_id):
        await update.message.reply_text("⛔ Não autorizado.")
        return

    args = context.args
    topic = args[0] if args else None
    style = args[1] if len(args) > 1 else "insight"
    if style not in STYLES:
        style = "insight"

    msg = await update.message.reply_text("⏳ Gerando...")
    try:
        text = generate_post(topic=topic, style=style)
    except Exception as e:
        await msg.edit_text(f"❌ Erro: {e}")
        return

    post_id = msg.message_id
    await send_for_approval(msg, post_id, {
        "text": text, "topic": topic, "style": style,
        "chat_id": chat_id, "context": None, "image_path": None
    })


async def cmd_newsletter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if not is_authorized(chat_id):
        await update.message.reply_text("⛔ Não autorizado.")
        return

    args = context.args
    style = args[0] if args else "insight"
    if style not in STYLES:
        style = "insight"

    msg = await update.message.reply_text("📧 Buscando newsletters...")
    try:
        from gmail_reader import fetch_latest_newsletters
        newsletters = fetch_latest_newsletters(max_per_source=1)
    except FileNotFoundError as e:
        await msg.edit_text(f"❌ {e}")
        return
    except Exception as e:
        await msg.edit_text(f"❌ Erro Gmail: {e}")
        return

    if not newsletters:
        await msg.edit_text("📭 Nenhuma newsletter nos últimos 7 dias.")
        return

    newsletter = newsletters[0]
    source_label = newsletter["source"].capitalize()
    await msg.edit_text(
        f"📧 *{source_label}*: _{newsletter['subject'][:60]}_\n\n⏳ Gerando...",
        parse_mode="Markdown"
    )

    try:
        text = generate_post(style=style, context=newsletter["body"])
    except Exception as e:
        await msg.edit_text(f"❌ Erro: {e}")
        return

    post_id = msg.message_id
    await send_for_approval(msg, post_id, {
        "text": text, "topic": None, "style": style,
        "chat_id": chat_id, "context": newsletter["body"],
        "source": source_label, "image_path": None
    })


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Recebe imagem enviada para anexar ao post."""
    chat_id = update.effective_chat.id
    if not is_authorized(chat_id):
        return

    post_id = waiting_image.pop(chat_id, None)
    if not post_id or post_id not in pending_posts:
        await update.message.reply_text("⚠️ Nenhum post aguardando imagem.")
        return

    photo = update.message.photo[-1]
    file = await context.bot.get_file(photo.file_id)
    img_path = f"/tmp/x_agent_img_{post_id}.jpg"
    await file.download_to_drive(img_path)

    pending_posts[post_id]["image_path"] = img_path
    data = pending_posts[post_id]
    preview = format_preview(data["text"], data["style"], data.get("source"))

    await update.message.reply_text(
        f"🖼 Imagem salva!\n\n{preview}",
        parse_mode="Markdown",
        reply_markup=build_approval_keyboard(post_id, has_image=True)
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    action, post_id_str = query.data.split(":", 1)
    post_id = int(post_id_str)
    chat_id = query.message.chat_id

    if not is_authorized(chat_id):
        await query.edit_message_text("⛔ Não autorizado.")
        return

    post_data = pending_posts.get(post_id)
    if not post_data:
        await query.edit_message_text("⚠️ Post expirado. Use /gerar novamente.")
        return

    if action == "approve":
        text = post_data["text"]
        image_path = post_data.get("image_path")
        try:
            if is_thread(text):
                tweets = parse_thread(text)
                results = post_thread(tweets, image_path=image_path)
                url = results[0]["url"]
                count = len(results)
                del pending_posts[post_id]
                await query.edit_message_text(
                    f"✅ *Thread postada! ({count} tweets)*\n\n[Ver no X]({url})",
                    parse_mode="Markdown",
                )
            else:
                result = post_tweet(text, image_path=image_path)
                url = result["url"]
                del pending_posts[post_id]
                await query.edit_message_text(
                    f"✅ *Postado no X!*\n\n{text}\n\n[Ver tweet]({url})",
                    parse_mode="Markdown",
                )
        except Exception as e:
            await query.edit_message_text(f"❌ Erro ao postar: {e}")

    elif action == "regen":
        await query.edit_message_text("⏳ Regenerando...")
        try:
            text = generate_post(
                topic=post_data.get("topic"),
                style=post_data["style"],
                context=post_data.get("context"),
            )
        except Exception as e:
            await query.edit_message_text(f"❌ Erro: {e}")
            return

        updated = {**post_data, "text": text, "image_path": None}
        await send_for_approval(query, post_id, updated)

    elif action == "img":
        has_image = bool(post_data.get("image_path"))
        if has_image:
            # Remove imagem
            pending_posts[post_id]["image_path"] = None
            data = pending_posts[post_id]
            await query.edit_message_text(
                format_preview(data["text"], data["style"], data.get("source")),
                parse_mode="Markdown",
                reply_markup=build_approval_keyboard(post_id, has_image=False)
            )
        else:
            # Aguarda envio de imagem
            waiting_image[chat_id] = post_id
            await query.edit_message_text(
                f"{format_preview(post_data['text'], post_data['style'], post_data.get('source'))}\n\n"
                f"📎 *Envie a imagem agora* (ou /cancelar para voltar).",
                parse_mode="Markdown"
            )

    elif action == "discard":
        del pending_posts[post_id]
        await query.edit_message_text("🗑️ Post descartado.")


async def cmd_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    waiting_image.pop(chat_id, None)
    await update.message.reply_text("Cancelado.")


def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("gerar", cmd_gerar))
    app.add_handler(CommandHandler("newsletter", cmd_newsletter))
    app.add_handler(CommandHandler("cancelar", cmd_cancelar))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND, handle_photo))

    log.info("Bot iniciado com polling...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
