import json
import os
from html import escape
from typing import Any, Dict, Optional, Tuple

from telegram import ChatPermissions, Update
from telegram.constants import ChatType, ParseMode
from telegram.ext import (
    ApplicationHandlerStop,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

OWNER_ID = int(os.getenv("OWNER_ID", "8707763476"))
ROLES_FILE = "ph_roles.json"
WARNS_FILE = "ph_warns.json"
CHATS_FILE = "group_chats.json"


def _load_json(path: str, default: Any) -> Any:
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path: str, data: Any) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _is_owner(update: Update) -> bool:
    u = update.effective_user
    return bool(u and int(u.id) == OWNER_ID)


def _get_roles(chat_id: int) -> Dict[str, Any]:
    data = _load_json(ROLES_FILE, {})
    return data.setdefault(str(chat_id), {"mods": {}, "muters": {}})


def _save_roles(chat_id: int, g_roles: Dict[str, Any]) -> None:
    data = _load_json(ROLES_FILE, {})
    data[str(chat_id)] = g_roles
    _save_json(ROLES_FILE, data)


def _has_mod(chat_id: int, user_id: int) -> bool:
    if int(user_id) == OWNER_ID:
        return True
    return str(user_id) in _get_roles(chat_id).get("mods", {})


def _has_muter(chat_id: int, user_id: int) -> bool:
    if _has_mod(chat_id, user_id):
        return True
    return str(user_id) in _get_roles(chat_id).get("muters", {})


async def _resolve_target(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    raw_arg: Optional[str] = None,
) -> Tuple[Optional[int], str]:
    msg = update.effective_message
    if msg and msg.reply_to_message and msg.reply_to_message.from_user:
        tu = msg.reply_to_message.from_user
        return int(tu.id), tu.full_name

    token = (raw_arg or (context.args[0] if context.args else "")).strip()
    if not token:
        return None, ""

    if token.lstrip("-").isdigit():
        return int(token), token

    if token.startswith("@"):
        uname_low = token.lower()
        data = _load_json(CHATS_FILE, {})
        for gdata in data.values():
            if not isinstance(gdata, dict):
                continue
            for uid, rec in gdata.items():
                if str(rec.get("username", "")).lower() == uname_low and uid.lstrip("-").isdigit():
                    return int(uid), str(rec.get("name", token))
        try:
            chat_obj = await context.bot.get_chat(token)
            if chat_obj and chat_obj.id:
                name = getattr(chat_obj, "full_name", None) or getattr(chat_obj, "title", None) or token
                return int(chat_obj.id), name
        except Exception:
            pass
    return None, ""


# ================= OWNER ROLE COMMANDS (/mod, /unmod, /muter, /unmuter) =================

