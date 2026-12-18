import json
import os
import tempfile
import time
import uuid
import zlib
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional
from xml.sax.saxutils import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatType, ParseMode
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

DB_FILE = "ph_royal_db.json"
BRAND_TITLE = "˹𝐏ꭆɪᴠᴀᴄʏ | 𝐇ᴜʙ˼"
OWNER_ID = int(os.getenv("OWNER_ID", "8707763476"))

_SC = str.maketrans({
    "a": "ᴀ", "b": "ʙ", "c": "ᴄ", "d": "ᴅ", "e": "ᴇ", "f": "ꜰ", "g": "ɢ",
    "h": "ʜ", "i": "ɪ", "j": "ᴊ", "k": "ᴋ", "l": "ʟ", "m": "ᴍ", "n": "ɴ",
    "o": "ᴏ", "p": "ᴘ", "q": "ǫ", "r": "ʀ", "s": "ꜱ", "t": "ᴛ", "u": "ᴜ",
    "v": "ᴠ", "w": "ᴡ", "x": "x", "y": "ʏ", "z": "ᴢ",
})

COMMANDS_LIST = [
    ("/royal", "Start Royal tournament"),
    ("/gwroyal", "Start Giveaway Royal"),
    ("/verify", "Generate match audit PDF by PH code"),
    ("/help", "All commands in Small Caps code quotes"),
    ("/update", "Latest bot updates & changelog"),
    ("/admin", "Owner DM panel & live buttons"),
    ("/bot c", "Clean recent bot messages"),
    ("rbot", "Refresh bot safely"),
]

LAST_UPDATES = [
    "Har Royal/GWS match ke saath PH- code bind kiya gaya",
    "PDF generator ko pure-Python fallback ke saath NBSP-safe banaya",
    "/help mein saare commands Small Caps code quotes mein kiye",
    "/admin buttons (Commands, Updates, Unstick, Codes) attach kiye",
    "/bot c (aur bot see) cleanup handler joda",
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
    return "\n".join(" ".join(ln.split()) for ln in text.splitlines()) if "\n" in text else " ".join(text.split())


def sc(text: str) -> str:
    return clean_text(text).lower().translate(_SC)


def qsc_code(cmd: str) -> str:
    return f"<code>“{escape(sc(cmd))}”</code>"


def build_help_text() -> str:
    lines = [f"{BRAND_TITLE} — <code>“{escape(sc('help menu'))}”</code>", ""]
    for cmd, desc in COMMANDS_LIST:
        lines.append(f"• {qsc_code(cmd)} — {sc(desc)}")
    lines.append("")
    lines.append(f"Verify: <code>/verify PH-20261218-AB12C</code>")
    return "\n".join(lines)


def build_update_text() -> str:
    lines = [f"{BRAND_TITLE} — <code>“{escape(sc('last updates'))}”</code>", ""]
    for item in LAST_UPDATES:
        lines.append(f"• {sc(item)}")
    lines.append("")
    lines.append("Commands:")
    for cmd, _ in COMMANDS_LIST:
        lines.append(f"  {qsc_code(cmd)}")
    return "\n".join(lines)


def owner_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Commands", callback_data="ph_adm_cmds"),
            InlineKeyboardButton("Updates", callback_data="ph_adm_upd"),
        ],
        [
            InlineKeyboardButton("Unstick Games", callback_data="ph_adm_unstick"),
            InlineKeyboardButton("Recent PH Codes", callback_data="ph_adm_codes"),
        ],
    ])


def _load_db() -> Dict[str, Any]:
    if not os.path.exists(DB_FILE):
        return {"chats": {}, "matches": {}}
    try:
        raw = open(DB_FILE, "rb").read()
        data = json.loads(clean_text(raw))
        if isinstance(data, dict):
            data.setdefault("chats", {})
            data.setdefault("matches", {})
            return data
    except Exception:
        pass
    return {"chats": {}, "matches": {}}


def _save_db(data: Dict[str, Any]) -> None:
    tmp = DB_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DB_FILE)


