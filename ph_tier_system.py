import os
import sqlite3
import logging
from pathlib import Path
from telegram import Update
from telegram.ext import (
    MessageHandler,
    CommandHandler,
    ContextTypes,
    filters,
)

logger = logging.getLogger(__name__)

# SQLite Database Setup (Data permanently saved locally)
DB_PATH = Path(__file__).parent / "bot_data.db"
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cursor = conn.cursor()
cursor.execute('''
    CREATE TABLE IF NOT EXISTS user_stats (
        chat_id INTEGER,
        user_id INTEGER,
        name TEXT,
        total_msgs INTEGER DEFAULT 0,
        weekly_msgs INTEGER DEFAULT 0,
        tier INTEGER DEFAULT 0,
        is_bot_promoted INTEGER DEFAULT 0,
        demoted_from INTEGER DEFAULT 0,
        PRIMARY KEY (chat_id, user_id)
    )
''')
conn.commit()

SMALL_CAPS_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ",
)

def sc(text: str) -> str:
    return text.translate(SMALL_CAPS_MAP)

TIERS = {
    0: {"name": "Member", "total_req": 0, "weekly_req": 0},
    1: {"name": "Muter", "total_req": 5000, "weekly_req": 700},
    2: {"name": "Level 1 Admin", "total_req": 15000, "weekly_req": 2000},
    3: {"name": "Level 2 Admin", "total_req": 25000, "weekly_req": 2500},
    4: {"name": "Level 3 Admin", "total_req": 35000, "weekly_req": 3000},
}

def _get_user_doc(chat_id: int, user_id: int, name: str):
    cursor.execute(
        "SELECT total_msgs, weekly_msgs, tier, is_bot_promoted, demoted_from FROM user_stats WHERE chat_id = ? AND user_id = ?",
        (chat_id, user_id),
    )
    row = cursor.fetchone()
    if not row:
        cursor.execute(
            "INSERT INTO user_stats (chat_id, user_id, name, total_msgs, weekly_msgs, tier, is_bot_promoted, demoted_from) VALUES (?, ?, ?, 0, 0, 0, 0, 0)",
            (chat_id, user_id, name),
        )
        conn.commit()
        return {"total_msgs": 0, "weekly_msgs": 0, "tier": 0, "is_bot_promoted": False, "demoted_from": 0}
    return {
        "total_msgs": row[0],
        "weekly_msgs": row[1],
        "tier": row[2],
        "is_bot_promoted": bool(row[3]),
        "demoted_from": row[4],
    }

async def apply_tier_rights(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int, tier: int):
    try:
        if tier == 0:
            await context.bot.promote_chat_member(
                chat_id=chat_id, user_id=user_id,
                can_manage_chat=False, can_delete_messages=False,
                can_manage_video_chats=False, can_restrict_members=False,
                can_promote_members=False, can_change_info=False,
                can_invite_users=False, can_pin_messages=False,
            )
        elif tier == 1:
            await context.bot.promote_chat_member(
                chat_id=chat_id, user_id=user_id,
                can_manage_chat=True, can_restrict_members=True,
                can_delete_messages=False, can_pin_messages=False,
                can_invite_users=False, can_change_info=False, can_promote_members=False,
            )
            await context.bot.set_chat_administrator_custom_title(chat_id, user_id, "ᴍᴜᴛᴇʀ")
        elif tier == 2:
            await context.bot.promote_chat_member(
                chat_id=chat_id, user_id=user_id,
                can_manage_chat=True, can_restrict_members=True,
                can_delete_messages=True, can_pin_messages=False, can_invite_users=True,
            )
            await context.bot.set_chat_administrator_custom_title(chat_id, user_id, "ʟᴠʟ 1 ᴀᴅᴍɪɴ")
        elif tier == 3:
            await context.bot.promote_chat_member(
                chat_id=chat_id, user_id=user_id,
                can_manage_chat=True, can_restrict_members=True,
                can_delete_messages=True, can_pin_messages=True,
                can_invite_users=True, can_manage_video_chats=True,
            )
            await context.bot.set_chat_administrator_custom_title(chat_id, user_id, "ʟᴠʟ 2 ᴀᴅᴍɪɴ")
        elif tier == 4:
            await context.bot.promote_chat_member(
                chat_id=chat_id, user_id=user_id,
                can_manage_chat=True, can_restrict_members=True,
                can_delete_messages=True, can_pin_messages=True,
                can_invite_users=True, can_manage_video_chats=True, can_change_info=True,
            )
            await context.bot.set_chat_administrator_custom_title(chat_id, user_id, "ʟᴠʟ 3 ᴀᴅᴍɪɴ")
        return True
    except Exception as e:
        logger.warning(f"Rights update error: {e}")
        return False

