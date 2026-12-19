import sqlite3
import logging
from pathlib import Path
from telegram import Update, BotCommand, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ChatJoinRequestHandler,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent / "bot_data.db"
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cursor = conn.cursor()

# Queue for pending join requests (FIFO: oldest approved first)
cursor.execute('''
    CREATE TABLE IF NOT EXISTS pending_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER,
        user_id INTEGER,
        name TEXT,
        UNIQUE(chat_id, user_id)
    )
''')

# Auto-approve ON/OFF setting per group
cursor.execute('''
    CREATE TABLE IF NOT EXISTS req_settings (
        chat_id INTEGER PRIMARY KEY,
        auto_enabled INTEGER DEFAULT 1
    )
''')
conn.commit()

def _is_enabled(chat_id: int) -> bool:
    cursor.execute("SELECT auto_enabled FROM req_settings WHERE chat_id = ?", (chat_id,))
    row = cursor.fetchone()
    return True if row is None else bool(row[0])

def _set_enabled(chat_id: int, enabled: bool):
    cursor.execute(
        "INSERT INTO req_settings (chat_id, auto_enabled) VALUES (?, ?) "
        "ON CONFLICT(chat_id) DO UPDATE SET auto_enabled = excluded.auto_enabled",
        (chat_id, 1 if enabled else 0),
    )
    conn.commit()

async def _is_admin(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int) -> bool:
    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False

async def capture_join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Stores incoming join requests so the 30-min job can approve 1 at a time."""
    req = update.chat_join_request
    if not req:
        return
    try:
        cursor.execute(
            "INSERT OR IGNORE INTO pending_requests (chat_id, user_id, name) VALUES (?, ?, ?)",
            (req.chat.id, req.from_user.id, req.from_user.first_name or "User"),
        )
        conn.commit()
    except Exception as e:
        logger.warning(f"capture_join_request error: {e}")

async def _approve_one(context: ContextTypes.DEFAULT_TYPE, chat_id: int):
    """Approves the oldest pending request for a chat. Returns (success, name)."""
    cursor.execute(
        "SELECT id, user_id, name FROM pending_requests WHERE chat_id = ? ORDER BY id ASC LIMIT 1",
        (chat_id,),
    )
    row = cursor.fetchone()
    if not row:
        return False, None

    row_id, user_id, name = row
    try:
        await context.bot.approve_chat_join_request(chat_id=chat_id, user_id=user_id)
        cursor.execute("DELETE FROM pending_requests WHERE id = ?", (row_id,))
        conn.commit()
        return True, name
    except Exception as e:
        logger.warning(f"Could not approve {user_id} in {chat_id}: {e}")
        # Remove stale/invalid request (e.g., user already joined or cancelled)
        cursor.execute("DELETE FROM pending_requests WHERE id = ?", (row_id,))
        conn.commit()
        return False, None

async def auto_approve_job(context: ContextTypes.DEFAULT_TYPE):
    """Runs every 30 minutes and approves 1 pending request per enabled group."""
    cursor.execute("SELECT DISTINCT chat_id FROM pending_requests")
    chats = [r[0] for r in cursor.fetchall()]

    for chat_id in chats:
        if _is_enabled(chat_id):
            approved, name = await _approve_one(context, chat_id)
            if approved:
                logger.info(f"Auto-approved 1 request ({name}) in chat {chat_id}")

def _build_menu_text_and_kb(chat_id: int):
    cursor.execute("SELECT COUNT(*) FROM pending_requests WHERE chat_id = ?", (chat_id,))
    count = cursor.fetchone()[0]
    enabled = _is_enabled(chat_id)
    status_text = "ON (1 request / 30 min)" if enabled else "OFF"
    toggle_label = "Turn OFF Auto-Accept" if enabled else "Turn ON Auto-Accept"

    text = (
        f"📥 <b>Pending Join Requests</b>\n\n"
        f"• Pending in queue: <b>{count}</b>\n"
        f"• Auto-accept: <b>{status_text}</b>"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("Accept 1 Now", callback_data="acceptreq:one")],
        [InlineKeyboardButton(toggle_label, callback_data="acceptreq:toggle")],
    ])
    return text, kb

async def acceptreq_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or update.effective_chat.type not in ("group", "supergroup"):
        await update.message.reply_text("Use /acceptreq inside your group.")
        return

    chat_id = update.effective_chat.id
    if not await _is_admin(context, chat_id, update.effective_user.id):
        await update.message.reply_text("Only group admins can use /acceptreq.")
        return

    text, kb = _build_menu_text_and_kb(chat_id)
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=kb)

async def acceptreq_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data.startswith("acceptreq:"):
        return

    chat_id = query.message.chat.id
    if not await _is_admin(context, chat_id, query.from_user.id):
        await query.answer("Only admins can use these buttons.", show_alert=True)
        return

    action = query.data.split(":", 1)[1]
    if action == "one":
        approved, name = await _approve_one(context, chat_id)
        if approved:
            await query.answer(f"Approved {name}!")
        else:
            await query.answer("No pending requests in queue.", show_alert=True)
    elif action == "toggle":
        _set_enabled(chat_id, not _is_enabled(chat_id))
        await query.answer("Auto-accept setting updated.")

    text, kb = _build_menu_text_and_kb(chat_id)
    try:
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=kb)
    except Exception:
        pass

async def _add_acceptreq_menu_cmd(app):
    try:
        existing = list(await app.bot.get_my_commands())
        existing_names = {cmd.command for cmd in existing}
        if "acceptreq" not in existing_names:
            existing.append(BotCommand("acceptreq", "Manage pending join requests (1 / 30 min)"))
            await app.bot.set_my_commands(existing)
            logger.info("Added /acceptreq to Telegram Menu Button")
    except Exception as e:
        logger.warning(f"Could not update menu commands: {e}")

def register_acceptreq(app):
    app.add_handler(ChatJoinRequestHandler(capture_join_request))
    app.add_handler(CommandHandler("acceptreq", acceptreq_command))
    app.add_handler(CallbackQueryHandler(acceptreq_callback, pattern=r"^acceptreq:"))

    # Approve 1 request every 30 minutes (1800 seconds)
    if app.job_queue:
        app.job_queue.run_repeating(auto_approve_job, interval=1800, first=60)
    else:
        logger.warning("job_queue not available; auto-approve timer skipped")

    # Safely append /acceptreq to the existing Telegram Menu Button
    old_post_init = app.post_init
    async def combined_post_init(application):
        if old_post_init:
            await old_post_init(application)
        await _add_acceptreq_menu_cmd(application)

    app.post_init = combined_post_init
