def _safe_txt(v):
    return ("" if v is None else str(v)).replace("\u00a0", " ").replace("\x00", "")

import json
import os
import tempfile
import uuid
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

LOGS_FILE = "ph_royal_logs.json"

_SC = str.maketrans({
    "a": "ᴀ", "b": "ʙ", "c": "ᴄ", "d": "ᴅ", "e": "ᴇ", "f": "ꜰ", "g": "ɢ",
    "h": "ʜ", "i": "ɪ", "j": "ᴊ", "k": "ᴋ", "l": "ʟ", "m": "ᴍ", "n": "ɴ",
    "o": "ᴏ", "p": "ᴘ", "q": "ǫ", "r": "ʀ", "s": "ꜱ", "t": "ᴛ", "u": "ᴜ",
    "v": "ᴠ", "w": "ᴡ", "x": "x", "y": "ʏ", "z": "ᴢ",
})

_DICE = {1: "⚀", 2: "⚁", 3: "⚂", 4: "⚃", 5: "⚄", 6: "⚅"}

CURRENT_UPDATE_INFO = {
    "version": "v2.4",
    "date": "18 Dec 2026",
    "this_update": [
        "Result card upgraded with PH- unique code & Small Caps quotes",
        "Removed 'proof' label; use /verify PH-CODE for PDF",
        "Added DM 'update' feed showing latest changes & commands",
        "Added safe re-roll/turn unlock guard to prevent stuck games",
    ],
    "commands": [
        "/royal — Start Royal tournament",
        "/gwroyal — Start Giveaway Royal",
        "/verify PH-CODE — Download match PDF report",
        "/bot c — Clean bot messages (10s window)",
        "rbot — Refresh bot without deleting chats/pins",
        "/Helpme — Styled command menu",
        "/admin — Owner DM admin panel",
        "update — Show latest updates & commands (DM)",
    ],
}

def sc(text: str) -> str:
    return (text or "").lower().translate(_SC)

def qsc(text: str) -> str:
    return f"“{sc(text)}”"

def dice_faces(rolls: list) -> str:
    if not rolls:
        return "-"
    faces = " + ".join(_DICE.get(int(r), str(r)) for r in rolls)
    return f"{faces} ({sum(int(r) for r in rolls)})"

def new_ph_code() -> str:
    now = datetime.now()
    return f"PH-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

def _load_logs() -> dict:
    if not os.path.exists(LOGS_FILE):
        return {}
    try:
        with open(LOGS_FILE, "r", encoding="utf-8", errors="replace") as f:
            return json.load(f)
    except Exception:
        return {}

def _save_logs(data: dict) -> None:
    tmp = LOGS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, LOGS_FILE)

def start_ph_match(chat_id: int, title: str, mode: str = "7 Up Down") -> str:
    code = new_ph_code()
    data = _load_logs()
    data[code] = {
        "code": code,
        "chat_id": chat_id,
        "title": title or "˹𝐏ꭆɪᴠᴀᴄʏ | 𝐇ᴜʙ˼",
        "mode": mode,
        "created_at": datetime.now().strftime("%d %b %Y, %I:%M:%S %p"),
        "events": [],
        "summary": None,
    }
    _save_logs(data)
    return code

def log_ph_roll(code: str, player: str, rolls: list, note: str = "") -> None:
    if not code:
        return
    data = _load_logs()
    entry = data.get(code)
    if not entry:
        return
    entry["events"].append({
        "time": datetime.now().strftime("%I:%M:%S %p"),
        "player": player,
        "rolls": list(rolls or []),
        "total": sum(int(x) for x in (rolls or [])),
        "note": note,
    })
    _save_logs(data)

def format_ph_result_card(
    code: str,
    title: str,
    mode: str,
    player: str,
    pick: str,
    rolls: list,
    stake: str,
    payout: str,
    outcome: str,
    balance: str,
) -> str:
    lines = [
        f"{title or '˹𝐏ꭆɪᴠᴀᴄʏ | 𝐇ᴜʙ˼'} — {qsc(mode)}",
        f"Cᴏᴅᴇ: <code>{code}</code>",
        f"Pʟᴀʏᴇʀ: {sc(player)}",
        f"Pɪᴄᴋ: {sc(pick)}",
        f"Dɪᴄᴇ ʀᴏʟʟ: {dice_faces(rolls)}",
        f"Sᴛᴀᴋᴇ: {stake} · Pᴀʏᴏᴜᴛ: {payout}",
        f"Oᴜᴛᴄᴏᴍᴇ: {qsc(outcome)}",
        f"Bᴀʟᴀɴᴄᴇ: {balance}",
        f"Pᴅꜰ: <code>/verify {code}</code>",
    ]
    data = _load_logs()
    if code in data:
        data[code]["summary"] = {
            "player": player,
            "pick": pick,
            "rolls": list(rolls or []),
            "stake": stake,
            "payout": payout,
            "outcome": outcome,
            "balance": balance,
        }
        _save_logs(data)
    return "\n".join(lines)

def build_ph_verify_pdf(code: str) -> str | None:
    data = _load_logs()
    entry = data.get(code)
    if not entry:
        return None
    out_path = os.path.join(tempfile.gettempdir(), f"{code}.pdf")
    doc = SimpleDocTemplate(out_path, pagesize=A4, rightMargin=24, leftMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    title_s = ParagraphStyle("T", parent=styles["Heading1"], fontSize=16, textColor=colors.HexColor("#D4AF37"))
    meta_s = ParagraphStyle("M", parent=styles["Normal"], fontSize=10, textColor=colors.HexColor("#374151"), spaceAfter=12)

    s = entry.get("summary") or {}
    story = [
        Paragraph(f"PRIVACY HUB — VERIFY REPORT ({code})", title_s),
        Paragraph(
            f"Title: {entry.get('title')} | Mode: {entry.get('mode')} | Created: {entry.get('created_at')}<br/>"
            f"Player: {s.get('player', '-')} | Pick: {s.get('pick', '-')} | Outcome: {s.get('outcome', '-')} | Balance: {s.get('balance', '-')}",
            meta_s,
        ),
    ]

    rows = [["Time", "Player", "Dice", "Total", "Note"]]
    for ev in entry.get("events", []):
        rows.append([
            ev.get("time", ""),
            ev.get("player", ""),
            " + ".join(str(x) for x in ev.get("rolls", [])),
            str(ev.get("total", "")),
            ev.get("note", ""),
        ])
    if len(rows) == 1:
        rows.append(["-", s.get("player", "-"), dice_faces(s.get("rolls", [])), "-", "Final snapshot"])

    tbl = Table(rows, colWidths=[90, 150, 95, 55, 130])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#FDE68A")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#FFFFFF"), colors.HexColor("#F8FAFC")]),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 10))
    doc.build(story)
    return out_path

def build_dm_update_text() -> str:
    info = CURRENT_UPDATE_INFO
    lines = [
        f"˹𝐏ꭆɪᴠᴀᴄʏ | 𝐇ᴜʙ˼ — {qsc('Update Feed')} ({info['version']} · {info['date']})",
        "",
        f"✨ {sc('Is baar kya update hua')}:",
    ]
    for item in info["this_update"]:
        lines.append(f"• {sc(item)}")
    lines.append("")
    lines.append(f"📌 {sc('All commands')}:")
    for cmd in info["commands"]:
        lines.append(f"• {cmd}")
    return "\n".join(lines)
