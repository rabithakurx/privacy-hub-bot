import os
import logging
from telegram import Update
from telegram.ext import (
    MessageHandler,
    CommandHandler,
    ContextTypes,
    filters,
)
from pymongo import MongoClient

logger = logging.getLogger(__name__)

# MongoDB Connection (Render/Termux environment variable)
MONGO_URI = os.getenv("MONGO_URI")
_client = MongoClient(MONGO_URI) if MONGO_URI else None
_db = _client["privacy_hub_db"] if _client else None
users_col = _db["user_stats"] if _db is not None else None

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
    4: {"name": "Level 3 Admin", "total_req": 40000, "weekly_req": 2500},
}

def _get_user_doc(chat_id: int, user_id: int, name: str):
    if users_col is None:
        return None
    doc = users_col.find_one({"chat_id": chat_id, "user_id": user_id})
    if not doc:
        doc = {
            "chat_id": chat_id,
            "user_id": user_id,
            "name": name,
            "total_msgs": 0,
            "weekly_msgs": 0,
            "tier": 0,
            "is_bot_promoted": False,
            "demoted_from": 0,
        }
        users_col.insert_one(doc)
    return doc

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
                can_invite_users=False, can_change_info=False,
                can_promote_members=False,
            )
            await context.bot.set_chat_administrator_custom_title(chat_id, user_id, "ᴍᴜᴛᴇʀ")
        elif tier == 2:
            await context.bot.promote_chat_member(
                chat_id=chat_id, user_id=user_id,
                can_manage_chat=True, can_restrict_members=True,
                can_delete_messages=True, can_pin_messages=False,
                can_invite_users=True,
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
                can_invite_users=True, can_manage_video_chats=True,
                can_change_info=True,
            )
            await context.bot.set_chat_administrator_custom_title(chat_id, user_id, "ʟᴠʟ 3 ᴀᴅᴍɪɴ")
        return True
    except Exception as e:
        logger.warning(f"Rights update error for {user_id} in {chat_id}: {e}")
        return False

async def is_manual_admin(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int, doc: dict) -> bool:
    if doc and doc.get("is_bot_promoted", False):
        return False
    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False

async def track_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if users_col is None or not update.message or not update.effective_user or update.effective_user.is_bot:
        return
    if update.effective_chat.type not in ("group", "supergroup"):
        return

    chat_id = update.effective_chat.id
    user = update.effective_user
    doc = _get_user_doc(chat_id, user.id, user.first_name)
    if not doc:
        return

    new_total = doc["total_msgs"] + 1
    new_weekly = doc["weekly_msgs"] + 1
    current_tier = doc["tier"]
    demoted_from = doc.get("demoted_from", 0)

    users_col.update_one(
        {"chat_id": chat_id, "user_id": user.id},
        {"$set": {"total_msgs": new_total, "weekly_msgs": new_weekly, "name": user.first_name}},
    )

    if await is_manual_admin(context, chat_id, user.id, doc):
        return

    mention = f'<a href="tg://user?id={user.id}">{user.first_name}</a>'

    # Re-promotion check
    if demoted_from > 0:
        req_weekly = TIERS[demoted_from]["weekly_req"]
        if new_weekly >= req_weekly:
            if await apply_tier_rights(context, chat_id, user.id, demoted_from):
                users_col.update_one(
                    {"chat_id": chat_id, "user_id": user.id},
                    {"$set": {"tier": demoted_from, "is_bot_promoted": True, "demoted_from": 0}},
                )
                role_name = TIERS[demoted_from]["name"]
                msg = (
                    f"🎉 <b>{sc('congratulations')} {mention}!</b>\n\n"
                    f"{sc(f'you completed {new_weekly} weekly chats and got your')} <b>{sc(role_name)}</b> {sc('power back!')}\n"
                    f"{sc('keep staying active every week to maintain your role.')}"
                )
                await update.message.reply_text(msg, parse_mode="HTML")
            return

    # Total message promotion check
    target_tier = current_tier
    for t in [4, 3, 2, 1]:
        if new_total >= TIERS[t]["total_req"]:
            target_tier = max(current_tier, t)
            break

    if target_tier > current_tier:
        if await apply_tier_rights(context, chat_id, user.id, target_tier):
            users_col.update_one(
                {"chat_id": chat_id, "user_id": user.id},
                {"$set": {"tier": target_tier, "is_bot_promoted": True, "demoted_from": 0}},
            )
            role_name = TIERS[target_tier]["name"]
            req_total = TIERS[target_tier]["total_req"]
            req_weekly = TIERS[target_tier]["weekly_req"]

            extra = sc("now you can mute and warn members in this group!") if target_tier == 1 else sc(f"you have been promoted to {role_name}!")
            msg = (
                f"🎉 <b>{sc('congratulations')} {mention}!</b>\n\n"
                f"{sc(f'you reached {req_total:,} messages and unlocked the')} <b>{sc(role_name)}</b> {sc('tag!')}\n"
                f"{extra}\n\n"
                f"📌 {sc(f'weekly requirement: {req_weekly:,} chats/week to keep this power.')}"
            )
            await update.message.reply_text(msg, parse_mode="HTML")

async def weekly_tier_check(context: ContextTypes.DEFAULT_TYPE):
    if users_col is None:
        return
    logger.info("Running weekly tier check...")
    all_promoted = list(users_col.find({"tier": {"$gt": 0}, "is_bot_promoted": True}))

    for doc in all_promoted:
        chat_id = doc["chat_id"]
        user_id = doc["user_id"]
        tier = doc["tier"]
        weekly_msgs = doc.get("weekly_msgs", 0)
        name = doc.get("name", "User")
        req_weekly = TIERS[tier]["weekly_req"]

        if weekly_msgs < req_weekly:
            if await apply_tier_rights(context, chat_id, user_id, 0):
                users_col.update_one(
                    {"chat_id": chat_id, "user_id": user_id},
                    {"$set": {"tier": 0, "is_bot_promoted": False, "demoted_from": tier}},
                )
                role_name = TIERS[tier]["name"]
                mention = f'<a href="tg://user?id={user_id}">{name}</a>'
                msg = (
                    f"⚠️ <b>{sc('you are demoted')} {mention}!</b>\n\n"
                    f"{sc(f'your {role_name} power has been removed.')}\n"
                    f"<b>{sc('reason:')}</b> {sc(f'you only sent {weekly_msgs:,} chats this week (required: {req_weekly:,}).')}\n\n"
                    f"🔄 {sc(f'if you want your {role_name} power back in the future, just stay active and reach {req_weekly:,} chats in a week — you will be automatically promoted again!')}"
                )
                try:
                    await context.bot.send_message(chat_id=chat_id, text=msg, parse_mode="HTML")
                except Exception as e:
                    logger.warning(f"Could not send demotion message in {chat_id}: {e}")

    users_col.update_many({}, {"$set": {"weekly_msgs": 0}})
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
        doc = users_col.find_one({"chat_id": chat_id, "user_id": user.id}) if users_col is not None else None
        mention = f'<a href="tg://user?id={user.id}">{user.first_name}</a>'

        if member.status == "creator":
            tag = "ᴏᴡɴᴇʀ"
        elif doc and doc.get("is_bot_promoted", False):
            tier = doc.get("tier", 0)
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
        logger.warning("job_queue not available; install python-telegram-bot[job-queue]")
