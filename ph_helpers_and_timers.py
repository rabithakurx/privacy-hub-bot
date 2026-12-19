import json
import os
import re
import time
from html import escape
from typing import Any, Optional, Tuple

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


def _sc(text: str) -> str:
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


def _parse_duration(arg: str) -> Optional[int]:
    m = re.fullmatch(r"(\d+)([smhdSMHD])", arg.strip())
    if not m:
        return None
    val = int(m.group(1))
    unit = m.group(2).lower()
    mult = {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]
    return max(30, val * mult)


def _fmt_dur(sec: int) -> str:
    if sec >= 86400 and sec % 86400 == 0:
        return f"{sec // 86400}d"
    if sec >= 3600 and sec % 3600 == 0:
        return f"{sec // 3600}h"
    if sec >= 60 and sec % 60 == 0:
        return f"{sec // 60}m"
    return f"{sec}s"


def _get_role(chat_id: int, user_id: int) -> str:
    if int(user_id) == OWNER_ID:
        return "owner"
    roles = _load_json(ROLES_FILE, {})
    g = roles.get(str(chat_id), {}) if isinstance(roles, dict) else {}
    uid = str(user_id)
    if uid in g.get("mods", {}):
        return "mod"
    if uid in g.get("muters", {}):
        return "muter"
    return "none"


def _mention(uid: int, name: str) -> str:
    return f'<a href="tg://user?id={uid}">{escape(name or str(uid))}</a>'


async def _resolve_from_msg(msg) -> Tuple[Optional[int], str]:
    if msg.reply_to_message and msg.reply_to_message.from_user:
        u = msg.reply_to_message.from_user
        return u.id, u.full_name
    return None, ""


# ── /phelpers & /phelper (no space) ──
async def cmd_phelper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat:
        raise ApplicationHandlerStop

    def _extract(bucket):
        out = []
        if isinstance(bucket, dict):
            for k, v in bucket.items():
                if isinstance(v, dict):
                    nm = v.get("name") or v.get("username") or str(k)
                else:
                    nm = str(v) if str(v) else str(k)
                out.append((str(k), nm))
        elif isinstance(bucket, list):
            for item in bucket:
                if isinstance(item, dict):
                    uid = str(item.get("id") or item.get("user_id") or "")
                    nm = item.get("name") or item.get("username") or uid
                    if uid:
                        out.append((uid, nm))
                else:
                    out.append((str(item), str(item)))
        return out

    roles = _load_json(ROLES_FILE, {})
    g = roles.get(str(chat.id), {}) if isinstance(roles, dict) else {}
    if not isinstance(g, dict):
        g = {}

    mods = _extract(g.get("mods") or g.get("mod") or {})
    muters = _extract(g.get("muters") or g.get("muter") or {})

    lines = []
    if mods:
        lines.append(f"<b>{escape(_sc('Mods (Ban, Kick, Mute, Warn)'))}</b>")
        for uid, nm in mods:
            if uid.isdigit():
                lines.append(f"• {_mention(int(uid), nm)} — <i>{escape(_sc('mod'))}</i>")
            else:
                lines.append(f"• <b>{escape(nm)}</b> — <i>{escape(_sc('mod'))}</i>")
    if muters:
        if lines:
            lines.append("")
        lines.append(f"<b>{escape(_sc('Muters (Mute, Unmute, Warn)'))}</b>")
        for uid, nm in muters:
            if uid.isdigit():
                lines.append(f"• {_mention(int(uid), nm)} — <i>{escape(_sc('muter'))}</i>")
            else:
                lines.append(f"• <b>{escape(nm)}</b> — <i>{escape(_sc('muter'))}</i>")

    body = "\n".join(lines) if lines else escape(_sc(f"no mods or muters assigned yet in {chat.title or 'this group'}."))
    await msg.reply_text(_quote(f"{chat.title or 'Privacy Hub'} Helpers", body), parse_mode=ParseMode.HTML)
    raise ApplicationHandlerStop


# ── .pmute / .pkick with Timer (NO INLINE BUTTONS) ──
async def handle_pmute_pkick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    chat = update.effective_chat
    user = update.effective_user
    if not msg or not chat or not user or not msg.text:
        return
    if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return

    parts = msg.text.strip().split()
    cmd = parts[0].lower()
    if cmd not in (".pmute", "p!mute", "/pmute", ".pkick", "p!kick", "/pkick"):
        return

    role = _get_role(chat.id, user.id)
    is_kick = "kick" in cmd

    if is_kick and role not in ("owner", "mod"):
        await msg.reply_text(_quote("Access Denied", escape(_sc("only mods or owner can use pkick."))), parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop
    if not is_kick and role not in ("owner", "mod", "muter"):
        await msg.reply_text(_quote("Access Denied", escape(_sc("only mod, muter or owner can use pmute."))), parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop

    tid, tname = await _resolve_from_msg(msg)
    if not tid:
        await msg.reply_text(
            _quote("Usage", f"{escape(_sc('reply to the user message:'))} <code>{cmd} [10m/1h/1d]</code>"),
            parse_mode=ParseMode.HTML,
        )
        raise ApplicationHandlerStop

    dur = None
    for a in parts[1:]:
        d = _parse_duration(a)
        if d:
            dur = d
            break

    until = int(time.time()) + dur if dur else None
    t_mention = _mention(tid, tname)

    try:
        if is_kick:
            if dur:
                await context.bot.ban_chat_member(chat.id, tid, until_date=until)
                await msg.reply_text(
                    _quote("Kicked (Timed)", f"{t_mention} — {escape(_sc('for'))} <code>{_fmt_dur(dur)}</code>"),
                    parse_mode=ParseMode.HTML,
                )
            else:
                await context.bot.ban_chat_member(chat.id, tid)
                await context.bot.unban_chat_member(chat.id, tid, only_if_banned=True)
                await msg.reply_text(
                    _quote("Kicked", f"{t_mention} {escape(_sc('has been kicked from the group.'))}"),
                    parse_mode=ParseMode.HTML,
                )
        else:
            perms = ChatPermissions(can_send_messages=False)
            await context.bot.restrict_chat_member(chat.id, tid, permissions=perms, until_date=until)
            dur_txt = f" ({_fmt_dur(dur)})" if dur else ""
            await msg.reply_text(
                _quote("Muted", f"{t_mention}{escape(_sc(dur_txt))}"),
                parse_mode=ParseMode.HTML,
            )
    except Exception as e:
        await msg.reply_text(_quote("Error", escape(str(e))), parse_mode=ParseMode.HTML)
    raise ApplicationHandlerStop


def register_helpers_and_timers(application) -> None:
    application.add_handler(CommandHandler(["phelpers", "phelper"], cmd_phelper), group=-50)
    application.add_handler(
        MessageHandler(
            filters.ChatType.GROUPS & filters.TEXT & filters.Regex(r"(?i)^(\.p|p!|/p)(mute|kick)\b"),
            handle_pmute_pkick,
        ),
        group=-50,
    )
