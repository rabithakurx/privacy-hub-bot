import json
import os
import re
import tempfile
import uuid
import zlib
from datetime import datetime
from html import escape
from typing import Any, Dict, Iterable, List, Optional

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatType, ParseMode
from telegram.ext import (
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
        "version": "v3.2 — Current",
        "ts": "18 Dec 2026 · 02:09 PM IST",
        "items": [
            "single unified /helpme card with copyable commands",
            "removed 7 up down; added host auth, close royal & broadcast",
            "added prev/next slider buttons for update history",
            "interactive unstick games button per stuck match + back button",
            "strict pdf text cleaning with tournament-named audit pdf",
        ],
    },
    {
        "version": "v3.1 — Proof Engine",
        "ts": "18 Dec 2026 · 01:45 PM IST",
        "items": [
            "removed duplicate handlers so every command replies once",
            "added short 8-char ph-xxxxx code for royal & gw royal proofs",
            "pdf footer now includes group name, bot username & code",
            "round-by-round emoji throw and score logging support",
        ],
    },
    {
        "version": "v3.0 — Core Suite",
        "ts": "17 Dec 2026 · 09:30 PM IST",
        "items": [
            "merged fragmented proof scripts into ph_unified_suite.py",
            "added /verify ph-xxxxx direct pdf download command",
            "added owner-only dm /admin control panel",
            "added /bot c quick cleanup for recent bot messages",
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


def make_ph_code() -> str:
    return f"PH-{uuid.uuid4().hex[:5].upper()}"


def _load_store() -> Dict[str, Any]:
    if not os.path.exists(DB_FILE):
        return {"royal": [], "gw": [], "chats": {}, "by_code": {}}
    try:
        raw = open(DB_FILE, "rb").read()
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
    emoji: str = "Dice",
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
        "emoji": clean_text(emoji) or "Dice",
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


def format_winner_card(code: str, mode: str, winner: str, prize: str = "-") -> str:
    return (
        f"<b>{escape(sc(mode))}</b>\n"
        f"<blockquote>"
        f"<b>{escape(sc('winner'))}:</b> {escape(clean_text(winner))}\n"
        f"<b>{escape(sc('prize'))}:</b> {escape(clean_text(prize))}\n"
        f"<b>{escape(sc('code'))}:</b> <code>{escape(code)}</code>"
        f"</blockquote>"
    )


def _pdf_escape(text: str) -> str:
    s = clean_text(text).encode("latin-1", errors="replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_raw_pdf(lines: List[str], out_path: str) -> str:
    chunks = ["BT", "/F1 9.5 Tf", "32 805 Td", "13 TL"]
    for ln in lines[:56]:
        chunks.append(f"({_pdf_escape(ln)}) Tj T*")
    chunks.append("ET")
    comp = zlib.compress(("\n".join(chunks)).encode("latin-1", errors="replace"))
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        f"5 0 obj\n<< /Length {len(comp)} >>\nstream\n".encode("latin-1") + comp + b"\nendstream\nendobj\n",
    ]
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
        "mode": "Royal Tournament",
        "chat_title": BRAND_TITLE,
        "bot_username": BOT_USERNAME,
        "created_at": datetime.now().strftime("%d-%m-%Y %I:%M %p"),
        "winner": "-",
        "win_reason": "-",
        "win_time": "-",
        "prize": "-",
        "players": [],
        "rounds": [],
    }
    mode_name = clean_text(rec.get("mode") or "Royal_Tournament")
    out_path = os.path.join(tempfile.gettempdir(), f"{safe_slug(mode_name)}_{rec['code']}.pdf")
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        group_name = clean_text(rec.get("chat_title") or BRAND_TITLE)
        bot_user = clean_text(rec.get("bot_username") or BOT_USERNAME)

        def _footer(canvas, doc_obj):
            canvas.saveState()
            canvas.setFont("Helvetica", 8.5)
            canvas.setFillColor(colors.HexColor("#4B5563"))
            canvas.drawString(22, 16, f"Group: {group_name}  |  Bot: {bot_user}  |  Code: {rec['code']}")
            canvas.drawRightString(A4[0] - 22, 16, f"Page {doc_obj.page}")
            canvas.restoreState()

        doc = SimpleDocTemplate(out_path, pagesize=A4, rightMargin=22, leftMargin=22, topMargin=22, bottomMargin=34)
        styles = getSampleStyleSheet()
        hdr_s = ParagraphStyle("PHHdr", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=14, textColor=colors.HexColor("#92400E"), spaceAfter=6)
        sec_s = ParagraphStyle("PHSec", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=10.5, textColor=colors.HexColor("#111827"), spaceBefore=8, spaceAfter=4)
        meta_s = ParagraphStyle("PHMeta", parent=styles["Normal"], fontName="Helvetica", fontSize=9.5, leading=14, spaceAfter=8)

        story = [
            Paragraph(f"{escape(mode_name)} — COMPLETE AUDIT", hdr_s),
            Paragraph(
                f"<b>Code:</b> {escape(rec['code'])} | <b>Winner:</b> {escape(clean_text(rec.get('winner','-')))} | <b>Prize:</b> {escape(clean_text(rec.get('prize','-')))}<br/>"
                f"<b>Started:</b> {escape(clean_text(rec.get('created_at','-')))} | <b>Win Time:</b> {escape(clean_text(rec.get('win_time','-')))}<br/>"
                f"<b>Win Reason:</b> {escape(clean_text(rec.get('win_reason','-')))}",
                meta_s,
            ),
            Paragraph("Players Directory (Name / Username / User ID)", sec_s),
        ]
        p_rows = [["#", "Name", "Username", "User ID"]]
        for i, p in enumerate(rec.get("players") or [], 1):
            p_rows.append([str(i), escape(clean_text(p.get("name","-"))), escape(clean_text(p.get("username","-"))), escape(clean_text(p.get("user_id","-")))])
        if len(p_rows) == 1:
            p_rows.append(["1", escape(clean_text(rec.get("winner","-"))), "-", "-"])
        p_tbl = Table(p_rows, colWidths=[32, 185, 175, 159], repeatRows=1)
        p_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F2937")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#FDE68A")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(p_tbl)
        story.append(Spacer(1, 8))
        story.append(Paragraph("Round-by-Round Emoji & Score Audit", sec_s))
        r_rows = [["Rnd", "Time", "Player (@User / ID)", "Emoji", "Score", "Status"]]
        for r in rec.get("rounds") or []:
            who = f"{clean_text(r.get('player','-'))} ({clean_text(r.get('username','-'))}, {clean_text(r.get('user_id','-'))})"
            r_rows.append([
                escape(clean_text(r.get("round","-"))),
                escape(clean_text(r.get("time","-"))),
                escape(who),
                escape(clean_text(r.get("emoji","Dice"))),
                escape(clean_text(r.get("rolls","-"))),
                escape(clean_text(r.get("status","-"))),
            ])
        if len(r_rows) == 1:
            r_rows.append(["Final", clean_text(rec.get("finished_at", rec.get("created_at","-"))), escape(clean_text(rec.get("winner","-"))), "-", "-", "Winner"])
        r_tbl = Table(r_rows, colWidths=[36, 68, 215, 62, 70, 100], repeatRows=1)
        r_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#FBBF24")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(r_tbl)
        doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
        return out_path
    except Exception:
        lines = [
            f"{mode_name} AUDIT - {rec['code']}",
            f"Winner: {rec.get('winner','-')} | Prize: {rec.get('prize','-')} | Why: {rec.get('win_reason','-')}",
            f"Group: {rec.get('chat_title',BRAND_TITLE)} | Bot: {rec.get('bot_username',BOT_USERNAME)}",
        ]
        for r in rec.get("rounds") or []:
            lines.append(f"R{r.get('round','')} {r.get('time','')} | {r.get('player','')} | {r.get('emoji','Dice')} -> {r.get('rolls','')} | {r.get('status','')}")
        return _build_raw_pdf(lines, out_path)


