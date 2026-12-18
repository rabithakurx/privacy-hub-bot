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
BRAND_TITLE = "˹𝐏ꭆɪᴠᴀᴄʏ | 𝐇ᴜʙ˼"
OWNER_ID = int(os.getenv("OWNER_ID", "8707763476"))

_SC = str.maketrans({
    "a": "ᴀ", "b": "ʙ", "c": "ᴄ", "d": "ᴅ", "e": "ᴇ", "f": "ꜰ", "g": "ɢ",
    "h": "ʜ", "i": "ɪ", "j": "ᴊ", "k": "ᴋ", "l": "ʟ", "m": "ᴍ", "n": "ɴ",
    "o": "ᴏ", "p": "ᴘ", "q": "ǫ", "r": "ʀ", "s": "ꜱ", "t": "ᴛ", "u": "ᴜ",
    "v": "ᴠ", "w": "ᴡ", "x": "x", "y": "ʏ", "z": "ᴢ",
})

COMMANDS_HELP = [
    ("/royal", "start royal tournament"),
    ("/gwroyal", "start giveaway royal"),
    ("/proofroyal", "royal proof logs & pdf"),
    ("/verify", "verify ph code & get pdf"),
    ("/help", "styled command menu"),
    ("/update", "latest bot updates"),
    ("/admin", "owner dm panel"),
    ("/bot c", "clean recent bot messages"),
    ("rbot", "refresh bot safely"),
]

LAST_UPDATES = [
    "royal aur gw royal proof mein 8-digit copyable ph- code joda",
    "/proofroyal 1 aur /verify ph-code ka pdf generator fix kiya",
    "0xa0 / nbsp aur bad utf-8 characters se pdf crash roka",
    "/help mein small caps text aur copyable code commands set kiye",
    "owner dm (8707763476) mein /admin buttons jode",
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
        return "\n".join(" ".join(line.split()) for line in text.splitlines())
    return " ".join(text.split())


def sc(text: str) -> str:
    return clean_text(text).lower().translate(_SC)


def make_ph_code() -> str:
    return f"PH-{uuid.uuid4().hex[:8].upper()}"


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
    players: Optional[List[str]] = None,
) -> str:
    kind_key = "gw" if str(kind).lower().startswith("gw") else "royal"
    store = _load_store()
    code = make_ph_code()
    record = {
        "code": code,
        "kind": kind_key,
        "chat_id": int(chat_id),
        "mode": clean_text(mode) or ("GW Royal" if kind_key == "gw" else "Royal"),
        "created_at": datetime.now().strftime("%d-%m-%Y %I:%M %p"),
        "winner": "-",
        "prize": "-",
        "players": [clean_text(p) for p in (players or [])],
        "rounds": [],
    }
    store["chats"][f"{chat_id}:{kind_key}"] = code
    store["by_code"][code] = record
    store[kind_key].append(record)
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
) -> str:
    kind_key = "gw" if str(kind).lower().startswith("gw") else "royal"
    store = _load_store()
    code = store["chats"].get(f"{chat_id}:{kind_key}")
    if not code or code not in store["by_code"]:
        code = start_match_proof(chat_id, kind=kind_key)
        store = _load_store()
    rec = store["by_code"][code]
    rolls_clean = ", ".join(clean_text(r) for r in (rolls or []) if clean_text(r))
    rec["rounds"].append({
        "round": clean_text(round_no),
        "time": datetime.now().strftime("%I:%M:%S %p"),
        "player": clean_text(player),
        "rolls": rolls_clean or "-",
        "note": clean_text(note),
    })
    for idx, item in enumerate(store[kind_key]):
        if item.get("code") == code:
            store[kind_key][idx] = rec
            break
    _save_store(store)
    return code


