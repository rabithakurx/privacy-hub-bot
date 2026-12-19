import json
import os
import re
import tempfile
import uuid
import zlib
from datetime import datetime
from html import escape
from typing import Any, Dict, Iterable, List, Optional

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonCommands,
    Update,
)
from telegram.constants import ChatType, ParseMode
from telegram.ext import (
    ApplicationHandlerStop,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

DB_FILE = "ph_proof_store.json"
BRAND_TITLE = "ᴘʀɪᴠᴀᴄʏ ʜᴜʙ"
OWNER_ID = int(os.getenv("OWNER_ID", "8707763476"))
BOT_USERNAME = os.getenv("BOT_USERNAME", "@rabithakurx")

_SC = str.maketrans({
    "a": "ᴀ", "b": "ʙ", "c": "ᴄ", "d": "ᴅ", "e": "ᴇ", "f": "ꜰ", "g": "ɢ",
    "h": "ʜ", "i": "ɪ", "j": "ᴊ", "k": "ᴋ", "l": "ʟ", "m": "ᴍ", "n": "ɴ",
    "o": "ᴏ", "p": "ᴘ", "q": "ǫ", "r": "ʀ", "s": "ꜱ", "t": "ᴛ", "u": "ᴜ",
    "v": "ᴠ", "w": "ᴡ", "x": "x", "y": "ʏ", "z": "ᴢ",
})

UPDATE_PAGES = [
    {
        "version": "v3.4 — Current",
        "ts": "19 Dec 2026 · 10:15 AM IST",
        "items": [
            "fixed duplicate /helpme and duplicate /proofroyal pdf using ApplicationHandlerStop",
            "added telegram bot menu button with all main commands",
            "rebuilt zero-crash multi-page pdf statement engine (works without reportlab)",
            "full round-by-round dice throw, score & winner statement in every pdf",
        ],
    },
    {
        "version": "v3.3 — Auth & Unstick",
        "ts": "18 Dec 2026 · 02:20 PM IST",
        "items": [
            "updated host auth commands to /authroyal & /unauthroyal",
            "improved unstick games detection for tie / stuck turns",
            "prev/next inline slider buttons for update history",
        ],
    },
]


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray)):
        raw = bytes(value)
        for enc in ("utf-8", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("latin-1", errors="replace")
    else:
        text = str(value)
    text = text.replace("\u00a0", " ").replace("\u202f", " ").replace("\x00", "")
    if "\n" in text:
        return "\n".join(" ".join(ln.split()) for ln in text.splitlines())
    return " ".join(text.split())


def sc(text: str) -> str:
    return clean_text(text).lower().translate(_SC)


def safe_slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", clean_text(name)).strip("_")
    return s[:45] or "Royal_Match"


def ascii_safe(text: Any) -> str:
    s = clean_text(text)
    repl = {
        "🎲": "DICE", "🎳": "BOWL", "🎯": "DART", "🏀": "BALL",
        "⚽": "FOOT", "🎰": "SLOT", "🏆": "WIN", "·": "|", "—": "-",
        "–": "-", "◀": "<", "▶": ">", "⬅": "<", "•": "-",
    }
    for k, v in repl.items():
        s = s.replace(k, v)
    return s.encode("ascii", errors="ignore").decode("ascii").strip() or "-"


def make_ph_code() -> str:
    return f"PH-{uuid.uuid4().hex[:5].upper()}"


def _load_store() -> Dict[str, Any]:
    if not os.path.exists(DB_FILE):
        return {"royal": [], "gw": [], "chats": {}, "by_code": {}}
    try:
        with open(DB_FILE, "rb") as f:
            raw = f.read()
        data = json.loads(clean_text(raw))
        if isinstance(data, dict):
            data.setdefault("royal", [])
            data.setdefault("gw", [])
            data.setdefault("chats", {})
            data.setdefault("by_code", {})
            return data
    except Exception:
        pass
    return {"royal": [], "gw": [], "chats": {}, "by_code": {}}


def _save_store(data: Dict[str, Any]) -> None:
    tmp = DB_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DB_FILE)