def royal_bind_start(chat_id: int, mode: str = "Royal") -> str:
    db = _load_db()
    code = f"PH-{datetime.now():%Y%m%d}-{uuid.uuid4().hex[:5].upper()}"
    db["chats"][str(chat_id)] = code
    db["matches"][code] = {
        "code": code,
        "chat_id": int(chat_id),
        "mode": clean_text(mode) or "Royal",
        "started_at": datetime.now().strftime("%d %b %Y, %I:%M:%S %p"),
        "winner": "-",
        "events": [],
    }
    _save_db(db)
    return code


def royal_get_code(chat_id: int) -> str:
    db = _load_db()
    code = db["chats"].get(str(chat_id))
    return code or royal_bind_start(chat_id, "Royal")


def royal_log_event(
    chat_id: int,
    player: str,
    rolls: Iterable[int],
    note: str = "",
    winner: Optional[str] = None,
) -> str:
    db = _load_db()
    key = str(chat_id)
    code = db["chats"].get(key)
    if not code or code not in db["matches"]:
        code = royal_bind_start(chat_id, "Royal")
        db = _load_db()
    match = db["matches"][code]
    nums = [int(r) for r in (rolls or []) if str(r).lstrip("-").isdigit()]
    match["events"].append({
        "time": datetime.now().strftime("%I:%M:%S %p"),
        "player": clean_text(player),
        "rolls": nums,
        "total": sum(nums),
        "note": clean_text(note),
    })
    if winner:
        match["winner"] = clean_text(winner)
    _save_db(db)
    return code


def royal_match_footer(chat_id: int, mode: str = "Royal", winner: Optional[str] = None) -> str:
    code = royal_get_code(chat_id)
    if winner:
        db = _load_db()
        if code in db["matches"]:
            db["matches"][code]["winner"] = clean_text(winner)
            db["matches"][code]["mode"] = clean_text(mode) or db["matches"][code]["mode"]
            _save_db(db)
    return f"Code: <code>{escape(code)}</code> · Verify: <code>/verify {escape(code)}</code>"


def recent_ph_codes(limit: int = 8) -> List[str]:
    matches = _load_db().get("matches", {})
    return list(reversed(list(matches.keys())[-limit:]))


