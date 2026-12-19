import sqlite3
import asyncio
import logging
from pathlib import Path
from telegram import Update
from telegram.ext import CommandHandler, MessageHandler, ContextTypes, filters

logger = logging.getLogger(__name__)

# Same SQLite database as your tier system
DB_PATH = Path(__file__).parent / "bot_data.db"
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cursor = conn.cursor()
cursor.execute('''
    CREATE TABLE IF NOT EXISTS user_messages (
        chat_id INTEGER,
        user_id INTEGER,
        message_id INTEGER,
        PRIMARY KEY (chat_id, message_id)
    )
''')
conn.commit()

async def save_message_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Saves every user message ID in the group so /delme can delete them."""
    if not update.message or not update.effective_user or update.effective_user.is_bot:
        return
    if update.effective_chat.type not in ("group", "supergroup"):
        return

    try:
        cursor.execute(
            "INSERT OR IGNORE INTO user_messages (chat_id, user_id, message_id) VALUES (?, ?, ?)",
            (update.effective_chat.id, update.effective_user.id, update.message.message_id),
        )
        conn.commit()
    except Exception as e:
        logger.warning(f"save_message_id error: {e}")

async def delme_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Deletes all tracked messages sent by the user who ran /delme."""
    if not update.message or update.effective_chat.type not in ("group", "supergroup"):
        return

    chat_id = update.effective_chat.id
    user_id = update.effective_user.id
    cmd_msg_id = update.message.message_id

    # Small status message
    status_msg = await update.message.reply_text("Deleting all your messages...")

    # Fetch saved message IDs for this user in this group
    cursor.execute(
        "SELECT message_id FROM user_messages WHERE chat_id = ? AND user_id = ?",
        (chat_id, user_id),
    )
    rows = cursor.fetchall()
    msg_ids = [r[0] for r in rows]

    # Also include the /delme command message itself
    if cmd_msg_id not in msg_ids:
        msg_ids.append(cmd_msg_id)

    deleted_count = 0
    for mid in msg_ids:
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=mid)
            deleted_count += 1
        except Exception:
            # Skip messages older than 48 hours or already deleted
            pass
        # Small delay to avoid Telegram rate limit
        await asyncio.sleep(0.05)

    # Clear user's message history from DB
    cursor.execute(
        "DELETE FROM user_messages WHERE chat_id = ? AND user_id = ?",
        (chat_id, user_id),
    )
    conn.commit()

    # Delete the "Deleting all your messages..." popup message too
    try:
        await asyncio.sleep(1)
        await context.bot.delete_message(chat_id=chat_id, message_id=status_msg.message_id)
    except Exception:
        pass

def register_delme(app):
    app.add_handler(CommandHandler(["delme", "dlme"], delme_command))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, save_message_id), group=6)
