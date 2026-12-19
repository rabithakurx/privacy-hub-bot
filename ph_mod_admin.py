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


def _sc(text: str) -> str:
    """Convert text to Small Caps while keeping the first letter of each word Capital."""
    src = "abcdefghijklmnopqrstuvwxyz"
    dst = "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ"
    tbl = str.maketrans(src, dst)
    out = []
    cap_next = True
    for ch in text:
        if ch.isalpha():
            if cap_next:
                out.append(ch.upper())
                cap_next = False
            else:
                out.append(ch.lower().translate(tbl))
        else:
            out.append(ch)
            if ch in (" ", "\n", "-", "(", "/", "."):
                cap_next = True
    return "".join(out)


def _mention_html(user_id: int, name: str, username: str = "") -> str:
    if username and username.startswith("@"):
        return escape(username)
    return f'<a href="tg://user?id={int(user_id)}">{escape(name or str(user_id))}</a>'


def _quote(title: str, body: str) -> str:
    return f"<blockquote><b>{escape(_sc(title))}</b>\n{body}</blockquote>"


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
    raw_arg: Optional[str] = None,
    context: Optional[ContextTypes.DEFAULT_TYPE] = None,
) -> Tuple[Optional[int], str, str]:
    msg = update.effective_message
    if msg and msg.reply_to_message and msg.reply_to_message.from_user:
        tu = msg.reply_to_message.from_user
        uname = f"@{tu.username}" if tu.username else ""
        return int(tu.id), tu.full_name, uname

    token = (raw_arg or "").strip()
    if not token:
        return None, "", ""

    if token.lstrip("-").isdigit():
        tid = int(token)
        data = _load_json(CHATS_FILE, {})
        for gdata in data.values():
            if isinstance(gdata, dict) and str(tid) in gdata:
                rec = gdata[str(tid)]
                uname = str(rec.get("username", ""))
                if uname == "-":
                    uname = ""
                return tid, str(rec.get("name", token)), uname
        return tid, token, ""

    if token.startswith("@"):
        uname_low = token.lower()
        data = _load_json(CHATS_FILE, {})
        for gdata in data.values():
            if not isinstance(gdata, dict):
                continue
            for uid, rec in gdata.items():
                if str(rec.get("username", "")).lower() == uname_low and uid.lstrip("-").isdigit():
                    return int(uid), str(rec.get("name", token)), token
        if context is not None:
            try:
                chat_obj = await context.bot.get_chat(token)
                if chat_obj and chat_obj.id:
                    name = getattr(chat_obj, "full_name", None) or getattr(chat_obj, "title", None) or token
                    uname = f"@{chat_obj.username}" if getattr(chat_obj, "username", None) else token
                    return int(chat_obj.id), name, uname
            except Exception:
                pass
    return None, "", ""