async def is_manual_admin(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int, doc: dict) -> bool:
    if doc.get("is_bot_promoted", False):
        return False
    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False

async def track_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user or update.effective_user.is_bot:
        return
    if update.effective_chat.type not in ("group", "supergroup"):
        return

    chat_id = update.effective_chat.id
    user = update.effective_user
    doc = _get_user_doc(chat_id, user.id, user.first_name)

    new_total = doc["total_msgs"] + 1
    new_weekly = doc["weekly_msgs"] + 1
    current_tier = doc["tier"]
    demoted_from = doc["demoted_from"]

    cursor.execute(
        "UPDATE user_stats SET total_msgs = ?, weekly_msgs = ?, name = ? WHERE chat_id = ? AND user_id = ?",
        (new_total, new_weekly, user.first_name, chat_id, user.id),
    )
    conn.commit()

    if await is_manual_admin(context, chat_id, user.id, doc):
        return

    mention = f'<a href="tg://user?id={user.id}">{user.first_name}</a>'

    # Recovery after demotion
    if demoted_from > 0:
        req_weekly = TIERS[demoted_from]["weekly_req"]
        if new_weekly >= req_weekly:
            if await apply_tier_rights(context, chat_id, user.id, demoted_from):
                cursor.execute(
                    "UPDATE user_stats SET tier = ?, is_bot_promoted = 1, demoted_from = 0 WHERE chat_id = ? AND user_id = ?",
                    (demoted_from, chat_id, user.id),
                )
                conn.commit()
                role_name = TIERS[demoted_from]["name"]
                msg = (
                    f"🎉 <b>{sc('congratulations')} {mention}!</b>\n\n"
                    f"{sc(f'you completed {new_weekly:,} weekly chats and got your')} <b>{sc(role_name)}</b> {sc('power back!')}\n"
                    f"{sc('keep staying active every week to maintain your title.')}"
                )
                await update.message.reply_text(msg, parse_mode="HTML")
            return

    # Auto-promotion check
    target_tier = current_tier
    for t in [4, 3, 2, 1]:
        if new_total >= TIERS[t]["total_req"]:
            target_tier = max(current_tier, t)
            break

    if target_tier > current_tier:
        if await apply_tier_rights(context, chat_id, user.id, target_tier):
            cursor.execute(
                "UPDATE user_stats SET tier = ?, is_bot_promoted = 1, demoted_from = 0 WHERE chat_id = ? AND user_id = ?",
                (target_tier, chat_id, user.id),
            )
            conn.commit()
            role_name = TIERS[target_tier]["name"]
            req_total = TIERS[target_tier]["total_req"]
            req_weekly = TIERS[target_tier]["weekly_req"]

            if target_tier == 1:
                permissions_info = sc("you are now an official muter — you can mute and warn members in this group.")
            elif target_tier == 2:
                permissions_info = sc("you are now an official level 1 admin — you can mute, warn, and delete messages.")
            elif target_tier == 3:
                permissions_info = sc("you are now an official level 2 admin — you can restrict members, delete/pin messages, and manage video chats.")
            else:
                permissions_info = sc("you are now an official level 3 admin with full administrative authority.")

            msg = (
                f"🎉 <b>{sc('congratulations')} {mention}!</b>\n\n"
                f"{sc(f'you reached {req_total:,} total chats and unlocked')} <b>{sc(role_name)}</b>!\n\n"
                f"{permissions_info}\n\n"
                f"📌 <b>{sc('weekly quota:')}</b> {sc(f'{req_weekly:,} chats/week required to keep this power.')}"
            )
            await update.message.reply_text(msg, parse_mode="HTML")

