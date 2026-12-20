import sqlite3
import logging
from pathlib import Path
from telegram import Update, BotCommand
from telegram.ext import (
    ChatMemberHandler,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logger = logging.getLogger(__name__)

# Uses a separate table inside bot_data.db — does NOT touch /rank, /me, or any existing tables
DB_PATH = Path(__file__).parent / "bot_data.db"
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cursor = conn.cursor()
cursor.execute('''
    CREATE TABLE IF NOT EXISTS welcome_settings (
        chat_id INTEGER PRIMARY KEY,
        enabled INTEGER DEFAULT 1
    )
''')
conn.commit()

def _is_welcome_on(chat_id: int) -> bool:
    cursor.execute("SELECT enabled FROM welcome_settings WHERE chat_id = ?", (chat_id,))
    row = cursor.fetchone()
    return True if row is None else bool(row[0])

def _set_welcome(chat_id: int, enabled: bool):
    cursor.execute(
        "INSERT INTO welcome_settings (chat_id, enabled) VALUES (?, ?) "
        "ON CONFLICT(chat_id) DO UPDATE SET enabled = excluded.enabled",
        (chat_id, 1 if enabled else 0),
    )
    conn.commit()

async def _is_admin(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int) -> bool:
    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False

def _build_welcome_text(user) -> str:
    safe_name = (user.first_name or "Friend").replace("<", "&lt;").replace(">", "&gt;")
    mention = f'<a href="tg://user?id={user.id}">{safe_name}</a>'
    return (
        f"✨ <b>ᴡᴇʟᴄᴏᴍᴇ ᴛᴏ ᴘʀɪᴠᴀᴄʏ ʜᴜʙ, {mention}!</b>\n\n"
        f"<blockquote>"
        f"ɢʟᴀᴅ ᴛᴏ ʜᴀᴠᴇ ʏᴏᴜ ʜᴇʀᴇ. sᴛᴀʏ ᴀᴄᴛɪᴠᴇ, ʀᴇsᴘᴇᴄᴛ ᴇᴠᴇʀʏᴏɴᴇ &amp; ᴇɴᴊᴏʏ ᴛʜᴇ ᴠɪʙᴇs."
        f"</blockquote>\n"
        f"<code>ɪᴅ: {user.id}</code>"
    )

async def welcome_new_member_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.new_chat_members:
        return
    chat_id = update.effective_chat.id
    if update.effective_chat.type not in ("group", "supergroup"):
        return
    if not _is_welcome_on(chat_id):
        return

    for member in update.message.new_chat_members:
        if member.is_bot:
            continue
        try:
            await update.message.reply_text(_build_welcome_text(member), parse_mode="HTML")
        except Exception as e:
            logger.warning(f"Welcome send error: {e}")

async def welcome_chat_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cm = update.chat_member
    if not cm or cm.chat.type not in ("group", "supergroup"):
        return
    if not _is_welcome_on(cm.chat.id):
        return

    old_status = cm.old_chat_member.status
    new_status = cm.new_chat_member.status
    member = cm.new_chat_member.user
    if member.is_bot:
        return

    if old_status in ("left", "kicked") and new_status == "member":
        try:
            await context.bot.send_message(
                chat_id=cm.chat.id,
                text=_build_welcome_text(member),
                parse_mode="HTML",
            )
        except Exception as e:
            logger.warning(f"Welcome chat_member error: {e}")

async def pwelcome_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles /pwelcome on, /pwelcome off, or shows current status."""
    if not update.message or update.effective_chat.type not in ("group", "supergroup"):
        await update.message.reply_text("ᴜsᴇ <code>/pwelcome on</code> ᴏʀ <code>/pwelcome off</code> ɪɴ ʏᴏᴜʀ ɢʀᴏᴜᴘ.", parse_mode="HTML")
        return

    chat_id = update.effective_chat.id
    if not await _is_admin(context, chat_id, update.effective_user.id):
        await update.message.reply_text("ᴏɴʟʏ ɢʀᴏᴜᴘ ᴀᴅᴍɪɴs ᴄᴀɴ ᴛᴜʀɴ ᴡᴇʟᴄᴏᴍᴇ ᴏɴ/ᴏꜰꜰ.")
        return

    arg = context.args[0].lower() if context.args else ""
    if arg == "on":
        _set_welcome(chat_id, True)
        await update.message.reply_text("✅ <b>ᴡᴇʟᴄᴏᴍᴇ ᴍᴇssᴀɢᴇs ᴀʀᴇ ɴᴏᴡ ᴏɴ.</b>", parse_mode="HTML")
    elif arg == "off":
        _set_welcome(chat_id, False)
        await update.message.reply_text("⛔ <b>ᴡᴇʟᴄᴏᴍᴇ ᴍᴇssᴀɢᴇs ᴀʀᴇ ɴᴏᴡ ᴏꜰꜰ.</b>", parse_mode="HTML")
    else:
        status = "ᴏɴ" if _is_welcome_on(chat_id) else "ᴏꜰꜰ"
        await update.message.reply_text(
            f"ᴡᴇʟᴄᴏᴍᴇ sᴛᴀᴛᴜs: <b>{status}</b>\n"
            f"ᴜsᴇ: <code>/pwelcome on</code> ᴏʀ <code>/pwelcome off</code>",
            parse_mode="HTML",
        )

async def pwelcome_text_trigger(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Also allows typing 'P welcome on' or 'P welcome off' without slash."""
    if not update.message or not update.message.text:
        return
    if update.effective_chat.type not in ("group", "supergroup"):
        return

    txt = update.message.text.strip().lower()
    if txt not in ("p welcome on", "p welcome off", "/p welcome on", "/p welcome off"):
        return

    chat_id = update.effective_chat.id
    if not await _is_admin(context, chat_id, update.effective_user.id):
        await update.message.reply_text("ᴏɴʟʏ ɢʀᴏᴜᴘ ᴀᴅᴍɪɴs ᴄᴀɴ ᴛᴜʀɴ ᴡᴇʟᴄᴏᴍᴇ ᴏɴ/ᴏꜰꜰ.")
        return

    if txt.endswith("on"):
        _set_welcome(chat_id, True)
        await update.message.reply_text("✅ <b>ᴡᴇʟᴄᴏᴍᴇ ᴍᴇssᴀɢᴇs ᴀʀᴇ ɴᴏᴡ ᴏɴ.</b>", parse_mode="HTML")
    else:
        _set_welcome(chat_id, False)
        await update.message.reply_text("⛔ <b>ᴡᴇʟᴄᴏᴍᴇ ᴍᴇssᴀɢᴇs ᴀʀᴇ ɴᴏᴡ ᴏꜰꜰ.</b>", parse_mode="HTML")

async def _add_welcome_menu_cmd(app):
    try:
        existing = list(await app.bot.get_my_commands())
        existing_names = {cmd.command for cmd in existing}
        if "pwelcome" not in existing_names:
            existing.append(BotCommand("pwelcome", "Turn group welcome on/off"))
            await app.bot.set_my_commands(existing)
            logger.info("Added /pwelcome to Telegram Menu Button")
    except Exception as e:
        logger.warning(f"Could not update menu commands: {e}")

def register_welcome(app):
    app.add_handler(CommandHandler("pwelcome", pwelcome_cmd), group=7)
    app.add_handler(
        MessageHandler(
            filters.TEXT & filters.Regex(r"(?i)^/?p\s+welcome\s+(on|off)$"),
            pwelcome_text_trigger,
        ),
        group=7,
    )
    app.add_handler(
        MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_member_msg),
        group=7,
    )
    app.add_handler(
        ChatMemberHandler(welcome_chat_member_update, ChatMemberHandler.CHAT_MEMBER),
        group=7,
    )

    old_post_init = app.post_init
    async def combined_post_init(application):
        if old_post_init:
            await old_post_init(application)
        await _add_welcome_menu_cmd(application)

    app.post_init = combined_post_init