def finalize_match_proof(
    chat_id: int,
    kind: str,
    mode: str,
    winner: str,
    prize: str = "-",
    players: Optional[List[str]] = None,
) -> str:
    kind_key = "gw" if str(kind).lower().startswith("gw") else "royal"
    store = _load_store()
    code = store["chats"].get(f"{chat_id}:{kind_key}")
    if not code or code not in store["by_code"]:
        code = start_match_proof(chat_id, kind=kind_key, mode=mode, players=players)
        store = _load_store()
    rec = store["by_code"][code]
    rec["mode"] = clean_text(mode) or rec["mode"]
    rec["winner"] = clean_text(winner) or "-"
    rec["prize"] = clean_text(prize) or "-"
    rec["finished_at"] = datetime.now().strftime("%d-%m-%Y %I:%M %p")
    if players:
        rec["players"] = [clean_text(p) for p in players]
    for idx, item in enumerate(store[kind_key]):
        if item.get("code") == code:
            store[kind_key][idx] = rec
            break
    _save_store(store)
    return code


def format_winner_proof_block(code: str, mode: str, winner: str, prize: str = "-") -> str:
    return (
        f"🏆 <b>{escape(sc(mode))}</b>\n"
        f"🥇 <b>{escape(sc('winner'))}:</b> {escape(clean_text(winner))}\n"
        f"💰 <b>{escape(sc('prize'))}:</b> {escape(clean_text(prize))}\n"
        f"🔑 <b>{escape(sc('ph code'))}:</b> <code>{escape(code)}</code>\n"
        f"📄 <b>{escape(sc('verify'))}:</b> <code>/verify {escape(code)}</code>"
    )