def start_match_proof(
    chat_id: int,
    kind: str = "royal",
    mode: str = "Royal Tournament",
    players: Optional[List[Dict[str, Any]]] = None,
    chat_title: str = BRAND_TITLE,
    bot_username: str = BOT_USERNAME,
) -> str:
    kind_key = "gw" if str(kind).lower().startswith("gw") else "royal"
    store = _load_store()
    code = make_ph_code()
    norm_players = []
    for p in (players or []):
        if isinstance(p, dict):
            norm_players.append({
                "name": clean_text(p.get("name", "-")),
                "username": clean_text(p.get("username", "-")),
                "user_id": clean_text(p.get("user_id", "-")),
            })
        else:
            norm_players.append({"name": clean_text(p), "username": "-", "user_id": "-"})
    rec = {
        "code": code,
        "kind": kind_key,
        "chat_id": int(chat_id),
        "chat_title": clean_text(chat_title) or BRAND_TITLE,
        "bot_username": clean_text(bot_username) or BOT_USERNAME,
        "mode": clean_text(mode) or ("GW Royal" if kind_key == "gw" else "Royal"),
        "created_at": datetime.now().strftime("%d-%m-%Y %I:%M %p"),
        "winner": "-",
        "win_reason": "-",
        "win_time": "-",
        "prize": "-",
        "players": norm_players,
        "rounds": [],
    }
    store["chats"][f"{chat_id}:{kind_key}"] = code
    store["by_code"][code] = rec
    store[kind_key].append(rec)
    store[kind_key] = store[kind_key][-100:]
    _save_store(store)
    return code


def get_active_code(chat_id: int, kind: str = "royal") -> str:
    kind_key = "gw" if str(kind).lower().startswith("gw") else "royal"
    store = _load_store()
    code = store["chats"].get(f"{chat_id}:{kind_key}")
    if code and code in store["by_code"]:
        return code
    return start_match_proof(chat_id, kind=kind_key)


def log_match_round(
    chat_id: int,
    kind: str,
    round_no: Any,
    player: str,
    rolls: Iterable[Any],
    note: str = "",
    username: str = "-",
    user_id: Any = "-",
    status: str = "Played",
    emoji: str = "DICE",
) -> str:
    kind_key = "gw" if str(kind).lower().startswith("gw") else "royal"
    store = _load_store()
    code = store["chats"].get(f"{chat_id}:{kind_key}")
    if not code or code not in store["by_code"]:
        code = start_match_proof(chat_id, kind=kind_key)
        store = _load_store()
    rec = store["by_code"][code]
    p_name = clean_text(player)
    p_user = clean_text(username) or "-"
    p_uid = clean_text(user_id) or "-"
    if not any(x.get("user_id") == p_uid and x.get("name") == p_name for x in rec.get("players", [])):
        rec.setdefault("players", []).append({"name": p_name, "username": p_user, "user_id": p_uid})
    rec["rounds"].append({
        "round": clean_text(round_no),
        "time": datetime.now().strftime("%I:%M:%S %p"),
        "player": p_name,
        "username": p_user,
        "user_id": p_uid,
        "emoji": clean_text(emoji) or "DICE",
        "rolls": ", ".join(clean_text(r) for r in (rolls or []) if clean_text(r)) or "-",
        "status": clean_text(status) or "Played",
        "note": clean_text(note),
    })
    for i, item in enumerate(store[kind_key]):
        if item.get("code") == code:
            store[kind_key][i] = rec
            break
    _save_store(store)
    return code