async def cmd_mod(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    if not _is_owner(update):
        await update.message.reply_text("Owner only.")
        raise ApplicationHandlerStop
    tid, tname = await _resolve_target(update, context)
    if not tid:
        await update.message.reply_text("Usage: Reply karke <code>/mod</code> ya <code>/mod @username/id</code>", parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop
    r = _get_roles(update.effective_chat.id)
    r.setdefault("mods", {})[str(tid)] = tname
    _save_roles(update.effective_chat.id, r)
    await update.message.reply_text(
        f"<b>MOD GRANTED</b>\nUser: <b>{escape(tname)}</b> (<code>{tid}</code>)\n"
        f"Powers: <code>.ban</code> / <code>.pban</code>, <code>.unban</code> / <code>.punban</code>, <code>.mute</code> / <code>.pmute</code>, <code>.unmute</code> / <code>.punmute</code>, <code>.warn</code> / <code>.pwarn</code>",
        parse_mode=ParseMode.HTML,
    )
    raise ApplicationHandlerStop


async def cmd_unmod(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    if not _is_owner(update):
        await update.message.reply_text("Owner only.")
        raise ApplicationHandlerStop
    tid, tname = await _resolve_target(update, context)
    if not tid:
        await update.message.reply_text("Usage: Reply karke <code>/unmod</code> ya <code>/unmod @username/id</code>", parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop
    r = _get_roles(update.effective_chat.id)
    r.setdefault("mods", {}).pop(str(tid), None)
    _save_roles(update.effective_chat.id, r)
    await update.message.reply_text(f"<b>MOD REMOVED:</b> <b>{escape(tname)}</b> (<code>{tid}</code>)", parse_mode=ParseMode.HTML)
    raise ApplicationHandlerStop


async def cmd_muter(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    if not _is_owner(update):
        await update.message.reply_text("Owner only.")
        raise ApplicationHandlerStop
    tid, tname = await _resolve_target(update, context)
    if not tid:
        await update.message.reply_text("Usage: Reply karke <code>/muter</code> ya <code>/muter @username/id</code>", parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop
    r = _get_roles(update.effective_chat.id)
    r.setdefault("muters", {})[str(tid)] = tname
    _save_roles(update.effective_chat.id, r)
    await update.message.reply_text(
        f"<b>MUTER GRANTED</b>\nUser: <b>{escape(tname)}</b> (<code>{tid}</code>)\n"
        f"Powers: <code>.mute</code> / <code>.pmute</code>, <code>.unmute</code> / <code>.punmute</code>, <code>.warn</code> / <code>.pwarn</code>",
        parse_mode=ParseMode.HTML,
    )
    raise ApplicationHandlerStop


async def cmd_unmuter(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    if not _is_owner(update):
        await update.message.reply_text("Owner only.")
        raise ApplicationHandlerStop
    tid, tname = await _resolve_target(update, context)
    if not tid:
        await update.message.reply_text("Usage: Reply karke <code>/unmuter</code> ya <code>/unmuter @username/id</code>", parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop
    r = _get_roles(update.effective_chat.id)
    r.setdefault("muters", {}).pop(str(tid), None)
    _save_roles(update.effective_chat.id, r)
    await update.message.reply_text(f"<b>MUTER REMOVED:</b> <b>{escape(tname)}</b> (<code>{tid}</code>)", parse_mode=ParseMode.HTML)
    raise ApplicationHandlerStop


# ================= /padmin <0|1|2|3|4|5> =================

async def cmd_padmin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    if not _is_owner(update):
        await update.message.reply_text("Owner only.")
        raise ApplicationHandlerStop
    chat = update.effective_chat
    if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        await update.message.reply_text("Yeh command group mein use karein.")
        raise ApplicationHandlerStop

    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text(
            "Usage: User ko reply karke:\n"
            "<code>/padmin 0</code> — No power + title: Speak Permission\n"
            "<code>/padmin 1</code> — Delete Messages only\n"
            "<code>/padmin 2</code> — All except Ban, Info Change, Add Admins\n"
            "<code>/padmin 3</code> — All except Info Change & Add Admins\n"
            "<code>/padmin 4</code> — All except Add Admins\n"
            "<code>/padmin 5</code> — Full Admin Powers",
            parse_mode=ParseMode.HTML,
        )
        raise ApplicationHandlerStop

    level = int(context.args[0])
    extra_arg = context.args[1] if len(context.args) > 1 else None
    tid, tname = await _resolve_target(update, context, extra_arg)
    if not tid:
        await update.message.reply_text("User ke message par reply karein ya <code>/padmin 1 @username</code> likhein.", parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop

    if level == 0:
        rights = dict(
            can_manage_chat=True,
            can_delete_messages=False,
            can_manage_video_chats=False,
            can_restrict_members=False,
            can_promote_members=False,
            can_change_info=False,
            can_invite_users=False,
            can_pin_messages=False,
        )
        title = "Speak Permission"
        desc = "No Powers (Title: Speak Permission)"
    elif level == 1:
        rights = dict(
            can_manage_chat=True,
            can_delete_messages=True,
            can_manage_video_chats=False,
            can_restrict_members=False,
            can_promote_members=False,
            can_change_info=False,
            can_invite_users=False,
            can_pin_messages=False,
        )
        title = "Admin L1"
        desc = "Delete Messages Only"
    elif level == 2:
        rights = dict(
            can_manage_chat=True,
            can_delete_messages=True,
            can_manage_video_chats=True,
            can_restrict_members=False,
            can_promote_members=False,
            can_change_info=False,
            can_invite_users=True,
            can_pin_messages=True,
        )
        title = "Admin L2"
        desc = "All except Ban, Info Change & Add Admins"
    elif level == 3:
        rights = dict(
            can_manage_chat=True,
            can_delete_messages=True,
            can_manage_video_chats=True,
            can_restrict_members=True,
            can_promote_members=False,
            can_change_info=False,
            can_invite_users=True,
            can_pin_messages=True,
        )
        title = "Admin L3"
        desc = "All except Info Change & Add Admins"
    elif level == 4:
        rights = dict(
            can_manage_chat=True,
            can_delete_messages=True,
            can_manage_video_chats=True,
            can_restrict_members=True,
            can_promote_members=False,
            can_change_info=True,
            can_invite_users=True,
            can_pin_messages=True,
        )
        title = "Admin L4"
        desc = "All except Add Admins"
    elif level == 5:
        rights = dict(
            can_manage_chat=True,
            can_delete_messages=True,
            can_manage_video_chats=True,
            can_restrict_members=True,
            can_promote_members=True,
            can_change_info=True,
            can_invite_users=True,
            can_pin_messages=True,
        )
        title = "Full Admin"
        desc = "Full Admin Powers"
    else:
        await update.message.reply_text("Valid levels: <code>0, 1, 2, 3, 4, 5</code>", parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop

    try:
        await context.bot.promote_chat_member(chat_id=chat.id, user_id=tid, **rights)
        try:
            await context.bot.set_chat_administrator_custom_title(chat_id=chat.id, user_id=tid, custom_title=title)
        except Exception:
            pass
        await update.message.reply_text(
            f"<b>ADMIN UPDATED (Level {level})</b>\n"
            f"User: <b>{escape(tname)}</b> (<code>{tid}</code>)\n"
            f"Powers: {escape(desc)}",
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        await update.message.reply_text(
            f"<b>Promote Failed:</b> <code>{escape(str(e)[:140])}</code>\n"
            f"<i>Check karein ki bot ke paas 'Add New Admins' permission hai.</i>",
            parse_mode=ParseMode.HTML,
        )
    raise ApplicationHandlerStop


# ================= DOT COMMANDS (.ban/.pban, .unban/.punban, .mute/.pmute, .unmute/.punmute, .warn/.pwarn) =================

async def handle_dot_commands(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or not user or not msg.text:
        return
    if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return

    parts = msg.text.strip().split(maxsplit=1)
    cmd = parts[0].lower()
    valid_cmds = (".ban", ".pban", ".unban", ".punban", ".mute", ".pmute", ".unmute", ".punmute", ".warn", ".pwarn")
    if cmd not in valid_cmds:
        return

    arg = parts[1].strip() if len(parts) > 1 else None
    tid, tname = await _resolve_target(update, context, arg)

    if cmd in (".ban", ".pban", ".unban", ".punban"):
        if not _has_mod(chat.id, user.id):
            await msg.reply_text("Sirf Owner ya <code>/mod</code> hi ban/unban kar sakta hai.", parse_mode=ParseMode.HTML)
            raise ApplicationHandlerStop
    else:
        if not _has_muter(chat.id, user.id):
            await msg.reply_text("Sirf Owner, <code>/mod</code>, ya <code>/muter</code> hi mute/warn kar sakta hai.", parse_mode=ParseMode.HTML)
            raise ApplicationHandlerStop

    if not tid:
        await msg.reply_text(f"Usage: User ke message par reply karke <code>{cmd}</code> ya <code>{cmd} @username/id</code>", parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop

    try:
        if cmd in (".ban", ".pban"):
            await context.bot.ban_chat_member(chat.id, tid)
            await msg.reply_text(f"<b>BANNED:</b> <b>{escape(tname)}</b> (<code>{tid}</code>)", parse_mode=ParseMode.HTML)
        elif cmd in (".unban", ".punban"):
            await context.bot.unban_chat_member(chat.id, tid, only_if_banned=True)
            await msg.reply_text(f"<b>UNBANNED:</b> <b>{escape(tname)}</b> (<code>{tid}</code>)", parse_mode=ParseMode.HTML)
        elif cmd in (".mute", ".pmute"):
            await context.bot.restrict_chat_member(chat.id, tid, permissions=ChatPermissions(can_send_messages=False))
            await msg.reply_text(f"<b>MUTED:</b> <b>{escape(tname)}</b> (<code>{tid}</code>)", parse_mode=ParseMode.HTML)
        elif cmd in (".unmute", ".punmute"):
            await context.bot.restrict_chat_member(
                chat.id,
                tid,
                permissions=ChatPermissions(
                    can_send_messages=True,
                    can_send_audios=True,
                    can_send_documents=True,
                    can_send_photos=True,
                    can_send_videos=True,
                    can_send_video_notes=True,
                    can_send_voice_notes=True,
                    can_send_polls=True,
                    can_send_other_messages=True,
                    can_add_web_page_previews=True,
                ),
            )
            await msg.reply_text(f"<b>UNMUTED:</b> <b>{escape(tname)}</b> (<code>{tid}</code>)", parse_mode=ParseMode.HTML)
        elif cmd in (".warn", ".pwarn"):
            warns = _load_json(WARNS_FILE, {})
            g_w = warns.setdefault(str(chat.id), {})
            cnt = int(g_w.get(str(tid), 0)) + 1
            if cnt >= 3:
                g_w[str(tid)] = 0
                _save_json(WARNS_FILE, warns)
                await context.bot.restrict_chat_member(chat.id, tid, permissions=ChatPermissions(can_send_messages=False))
                await msg.reply_text(
                    f"<b>3/3 WARN — AUTO MUTED:</b> <b>{escape(tname)}</b> (<code>{tid}</code>)",
                    parse_mode=ParseMode.HTML,
                )
            else:
                g_w[str(tid)] = cnt
                _save_json(WARNS_FILE, warns)
                await msg.reply_text(
                    f"<b>WARNED ({cnt}/3):</b> <b>{escape(tname)}</b> (<code>{tid}</code>)",
                    parse_mode=ParseMode.HTML,
                )
    except Exception as e:
        await msg.reply_text(f"<b>Action Failed:</b> <code>{escape(str(e)[:120])}</code>", parse_mode=ParseMode.HTML)

    raise ApplicationHandlerStop


def register_mod_admin(application) -> None:
    application.add_handler(CommandHandler("mod", cmd_mod), group=-1)
    application.add_handler(CommandHandler("unmod", cmd_unmod), group=-1)
    application.add_handler(CommandHandler("muter", cmd_muter), group=-1)
    application.add_handler(CommandHandler("unmuter", cmd_unmuter), group=-1)
    application.add_handler(CommandHandler(["padmin", "p-admin"], cmd_padmin), group=-1)
    application.add_handler(
        MessageHandler(
            filters.ChatType.GROUPS & filters.TEXT & filters.Regex(r"^\.(ban|pban|unban|punban|mute|pmute|unmute|punmute|warn|pwarn)\b"),
            handle_dot_commands,
        ),
        group=-1,
    )
