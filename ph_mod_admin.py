
# ── Lightweight SQLite username cache for /padmin @username ──
import sqlite3 as _sqlite3
from pathlib import Path as _Path

_UC_DB = _Path(__file__).parent / "bot_data.db"
_uc_conn = _sqlite3.connect(_UC_DB, check_same_thread=False)
_uc_cur = _uc_conn.cursor()
_uc_cur.execute("""
    CREATE TABLE IF NOT EXISTS ph_user_cache (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        full_name TEXT
    )
""")
_uc_conn.commit()

async def _cache_user_for_padmin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = update.effective_user
    if not u or u.is_bot:
        return
    uname = (u.username or "").lower()
    fname = u.full_name or u.first_name or str(u.id)
    try:
        _uc_cur.execute(
            "INSERT INTO ph_user_cache (user_id, username, full_name) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET username = excluded.username, full_name = excluded.full_name",
            (int(u.id), uname, fname),
        )
        _uc_conn.commit()
    except Exception:
        pass

import json
import os
from html import escape
from typing import Any, Dict, Optional, Tuple

from telegram import BotCommand, ChatPermissions, MenuButtonCommands, Update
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
        uname_bare = token.lower().lstrip("@")

        # 1. Check SQLite username cache (populated on every message)
        try:
            _uc_cur.execute(
                "SELECT user_id, full_name, username FROM ph_user_cache WHERE username = ?",
                (uname_bare,),
            )
            row = _uc_cur.fetchone()
            if row:
                return int(row[0]), str(row[1]), f"@{row[2]}" if row[2] else token
        except Exception:
            pass

        # 2. Check CHATS_FILE JSON
        data = _load_json(CHATS_FILE, {})
        for gdata in data.values():
            if not isinstance(gdata, dict):
                continue
            for uid, rec in gdata.items():
                rec_u = str(rec.get("username", "")).lower().lstrip("@")
                if rec_u == uname_bare and uid.lstrip("-").isdigit():
                    return int(uid), str(rec.get("name", token)), f"@{uname_bare}"

        # 3. Check current group admins
        if context and update.effective_chat:
            try:
                admins = await context.bot.get_chat_administrators(update.effective_chat.id)
                for adm in admins:
                    au = adm.user
                    if au.username and au.username.lower() == uname_bare:
                        return int(au.id), au.full_name, f"@{au.username}"
            except Exception:
                pass

        # 4. Fallback via Telegram API
        if context:
            try:
                ch = await context.bot.get_chat(token)
                if ch and ch.id:
                    uname_out = f"@{ch.username}" if ch.username else token
                    return int(ch.id), ch.full_name or ch.first_name or token, uname_out
            except Exception:
                pass

        # Fallback 1: check current group admins (works even when CHATS_FILE is empty)
        if context and update.effective_chat:
            try:
                admins = await context.bot.get_chat_administrators(update.effective_chat.id)
                for adm in admins:
                    au = adm.user
                    if au.username and au.username.lower() == uname_bare:
                        return int(au.id), au.full_name, f"@{au.username}"
            except Exception:
                pass

        # Fallback 2: resolve directly via Telegram API
        if context:
            try:
                ch = await context.bot.get_chat(token)
                if ch and ch.id:
                    uname_out = f"@{ch.username}" if ch.username else token
                    return int(ch.id), ch.full_name or ch.first_name or token, uname_out
            except Exception:
                pass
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



# ── SQLite Moderation Logs (for /bans and /mutes) ──
_uc_cur.execute("""
    CREATE TABLE IF NOT EXISTS ph_mod_logs (
        chat_id INTEGER,
        target_id INTEGER,
        action TEXT,
        target_name TEXT,
        by_id INTEGER,
        by_name TEXT,
        PRIMARY KEY (chat_id, target_id, action)
    )
""")
_uc_conn.commit()

def _log_mod_action(chat_id: int, target_id: int, action: str, target_name: str, by_id: int, by_name: str):
    try:
        if action in ("ban", "mute"):
            _uc_cur.execute(
                "INSERT INTO ph_mod_logs (chat_id, target_id, action, target_name, by_id, by_name) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(chat_id, target_id, action) DO UPDATE SET "
                "target_name = excluded.target_name, by_id = excluded.by_id, by_name = excluded.by_name",
                (int(chat_id), int(target_id), action, target_name, int(by_id), by_name),
            )
        elif action == "unban":
            _uc_cur.execute("DELETE FROM ph_mod_logs WHERE chat_id = ? AND target_id = ? AND action = 'ban'", (int(chat_id), int(target_id)))
        elif action == "unmute":
            _uc_cur.execute("DELETE FROM ph_mod_logs WHERE chat_id = ? AND target_id = ? AND action = 'mute'", (int(chat_id), int(target_id)))
        _uc_conn.commit()
    except Exception:
        pass