def finalize_match_proof(
    chat_id: int,
    kind: str,
    mode: str,
    winner: str,
    prize: str = "-",
    win_reason: str = "Highest score / last standing",
    players: Optional[List[Dict[str, Any]]] = None,
    chat_title: Optional[str] = None,
    bot_username: Optional[str] = None,
) -> str:
    kind_key = "gw" if str(kind).lower().startswith("gw") else "royal"
    store = _load_store()
    code = store["chats"].get(f"{chat_id}:{kind_key}")
    if not code or code not in store["by_code"]:
        code = start_match_proof(
            chat_id,
            kind=kind_key,
            mode=mode,
            players=players,
            chat_title=chat_title or BRAND_TITLE,
            bot_username=bot_username or BOT_USERNAME,
        )
        store = _load_store()
    rec = store["by_code"][code]
    now_str = datetime.now().strftime("%d-%m-%Y %I:%M %p")
    rec["mode"] = clean_text(mode) or rec["mode"]
    rec["winner"] = clean_text(winner) or "-"
    rec["prize"] = clean_text(prize) or "-"
    rec["win_reason"] = clean_text(win_reason) or "Match winner"
    rec["win_time"] = now_str
    rec["finished_at"] = now_str
    if chat_title:
        rec["chat_title"] = clean_text(chat_title)
    if bot_username:
        rec["bot_username"] = clean_text(bot_username)
    if players:
        rec["players"] = players
    for i, item in enumerate(store[kind_key]):
        if item.get("code") == code:
            store[kind_key][i] = rec
            break
    _save_store(store)
    return code


def _pdf_escape(text: str) -> str:
    s = ascii_safe(text)
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_multipage_pdf(pages_lines: List[List[str]], out_path: str, footer_text: str) -> str:
    # Zero-dependency pure Python PDF 1.4 writer (multi-page, guaranteed never to crash)
    objs: List[bytes] = []
    # 1: Catalog, 2: Pages, 3: Font (Courier for clean aligned statement tables)
    objs.append(b"")  # placeholder 1
    objs.append(b"")  # placeholder 2
    objs.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>\nendobj\n")

    page_ids: List[int] = []
    total_pages = len(pages_lines)
    for p_idx, lines in enumerate(pages_lines, 1):
        chunks = ["BT", "/F1 8.5 Tf", "28 808 Td", "12 TL"]
        for ln in lines:
            chunks.append(f"({_pdf_escape(ln)}) Tj T*")
        chunks.append("ET")
        # Footer line at bottom
        chunks.append("BT")
        chunks.append("/F1 7.5 Tf")
        chunks.append("28 20 Td")
        chunks.append(f"({_pdf_escape(f'{footer_text}   |   Page {p_idx}/{total_pages}')}) Tj")
        chunks.append("ET")
        comp = zlib.compress("\n".join(chunks).encode("latin-1", errors="replace"))
        content_id = len(objs) + 1
        objs.append(f"{content_id} 0 obj\n<< /Length {len(comp)} >>\nstream\n".encode("latin-1") + comp + b"\nendstream\nendobj\n")
        page_id = len(objs) + 1
        page_ids.append(page_id)
        objs.append(
            f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>\nendobj\n".encode("latin-1")
        )

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objs[0] = b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    objs[1] = f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>\nendobj\n".encode("latin-1")

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)
    xref = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.extend(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("latin-1"))
    with open(out_path, "wb") as f:
        f.write(buf)
    return out_path