async def _do_grant(msg, chat, context, role: str, target_arg: Optional[str], update: Update):
    if not _is_owner(update):
        await msg.reply_text(_quote("Access Denied", escape(_sc("owner only."))), parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop
    tid, tname, tuname = await _resolve_target(update, target_arg, context)
    if not tid:
        await msg.reply_text(
            _quote("Usage", f"{escape(_sc('reply or use'))} <code>/p {role} @username</code>"),
            parse_mode=ParseMode.HTML,
        )
        raise ApplicationHandlerStop
    mention = _mention_html(tid, tname, tuname)
    r = _get_roles(chat.id)
    if role == "mod":
        r.setdefault("mods", {})[str(tid)] = tname
        _save_roles(chat.id, r)
        await msg.reply_text(
            _quote(
                "Congratulations",
                f"{mention} {escape(_sc('you are now a mod.'))}\n"
                f"{escape(_sc('you can use these commands without admin:'))}\n"
                f"• <code>.pban</code> / <code>.punban</code>\n"
                f"• <code>.pmute</code> / <code>.punmute</code>\n"
                f"• <code>.pwarn</code>",
            ),
            parse_mode=ParseMode.HTML,
        )
    elif role == "unmod":
        r.setdefault("mods", {}).pop(str(tid), None)
        _save_roles(chat.id, r)
        await msg.reply_text(
            _quote("Mod Removed", f"{mention} {escape(_sc('is no longer a mod.'))}"),
            parse_mode=ParseMode.HTML,
        )
    elif role in ("mute", "muter"):
        r.setdefault("muters", {})[str(tid)] = tname
        _save_roles(chat.id, r)
        await msg.reply_text(
            _quote(
                "Congratulations",
                f"{mention} {escape(_sc('you are now a muter.'))}\n"
                f"{escape(_sc('you can use these commands without admin:'))}\n"
                f"• <code>.pmute</code> / <code>.punmute</code>\n"
                f"• <code>.pwarn</code>",
            ),
            parse_mode=ParseMode.HTML,
        )
    elif role in ("unmute", "unmuter"):
        r.setdefault("muters", {}).pop(str(tid), None)
        _save_roles(chat.id, r)
        await msg.reply_text(
            _quote("Muter Removed", f"{mention} {escape(_sc('is no longer a muter.'))}"),
            parse_mode=ParseMode.HTML,
        )


async def _do_admin(msg, chat, context, args, update: Update):
    if not _is_owner(update):
        await msg.reply_text(_quote("Access Denied", escape(_sc("owner only."))), parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop
    level = None
    target_arg = None
    for a in args:
        if a.isdigit() and len(a) == 1 and int(a) in (0, 1, 2, 3, 4, 5) and level is None:
            level = int(a)
        elif target_arg is None:
            target_arg = a
    if level is None:
        await msg.reply_text(
            _quote(
                "Usage",
                f"{escape(_sc('reply or use'))} <code>/p admin @username 0-5</code>\n"
                f"<code>0</code> — {escape(_sc('speak permission title only'))}\n"
                f"<code>1</code> — {escape(_sc('delete messages only'))}\n"
                f"<code>2</code> — {escape(_sc('all except ban info change add admins'))}\n"
                f"<code>3</code> — {escape(_sc('all except info change and add admins'))}\n"
                f"<code>4</code> — {escape(_sc('all except add admins'))}\n"
                f"<code>5</code> — {escape(_sc('full admin powers'))}",
            ),
            parse_mode=ParseMode.HTML,
        )
        raise ApplicationHandlerStop
    tid, tname, tuname = await _resolve_target(update, target_arg, context)
    if not tid:
        await msg.reply_text(
            _quote("Usage", f"{escape(_sc('reply or use'))} <code>/p admin @username 0-5</code>"),
            parse_mode=ParseMode.HTML,
        )
        raise ApplicationHandlerStop
    mention = _mention_html(tid, tname, tuname)
    level_map = {
        0: (dict(can_manage_chat=True, can_delete_messages=False, can_manage_video_chats=False, can_restrict_members=False, can_promote_members=False, can_change_info=False, can_invite_users=False, can_pin_messages=False), "Speak Permission", "no powers title speak permission"),
        1: (dict(can_manage_chat=True, can_delete_messages=True, can_manage_video_chats=False, can_restrict_members=False, can_promote_members=False, can_change_info=False, can_invite_users=False, can_pin_messages=False), "Admin L1", "delete messages only"),
        2: (dict(can_manage_chat=True, can_delete_messages=True, can_manage_video_chats=True, can_restrict_members=False, can_promote_members=False, can_change_info=False, can_invite_users=True, can_pin_messages=True), "Admin L2", "all except ban info change and add admins"),
        3: (dict(can_manage_chat=True, can_delete_messages=True, can_manage_video_chats=True, can_restrict_members=True, can_promote_members=False, can_change_info=False, can_invite_users=True, can_pin_messages=True), "Admin L3", "all except info change and add admins"),
        4: (dict(can_manage_chat=True, can_delete_messages=True, can_manage_video_chats=True, can_restrict_members=True, can_promote_members=False, can_change_info=True, can_invite_users=True, can_pin_messages=True), "Admin L4", "all except add admins"),
        5: (dict(can_manage_chat=True, can_delete_messages=True, can_manage_video_chats=True, can_restrict_members=True, can_promote_members=True, can_change_info=True, can_invite_users=True, can_pin_messages=True), "Full Admin", "full admin powers"),
    }
    rights, title, desc = level_map[level]
    try:
        await context.bot.promote_chat_member(chat_id=chat.id, user_id=tid, **rights)
        try:
            await context.bot.set_chat_administrator_custom_title(chat_id=chat.id, user_id=tid, custom_title=title)
        except Exception:
            pass
        await msg.reply_text(
            _quote(
                f"Congratulations Admin Level {level}",
                f"{mention} {escape(_sc('is now promoted.'))}\n"
                f"{escape(_sc('powers:'))} {escape(_sc(desc))}",
            ),
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        await msg.reply_text(
            _quote("Promote Failed", f"<code>{escape(str(e)[:140])}</code>"),
            parse_mode=ParseMode.HTML,
        )
    raise ApplicationHandlerStop


async def _do_action(msg, chat, user, context, action: str, target_arg: Optional[str], update: Update):
    if action in ("ban", "unban"):
        if not _has_mod(chat.id, user.id):
            await msg.reply_text(
                _quote("Access Denied", f"{escape(_sc('only owner or mod can use this.'))}"),
                parse_mode=ParseMode.HTML,
            )
            raise ApplicationHandlerStop
    else:
        if not _has_muter(chat.id, user.id):
            await msg.reply_text(
                _quote("Access Denied", f"{escape(_sc('only owner mod or muter can use this.'))}"),
                parse_mode=ParseMode.HTML,
            )
            raise ApplicationHandlerStop

    tid, tname, tuname = await _resolve_target(update, target_arg, context)
    if not tid:
        await msg.reply_text(
            _quote("Usage", f"{escape(_sc('reply or use'))} <code>.p{action} @username</code>"),
            parse_mode=ParseMode.HTML,
        )
        raise ApplicationHandlerStop
    mention = _mention_html(tid, tname, tuname)

    try:
        if action == "ban":
            await context.bot.ban_chat_member(chat.id, tid)
            await msg.reply_text(
                _quote("Banned", f"{mention} {escape(_sc('has been banned from the chat.'))}"),
                parse_mode=ParseMode.HTML,
            )
        elif action == "unban":
            await context.bot.unban_chat_member(chat.id, tid, only_if_banned=True)
            await msg.reply_text(
                _quote("Unbanned", f"{mention} {escape(_sc('has been unbanned.'))}"),
                parse_mode=ParseMode.HTML,
            )
        elif action == "mute":
            await context.bot.restrict_chat_member(chat.id, tid, permissions=ChatPermissions(can_send_messages=False))
            await msg.reply_text(
                _quote("Muted", f"{mention} {escape(_sc('has been muted in the chat.'))}"),
                parse_mode=ParseMode.HTML,
            )
        elif action == "unmute":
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
            await msg.reply_text(
                _quote("Unmuted", f"{mention} {escape(_sc('has been unmuted.'))}"),
                parse_mode=ParseMode.HTML,
            )
        elif action == "warn":
            warns = _load_json(WARNS_FILE, {})
            g_w = warns.setdefault(str(chat.id), {})
            cnt = int(g_w.get(str(tid), 0)) + 1
            if cnt >= 3:
                g_w[str(tid)] = 0
                _save_json(WARNS_FILE, warns)
                await context.bot.restrict_chat_member(chat.id, tid, permissions=ChatPermissions(can_send_messages=False))
                await msg.reply_text(
                    _quote("Auto Muted", f"{mention} {escape(_sc('reached 3/3 warnings and is now muted.'))}"),
                    parse_mode=ParseMode.HTML,
                )
            else:
                g_w[str(tid)] = cnt
                _save_json(WARNS_FILE, warns)
                await msg.reply_text(
                    _quote("Warned", f"{mention} {escape(_sc(f'warning {cnt}/3.'))}"),
                    parse_mode=ParseMode.HTML,
                )
    except Exception as e:
        await msg.reply_text(
            _quote("Action Failed", f"<code>{escape(str(e)[:120])}</code>"),
            parse_mode=ParseMode.HTML,
        )
    raise ApplicationHandlerStop


async def cmd_slash_p(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat or chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return
    args = list(context.args or [])
    if not args:
        await msg.reply_text(
            _quote(
                "Power Commands",
                f"• <code>/p mod @username</code> — {escape(_sc('grant mod power'))}\n"
                f"• <code>/p mute @username</code> — {escape(_sc('grant muter power'))}\n"
                f"• <code>/p admin @username 0-5</code> — {escape(_sc('set admin level'))}",
            ),
            parse_mode=ParseMode.HTML,
        )
        raise ApplicationHandlerStop
    sub = args[0].lower()
    rest = args[1:]
    if sub in ("mod", "unmod", "mute", "muter", "unmute", "unmuter"):
        await _do_grant(msg, chat, context, sub, rest[0] if rest else None, update)
        raise ApplicationHandlerStop
    if sub in ("admin", "padmin"):
        await _do_admin(msg, chat, context, rest, update)


async def handle_prefix_commands(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or not user or not msg.text:
        return
    if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return
    parts = msg.text.strip().split()
    if not parts:
        return
    cmd = parts[0].lower()
    args = parts[1:]

    # Owner grant via p!mod / p!muter / p!admin
    if cmd in ("p!mod", "p!unmod", "p!muter", "p!unmuter"):
        await _do_grant(msg, chat, context, cmd.replace("p!", ""), args[0] if args else None, update)
        raise ApplicationHandlerStop
    if cmd in ("p!admin", "p!padmin"):
        await _do_admin(msg, chat, context, args, update)

    # Actions via .pban/.pmute/.pwarn OR p!ban/p!mute/p!warn
    action_map = {
        ".pban": "ban", "p!ban": "ban",
        ".punban": "unban", "p!unban": "unban",
        ".pmute": "mute", "p!mute": "mute",
        ".punmute": "unmute", "p!unmute": "unmute",
        ".pwarn": "warn", "p!warn": "warn",
    }
    if cmd in action_map:
        await _do_action(msg, chat, user, context, action_map[cmd], args[0] if args else None, update)


def register_mod_admin(application) -> None:
    application.add_handler(CommandHandler("p", cmd_slash_p), group=-1)
    application.add_handler(
        MessageHandler(
            filters.ChatType.GROUPS & filters.TEXT & filters.Regex(r"(?i)^(p!|\.p)"),
            handle_prefix_commands,
        ),
        group=-1,
    )