async def cmd_helpers(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or update.effective_chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return
    r = _get_roles(update.effective_chat.id)
    mods = r.get("mods", {})
    muters = r.get("muters", {})
    mod_lines = [f"• {_mention_html(int(uid), name, '')}" for uid, name in mods.items() if str(uid).isdigit()]
    muter_lines = [f"• {_mention_html(int(uid), name, '')}" for uid, name in muters.items() if str(uid).isdigit()]
    body = (
        f"<b>{escape(_sc('Mods'))} ({len(mod_lines)})</b>\n"
        + ("\n".join(mod_lines) if mod_lines else f"<i>{escape(_sc('none'))}</i>")
        + f"\n\n<b>{escape(_sc('Muters'))} ({len(muter_lines)})</b>\n"
        + ("\n".join(muter_lines) if muter_lines else f"<i>{escape(_sc('none'))}</i>")
    )
    await update.message.reply_text(_quote("Privacy Hub Helpers", body), parse_mode=ParseMode.HTML)
    raise ApplicationHandlerStop

async def cmd_bans(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or update.effective_chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return
    _uc_cur.execute(
        "SELECT target_id, target_name, by_id, by_name FROM ph_mod_logs WHERE chat_id = ? AND action = 'ban'",
        (int(update.effective_chat.id),),
    )
    rows = _uc_cur.fetchall()
    if not rows:
        await update.message.reply_text(_quote("Bans List", escape(_sc("no bans recorded yet."))), parse_mode=ParseMode.HTML)
    else:
        lines = [f"• {_mention_html(r[0], r[1], '')} — {escape(_sc('by'))} {_mention_html(r[2], r[3], '')}" for r in rows]
        await update.message.reply_text(_quote(f"Bans ({len(rows)})", "\n".join(lines)), parse_mode=ParseMode.HTML)
    raise ApplicationHandlerStop

async def cmd_mutes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or update.effective_chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return
    _uc_cur.execute(
        "SELECT target_id, target_name, by_id, by_name FROM ph_mod_logs WHERE chat_id = ? AND action = 'mute'",
        (int(update.effective_chat.id),),
    )
    rows = _uc_cur.fetchall()
    if not rows:
        await update.message.reply_text(_quote("Mutes List", escape(_sc("no mutes recorded yet."))), parse_mode=ParseMode.HTML)
    else:
        lines = [f"• {_mention_html(r[0], r[1], '')} — {escape(_sc('by'))} {_mention_html(r[2], r[3], '')}" for r in rows]
        await update.message.reply_text(_quote(f"Mutes ({len(rows)})", "\n".join(lines)), parse_mode=ParseMode.HTML)
    raise ApplicationHandlerStop

async def _do_grant(msg, chat, context, role: str, target_arg: Optional[str], update: Update):
    if not _is_owner(update):
        await msg.reply_text(_quote("Access Denied", escape(_sc("owner only."))), parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop
    tid, tname, tuname = await _resolve_target(update, target_arg, context)
    if not tid:
        if target_arg:
            await msg.reply_text(
                _quote(
                    "User Not Found",
                    f"{escape(_sc('telegram could not resolve'))} <code>{escape(target_arg)}</code>.\n"
                    f"{escape(_sc('please reply to their message or use numeric user id.'))}",
                ),
                parse_mode=ParseMode.HTML,
            )
        else:
            await msg.reply_text(
                _quote("Usage", f"{escape(_sc('reply or use'))} <code>/p{role} @username</code>"),
                parse_mode=ParseMode.HTML,
            )
        raise ApplicationHandlerStop
    mention = _mention_html(tid, tname, tuname)
    r = _get_roles(chat.id)
    if role == "mod":
        r.setdefault("mods", {})[str(tid)] = tname
        _save_roles(chat.id, r)
        gname = chat.title or "Privacy Hub"
        await msg.reply_text(
            _quote(
                "Congratulations",
                f"{mention} {escape(_sc(f'you are the mod of {gname}.'))}\n\n"
                f"<b>{escape(_sc('Your Powers (Without Admin)'))}</b>\n"
                f"• <code>.pban</code> / <code>p!ban</code> — {escape(_sc('ban any user'))}\n"
                f"• <code>.punban</code> / <code>p!unban</code> — {escape(_sc('unban user'))}\n"
                f"• <code>.pmute</code> / <code>p!mute</code> — {escape(_sc('mute user'))}\n"
                f"• <code>.punmute</code> / <code>p!unmute</code> — {escape(_sc('unmute user'))}\n"
                f"• <code>.pwarn</code> / <code>p!warn</code> — {escape(_sc('warn user (3 warn auto-mute)'))}\n"
                f"• <code>.punwarn</code> / <code>p!unwarn</code> — {escape(_sc('remove 1 warn'))}\n\n"
                f"<i>{escape(_sc('How To Use:'))} {escape(_sc('reply to message or add @username'))}</i>",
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
        gname = chat.title or "Privacy Hub"
        await msg.reply_text(
            _quote(
                "Congratulations",
                f"{mention} {escape(_sc(f'you are the muter of {gname}.'))}\n\n"
                f"<b>{escape(_sc('Your Powers (Without Admin)'))}</b>\n"
                f"• <code>.pmute</code> / <code>p!mute</code> — {escape(_sc('mute user'))}\n"
                f"• <code>.punmute</code> / <code>p!unmute</code> — {escape(_sc('unmute user'))}\n"
                f"• <code>.pwarn</code> / <code>p!warn</code> — {escape(_sc('warn user (3 warn auto-mute)'))}\n"
                f"• <code>.punwarn</code> / <code>p!unwarn</code> — {escape(_sc('remove 1 warn'))}\n\n"
                f"<i>{escape(_sc('How To Use:'))} {escape(_sc('reply to message or add @username'))}</i>",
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
                f"{escape(_sc('reply or use'))} <code>/padmin @username 0-5</code>\n"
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
            _quote("Usage", f"{escape(_sc('reply or use'))} <code>/padmin @username 0-5</code>"),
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
                _quote("Access Denied", escape(_sc("only owner or mod can use this."))),
                parse_mode=ParseMode.HTML,
            )
            raise ApplicationHandlerStop
    else:
        if not _has_muter(chat.id, user.id):
            await msg.reply_text(
                _quote("Access Denied", escape(_sc("only owner mod or muter can use this."))),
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
            _log_mod_action(chat.id, tid, "ban", tname, user.id, user.full_name)
            await msg.reply_text(_quote("Banned", f"{mention} {escape(_sc('has been banned from the chat.'))}"), parse_mode=ParseMode.HTML)
        elif action == "unban":
            await context.bot.unban_chat_member(chat.id, tid, only_if_banned=True)
            _log_mod_action(chat.id, tid, "unban", tname, user.id, user.full_name)
            await msg.reply_text(_quote("Unbanned", f"{mention} {escape(_sc('has been unbanned.'))}"), parse_mode=ParseMode.HTML)
        elif action == "mute":
            await context.bot.restrict_chat_member(chat.id, tid, permissions=ChatPermissions(can_send_messages=False), use_independent_chat_permissions=True)
            _log_mod_action(chat.id, tid, "mute", tname, user.id, user.full_name)
            await msg.reply_text(_quote("Muted", f"{mention} {escape(_sc('has been muted in the chat.'))}"), parse_mode=ParseMode.HTML)
        elif action == "unmute":
            await context.bot.restrict_chat_member(
                chat.id, tid,
                permissions=ChatPermissions(
                    can_send_messages=True, can_send_audios=True, can_send_documents=True,
                    can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
                    can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True,
                    can_add_web_page_previews=True,
                ),
                use_independent_chat_permissions=True,
            )
            _log_mod_action(chat.id, tid, "unmute", tname, user.id, user.full_name)
            await msg.reply_text(_quote("Unmuted", f"{mention} {escape(_sc('has been unmuted.'))}"), parse_mode=ParseMode.HTML)
        elif action == "warn":
            warns = _load_json(WARNS_FILE, {})
            g_w = warns.setdefault(str(chat.id), {})
            cnt = int(g_w.get(str(tid), 0)) + 1
            if cnt >= 3:
                g_w[str(tid)] = 0
                _save_json(WARNS_FILE, warns)
                await context.bot.restrict_chat_member(chat.id, tid, permissions=ChatPermissions(can_send_messages=False))
                await msg.reply_text(_quote("Auto Muted", f"{mention} {escape(_sc('reached 3/3 warnings and is now muted.'))}"), parse_mode=ParseMode.HTML)
            else:
                g_w[str(tid)] = cnt
                _save_json(WARNS_FILE, warns)
                await msg.reply_text(_quote("Warned", f"{mention} {escape(_sc(f'warning {cnt}/3.'))}"), parse_mode=ParseMode.HTML)
        elif action == "unwarn":
            warns = _load_json(WARNS_FILE, {})
            g_w = warns.setdefault(str(chat.id), {})
            cnt = max(0, int(g_w.get(str(tid), 0)) - 1)
            g_w[str(tid)] = cnt
            _save_json(WARNS_FILE, warns)
            await msg.reply_text(_quote("Unwarned", f"{mention} {escape(_sc(f'warnings now {cnt}/3.'))}"), parse_mode=ParseMode.HTML)
    except Exception as e:
        await msg.reply_text(_quote("Action Failed", f"<code>{escape(str(e)[:120])}</code>"), parse_mode=ParseMode.HTML)
    raise ApplicationHandlerStop


# ── No-Space Slash Commands (/pmod, /pmuter, /padmin, /punmod, /punmuter) ──
async def cmd_pmod(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message and update.effective_chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        await _do_grant(update.message, update.effective_chat, context, "mod", context.args[0] if context.args else None, update)
        raise ApplicationHandlerStop

async def cmd_punmod(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message and update.effective_chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        await _do_grant(update.message, update.effective_chat, context, "unmod", context.args[0] if context.args else None, update)
        raise ApplicationHandlerStop

async def cmd_pmuter(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message and update.effective_chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        await _do_grant(update.message, update.effective_chat, context, "muter", context.args[0] if context.args else None, update)
        raise ApplicationHandlerStop

async def cmd_punmuter(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message and update.effective_chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        await _do_grant(update.message, update.effective_chat, context, "unmuter", context.args[0] if context.args else None, update)
        raise ApplicationHandlerStop

async def cmd_padmin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message and update.effective_chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        await _do_admin(update.message, update.effective_chat, context, list(context.args or []), update)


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

    action_map = {
        ".pban": "ban", "p!ban": "ban",
        ".punban": "unban", "p!unban": "unban",
        ".pmute": "mute", "p!mute": "mute",
        ".punmute": "unmute", "p!unmute": "unmute",
        ".pwarn": "warn", "p!warn": "warn",
        ".punwarn": "unwarn", "p!unwarn": "unwarn",
    }
    if cmd in action_map:
        await _do_action(msg, chat, user, context, action_map[cmd], args[0] if args else None, update)


# ── /helpme & /update (Small Caps + Blockquote) ──
HELP_HTML = _quote(
    "Privacy Hub Command Menu",
    f"<b>{escape(_sc('Chat And Rank'))}</b>\n"
    f"• <code>/chat</code> — {escape(_sc('top chatters leaderboard'))}\n"
    f"• <code>/rank me</code> — {escape(_sc('your rank and total chats'))}\n"
    f"• <code>/rank all</code> — {escape(_sc('all members chat count'))}\n\n"
    f"<b>{escape(_sc('No-Space Mod And Muter'))}</b>\n"
    f"• <code>/pmod</code> / <code>/punmod</code> — {escape(_sc('grant or remove mod power'))}\n"
    f"• <code>/pmuter</code> / <code>/punmuter</code> — {escape(_sc('grant or remove muter power'))}\n"
    f"• <code>.pban</code> / <code>.punban</code> — {escape(_sc('mod only without admin'))}\n"
    f"• <code>.pmute</code> / <code>.punmute</code> / <code>.pwarn</code> — {escape(_sc('mod and muter'))}\n\n"
    f"<b>{escape(_sc('Admin Levels (Owner)'))}</b>\n"
    f"• <code>/padmin @username 0</code> — {escape(_sc('speak permission title only'))}\n"
    f"• <code>/padmin @username 1</code> — {escape(_sc('delete messages only'))}\n"
    f"• <code>/padmin @username 2</code> — {escape(_sc('all except ban info add admins'))}\n"
    f"• <code>/padmin @username 3</code> — {escape(_sc('all except info and add admins'))}\n"
    f"• <code>/padmin @username 4</code> — {escape(_sc('all except add admins'))}\n"
    f"• <code>/padmin @username 5</code> — {escape(_sc('full admin powers'))}\n\n"
    f"<b>{escape(_sc('Global Security And Games'))}</b>\n"
    f"• <code>/pban</code> / <code>/unpban</code> / <code>/pbanlist</code> — {escape(_sc('global ban'))}\n"
    f"• <code>/royal</code> / <code>/join</code> / <code>/fstart</code> — {escape(_sc('royal match'))}\n"
    f"• <code>/proofroyal</code> — {escape(_sc('official pdf proof'))}\n"
    f"• <code>/update</code> — {escape(_sc('latest bot updates'))}\n\n"
    f"<i>{escape(_sc('created by @rabithakurx'))}</i>"
)

UPDATE_HTML = _quote(
    "Privacy Hub Bot Latest Updates",
    f"<b>1. {escape(_sc('No-Space Power Commands'))}</b>\n"
    f"• <code>/pmod</code>, <code>/pmuter</code>, <code>/padmin</code> — {escape(_sc('zero space commands'))}\n"
    f"• {escape(_sc('congratulations quote with user mention and small caps'))}\n\n"
    f"<b>2. {escape(_sc('Non-Admin Actions'))}</b>\n"
    f"• <code>.pban</code>, <code>.punban</code>, <code>.pmute</code>, <code>.punmute</code>, <code>.pwarn</code>\n"
    f"• {escape(_sc('3 warnings auto-mute active'))}\n\n"
    f"<b>3. {escape(_sc('Admin Levels 0-5'))}</b>\n"
    f"• <code>/padmin @username 0-5</code> {escape(_sc('in any order'))}\n\n"
    f"<b>4. {escape(_sc('Chat Rank And Global Security'))}</b>\n"
    f"• <code>/chat</code>, <code>/rank me</code>, <code>/rank all</code>, <code>/pban</code>, <code>/unpban</code>\n"
    f"• {escape(_sc('royal match and official pdf proof active'))}\n\n"
    f"<i>{escape(_sc('powered by @rabithakurx'))}</i>"
)


async def cmd_helpme(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await update.message.reply_text(HELP_HTML, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        raise ApplicationHandlerStop


async def cmd_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await update.message.reply_text(UPDATE_HTML, parse_mode=ParseMode.HTML, disable_web_page_preview=True)
        raise ApplicationHandlerStop


async def _setup_menu(application) -> None:
    cmds = [
        BotCommand("start", "Start the bot"),
        BotCommand("helpme", "Show all commands menu"),
        BotCommand("update", "See latest bot updates"),
        BotCommand("chat", "Top chatters rank"),
        BotCommand("rank", "Your chat rank (/rank me | all)"),
        BotCommand("royal", "Start Royal match"),
        BotCommand("proofroyal", "Get Royal PDF proof"),
        BotCommand("pban", "Global ban (Owner)"),
        BotCommand("pmod", "Grant mod power (Owner)"),
        BotCommand("pmuter", "Grant muter power (Owner)"),
        BotCommand("padmin", "Set admin level 0-5 (Owner)"),
    ]
    try:
        await application.bot.set_my_commands(cmds)
        await application.bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    except Exception:
        pass


def register_mod_admin(application) -> None:
    application.add_handler(MessageHandler(filters.ALL, _cache_user_for_padmin), group=-20)
    application.add_handler(CommandHandler(["pmod", "pMod"], cmd_pmod), group=-5)
    application.add_handler(CommandHandler(["punmod", "pUnmod"], cmd_punmod), group=-5)
    application.add_handler(CommandHandler(["pmuter", "pMuter", "pmute"], cmd_pmuter), group=-5)
    application.add_handler(CommandHandler(["punmuter", "pUnmuter"], cmd_punmuter), group=-5)
    application.add_handler(CommandHandler(["padmin", "pAdmin"], cmd_padmin), group=-5)
    application.add_handler(CommandHandler("helpers", cmd_helpers), group=-5)
    application.add_handler(CommandHandler("bans", cmd_bans), group=-5)
    application.add_handler(CommandHandler("mutes", cmd_mutes), group=-5)
    application.add_handler(CommandHandler(["helpme", "help"], cmd_helpme), group=-5)
    application.add_handler(CommandHandler("update", cmd_update), group=-5)
    application.add_handler(
        MessageHandler(
            filters.ChatType.GROUPS & filters.TEXT & filters.Regex(r"(?i)^(\.p|p!)"),
            handle_prefix_commands,
        ),
        group=-15,
    )
    old_post_init = application.post_init

    async def _combined_post_init(app):
        if old_post_init:
            await old_post_init(app)
        await _setup_menu(app)

    application.post_init = _combined_post_init