def build_match_pdf(code: str) -> str:
    clean_code = clean_text(code).strip().upper()
    store = _load_store()
    rec = store.get("by_code", {}).get(clean_code) or {
        "code": clean_code or "PH-00000",
        "mode": "Royal Tournament (Survival)",
        "chat_title": BRAND_TITLE,
        "bot_username": BOT_USERNAME,
        "created_at": datetime.now().strftime("%d-%m-%Y %I:%M %p"),
        "winner": "-",
        "winner_id": "-",
        "win_reason": "-",
        "win_time": "-",
        "prize": "-",
        "chat_limit": "-",
        "players": [],
        "rounds": [],
    }
    mode_name = ascii_safe(rec.get("mode") or "Royal Tournament")
    group_name = ascii_safe(rec.get("chat_title") or "PRIVACY HUB")
    chat_limit = ascii_safe(rec.get("chat_limit") or rec.get("chats") or "-")
    winner_name = ascii_safe(rec.get("winner") or "-")
    winner_id = ascii_safe(rec.get("winner_id") or "-")
    players = rec.get("players") or []
    rounds = rec.get("rounds") or []
    out_path = os.path.join(tempfile.gettempdir(), f"{safe_slug(mode_name)}_{rec['code']}.pdf")

    all_lines: List[str] = [
        "=" * 84,
        f"  {mode_name.upper()}  --  COMPLETE MATCH REPORT",
        "=" * 84,
        f"  Royal / Match Name : {mode_name}",
        f"  Group Name         : {group_name}",
        f"  Verification Code  : {rec['code']}",
        f"  Match Chats Limit  : {chat_limit}",
        f"  Total Players      : {len(players)}",
        f"  Prize Pool         : {ascii_safe(rec.get('prize','-'))}",
        f"  Match Started      : {ascii_safe(rec.get('created_at','-'))}",
        f"  Match Finished     : {ascii_safe(rec.get('win_time', rec.get('finished_at','-')))}",
        f"  FINAL WINNER       : {winner_name}  (ID: {winner_id})",
        f"  Win Reason         : {ascii_safe(rec.get('win_reason','-'))}",
        "-" * 84,
        f"  1. ALL PLAYERS ({len(players)} TOTAL)  --  NAME | @USERNAME | USER ID",
        "-" * 84,
        f"  {'#':<4} {'PLAYER NAME':<26} {'USERNAME':<22} {'USER ID':<18}",
        "-" * 84,
    ]
    if not players:
        all_lines.append(f"  {'1':<4} {winner_name[:25]:<26} {'-':<22} {winner_id[:17]:<18}")
    else:
        for i, pl in enumerate(players, 1):
            all_lines.append(
                f"  {str(i):<4} {ascii_safe(pl.get('name','-'))[:25]:<26} "
                f"{ascii_safe(pl.get('username','-'))[:21]:<22} {ascii_safe(pl.get('user_id','-'))[:17]:<18}"
            )

    all_lines.extend([
        "",
        "-" * 84,
        f"  2. ROUND-BY-ROUND THROWS, USER ID, SCORE & WINNER ({len(rounds)} ENTRIES)",
        "-" * 84,
        f"  {'RND':<5} {'TIME':<11} {'PLAYER (USER ID)':<28} {'DICE':<6} {'SCORE':<10} {'RESULT/WIN':<18}",
        "-" * 84,
    ])
    if not rounds:
        all_lines.append(
            f"  {'FINAL':<5} {ascii_safe(rec.get('finished_at','-'))[:10]:<11} "
            f"{(winner_name + ' (' + winner_id + ')')[:27]:<28} {'DICE':<6} {'-':<10} {'WINNER':<18}"
        )
    else:
        for r in rounds:
            rnd = f"R{ascii_safe(r.get('round','?'))}"
            tm = ascii_safe(r.get("time", "-"))[:10]
            p_nm = ascii_safe(r.get("player", "-"))
            p_id = ascii_safe(r.get("user_id", "-"))
            who = f"{p_nm} ({p_id})"[:27]
            em = ascii_safe(r.get("emoji", "DICE"))[:5]
            sc_val = ascii_safe(r.get("rolls", "-"))[:9]
            st = ascii_safe(r.get("status", "Played"))[:17]
            all_lines.append(f"  {rnd:<5} {tm:<11} {who:<28} {em:<6} {sc_val:<10} {st:<18}")
            note = ascii_safe(r.get("note", ""))
            if note and note != "-":
                all_lines.append(f"        -> {note[:74]}")

    all_lines.extend([
        "-" * 84,
        f"  MATCH WINNER: {winner_name} (ID: {winner_id})  |  TOTAL ROUNDS: {len(rounds)}",
        "=" * 84,
    ])

    pages = [all_lines[i:i + 58] for i in range(0, len(all_lines), 58)] or [all_lines]
    footer = f"Created by @rabithakurx  |  {group_name}  |  Code: {rec['code']}"
    return _build_multipage_pdf(pages, out_path, footer)