def _pdf_escape(text: str) -> str:
    s = clean_text(text).encode("latin-1", errors="replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_simple_pdf(lines: List[str], out_path: str) -> str:
    content_lines = ["BT", "/F1 11 Tf", "40 790 Td", "15 TL"]
    for line in lines[:48]:
        content_lines.append(f"({_pdf_escape(line)}) Tj T*")
    content_lines.append("ET")
    stream_data = ("\n".join(content_lines)).encode("latin-1", errors="replace")
    compressed = zlib.compress(stream_data)

    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        f"5 0 obj\n<< /Length {len(compressed)} >>\nstream\n".encode("latin-1") + compressed + b"\nendstream\nendobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))

    with open(out_path, "wb") as f:
        f.write(pdf)
    return out_path


def build_verify_pdf(code: str) -> str:
    clean_code = clean_text(code).strip().upper() or "PH-UNKNOWN"
    db = _load_db()
    match = db.get("matches", {}).get(clean_code) or {
        "code": clean_code,
        "mode": "Royal",
        "started_at": datetime.now().strftime("%d %b %Y, %I:%M:%S %p"),
        "winner": "-",
        "events": [],
    }
    lines = [
        f"PRIVACY HUB AUDIT - {clean_code}",
        f"Mode: {match.get('mode', 'Royal')} | Started: {match.get('started_at', '-')} | Winner: {match.get('winner', '-')}",
        "------------------------------------------------------------",
    ]
    for ev in match.get("events", []):
        rolls = " + ".join(str(r) for r in (ev.get("rolls") or []))
        lines.append(f"{ev.get('time','')} | {ev.get('player','')} | {rolls} (={ev.get('total','')}) | {ev.get('note','')}")
    if len(lines) == 3:
        lines.append("No events logged yet for this match.")

    out_path = os.path.join(tempfile.gettempdir(), f"{clean_code}.pdf")
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        doc = SimpleDocTemplate(out_path, pagesize=A4, rightMargin=24, leftMargin=24, topMargin=24, bottomMargin=24)
        styles = getSampleStyleSheet()
        title_s = ParagraphStyle("PHTitle", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=14, textColor=colors.HexColor("#B45309"), spaceAfter=8)
        meta_s = ParagraphStyle("PHMeta", parent=styles["Normal"], fontName="Helvetica", fontSize=10, leading=14, spaceAfter=10)
        story = [
            Paragraph(escape(lines[0]), title_s),
            Paragraph(escape(lines[1]), meta_s),
        ]
        rows = [["Time", "Player", "Dice", "Total", "Note"]]
        for ev in match.get("events", []):
            rows.append([
                escape(clean_text(ev.get("time", ""))),
                escape(clean_text(ev.get("player", ""))),
                escape(" + ".join(str(r) for r in (ev.get("rolls") or []))),
                escape(clean_text(ev.get("total", ""))),
                escape(clean_text(ev.get("note", ""))),
            ])
        if len(rows) == 1:
            rows.append(["-", "-", "-", "-", "No events logged yet"])
        tbl = Table(rows, colWidths=[80, 140, 90, 50, 140], repeatRows=1)
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#FDE68A")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(tbl)
        story.append(Spacer(1, 8))
        doc.build(story)
        return out_path
    except Exception:
        return _build_simple_pdf(lines, out_path)


class RoyalTurnGuard:
    def __init__(self, stuck_after_sec: float = 45.0):
        self.stuck_after_sec = float(stuck_after_sec)

    def acquire(self, game: Dict[str, Any], job_name: str = "roll") -> Optional[int]:
        game.setdefault("round_no", 1)
        game.setdefault("round_token", 1)
        game.setdefault("turn_busy", False)
        game.setdefault("turn_started_at", 0.0)
        game.setdefault("active_job_name", None)
        if game["turn_busy"] and (time.monotonic() - float(game["turn_started_at"] or 0.0)) >= self.stuck_after_sec:
            self.reroll(game)
        if game["turn_busy"]:
            return None
        game["turn_busy"] = True
        game["turn_started_at"] = time.monotonic()
        game["active_job_name"] = job_name
        return int(game["round_token"])

    def release(self, game: Dict[str, Any], token: Optional[int] = None) -> bool:
        if token is not None and int(game.get("round_token", 0)) != int(token):
            return False
        game["turn_busy"] = False
        game["turn_started_at"] = 0.0
        game["active_job_name"] = None
        return True

    def reroll(self, game: Dict[str, Any], tied_ids: Optional[Iterable[int]] = None) -> int:
        game["round_no"] = int(game.get("round_no", 1)) + 1
        game["round_token"] = int(game.get("round_token", 0)) + 1
        game["turn_busy"] = False
        game["turn_started_at"] = 0.0
        game["active_job_name"] = None
        if tied_ids is not None:
            game["waiting_users"] = [int(u) for u in tied_ids]
        return int(game["round_token"])

    def unstick_all(self, games: Dict[Any, Dict[str, Any]], job_queue=None) -> int:
        fixed = 0
        for chat_id, game in (games or {}).items():
            if not isinstance(game, dict):
                continue
            if game.get("turn_busy") or game.get("waiting_users"):
                if job_queue and game.get("active_job_name"):
                    for j in job_queue.get_jobs_by_name(game["active_job_name"]):
                        j.schedule_removal()
                if job_queue:
                    for j in job_queue.get_jobs_by_name(f"royal_nudge_{chat_id}"):
                        j.schedule_removal()
                self.reroll(game, tied_ids=[])
                fixed += 1
        return fixed


ROYAL_GUARD = RoyalTurnGuard(stuck_after_sec=45.0)


def is_owner(update: Update) -> bool:
    user = update.effective_user
    return bool(user and OWNER_ID and user.id == OWNER_ID)


def track_bot_msg(context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: int) -> None:
    store = context.bot_data.setdefault("ph_bot_msgs", {})
    bucket = store.setdefault(int(chat_id), [])
    bucket.append(int(message_id))
    if len(bucket) > 60:
        del bucket[:-60]


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    msg = await update.message.reply_text(build_help_text(), parse_mode=ParseMode.HTML)
    track_bot_msg(context, msg.chat_id, msg.message_id)


async def cmd_verify(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text("Usage: <code>/verify PH-20261218-AB12C</code>", parse_mode=ParseMode.HTML)
        return
    code = context.args[0].strip().upper()
    pdf_path = build_verify_pdf(code)
    with open(pdf_path, "rb") as fh:
        msg = await update.message.reply_document(document=fh, filename=os.path.basename(pdf_path))
    track_bot_msg(context, msg.chat_id, msg.message_id)


async def cmd_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if update.effective_chat.type == ChatType.PRIVATE and not is_owner(update):
        return
    msg = await update.message.reply_text(build_update_text(), parse_mode=ParseMode.HTML)
    track_bot_msg(context, msg.chat_id, msg.message_id)


async def cmd_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or update.effective_chat.type != ChatType.PRIVATE:
        return
    if not is_owner(update):
        await update.message.reply_text("Owner only.")
        return
    msg = await update.message.reply_text(
        f"{BRAND_TITLE} — <code>“{escape(sc('owner panel'))}”</code>",
        parse_mode=ParseMode.HTML,
        reply_markup=owner_menu_keyboard(),
    )
    track_bot_msg(context, msg.chat_id, msg.message_id)


async def cmd_bot_clean(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    chat_id = update.effective_chat.id
    store = context.bot_data.get("ph_bot_msgs") or {}
    ids = list(store.get(int(chat_id), []))
    deleted = 0
    for mid in ids[-25:]:
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=mid)
            deleted += 1
        except Exception:
            pass
    store[int(chat_id)] = []
    await update.message.reply_text(f"Cleaned {deleted} bot message(s).")


async def cb_owner_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not q:
        return
    if not is_owner(update):
        await q.answer("Owner only", show_alert=True)
        return
    await q.answer()
    data = q.data or ""
    if data == "ph_adm_cmds":
        await q.message.reply_text(build_help_text(), parse_mode=ParseMode.HTML, reply_markup=owner_menu_keyboard())
    elif data == "ph_adm_upd":
        await q.message.reply_text(build_update_text(), parse_mode=ParseMode.HTML, reply_markup=owner_menu_keyboard())
    elif data == "ph_adm_unstick":
        games = context.bot_data.get("royal_games") or {}
        fixed = ROYAL_GUARD.unstick_all(games, context.job_queue)
        await q.message.reply_text(f"Unlocked {fixed} stuck game(s).")
    elif data == "ph_adm_codes":
        codes = recent_ph_codes(8)
        body = "\n".join(f"• <code>{escape(c)}</code>" for c in codes) if codes else "No codes yet."
        await q.message.reply_text(f"Recent PH Codes:\n{body}", parse_mode=ParseMode.HTML)


def register_all_ph_handlers(application) -> None:
    application.add_handler(CommandHandler("help", cmd_help), group=10)
    application.add_handler(CommandHandler("verify", cmd_verify), group=10)
    application.add_handler(CommandHandler("update", cmd_update), group=10)
    application.add_handler(CommandHandler("admin", cmd_admin), group=10)
    application.add_handler(CommandHandler("bot", cmd_bot_clean), group=10)
    application.add_handler(CallbackQueryHandler(cb_owner_menu, pattern="^ph_adm_"), group=10)
    application.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & filters.TEXT & filters.Regex(r"(?i)^/?update$"),
            cmd_update,
        ),
        group=10,
    )
    application.add_handler(
        MessageHandler(
            filters.TEXT & filters.Regex(r"(?i)^/?bot\s+(c|see)$"),
            cmd_bot_clean,
        ),
        group=10,
    )