def _pdf_escape(text: str) -> str:
    s = clean_text(text).encode("latin-1", errors="replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_raw_pdf(lines: List[str], out_path: str) -> str:
    chunks = ["BT", "/F1 10 Tf", "36 800 Td", "14 TL"]
    for ln in lines[:52]:
        chunks.append(f"({_pdf_escape(ln)}) Tj T*")
    chunks.append("ET")
    stream_bytes = ("\n".join(chunks)).encode("latin-1", errors="replace")
    comp = zlib.compress(stream_bytes)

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
    rec = store.get("by_code", {}).get(clean_code)
    if not rec:
        rec = {
            "code": clean_code or "PH-00000000",
            "mode": "Royal / GW Royal",
            "created_at": datetime.now().strftime("%d-%m-%Y %I:%M %p"),
            "winner": "-",
            "prize": "-",
            "players": [],
            "rounds": [],
        }

    out_path = os.path.join(tempfile.gettempdir(), f"{rec['code']}_AUDIT.pdf")
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        doc = SimpleDocTemplate(out_path, pagesize=A4, rightMargin=22, leftMargin=22, topMargin=22, bottomMargin=22)
        styles = getSampleStyleSheet()
        hdr_s = ParagraphStyle("PHHdr", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=15, textColor=colors.HexColor("#92400E"), spaceAfter=6)
        sub_s = ParagraphStyle("PHSub", parent=styles["Normal"], fontName="Helvetica", fontSize=10, textColor=colors.HexColor("#111827"), leading=14, spaceAfter=10)

        players_str = escape(", ".join(rec.get("players") or []) or "-")
        story = [
            Paragraph(f"{escape(clean_text(BRAND_TITLE))} — MATCH AUDIT PDF", hdr_s),
            Paragraph(
                f"<b>PH Code:</b> {escape(rec['code'])} &nbsp;|&nbsp; "
                f"<b>Mode:</b> {escape(rec.get('mode', '-'))} &nbsp;|&nbsp; "
                f"<b>Date:</b> {escape(rec.get('created_at', '-'))}<br/>"
                f"<b>Winner:</b> {escape(rec.get('winner', '-'))} &nbsp;|&nbsp; "
                f"<b>Prize:</b> {escape(rec.get('prize', '-'))}<br/>"
                f"<b>Players:</b> {players_str}",
                sub_s,
            ),
        ]

        rows = [["Round", "Time", "Player", "Rolls / Score", "Note"]]
        for r in rec.get("rounds", []):
            rows.append([
                escape(r.get("round", "-")),
                escape(r.get("time", "-")),
                escape(r.get("player", "-")),
                escape(r.get("rolls", "-")),
                escape(r.get("note", "")),
            ])
        if len(rows) == 1:
            rows.append(["Final", rec.get("finished_at", rec.get("created_at", "-")), rec.get("winner", "-"), rec.get("prize", "-"), "Summary record"])

        tbl = Table(rows, colWidths=[60, 80, 140, 130, 140], repeatRows=1)
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#FBBF24")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#FFFFFF"), colors.HexColor("#F8FAFC")]),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(tbl)
        story.append(Spacer(1, 8))
        doc.build(story)
        return out_path
    except Exception:
        lines = [
            f"PRIVACY HUB MATCH AUDIT - {rec['code']}",
            f"Mode: {rec.get('mode', '-')} | Date: {rec.get('created_at', '-')}",
            f"Winner: {rec.get('winner', '-')} | Prize: {rec.get('prize', '-')}",
            "------------------------------------------------------------",
        ]
        for r in rec.get("rounds", []):
            lines.append(f"R{r.get('round','')} | {r.get('time','')} | {r.get('player','')} | {r.get('rolls','')} | {r.get('note','')}")
        return _build_raw_pdf(lines, out_path)


def build_help_html() -> str:
    lines = [f"<b>{escape(sc(BRAND_TITLE))}</b> — <code>/help</code>", ""]
    for cmd, desc in COMMANDS_HELP:
        lines.append(f"• <code>{escape(cmd)}</code> — {escape(sc(desc))}")
    lines.append("")
    lines.append(f"{escape(sc('copy & verify'))}: <code>/verify PH-1A2B3C4D</code>")
    return "\n".join(lines)


def build_updates_html() -> str:
    lines = [f"<b>{escape(sc(BRAND_TITLE))}</b> — <code>/update</code>", ""]
    for item in LAST_UPDATES:
        lines.append(f"• {escape(sc(item))}")
    return "\n".join(lines)


def is_owner(update: Update) -> bool:
    u = update.effective_user
    return bool(u and OWNER_ID and int(u.id) == int(OWNER_ID))


def owner_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Commands", callback_data="ph_panel_cmds"),
            InlineKeyboardButton("Updates", callback_data="ph_panel_upd"),
        ],
        [
            InlineKeyboardButton("Recent PH Codes", callback_data="ph_panel_codes"),
            InlineKeyboardButton("Unstick Games", callback_data="ph_panel_unstick"),
        ],
    ])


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
    label = "gw royal proof logs" if kind == "gw" else "royal proof logs"
    cmd_name = "/proofgw" if kind == "gw" else "/proofroyal"

    if not entries:
        code = start_match_proof(update.effective_chat.id, kind=kind)
        entries = [_load_store()["by_code"][code]]

    lines = [f"<b>[ {escape(sc(label))} ]</b>", ""]
    for idx, rec in enumerate(entries, 1):
        code = rec["code"]
        lines.append(
            f"{idx}. <code>{escape(code)}</code> — {escape(rec.get('created_at', ''))}\n"
            f"   🏆 {escape(rec.get('winner', '-'))} · <code>/verify {escape(code)}</code>"
        )
    lines.append("")
    lines.append(f"{escape(sc('download pdf'))}: <code>{cmd_name} 1</code> {escape(sc('or'))} <code>/verify PH-CODE</code>")
    msg = await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_proofroyal(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    args = context.args or []
    if not args:
        await _send_proof_list(update, context, "royal")
        return

    token = clean_text(args[0]).upper()
    store = _load_store()
    if token.startswith("PH-"):
        code = token
    else:
        entries = list(reversed(store.get("royal", [])))
        idx = int(token) - 1 if token.isdigit() else 0
        code = entries[idx]["code"] if 0 <= idx < len(entries) else get_active_code(update.effective_chat.id, "royal")

    pdf_path = build_match_pdf(code)
    with open(pdf_path, "rb") as fh:
        msg = await update.message.reply_document(
            document=fh,
            filename=os.path.basename(pdf_path),
            caption=f"🔑 <code>{escape(code)}</code>",
            parse_mode=ParseMode.HTML,
        )
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_proofgw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    args = context.args or []
    if not args:
        await _send_proof_list(update, context, "gw")
        return

    token = clean_text(args[0]).upper()
    store = _load_store()
    if token.startswith("PH-"):
        code = token
    else:
        entries = list(reversed(store.get("gw", [])))
        idx = int(token) - 1 if token.isdigit() else 0
        code = entries[idx]["code"] if 0 <= idx < len(entries) else get_active_code(update.effective_chat.id, "gw")

    pdf_path = build_match_pdf(code)
    with open(pdf_path, "rb") as fh:
        msg = await update.message.reply_document(
            document=fh,
            filename=os.path.basename(pdf_path),
            caption=f"🔑 <code>{escape(code)}</code>",
            parse_mode=ParseMode.HTML,
        )
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_verify(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    args = context.args or []
    code = clean_text(args[0]).upper() if args else ""
    if not re.fullmatch(r"PH-[A-Z0-9]{5,12}", code):
        await update.message.reply_text("Usage: <code>/verify PH-1A2B3C4D</code>", parse_mode=ParseMode.HTML)
        return
    pdf_path = build_match_pdf(code)
    with open(pdf_path, "rb") as fh:
        msg = await update.message.reply_document(
            document=fh,
            filename=os.path.basename(pdf_path),
            caption=f"📄 <code>{escape(code)}</code>",
            parse_mode=ParseMode.HTML,
        )
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    msg = await update.message.reply_text(build_help_html(), parse_mode=ParseMode.HTML)
    track_msg(context, msg.chat_id, msg.message_id)


async def cmd_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if update.effective_chat.type == ChatType.PRIVATE and not is_owner(update):
        return
    msg = await update.message.reply_text(build_updates_html(), parse_mode=ParseMode.HTML)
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
    if not is_owner(update):
        await q.answer("Owner only", show_alert=True)
        return
    await q.answer()
    data = q.data or ""
    if data == "ph_panel_cmds":
        await q.message.reply_text(build_help_html(), parse_mode=ParseMode.HTML, reply_markup=owner_keyboard())
    elif data == "ph_panel_upd":
        await q.message.reply_text(build_updates_html(), parse_mode=ParseMode.HTML, reply_markup=owner_keyboard())
    elif data == "ph_panel_codes":
        store = _load_store()
        codes = list(store.get("by_code", {}).keys())[-10:]
        body = "\n".join(f"• <code>{escape(c)}</code>" for c in reversed(codes)) or "No codes yet."
        await q.message.reply_text(f"<b>Recent PH Codes</b>\n{body}", parse_mode=ParseMode.HTML)
    elif data == "ph_panel_unstick":
        games = context.bot_data.get("royal_games") or {}
        unlocked = 0
        for g in games.values():
            if isinstance(g, dict) and g.get("turn_busy"):
                g["turn_busy"] = False
                g["round_token"] = int(g.get("round_token", 0)) + 1
                unlocked += 1
        await q.message.reply_text(f"Unlocked {unlocked} game(s).")


def register_ph_proof_suite(application) -> None:
    application.add_handler(CommandHandler("proofroyal", cmd_proofroyal), group=30)
    application.add_handler(CommandHandler("proofgw", cmd_proofgw), group=30)
    application.add_handler(CommandHandler("verify", cmd_verify), group=30)
    application.add_handler(CommandHandler(["help", "helpme", "Helpme"], cmd_help), group=30)
    application.add_handler(CommandHandler("update", cmd_update), group=30)
    application.add_handler(CommandHandler("admin", cmd_admin), group=30)
    application.add_handler(CommandHandler("bot", cmd_bot_clean), group=30)
    application.add_handler(CallbackQueryHandler(cb_owner_panel, pattern="^ph_panel_"), group=30)
    application.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & filters.TEXT & filters.Regex(r"(?i)^/?update$"),
            cmd_update,
        ),
        group=30,
    )
    application.add_handler(
        MessageHandler(
            filters.TEXT & filters.Regex(r"(?i)^/?bot\s+(c|see)$"),
            cmd_bot_clean,
        ),
        group=30,
    )