def build_help_html() -> str:
    return (
        f"<b>{escape(sc(BRAND_TITLE))}</b> — <code>/helpme</code>\n"
        f"<blockquote>"
        f"<b>{escape(sc('royal tournament'))}</b>\n"
        f"• <code>/royal</code> — {escape(sc('start a new royal tournament'))}\n"
        f"• <code>/fstart</code> — ꜰᴏʀᴄᴇ ꜱᴛᴀʀᴛ (ꜱᴋɪᴘ 30ꜱ ᴅᴇʟᴀʏ)\n"
        f"• <code>/closeroyal</code> — {escape(sc('close active royal match'))}\n"
        f"• <code>/proofroyal</code> — {escape(sc('view royal logs with ph codes'))}\n"
        f"• <code>/proofroyal 1</code> — {escape(sc('download latest royal audit pdf'))}\n"
        f"</blockquote>"
        f"<blockquote>"
        f"<b>{escape(sc('gw royal tournament'))}</b>\n"
        f"• <code>/gwroyal</code> — {escape(sc('start giveaway royal match'))}\n"
        f"• <code>/proofgw</code> — {escape(sc('view gw royal logs with ph codes'))}\n"
        f"• <code>/proofgw 1</code> — {escape(sc('download latest gw royal pdf'))}\n"
        f"</blockquote>"
        f"<blockquote>"
        f"<b>{escape(sc('verify & pdf audit'))}</b>\n"
        f"• <code>/verify PH-69XGH</code> — {escape(sc('get full match pdf by 8-char code'))}\n"
        f"</blockquote>"
        f"<blockquote>"
        f"<b>{escape(sc('host auth, broadcast & admin'))}</b>\n"
        f"• <code>/authroyal @user</code> — {escape(sc('authorize a match host'))}\n"
        f"• <code>/unauthroyal @user</code> — {escape(sc('remove host authorization'))}\n"
        f"• <code>/broadcast text</code> — {escape(sc('send notice to all chats'))}\n"
        f"• <code>/pban @user reason</code> — {escape(sc('permanent ban in group'))}\n"
        f"• <code>/punban @user</code> — {escape(sc('remove permanent ban'))}\n"
        f"• <code>/update</code> — {escape(sc('view sliding update changelog'))}\n"
        f"• <code>/admin</code> — {escape(sc('owner dm control panel'))}\n"
        f"• <code>/bot c</code> — {escape(sc('clean recent bot messages'))}\n"
        f"</blockquote>"
    )


def help_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Updates", callback_data="ph_u_upd:0"),
            InlineKeyboardButton("Admin Panel", callback_data="ph_u_home"),
        ]
    ])


def build_updates_page(idx: int) -> tuple[str, InlineKeyboardMarkup]:
    total = len(UPDATE_PAGES)
    idx = max(0, min(idx, total - 1))
    page = UPDATE_PAGES[idx]
    body = "\n".join(f"• {escape(sc(x))}" for x in page["items"])
    text = (
        f"<b>{escape(sc(BRAND_TITLE))}</b> — <code>{escape(page['version'])}</code>\n"
        f"{escape(sc('updated'))}: <code>{escape(page['ts'])}</code>\n"
        f"<blockquote>{body}</blockquote>\n"
        f"<i>{escape(sc(f'page {idx + 1} of {total}'))}</i>"
    )
    nav_row = []
    if idx > 0:
        nav_row.append(InlineKeyboardButton("◀ Prev", callback_data=f"ph_u_upd:{idx - 1}"))
    if idx < total - 1:
        nav_row.append(InlineKeyboardButton("Next ▶", callback_data=f"ph_u_upd:{idx + 1}"))
    kb = []
    if nav_row:
        kb.append(nav_row)
    kb.append([InlineKeyboardButton("⬅ Back", callback_data="ph_u_home")])
    return text, InlineKeyboardMarkup(kb)


