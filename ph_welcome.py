import sqlite3
import logging
from pathlib import Path
from telegram import Update, BotCommand, BotCommandScopeDefault, BotCommandScopeAllGroupChats
from telegram.ext import (
    ChatMemberHandler,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logger = logging.getLogger(__name__)

# Separate table inside bot_data.db — does NOT touch /rank, /me, or any existing tables
DB_PATH = Path(__file__).parent / "bot_data.db"
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cursor = conn.cursor()
cursor.execute('''
    CREATE TABLE IF NOT EXISTS welcome_settings (
        chat_id INTEGER PRIMARY KEY,
        enabled INTEGER DEFAULT 1,
        custom_text TEXT DEFAULT NULL
    )
''')
try:
    cursor.execute("ALTER TABLE welcome_settings ADD COLUMN custom_text TEXT DEFAULT NULL")
    conn.commit()
except sqlite3.OperationalError:
    pass
conn.commit()

DEFAULT_WELCOME = (
    "✨ <b>ᴡᴇʟᴄᴏᴍᴇ ᴛᴏ {chat_title}, {mention}!</b>\n\n"
    "<blockquote>"
    "ɢʟᴀᴅ ᴛᴏ ʜᴀᴠᴇ ʏᴏᴜ ɪɴ {chat_title}. sᴛᴀʏ ᴀᴄᴛɪᴠᴇ, ʀᴇsᴘᴇᴄᴛ ᴇᴠᴇʀʏᴏɴᴇ &amp; ᴇɴᴊᴏʏ ᴛʜᴇ ᴠɪʙᴇs."
    "</blockquote>\n"
    "<code>ᴜsᴇʀɴᴀᴍᴇ: {username}</code>\n"
    "<code>ɪᴅ: {id}</code>"
)

def _get_settings(chat_id: int):
    cursor.execute("SELECT enabled, custom_text FROM welcome_settings WHERE chat_id = ?", (chat_id,))
    row = cursor.fetchone()
    if row is None:
        return True, None
    return bool(row[0]), row[1]

def _set_enabled(chat_id: int, enabled: bool):
    cursor.execute(
        "INSERT INTO welcome_settings (chat_id, enabled) VALUES (?, ?) "
        "ON CONFLICT(chat_id) DO UPDATE SET enabled = excluded.enabled",
        (chat_id, 1 if enabled else 0),
    )
    conn.commit()

def _set_custom_text(chat_id: int, text: str | None):
    cursor.execute(
        "INSERT INTO welcome_settings (chat_id, enabled, custom_text) VALUES (?, 1, ?) "
        "ON CONFLICT(chat_id) DO UPDATE SET custom_text = excluded.custom_text, enabled = 1",
        (chat_id, text),
    )
    conn.commit()

async def _is_admin(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int) -> bool:
    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False

def _build_welcome_text(user, chat_title: str, custom_text: str | None) -> str:
    mention = user.mention_html()
    safe_name = (user.first_name or "Friend").replace("<", "&lt;").replace(">", "&gt;")
    safe_title = (chat_title or "ᴘʀɪᴠᴀᴄʏ ʜᴜʙ").replace("<", "&lt;").replace(">", "&gt;")
    username = f"@{user.username}" if user.username else "None"
    template = custom_text if custom_text else DEFAULT_WELCOME

    try:
        return template.format(
            mention=mention,
            name=safe_name,
            username=username,
            id=user.id,
            chat_title=safe_title,
        )
    except Exception:
        return (
            f"<blockquote>{template}</blockquote>\n"
            f"{mention}\n"
            f"<code>ᴜsᴇʀɴᴀᴍᴇ: {username}</code>\n"
            f"<code>ɪᴅ: {user.id}</code>"
        )

async def welcome_new_member_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.new_chat_members:
        return
    if update.effective_chat.type not in ("group", "supergroup"):
        return

    enabled, custom_text = _get_settings(update.effective_chat.id)
    if not enabled:
        return

    chat_title = update.effective_chat.title or "ᴘʀɪᴠᴀᴄʏ ʜᴜʙ"
    for member in update.message.new_chat_members:
        if member.is_bot:
            continue
        try:
            await update.message.reply_text(
                _build_welcome_text(member, chat_title, custom_text),
                parse_mode="HTML", disable_web_page_preview=True,
            )
        except Exception as e:
            logger.warning(f"Welcome send error: {e}")

async def welcome_chat_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cm = update.chat_member
    if not cm or cm.chat.type not in ("group", "supergroup"):
        return

    enabled, custom_text = _get_settings(cm.chat.id)
    if not enabled:
        return

    old_status = cm.old_chat_member.status
    new_status = cm.new_chat_member.status
    member = cm.new_chat_member.user
    if member.is_bot:
        return

    if old_status in ("left", "kicked") and new_status == "member":
        chat_title = cm.chat.title or "ᴘʀɪᴠᴀᴄʏ ʜᴜʙ"
        try:
            await context.bot.send_message(
                chat_id=cm.chat.id,
                text=_build_welcome_text(member, chat_title, custom_text),
                parse_mode="HTML", disable_web_page_preview=True,
            )
        except Exception as e:
            logger.warning(f"Welcome chat_member error: {e}")

async def _send_status(update: Update, chat_id: int, chat_title: str):
    enabled, custom_text = _get_settings(chat_id)
    status = "ᴏɴ" if enabled else "ᴏꜰꜰ"
    mode = "ᴄᴜsᴛᴏᴍ" if custom_text else "ᴅᴇꜰᴀᴜʟᴛ"
    safe_title = (chat_title or "ᴘʀɪᴠᴀᴄʏ ʜᴜʙ").replace("<", "&lt;").replace(">", "&gt;")
    await update.message.reply_text(
        f"<blockquote>"
        f"<b>{safe_title} — ᴡᴇʟᴄᴏᴍᴇ</b>\n"
        f"• sᴛᴀᴛᴜs: <b>{status}</b>\n"
        f"• ᴍᴏᴅᴇ: <b>{mode}</b>\n\n"
        f"<code>/pwelcome</code> — sᴛᴀᴛᴜs &amp; ᴄᴏᴍᴍᴀɴᴅs\n"
        f"<code>/psetwelcome &lt;text&gt;</code> — sᴇᴛ ᴄᴜsᴛᴏᴍ\n"
        f"<code>/pwelcome on</code> — ᴛᴜʀɴ ᴏɴ\n"
        f"<code>/pwelcome off</code> — ᴛᴜʀɴ ᴏꜰꜰ\n"
        f"<code>/pwelcome test</code> — ᴘʀᴇᴠɪᴇᴡ\n"
        f"<code>/pwelcome reset</code> — ᴅᴇꜰᴀᴜʟᴛ\n\n"
        f"<b>ᴛᴀɢs:</b> <code>{{mention}}</code>, <code>{{username}}</code>, <code>{{id}}</code>, <code>{{chat_title}}</code>, <code>{{name}}</code>"
        f"</blockquote>",
        parse_mode="HTML", disable_web_page_preview=True,
    )

async def pwelcome_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or update.effective_chat.type not in ("group", "supergroup"):
        await update.message.reply_text(
            "<blockquote>ᴜsᴇ <code>/pwelcome</code>, <code>/pwelcome on</code>, <code>/pwelcome off</code>, ᴏʀ <code>/psetwelcome &lt;text&gt;</code> ɪɴ ʏᴏᴜʀ ɢʀᴏᴜᴘ.</blockquote>",
            parse_mode="HTML", disable_web_page_preview=True,
        )
        return

    chat_id = update.effective_chat.id
    if not await _is_admin(context, chat_id, update.effective_user.id):
        await update.message.reply_text(
            "<blockquote>ᴏɴʟʏ ɢʀᴏᴜᴘ ᴀᴅᴍɪɴs ᴄᴀɴ ᴍᴀɴᴀɢᴇ ᴡᴇʟᴄᴏᴍᴇ sᴇᴛᴛɪɴɢs.</blockquote>",
            parse_mode="HTML", disable_web_page_preview=True,
        )
        return

    arg = context.args[0].lower() if context.args else ""
    chat_title = update.effective_chat.title or "ᴘʀɪᴠᴀᴄʏ ʜᴜʙ"

    if arg == "on":
        _set_enabled(chat_id, True)
        await update.message.reply_text("<blockquote>✅ <b>ᴡᴇʟᴄᴏᴍᴇ ɪs ɴᴏᴡ ᴏɴ.</b></blockquote>", parse_mode="HTML")
    elif arg == "off":
        _set_enabled(chat_id, False)
        await update.message.reply_text("<blockquote>⛔ <b>ᴡᴇʟᴄᴏᴍᴇ ɪs ɴᴏᴡ ᴏꜰꜰ.</b></blockquote>", parse_mode="HTML")
    elif arg == "reset":
        _set_custom_text(chat_id, None)
        await update.message.reply_text("<blockquote>🔄 <b>ᴡᴇʟᴄᴏᴍᴇ ʀᴇsᴇᴛ ᴛᴏ ᴅᴇꜰᴀᴜʟᴛ.</b></blockquote>", parse_mode="HTML")
    elif arg == "test":
        _, custom_text = _get_settings(chat_id)
        await update.message.reply_text(
            _build_welcome_text(update.effective_user, chat_title, custom_text),
            parse_mode="HTML", disable_web_page_preview=True,
        )
    else:
        await _send_status(update, chat_id, chat_title)

async def psetwelcome_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or update.effective_chat.type not in ("group", "supergroup"):
        return

    chat_id = update.effective_chat.id
    if not await _is_admin(context, chat_id, update.effective_user.id):
        await update.message.reply_text(
            "<blockquote>ᴏɴʟʏ ɢʀᴏᴜᴘ ᴀᴅᴍɪɴs ᴄᴀɴ sᴇᴛ ᴛʜᴇ ᴡᴇʟᴄᴏᴍᴇ ᴍᴇssᴀɢᴇ.</blockquote>",
            parse_mode="HTML", disable_web_page_preview=True,
        )
        return

    reply = update.message.reply_to_message
    new_text = None

    if reply:
        new_text = (reply.text_html or reply.caption_html or reply.text or reply.caption or "").strip()
    elif context.args:
        raw_html = update.message.text_html or update.message.text
        new_text = raw_html.split(None, 1)[1].strip()

    if not new_text:
        await update.message.reply_text(
            "<blockquote>"
            "ᴜsᴇ: <code>/psetwelcome ʏᴏᴜʀ ᴍᴇssᴀɢᴇ {mention}</code>\n"
            "ᴏʀ <b>ʀᴇᴘʟʏ</b> ᴛᴏ ᴀɴʏ ᴍᴇssᴀɢᴇ ᴡɪᴛʜ <code>/psetwelcome</code>\n"
            "ᴛᴀɢs: <code>{mention}</code>, <code>{username}</code>, <code>{id}</code>, <code>{chat_title}</code>, <code>{name}</code>"
            "</blockquote>",
            parse_mode="HTML", disable_web_page_preview=True,
        )
        return

    _set_custom_text(chat_id, new_text)
    await update.message.reply_text(
        "<blockquote>✅ <b>ᴄᴜsᴛᴏᴍ ᴡᴇʟᴄᴏᴍᴇ sᴀᴠᴇᴅ &amp; ᴛᴜʀɴᴇᴅ ᴏɴ.</b></blockquote>",
        parse_mode="HTML", disable_web_page_preview=True,
    )

async def p_welcome_text_trigger(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    if update.effective_chat.type not in ("group", "supergroup"):
        return

    raw = update.message.text.strip()
    low = raw.lower()
    chat_id = update.effective_chat.id
    chat_title = update.effective_chat.title or "ᴘʀɪᴠᴀᴄʏ ʜᴜʙ"

    if not await _is_admin(context, chat_id, update.effective_user.id):
        return

    if low in ("p welcome", "/p welcome"):
        await _send_status(update, chat_id, chat_title)
    elif low in ("p welcome on", "/p welcome on"):
        _set_enabled(chat_id, True)
        await update.message.reply_text("<blockquote>✅ <b>ᴡᴇʟᴄᴏᴍᴇ ɪs ɴᴏᴡ ᴏɴ.</b></blockquote>", parse_mode="HTML")
    elif low in ("p welcome off", "/p welcome off"):
        _set_enabled(chat_id, False)
        await update.message.reply_text("<blockquote>⛔ <b>ᴡᴇʟᴄᴏᴍᴇ ɪs ɴᴏᴡ ᴏꜰꜰ.</b></blockquote>", parse_mode="HTML")
    elif low in ("p welcome reset", "/p welcome reset"):
        _set_custom_text(chat_id, None)
        await update.message.reply_text("<blockquote>🔄 <b>ᴡᴇʟᴄᴏᴍᴇ ʀᴇsᴇᴛ ᴛᴏ ᴅᴇꜰᴀᴜʟᴛ.</b></blockquote>", parse_mode="HTML")
    elif low in ("p welcome test", "/p welcome test"):
        _, custom_text = _get_settings(chat_id)
        await update.message.reply_text(
            _build_welcome_text(update.effective_user, chat_title, custom_text),
            parse_mode="HTML", disable_web_page_preview=True,
        )
    elif low in ("p set welcome", "/p set welcome") and update.message.reply_to_message:
        r = update.message.reply_to_message
        txt = (r.text_html or r.caption_html or r.text or r.caption or "").strip()
        if txt:
            _set_custom_text(chat_id, txt)
            await update.message.reply_text(
                "<blockquote>✅ <b>ᴄᴜsᴛᴏᴍ ᴡᴇʟᴄᴏᴍᴇ sᴀᴠᴇᴅ &amp; ᴛᴜʀɴᴇᴅ ᴏɴ.</b></blockquote>",
                parse_mode="HTML", disable_web_page_preview=True,
            )
    elif low.startswith("p set welcome ") or low.startswith("/p set welcome "):
        raw_html = update.message.text_html or raw
        parts = raw_html.split(None, 3)
        if len(parts) >= 4:
            _set_custom_text(chat_id, parts[3].strip())
            await update.message.reply_text(
                "<blockquote>✅ <b>ᴄᴜsᴛᴏᴍ ᴡᴇʟᴄᴏᴍᴇ sᴀᴠᴇᴅ &amp; ᴛᴜʀɴᴇᴅ ᴏɴ.</b></blockquote>",
                parse_mode="HTML", disable_web_page_preview=True,
            )

async def _sync_welcome_menu(context: ContextTypes.DEFAULT_TYPE):
    cmds_to_add = [
        BotCommand("pwelcome", "Welcome ON/OFF, test & status"),
        BotCommand("psetwelcome", "Set custom welcome message"),
    ]
    for scope in (BotCommandScopeDefault(), BotCommandScopeAllGroupChats()):
        try:
            existing = list(await context.bot.get_my_commands(scope=scope))
            names = {c.command for c in existing}
            changed = False
            for c in cmds_to_add:
                if c.command not in names:
                    existing.append(c)
                    changed = True
            if changed:
                await context.bot.set_my_commands(existing, scope=scope)
        except Exception as e:
            logger.warning(f"Menu sync error ({scope}): {e}")

def register_welcome(app):
    app.add_handler(CommandHandler("pwelcome", pwelcome_cmd), group=-2)
    app.add_handler(CommandHandler(["psetwelcome", "psetwecome"], psetwelcome_cmd), group=-2)
    app.add_handler(
        MessageHandler(
            filters.TEXT & filters.Regex(r"(?i)^/?p\s+(welcome(\s+(on|off|test|reset))?|set\s+welcome(\s+.+)?)$"),
            p_welcome_text_trigger,
        ),
        group=-2,
    )
    app.add_handler(
        MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome_new_member_msg),
        group=-2,
    )
    app.add_handler(
        ChatMemberHandler(welcome_chat_member_update, ChatMemberHandler.CHAT_MEMBER),
        group=-2,
    )

    if app.job_queue:
        app.job_queue.run_once(_sync_welcome_menu, when=6)