def build_help_html() -> str:
    return (
        f"<b>{escape(sc(BRAND_TITLE))}</b> — <code>/helpme</code>\n"
        f"<blockquote>"
        f"<b>{escape(sc('royal tournament'))}</b>\n"
        f"• <code>/royal</code> — {escape(sc('start a new royal tournament'))}\n"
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
        f"• <code>/auth @user</code> — {escape(sc('authorize a match host'))}\n"
        f"• <code>/unauth @user</code> — {escape(sc('remove host authorization'))}\n"
        f"• <code>/broadcast text</code> — {escape(sc('send notice to all chats'))}\n"
        f"• <code>/pban @user reason</code> — {escape(sc('permanent ban in group'))}\n"
        f"• <code>/punban @user</code> — {escape(sc('remove permanent ban'))}\n"
        f"• <code>/update</code> — {escape(sc('view sliding update changelog'))}\n"
        f"• <code>/admin</code> — {escape(sc('owner dm control panel'))}\n"
        f"• <code>/bot c</code> — {escape(sc('clean recent bot messages'))}\n"
        f"</blockquote>"
    )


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


def track_msg(context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: int) -> None:
    msgs = context.bot_data.setdefault("ph_tracked_msgs", {}).setdefault(int(chat_id), [])
    msgs.append(int(message_id))
    if len(msgs) > 80:
        del msgs[:-80]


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
    msg = await update.message.reply_text(
        f"<b>{escape(sc(title))}</b>\n<blockquote>" + "\n".join(lines) + "</blockquote>",
        parse_mode=ParseMode.HTML,
    )
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_proofroyal(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await _send_proof_list(update, context, "royal")
        return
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
        msg = await update.message.reply_document(document=fh, filename=os.path.basename(pdf_path), caption=f"<code>{escape(code)}</code>", parse_mode=ParseMode.HTML)
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_proofgw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await _send_proof_list(update, context, "gw")
        return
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
        msg = await update.message.reply_document(document=fh, filename=os.path.basename(pdf_path), caption=f"<code>{escape(code)}</code>", parse_mode=ParseMode.HTML)
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_verify(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    code = clean_text(context.args[0]).upper() if context.args else ""
    if not re.fullmatch(r"PH-[A-Z0-9]{4,10}", code):
        await update.message.reply_text("Usage: <code>/verify PH-69XGH</code>", parse_mode=ParseMode.HTML)
        return
    pdf_path = build_match_pdf(code)
    with open(pdf_path, "rb") as fh:
        msg = await update.message.reply_document(document=fh, filename=os.path.basename(pdf_path), caption=f"<code>{escape(code)}</code>", parse_mode=ParseMode.HTML)
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    msg = await update.message.reply_text(build_help_html(), parse_mode=ParseMode.HTML)
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    text, kb = build_updates_page(0)
    msg = await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or update.effective_chat.type != ChatType.PRIVATE:
        return
    if not is_owner(update):
        await update.message.reply_text("Owner only.")
        return
    msg = await update.message.reply_text(
        f"<b>{escape(sc(BRAND_TITLE))}</b> — <code>/admin</code>",
        parse_mode=ParseMode.HTML,
        reply_markup=owner_keyboard(),
    )
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_bot_clean(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    chat_id = update.effective_chat.id
    buckets = context.bot_data.get("ph_tracked_msgs") or {}
    ids = list(buckets.get(int(chat_id), []))
    removed = 0
    for mid in ids[-30:]:
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=mid)
            removed += 1
        except Exception:
            pass
    buckets[int(chat_id)] = []
    await update.message.reply_text(f"Cleaned {removed} bot message(s).")


async def cb_owner_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not q:
        return
    d = q.data or ""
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
            if isinstance(g, dict) and g.get("turn_busy"):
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
            g["round_token"] = int(g.get("round_token", 0)) + 1
            msg = f"Resumed game <code>{escape(gid)}</code>."
        else:
            msg = f"Game <code>{escape(gid)}</code> is already clear."
        await q.edit_message_text(f"<blockquote>{msg}</blockquote>", parse_mode=ParseMode.HTML, reply_markup=back_keyboard())


def register_ph_unified_suite(application) -> None:
    application.add_handler(CommandHandler("proofroyal", cmd_proofroyal), group=10)
    application.add_handler(CommandHandler("proofgw", cmd_proofgw), group=10)
    application.add_handler(CommandHandler("verify", cmd_verify), group=10)
    application.add_handler(CommandHandler(["help", "helpme", "Helpme"], cmd_help), group=10)
    application.add_handler(CommandHandler("update", cmd_update), group=10)
    application.add_handler(CommandHandler("admin", cmd_admin), group=10)
    application.add_handler(CommandHandler("bot", cmd_bot_clean), group=10)
    application.add_handler(CallbackQueryHandler(cb_owner_panel, pattern="^ph_u_"), group=10)
    application.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & filters.Regex(r"(?i)^/?update$"), cmd_update), group=10)
    application.add_handler(MessageHandler(filters.TEXT & filters.Regex(r"(?i)^/?bot\s+(c|see)$"), cmd_bot_clean), group=10)