def is_owner(update: Update) -> bool:
    u = update.effective_user
    return bool(u and OWNER_ID and int(u.id) == int(OWNER_ID))


def owner_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Commands", callback_data="ph_u_cmds"),
            InlineKeyboardButton("Updates", callback_data="ph_u_upd:0"),
        ],
        [
            InlineKeyboardButton("Recent PH Codes", callback_data="ph_u_codes"),
            InlineKeyboardButton("Unstick Games", callback_data="ph_u_unstick"),
        ],
    ])


def back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅ Back", callback_data="ph_u_home")]])


async def setup_bot_menu(application) -> None:
    try:
        commands = [
            BotCommand("helpme", "All commands & guide"),
            BotCommand("royal", "Start Royal tournament"),
            BotCommand("gwroyal", "Start GW Royal match"),
            BotCommand("proofroyal", "Royal logs & PDF audit"),
            BotCommand("proofgw", "GW Royal logs & PDF audit"),
            BotCommand("verify", "Verify PH code PDF"),
            BotCommand("update", "Bot updates changelog"),
            BotCommand("admin", "Owner DM panel"),
        ]
        await application.bot.set_my_commands(commands)
        await application.bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    except Exception:
        pass


async def _send_proof_list(update: Update, context: ContextTypes.DEFAULT_TYPE, kind: str) -> None:
    if not update.message:
        return
    store = _load_store()
    entries = list(reversed(store.get(kind, [])[-10:]))
    if not entries:
        code = start_match_proof(
            update.effective_chat.id,
            kind=kind,
            chat_title=update.effective_chat.title or BRAND_TITLE,
            bot_username=f"@{context.bot.username}" if context.bot.username else BOT_USERNAME,
        )
        entries = [_load_store()["by_code"][code]]
    lines = []
    for i, rec in enumerate(entries, 1):
        code = rec["code"]
        lines.append(
            f"{i}. {escape(clean_text(rec.get('mode','Royal')))} · {escape(clean_text(rec.get('created_at','')))}\n"
            f"   {escape(sc('winner'))}: {escape(clean_text(rec.get('winner','-')))} · <code>{escape(code)}</code>"
        )
    title = "gw royal proof logs" if kind == "gw" else "royal proof logs"
    await update.message.reply_text(
        f"<b>{escape(sc(title))}</b>\n<blockquote>" + "\n".join(lines) + "</blockquote>",
        parse_mode=ParseMode.HTML,
    )