async def weekly_tier_check(context: ContextTypes.DEFAULT_TYPE):
    logger.info("Running weekly tier check...")
    cursor.execute("SELECT chat_id, user_id, tier, weekly_msgs, name FROM user_stats WHERE tier > 0 AND is_bot_promoted = 1")
    all_promoted = cursor.fetchall()

    for chat_id, user_id, tier, weekly_msgs, name in all_promoted:
        req_weekly = TIERS[tier]["weekly_req"]
        if weekly_msgs < req_weekly:
            if await apply_tier_rights(context, chat_id, user_id, 0):
                cursor.execute(
                    "UPDATE user_stats SET tier = 0, is_bot_promoted = 0, demoted_from = ? WHERE chat_id = ? AND user_id = ?",
                    (tier, chat_id, user_id),
                )
                conn.commit()
                role_name = TIERS[tier]["name"]
                mention = f'<a href="tg://user?id={user_id}">{name}</a>'
                msg = (
                    f"⚠️ <b>{sc('you are demoted')} {mention}!</b>\n\n"
                    f"{sc('your official')} <b>{sc(role_name)}</b> {sc('power has been removed.')}\n"
                    f"<b>{sc('reason:')}</b> {sc(f'you only sent {weekly_msgs:,} chats this week (required: {req_weekly:,}).')}\n\n"
                    f"🔄 {sc('to regain your')} <b>{sc(role_name)}</b> {sc(f'power, reach {req_weekly:,} chats in a week and you will be promoted again automatically!')}"
                )
                try:
                    await context.bot.send_message(chat_id=chat_id, text=msg, parse_mode="HTML")
                except Exception as e:
                    logger.warning(f"Could not send demotion message: {e}")

    cursor.execute("UPDATE user_stats SET weekly_msgs = 0")
    conn.commit()
    logger.info("Weekly counters reset complete.")

async def list_admins(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type not in ("group", "supergroup"):
        await update.message.reply_text(sc("this command works only in groups."))
        return

    chat_id = update.effective_chat.id
    try:
        admins = await context.bot.get_chat_administrators(chat_id)
    except Exception as e:
        await update.message.reply_text(f"Error fetching admins: {e}")
        return

    lines = [f"👑 <b>{sc('group admins list')}</b>\n"]
    for member in admins:
        user = member.user
        if user.is_bot:
            continue
        cursor.execute("SELECT tier, is_bot_promoted FROM user_stats WHERE chat_id = ? AND user_id = ?", (chat_id, user.id))
        row = cursor.fetchone()
        mention = f'<a href="tg://user?id={user.id}">{user.first_name}</a>'

        if member.status == "creator":
            tag = "ᴏᴡɴᴇʀ"
        elif row and bool(row[1]):
            tier = row[0]
            tag = sc(f"{TIERS[tier]['name']} (Auto)")
        else:
            custom = member.custom_title or "Admin"
            tag = sc(f"{custom} (Manual)")

        lines.append(f"• {mention} — <code>{tag}</code>")

    await update.message.reply_text("\n".join(lines), parse_mode="HTML")

async def p_admins_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.args and context.args[0].lower() == "admins":
        await list_admins(update, context)

def register_tier_system(app):
    app.add_handler(CommandHandler("padmins", list_admins))
    app.add_handler(CommandHandler("p", p_admins_router), group=2)
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, track_message), group=5)
    if app.job_queue:
        app.job_queue.run_repeating(weekly_tier_check, interval=604800, first=604800)
    else:
        logger.warning("job_queue not available")