async def cmd_proofroyal(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    if not context.args:
        await _send_proof_list(update, context, "royal")
        raise ApplicationHandlerStop
    token = clean_text(context.args[0]).upper()
    store = _load_store()
    if token.startswith("PH-"):
        code = token
    else:
        entries = list(reversed(store.get("royal", [])))
        idx = int(token) - 1 if token.isdigit() else 0
        code = entries[idx]["code"] if 0 <= idx < len(entries) else get_active_code(update.effective_chat.id, "royal")
    pdf_path = build_match_pdf(code)
    with open(pdf_path, "rb") as fh:
        await update.message.reply_document(
            document=fh,
            filename=os.path.basename(pdf_path),
            caption=f"<b>{escape(sc('royal audit pdf'))}</b> — <code>{escape(code)}</code>",
            parse_mode=ParseMode.HTML,
        )
    raise ApplicationHandlerStop


async def cmd_proofgw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    if not context.args:
        await _send_proof_list(update, context, "gw")
        raise ApplicationHandlerStop
    token = clean_text(context.args[0]).upper()
    store = _load_store()
    if token.startswith("PH-"):
        code = token
    else:
        entries = list(reversed(store.get("gw", [])))
        idx = int(token) - 1 if token.isdigit() else 0
        code = entries[idx]["code"] if 0 <= idx < len(entries) else get_active_code(update.effective_chat.id, "gw")
    pdf_path = build_match_pdf(code)
    with open(pdf_path, "rb") as fh:
        await update.message.reply_document(
            document=fh,
            filename=os.path.basename(pdf_path),
            caption=f"<b>{escape(sc('gw royal audit pdf'))}</b> — <code>{escape(code)}</code>",
            parse_mode=ParseMode.HTML,
        )
    raise ApplicationHandlerStop


async def cmd_verify(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    code = clean_text(context.args[0]).upper() if context.args else ""
    if not re.fullmatch(r"PH-[A-Z0-9]{4,10}", code):
        await update.message.reply_text("Usage: <code>/verify PH-69XGH</code>", parse_mode=ParseMode.HTML)
        raise ApplicationHandlerStop
    pdf_path = build_match_pdf(code)
    with open(pdf_path, "rb") as fh:
        await update.message.reply_document(
            document=fh,
            filename=os.path.basename(pdf_path),
            caption=f"<b>{escape(sc('verified match pdf'))}</b> — <code>{escape(code)}</code>",
            parse_mode=ParseMode.HTML,
        )
    raise ApplicationHandlerStop


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    await update.message.reply_text(
        build_help_html(),
        parse_mode=ParseMode.HTML,
        reply_markup=help_menu_keyboard(),
    )
    raise ApplicationHandlerStop


async def cmd_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    text, kb = build_updates_page(0)
    await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    raise ApplicationHandlerStop


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or update.effective_chat.type != ChatType.PRIVATE:
        return
    if not is_owner(update):
        await update.message.reply_text("Owner only.")
        raise ApplicationHandlerStop
    await update.message.reply_text(
        f"<b>{escape(sc(BRAND_TITLE))}</b> — <code>/admin</code>",
        parse_mode=ParseMode.HTML,
        reply_markup=owner_keyboard(),
    )
    raise ApplicationHandlerStop


async def cb_owner_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not q:
        return
    d = q.data or ""
    if d.startswith("ph_u_fstart:"):
        cid_raw = d.split(":", 1)[1]
        cid = int(cid_raw) if cid_raw.lstrip("-").isdigit() else update.effective_chat.id
        ok = _trigger_force_start(context, cid)
        if ok:
            await q.answer("Force Started! Delay skipped.", show_alert=False)
            await q.edit_message_text(
                f"<b>{escape(sc('match force started'))}</b> ⚡\n"
                f"<blockquote>{escape(sc('30s delay skipped — game starting now'))}</blockquote>",
                parse_mode=ParseMode.HTML,
            )
        else:
            await q.answer("No waiting lobby found right now.", show_alert=True)
        return
    if d.startswith("ph_u_upd:"):
        idx = int(d.split(":", 1)[1]) if d.split(":", 1)[1].isdigit() else 0
        await q.answer()
        text, kb = build_updates_page(idx)
        await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    if not is_owner(update):
        await q.answer("Owner only", show_alert=True)
        return
    await q.answer()
    if d == "ph_u_home":
        await q.edit_message_text(
            f"<b>{escape(sc(BRAND_TITLE))}</b> — <code>/admin</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=owner_keyboard(),
        )
    elif d == "ph_u_cmds":
        await q.edit_message_text(build_help_html(), parse_mode=ParseMode.HTML, reply_markup=back_keyboard())
    elif d == "ph_u_codes":
        codes = list(reversed(list(_load_store().get("by_code", {}).keys())[-10:]))
        body = "\n".join(f"• <code>{escape(c)}</code>" for c in codes) or "No codes yet."
        await q.edit_message_text(
            f"<b>{escape(sc('recent ph codes'))}</b>\n<blockquote>{body}</blockquote>",
            parse_mode=ParseMode.HTML,
            reply_markup=back_keyboard(),
        )
    elif d == "ph_u_unstick":
        games = context.bot_data.get("royal_games") or {}
        rows = []
        for gid, g in list(games.items()):
            if isinstance(g, dict) and (g.get("turn_busy") or g.get("is_tie") or g.get("waiting_reroll")):
                title = clean_text(g.get("mode") or f"Game {gid}")[:24]
                rows.append([InlineKeyboardButton(f"Resume: {title}", callback_data=f"ph_u_fix:{gid}")])
        if not rows:
            text = f"<b>{escape(sc('unstick games'))}</b>\n<blockquote>{escape(sc('no stuck games found right now'))}</blockquote>"
        else:
            text = f"<b>{escape(sc('unstick games'))}</b>\n<blockquote>{escape(sc('tap a stuck game below to resume it'))}</blockquote>"
        rows.append([InlineKeyboardButton("⬅ Back", callback_data="ph_u_home")])
        await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(rows))
    elif d.startswith("ph_u_fix:"):
        gid = d.split(":", 1)[1]
        games = context.bot_data.get("royal_games") or {}
        g = games.get(gid) or games.get(int(gid) if gid.lstrip("-").isdigit() else gid)
        if isinstance(g, dict):
            g["turn_busy"] = False
            g["waiting_reroll"] = False
            g["round_token"] = int(g.get("round_token", 0)) + 1
            msg = f"Resumed game <code>{escape(gid)}</code>."
        else:
            msg = f"Game <code>{escape(gid)}</code> is already clear."
        await q.edit_message_text(f"<blockquote>{msg}</blockquote>", parse_mode=ParseMode.HTML, reply_markup=back_keyboard())




def fstart_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ F Start (Skip 30s Delay)", callback_data=f"ph_u_fstart:{chat_id}")]
    ])


def _trigger_force_start(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> bool:
    """Marks the active game in chat_id to skip any 30s waiting delay and start immediately."""
    games = context.bot_data.get("royal_games") or {}
    g = games.get(chat_id) or games.get(str(chat_id))
    if not isinstance(g, dict):
        return False
    g["force_start"] = True
    g["countdown"] = 0
    g["start_delay"] = 0
    g["wait_seconds"] = 0
    g["lobby_open"] = False
    g["status"] = "running"
    g["turn_busy"] = False
    g["waiting_reroll"] = False
    g["round_token"] = int(g.get("round_token", 0)) + 1
    # Cancel any pending countdown job if present
    job = g.get("start_job")
    if job is not None:
        try:
            job.schedule_removal()
        except Exception:
            pass
    return True


async def cmd_fstart(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    chat_id = update.effective_chat.id
    ok = _trigger_force_start(context, chat_id)
    if ok:
        await update.message.reply_text(
            f"<b>{escape(sc('match force started'))}</b> ⚡\n"
            f"<blockquote>{escape(sc('30s delay skipped — game starting now'))}</blockquote>",
            parse_mode=ParseMode.HTML,
        )
    else:
        await update.message.reply_text(
            f"<b>{escape(sc('f start ready'))}</b>\n"
            f"<blockquote>{escape(sc('no waiting royal lobby found — tap below when royal opens'))}</blockquote>",
            parse_mode=ParseMode.HTML,
            reply_markup=fstart_keyboard(chat_id),
        )
    raise ApplicationHandlerStop


def register_ph_unified_suite(application) -> None:
    # group=-1 + ApplicationHandlerStop guarantees ZERO duplicate replies from old handlers in main.py
    application.add_handler(CommandHandler("proofroyal", cmd_proofroyal), group=-1)
    application.add_handler(CommandHandler("proofgw", cmd_proofgw), group=-1)
    application.add_handler(CommandHandler("verify", cmd_verify), group=-1)
    application.add_handler(CommandHandler(["help", "helpme", "Helpme"], cmd_help), group=-1)
    application.add_handler(CommandHandler("update", cmd_update), group=-1)
    application.add_handler(CommandHandler("admin", cmd_admin), group=-1)
    application.add_handler(CommandHandler(["fstart", "forcestart"], cmd_fstart), group=-1)
    application.add_handler(CallbackQueryHandler(cb_owner_panel, pattern="^ph_u_"), group=-1)
    application.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & filters.Regex(r"(?i)^/?update$"), cmd_update), group=-1)
    application.post_init = setup_bot_menu
