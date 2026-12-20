from ph_tier_system import register_tier_system
from ph_helpers_and_timers import register_helpers_and_timers
from ph_help_back import register_help_back
from ph_menu_and_help_fix import register_menu_and_help_fix
from ph_mod_admin import register_mod_admin
import asyncio
from collections import deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import html
import json
import os
import random
import re
import threading
import time
import unicodedata
import urllib.request
from fpdf import FPDF
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ==========================================
# SETTINGS
# ==========================================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "9299289646:AAEIiQeXqvPDb3Y3HaAwARVFSL0N1_8AgfE")
OWNER_ID = 8707763476
OWNER_USERNAME = "@rabithakurx"
GROUP_LINK = "https://t.me/+C0Xyii6qOtpjMzA1"
DEFAULT_BC_BTN_TEXT = "Join Our Group"
CLEANUP_DELAY_SECONDS = 60  # 1 minute after tournament ends
# ==========================================

DATA_FILE = "group_chats.json"
GROUP_NAMES_FILE = "group_names.json"
STARTED_USERS_FILE = "started_users.json"
CONFIG_FILE = "bot_config.json"
STATS_FILE = "royal_stats.json"
GW_STATS_FILE = "gw_royal_stats.json"
PROOFS_FILE = "royal_proofs.json"
BROADCAST_LOG_FILE = "broadcast_history.json"
PBAN_FILE = "pbanned_users.json"

active_games = {}
pending_broadcasts = {}
awaiting_bc_button = set()
user_msg_times = {}

IST = timezone(timedelta(hours=5, minutes=30))

GAME_EMOJIS = {
    "dice": {"emoji": "🎲", "label": "Dice"},
    "bowling": {"emoji": "🎳", "label": "Bowling"},
    "dart": {"emoji": "🎯", "label": "Dart"},
    "basketball": {"emoji": "🏀", "label": "Basketball"},
}

DICE_FACES = {1: "⚀", 2: "⚁", 3: "⚂", 4: "⚃", 5: "⚄", 6: "⚅"}


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Privacy Hub Bot is alive and running!")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, format, *args):
        pass


def _start_health_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), _HealthHandler)
    server.serve_forever()


def _self_keep_alive():
    while True:
        time.sleep(600)
        ext_url = os.environ.get("RENDER_EXTERNAL_URL", "").strip()
        if ext_url:
            try:
                urllib.request.urlopen(ext_url, timeout=10)
            except Exception:
                pass


def format_throw_detail(game_label: str, rolls: list) -> str:
    if game_label.lower() == "dice":
        if len(rolls) == 2:
            f1 = DICE_FACES.get(rolls[0], "")
            f2 = DICE_FACES.get(rolls[1], "")
            return f"Dice 1: {rolls[0]} ({f1}) + Dice 2: {rolls[1]} ({f2}) = {sum(rolls)} pts"
        else:
            f1 = DICE_FACES.get(rolls[0], "")
            return f"Dice: {rolls[0]} ({f1}) = {rolls[0]} pts"
    else:
        if len(rolls) == 2:
            return f"{game_label} 1: {rolls[0]} + {game_label} 2: {rolls[1]} = {sum(rolls)} pts"
        else:
            return f"{game_label}: {rolls[0]} pts"


def load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default
    return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


chat_db = load_json(DATA_FILE, {})
group_names = load_json(GROUP_NAMES_FILE, {})
started_users = set(load_json(STARTED_USERS_FILE, []))
bot_cfg = load_json(CONFIG_FILE, {"royal_closed": False, "auth_users": {}})
if "auth_users" not in bot_cfg or not isinstance(bot_cfg["auth_users"], dict):
    bot_cfg["auth_users"] = {}

GW_PROOFS_FILE = "gw_royal_proofs.json"
royal_stats = load_json(STATS_FILE, [])
gw_royal_stats = load_json(GW_STATS_FILE, [])
royal_proofs = load_json(PROOFS_FILE, [])
gw_royal_proofs = load_json(GW_PROOFS_FILE, [])

for _lst in (royal_stats, gw_royal_stats, royal_proofs, gw_royal_proofs):
    for _item in _lst:
        for _w in _item.get("winners", []):
            if _w.get("id"):
                started_users.add(int(_w["id"]))
        for _p in _item.get("players", []):
            if _p.get("id"):
                started_users.add(int(_p["id"]))
broadcast_history = load_json(BROADCAST_LOG_FILE, [])
pbanned_users = load_json(PBAN_FILE, {})


def is_owner(user_id: int) -> bool:
    return user_id == OWNER_ID


def get_default_group_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(
            text=DEFAULT_BC_BTN_TEXT,
            url=GROUP_LINK,
            api_kwargs={"style": "success"},
        )
    ]])


async def send_user_dm(bot, user_id: int, text: str, reply_markup: InlineKeyboardMarkup = None):
    kb = reply_markup if reply_markup is not None else get_default_group_markup()
    return await bot.send_message(
        chat_id=user_id,
        text=text,
        reply_markup=kb,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


def register_started_user(user_id: int):
    if user_id not in started_users:
        started_users.add(user_id)
        save_json(STARTED_USERS_FILE, list(started_users))


def update_group_meta(chat):
    if chat and chat.type in ["group", "supergroup"] and chat.title:
        gid = str(chat.id)
        if group_names.get(gid) != chat.title:
            group_names[gid] = chat.title
            save_json(GROUP_NAMES_FILE, group_names)


def get_all_known_group_ids() -> list:
    all_gids = set(group_names.keys()) | set(chat_db.keys())
    result = []
    for g in all_gids:
        try:
            result.append(int(g))
        except ValueError:
            pass
    return result


def track_game_msg(game: dict, msg_id: int):
    if game is not None and msg_id:
        ids = game.setdefault("cleanup_msg_ids", [])
        if msg_id not in ids:
            ids.append(msg_id)


def log_proof_line(game: dict, line: str):
    if game is not None:
        game.setdefault("proof_log", []).append(line)


async def send_tracked_message(context: ContextTypes.DEFAULT_TYPE, gid: int, game: dict, **kwargs):
    sent = await context.bot.send_message(chat_id=gid, **kwargs)
    track_game_msg(game, sent.message_id)
    return sent


async def delete_messages_later(bot, chat_id: int, message_ids: list, delay: float = 5.0):
    await asyncio.sleep(delay)
    for mid in message_ids:
        if mid:
            try:
                await bot.delete_message(chat_id=chat_id, message_id=mid)
            except Exception:
                pass


async def cleanup_tournament_messages(bot, gid: int, lobby_msg_id: int, msg_ids: list, winner_msg_id: int = None):
    """Unpins lobby immediately, waits 1 minute, shows 'Deleting messages...', deletes all tournament & dice messages EXCEPT winner_msg_id."""
    if lobby_msg_id:
        try:
            await bot.unpin_chat_message(chat_id=gid, message_id=lobby_msg_id)
        except Exception:
            pass

    all_to_delete = list(msg_ids)
    if lobby_msg_id and lobby_msg_id not in all_to_delete:
        all_to_delete.append(lobby_msg_id)

    # Ensure winner message is NEVER deleted
    if winner_msg_id:
        all_to_delete = [m for m in all_to_delete if m != winner_msg_id]

    await asyncio.sleep(CLEANUP_DELAY_SECONDS)

    status_msg = None
    try:
        status_msg = await bot.send_message(
            chat_id=gid,
            text="🗑 <b>Deleting all messages...</b>",
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        pass

    unique_ids = list(dict.fromkeys(all_to_delete))
    # Delete in reverse order (newest first) for clean visual removal
    for mid in reversed(unique_ids):
        try:
            await bot.delete_message(chat_id=gid, message_id=mid)
            await asyncio.sleep(0.06)
        except Exception:
            pass

    if status_msg:
        await asyncio.sleep(3)
        try:
            await bot.delete_message(chat_id=gid, message_id=status_msg.message_id)
        except Exception:
            pass


# ==========================================
# PDF GENERATOR (FOR GIVEAWAY ROYAL ONLY)
# ==========================================
FANCY_CHAR_MAP = {
    "ᴀ": "A", "ʙ": "B", "ᴄ": "C", "ᴅ": "D", "ᴇ": "E", "ꜰ": "F", "ɢ": "G",
    "ʜ": "H", "ɪ": "I", "ᴊ": "J", "ᴋ": "K", "ʟ": "L", "ᴍ": "M", "ɴ": "N",
    "ᴏ": "O", "ᴘ": "P", "ǫ": "Q", "ʀ": "R", "ꜱ": "S", "ᴛ": "T", "ᴜ": "U",
    "ᴠ": "V", "ᴡ": "W", "ʏ": "Y", "ᴢ": "Z", "ꭆ": "R", "ᴎ": "N", "ᴁ": "AE",
    "𐍂": "R", "𐌰": "A", "𐌱": "B", "𐌲": "G", "𐌳": "D", "𐌴": "E", "𐌵": "Q",
    "𐌶": "Z", "𐌷": "H", "𐌸": "TH", "𐌹": "I", "𐌺": "K", "𐌻": "L", "𐌼": "M",
    "𐌽": "N", "𐌾": "J", "𐌿": "U", "𐍀": "P", "𐍁": "Q", "𐍃": "S", "𐍄": "T",
    "𐍅": "Y", "𐍆": "F", "𐍇": "X", "𐍈": "HW", "𐍉": "O",
    "˹": "[", "˼": "]", "「": "[", "」": "]", "『": "[", "』": "]",
    "【": "[", "】": "]", "〔": "[", "〕": "]", "《": "<", "》": ">",
    "•": "-", "↳": "->", "➔": "->", "—": "-", "–": "-",
}


def find_unicode_ttf():
    candidates = [
        "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/system/fonts/NotoSansSymbols-Regular-Subsetted.ttf",
        "/system/fonts/NotoSans-Regular.ttf",
        "/system/fonts/Roboto-Regular.ttf",
        "/system/fonts/DroidSans.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def normalize_fancy_text(raw_text: str) -> str:
    if not raw_text:
        return ""
    clean = re.sub(r"<[^>]+>", "", str(raw_text))
    clean = html.unescape(clean)
    nfkc = unicodedata.normalize("NFKC", clean)

    out = []
    for ch in nfkc:
        if unicodedata.category(ch) == "Mn":
            continue
        if ch in FANCY_CHAR_MAP:
            out.append(FANCY_CHAR_MAP[ch])
        elif ch in ("\n", "\r", "\t") or 32 <= ord(ch) <= 126:
            out.append(ch)
        elif ch in ("⚀", "⚁", "⚂", "⚃", "⚄", "⚅"):
            out.append(ch)
        else:
            uname = unicodedata.name(ch, "")
            m = re.search(r"LETTER (?:SMALL CAPITAL )?([A-Z])$", uname)
            if m:
                out.append(m.group(1))
            elif 160 <= ord(ch) <= 255:
                out.append(ch)

    result = "".join(out)
    result = re.sub(r"\s{2,}", " ", result).strip()
    return result


def build_proof_pdf(entry: dict, proof_num: int) -> str:
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_margins(10, 10, 10)
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    ttf_path = find_unicode_ttf()
    if ttf_path:
        pdf.add_font("UniFont", "", ttf_path)
        pdf.add_font("UniFont", "B", ttf_path)
        pdf.add_font("UniFont", "I", ttf_path)
        font_family = "UniFont"
    else:
        font_family = "Helvetica"

    usable_w = pdf.epw

    pdf.set_fill_color(20, 30, 48)
    pdf.rect(10, 10, usable_w, 22, "F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(font_family, "B", 14)
    pdf.set_xy(10, 14)
    pdf.cell(usable_w, 8, f"PRIVACY HUB - GIVEAWAY TOURNAMENT PROOF #{proof_num}", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(font_family, "", 9)
    pdf.set_x(10)
    pdf.cell(usable_w, 6, "Verified Match, Dice & Elimination Audit Report", align="C", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(8)
    pdf.set_text_color(20, 20, 20)

    title_clean = normalize_fancy_text(entry.get("title", "GIVEAWAY ROYAL")) or "GIVEAWAY ROYAL"
    group_clean = normalize_fancy_text(entry.get("group", "Privacy Hub")) or "Privacy Hub"
    date_clean = normalize_fancy_text(entry.get("date", ""))
    game_label = normalize_fancy_text(entry.get("game", "Dice"))
    mode_label = normalize_fancy_text(entry.get("mode", ""))
    prize_clean = normalize_fancy_text(str(entry.get("total_prize", "")))

    pdf.set_x(10)
    pdf.set_font(font_family, "B", 11)
    pdf.cell(usable_w, 7, "1. TOURNAMENT DETAILS", new_x="LMARGIN", new_y="NEXT")

    details = [
        ("Tournament Name:", title_clean, True),
        ("Group Name:", group_clean, True),
        ("Date & Time (IST):", date_clean, False),
        ("Game & Mode:", f"{game_label} ({mode_label})", False),
        ("Total Prize Pool:", prize_clean, False),
    ]
    for label, val, is_bold in details:
        pdf.set_x(10)
        pdf.set_font(font_family, "", 10)
        pdf.cell(45, 6, label)
        pdf.set_font(font_family, "B" if is_bold else "", 10)
        pdf.multi_cell(usable_w - 45, 6, val, new_x="LMARGIN", new_y="NEXT", wrapmode="CHAR")

    pdf.ln(4)

    players = entry.get("players", [])
    pdf.set_x(10)
    pdf.set_font(font_family, "B", 11)
    pdf.cell(usable_w, 7, f"2. REGISTERED PARTICIPANTS ({len(players)})", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(10)
    pdf.set_font(font_family, "B", 9)
    pdf.set_fill_color(230, 235, 242)
    pdf.cell(15, 7, "#", border=1, fill=True, align="C")
    pdf.cell(115, 7, "Player Name", border=1, fill=True)
    pdf.cell(60, 7, "Telegram User ID", border=1, fill=True, align="C", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font(font_family, "", 9)
    for idx, pl in enumerate(players, start=1):
        p_name = normalize_fancy_text(pl.get("name", "Player")) or f"Player {pl.get('id', '')}"
        p_id = str(pl.get("id", ""))
        pdf.set_x(10)
        pdf.cell(15, 6, str(idx), border=1, align="C")
        pdf.cell(115, 6, p_name[:55], border=1)
        pdf.cell(60, 6, p_id, border=1, align="C", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(5)

    pdf.set_x(10)
    pdf.set_font(font_family, "B", 11)
    pdf.cell(usable_w, 7, f"3. ROUND-BY-ROUND {game_label.upper()} & ELIMINATION STATEMENT", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(font_family, "", 9)

    rounds = entry.get("rounds", [])
    if not rounds:
        pdf.set_x(10)
        pdf.cell(usable_w, 6, "No round logs recorded.", new_x="LMARGIN", new_y="NEXT")
    else:
        for raw_line in rounds:
            clean_line = normalize_fancy_text(raw_line)
            if not clean_line:
                continue
            pdf.set_x(10)
            if clean_line.startswith("Round "):
                pdf.ln(2)
                pdf.set_x(10)
                pdf.set_font(font_family, "B", 10)
                pdf.set_text_color(15, 60, 120)
                pdf.multi_cell(usable_w, 6, clean_line, new_x="LMARGIN", new_y="NEXT", wrapmode="CHAR")
                pdf.set_font(font_family, "", 9)
                pdf.set_text_color(20, 20, 20)
            else:
                indent_prefix = "    " if clean_line.startswith("->") else "  "
                pdf.multi_cell(usable_w, 5.5, indent_prefix + clean_line, new_x="LMARGIN", new_y="NEXT", wrapmode="CHAR")

    pdf.ln(5)

    winners = entry.get("winners", [])
    pdf.set_x(10)
    pdf.set_font(font_family, "B", 11)
    pdf.cell(usable_w, 7, "4. OFFICIAL WINNERS & PRIZE DISTRIBUTION", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(10)
    pdf.set_font(font_family, "B", 9)
    pdf.set_fill_color(220, 242, 225)
    pdf.cell(30, 7, "Position", border=1, fill=True, align="C")
    pdf.cell(80, 7, "Winner Name", border=1, fill=True)
    pdf.cell(45, 7, "User ID", border=1, fill=True, align="C")
    pdf.cell(35, 7, "Prize", border=1, fill=True, align="C", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font(font_family, "", 9)
    for w in winners:
        rank_clean = normalize_fancy_text(w.get("rank", "")) or "Winner"
        w_name = normalize_fancy_text(w.get("name", "Winner")) or f"User {w.get('id', '')}"
        w_id = str(w.get("id", ""))
        w_prize = normalize_fancy_text(str(w.get("prize", "")))
        pdf.set_x(10)
        pdf.cell(30, 7, rank_clean[:15], border=1, align="C")
        pdf.cell(80, 7, w_name[:42], border=1)
        pdf.cell(45, 7, w_id, border=1, align="C")
        pdf.cell(35, 7, w_prize[:18], border=1, align="C", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(6)
    pdf.set_x(10)
    pdf.set_font(font_family, "I", 8)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(usable_w, 5, f"Generated automatically by Privacy Hub Bot | Owner: {OWNER_USERNAME}", align="C", new_x="LMARGIN", new_y="NEXT")

    os.makedirs("proof_pdfs", exist_ok=True)
    file_path = os.path.join("proof_pdfs", f"GW_Tournament_Proof_{proof_num}.pdf")
    pdf.output(file_path)
    return file_path


def get_period_keys():
    from datetime import datetime, timezone, timedelta
    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime.now(ist)
    day_key = now.strftime("%Y-%m-%d")
    iso_year, iso_week, _ = now.isocalendar()
    week_key = f"{iso_year}-W{iso_week:02d}"
    month_key = now.strftime("%Y-%m")
    return day_key, week_key, month_key


def ensure_user_record(gid: str, uid: str, raw_name: str = "User"):
    day_key, week_key, month_key = get_period_keys()
    if gid not in chat_db:
        chat_db[gid] = {}

    u = chat_db[gid].get(uid)
    if not u:
        u = {
            "name": raw_name,
            "first_month": month_key,
            "count": 0,
            "day_key": day_key,
            "daily": 0,
            "week_key": week_key,
            "weekly": 0,
            "month_key": month_key,
            "monthly": 0,
        }
        chat_db[gid][uid] = u

    if "first_month" not in u:
        u["first_month"] = month_key

    if u.get("day_key") != day_key:
        u["day_key"] = day_key
        u["daily"] = 0
    if u.get("week_key") != week_key:
        u["week_key"] = week_key
        u["weekly"] = 0
    if u.get("month_key") != month_key:
        u["month_key"] = month_key
        u["monthly"] = 0

    min_valid = max(u.get("daily", 0), u.get("weekly", 0), u.get("monthly", 0))
    if u.get("count", 0) < min_valid:
        u["count"] = min_valid

    return u


def is_royal_authorized(user_id: int) -> bool:
    if user_id == OWNER_ID:
        return True
    return str(user_id) in bot_cfg.get("auth_users", {})


def user_mention(user):
    name = html.escape(user.first_name or "Player")
    return f'<a href="tg://user?id={user.id}"><b>{name}</b></a>'


def name_mention_by_id(uid, raw_name):
    safe_name = html.escape(raw_name or "User")
    return f'<a href="tg://user?id={uid}"><b>{safe_name}</b></a>'


def compute_prize_splits(prize_raw: str, winners_list: list) -> list:
    medals = ["🥇 1st", "🥈 2nd", "🥉 3rd"]
    n = len(winners_list)
    results = []

    if prize_raw.isdigit():
        total_amount = int(prize_raw)
        if n == 1:
            splits = [str(total_amount)]
        elif n == 2:
            p1 = round(total_amount * 0.65)
            p2 = total_amount - p1
            splits = [str(p1), str(p2)]
        elif n == 3:
            p1 = round(total_amount * 0.50)
            p2 = round(total_amount * 0.30)
            p3 = total_amount - (p1 + p2)
            splits = [str(p1), str(p2), str(p3)]
        else:
            each = total_amount // n
            splits = [str(each)] * n

        for i, w in enumerate(winners_list):
            tag = medals[i] if i < len(medals) else f"🏅 #{i + 1}"
            results.append((tag, w, splits[i]))
    else:
        for i, w in enumerate(winners_list):
            tag = medals[i] if i < len(medals) else f"🏅 #{i + 1}"
            results.append((tag, w, prize_raw))

    return results


def get_prize_split_preview(prize_raw: str, winners_count: int) -> str:
    safe_prize = html.escape(prize_raw)
    if prize_raw.isdigit():
        amt = int(prize_raw)
        if winners_count == 1:
            return f"<b>{amt}</b> (1st: 100%)"
        elif winners_count == 2:
            p1 = round(amt * 0.65)
            p2 = amt - p1
            return f"<b>{amt}</b> (1st: {p1} | 2nd: {p2})"
        elif winners_count == 3:
            p1 = round(amt * 0.50)
            p2 = round(amt * 0.30)
            p3 = amt - (p1 + p2)
            return f"<b>{amt}</b> (1st: {p1} | 2nd: {p2} | 3rd: {p3})"
        else:
            return f"<b>{amt}</b> ({amt // winners_count} each)"
    else:
        return f"<b>{safe_prize}</b>"


# ==========================================
# 1. GLOBAL PERMANENT BAN (/pban, /unpban, /pbanlist)
# ==========================================
async def cmd_pban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    if update.effective_chat.type in ["group", "supergroup"]:
        update_group_meta(update.effective_chat)

    target_id = None
    target_name = None
    reason = "Violation of Privacy Hub community rules."

    if update.message.reply_to_message and update.message.reply_to_message.from_user:
        t_user = update.message.reply_to_message.from_user
        if t_user.is_bot:
            await update.message.reply_text("❌ Bots cannot be permanently banned with /pban.")
            return
        target_id = t_user.id
        target_name = t_user.first_name or "User"
        if context.args:
            reason = " ".join(context.args).strip()
    elif context.args and context.args[0].isdigit():
        target_id = int(context.args[0])
        target_name = "User"
        if len(context.args) > 1:
            reason = " ".join(context.args[1:]).strip()
    else:
        await update.message.reply_text(
            "⚠️ Usage:\n"
            "• Reply to a user: <code>/pban [reason]</code>\n"
            "• Or by ID: <code>/pban &lt;user_id&gt; [reason]</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    if target_id == OWNER_ID:
        await update.message.reply_text("❌ Cannot ban the Owner.")
        return

    pbanned_users[str(target_id)] = {"name": target_name, "reason": reason}
    save_json(PBAN_FILE, pbanned_users)

    all_gids = get_all_known_group_ids()
    if update.effective_chat.type in ["group", "supergroup"] and update.effective_chat.id not in all_gids:
        all_gids.append(update.effective_chat.id)

    banned_count = 0
    for gid in all_gids:
        try:
            await context.bot.ban_chat_member(chat_id=gid, user_id=target_id, revoke_messages=True)
            banned_count += 1
        except Exception:
            pass

    source_group = (
        update.effective_chat.title
        if update.effective_chat.type in ["group", "supergroup"] and update.effective_chat.title
        else "Privacy Hub Network"
    )
    dm_sent = False
    try:
        ban_dm_text = (
            "🚫 <b>ACCOUNT SUSPENSION NOTICE</b>\n\n"
            f"You have been permanently banned from <b>{html.escape(source_group)}</b> and all associated Privacy Hub groups.\n\n"
            f"• <b>Reason:</b> {html.escape(reason)}\n"
            f"• <b>Appeal:</b> Contact {html.escape(OWNER_USERNAME)}"
        )
        await send_user_dm(context.bot, target_id, ban_dm_text)
        dm_sent = True
    except Exception:
        pass

    mention = name_mention_by_id(target_id, target_name)
    dm_status = "Sent ✅" if dm_sent else "Not delivered"
    await update.message.reply_text(
        f"🚫 <b>PERMANENT BAN EXECUTED</b>\n\n"
        f"• <b>User:</b> {mention} (<code>{target_id}</code>)\n"
        f"• <b>Groups Banned:</b> {banned_count}/{len(all_gids)}\n"
        f"• <b>Reason:</b> {html.escape(reason)}\n"
        f"• <b>DM Notice:</b> {dm_status}",
        parse_mode=ParseMode.HTML,
    )


async def cmd_unpban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    if update.effective_chat.type in ["group", "supergroup"]:
        update_group_meta(update.effective_chat)

    target_id = None
    if update.message.reply_to_message and update.message.reply_to_message.from_user:
        target_id = update.message.reply_to_message.from_user.id
    elif context.args and context.args[0].isdigit():
        target_id = int(context.args[0])
    else:
        await update.message.reply_text(
            "⚠️ Reply to a user's message with <code>/unpban</code> or provide their user ID: <code>/unpban &lt;user_id&gt;</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    removed_entry = pbanned_users.pop(str(target_id), None)
    if removed_entry is None:
        await update.message.reply_text("⚠️ This user is not in the permanent ban list.")
        return

    removed_name = removed_entry["name"] if isinstance(removed_entry, dict) else str(removed_entry)
    save_json(PBAN_FILE, pbanned_users)

    all_gids = get_all_known_group_ids()
    if update.effective_chat.type in ["group", "supergroup"] and update.effective_chat.id not in all_gids:
        all_gids.append(update.effective_chat.id)

    unbanned_count = 0
    for gid in all_gids:
        try:
            await context.bot.unban_chat_member(chat_id=gid, user_id=target_id, only_if_banned=True)
            unbanned_count += 1
        except Exception:
            pass

    try:
        unban_dm_text = (
            "✅ <b>BAN LIFTED</b>\n\n"
            "Your permanent ban across the <b>Privacy Hub</b> network has been lifted. "
            "You may now rejoin the community using the button below."
        )
        await send_user_dm(context.bot, target_id, unban_dm_text)
    except Exception:
        pass

    mention = name_mention_by_id(target_id, removed_name)
    await update.message.reply_text(
        f"✅ <b>PERMANENT BAN REMOVED</b>\n\n"
        f"• <b>User:</b> {mention} (<code>{target_id}</code>)\n"
        f"• <b>Unbanned Across:</b> {unbanned_count}/{len(all_gids)} groups",
        parse_mode=ParseMode.HTML,
    )


async def cmd_pbanlist(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    if not pbanned_users:
        await update.message.reply_text(
            "🚫 <b>PERMANENTLY BANNED USERS</b>\n\n<i>No users are currently permanently banned.</i>",
            parse_mode=ParseMode.HTML,
        )
        return

    lines = ["🚫 <b>PERMANENTLY BANNED USERS</b>\n"]
    for i, (uid, info) in enumerate(pbanned_users.items(), start=1):
        if isinstance(info, dict):
            name = info.get("name", "User")
            reason = info.get("reason", "")
        else:
            name = str(info)
            reason = ""
        mention = name_mention_by_id(uid, name)
        r_str = f" — <i>{html.escape(reason)}</i>" if reason else ""
        lines.append(f"{i}. {mention} (<code>{uid}</code>){r_str}")

    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)


# ==========================================
# 2. START, ANTI-SPAM CHAT COUNTING, RANK & MYTOP
# ==========================================
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u:
        return
    register_started_user(u.id)

    mention = name_mention_by_id(u.id, u.full_name)
    text = (
        f"👋 <b>Welcome, {mention}!</b>\n\n"
        f"👑 <b>Privacy Hub Bot</b>\n"
        f"<i>Official community engagement &amp; tournament bot for Privacy Hub.</i>\n\n"
        f"👤 <b>Owner:</b> @rabithakurx"
    )
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "Join Our Group",
            url="https://t.me/+C0Xyii6qOtpjMzA1",
            api_kwargs={"style": "success"},
        )
    ]])
    await update.message.reply_text(text, reply_markup=kb, parse_mode=ParseMode.HTML, disable_web_page_preview=True)

async def handle_all_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    u = update.effective_user
    if not msg or not u:
        return

    if (
        update.effective_chat.type == "private"
        and is_owner(u.id)
        and u.id in awaiting_bc_button
        and msg.text
    ):
        raw = msg.text.strip()
        if "|" not in raw:
            await msg.reply_text(
                "⚠️ Invalid format! Send button name and URL separated by <code>|</code>:\n"
                "<code>Button Name | https://t.me/yourlink</code>",
                parse_mode=ParseMode.HTML,
            )
            return

        parts = raw.split("|", 1)
        btn_label = parts[0].strip()
        btn_url = parts[1].strip()

        if not btn_label or not (btn_url.startswith("http://") or btn_url.startswith("https://") or btn_url.startswith("tg://")):
            await msg.reply_text(
                "⚠️ Please provide a valid button label and URL starting with <code>https://</code> or <code>http://</code>.",
                parse_mode=ParseMode.HTML,
            )
            return

        draft = pending_broadcasts.get(u.id)
        if not draft:
            awaiting_bc_button.discard(u.id)
            await msg.reply_text("⚠️ No active broadcast draft found. Run /broadcast again.")
            return

        draft["btn_text"] = btn_label
        draft["btn_url"] = btn_url
        awaiting_bc_button.discard(u.id)
        await send_broadcast_preview(update, context, draft)
        return

    if update.effective_chat.type not in ["group", "supergroup"]:
        return

    update_group_meta(update.effective_chat)
    chat_id = update.effective_chat.id

    if msg.new_chat_members:
        for member in msg.new_chat_members:
            if str(member.id) in pbanned_users:
                try:
                    await context.bot.ban_chat_member(chat_id=chat_id, user_id=member.id, revoke_messages=True)
                except Exception:
                    pass
        return

    if str(u.id) in pbanned_users:
        try:
            await context.bot.ban_chat_member(chat_id=chat_id, user_id=u.id, revoke_messages=True)
        except Exception:
            pass
        return

    if u.is_bot:
        return

    if (
        msg.left_chat_member
        or msg.new_chat_title
        or msg.new_chat_photo
        or msg.delete_chat_photo
        or msg.pinned_message
    ):
        return

    gid = str(chat_id)
    uid = str(u.id)

    now = time.monotonic()
    key = (gid, uid)
    dq = user_msg_times.get(key)
    if dq is None:
        dq = deque()
        user_msg_times[key] = dq

    while dq and (now - dq[0]) > 0.5:
        dq.popleft()

    if len(dq) >= 2:
        return

    dq.append(now)

    raw_name = u.first_name or "User"
    rec = ensure_user_record(gid, uid, raw_name)
    rec["name"] = raw_name
    rec["daily"] += 1
    rec["weekly"] += 1
    rec["monthly"] += 1
    rec["count"] += 1
    save_json(DATA_FILE, chat_db)


def get_next_period(current: str) -> str:
    cycle = {"daily": "weekly", "weekly": "monthly", "monthly": "daily"}
    return cycle.get(current, "daily")


def build_cycle_button(prefix: str, active_period: str):
    next_p = get_next_period(active_period)
    cb_data = f"{prefix}_{next_p}"

    if active_period == "daily":
        return InlineKeyboardMarkup([[
            InlineKeyboardButton(text="📅 Daily ➔", callback_data=cb_data)
        ]])
    elif active_period == "weekly":
        return InlineKeyboardMarkup([[
            InlineKeyboardButton(
                text="📆 Weekly ➔",
                callback_data=cb_data,
                api_kwargs={"style": "success"},
            )
        ]])
    else:
        return InlineKeyboardMarkup([[
            InlineKeyboardButton(
                text="🗓 Monthly ➔",
                callback_data=cb_data,
                api_kwargs={"style": "primary"},
            )
        ]])


def build_rankme_text(gid: str, uid: str, raw_name: str, period: str) -> str:
    rec = ensure_user_record(gid, uid, raw_name)
    mention = name_mention_by_id(uid, rec["name"])

    if period == "daily":
        p_title = "📅 Daily Chats"
        val = rec.get("daily", 0)
    elif period == "weekly":
        p_title = "📆 Weekly Chats"
        val = rec.get("weekly", 0)
    else:
        p_title = "🗓 Monthly Chats"
        val = rec.get("monthly", 0)

    return (
        f"👤 {mention}\n"
        f"{p_title}: <b>{val}</b>\n"
        f"💬 All-Time Chats: <b>{rec.get('count', 0)}</b>"
    )


async def send_personal_stats(update: Update):
    update_group_meta(update.effective_chat)
    gid = str(update.effective_chat.id)
    u = update.effective_user
    uid = str(u.id)
    raw_name = u.first_name or "User"

    text = build_rankme_text(gid, uid, raw_name, "daily")
    kb = build_cycle_button(f"rm_{u.id}", "daily")
    await update.message.reply_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


async def cmd_me(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type not in ["group", "supergroup"]:
        return
    await send_personal_stats(update)


async def cmd_rank(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type not in ["group", "supergroup"]:
        return
    if not context.args or context.args[0].lower() != "me":
        return
    await send_personal_stats(update)


async def cmd_rankme_alias(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type not in ["group", "supergroup"]:
        return
    await send_personal_stats(update)


async def cb_rankme_switch(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    parts = query.data.split("_")
    if len(parts) < 3:
        return
    target_uid = parts[1]
    period = parts[2]
    if period not in ["daily", "weekly", "monthly"]:
        period = "daily"
    gid = str(query.message.chat.id)
    raw_name = chat_db.get(gid, {}).get(target_uid, {}).get("name", "User")
    text = build_rankme_text(gid, target_uid, raw_name, period)
    kb = build_cycle_button(f"rm_{target_uid}", period)
    await query.edit_message_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


def build_mytop_text(uid: str, raw_name: str, period: str) -> str:
    mention = name_mention_by_id(uid, raw_name)

    all_gids = set(group_names.keys()) | set(chat_db.keys())
    group_rows = []
    all_time_total = 0

    for gid in all_gids:
        if gid not in group_names:
            continue
        g_title = group_names[gid]
        users_in_gc = chat_db.get(gid, {})
        if uid in users_in_gc:
            rec = ensure_user_record(gid, uid, raw_name)
            val = rec.get("count", 0) if period == "alltime" else rec.get("count", 0) if period == "alltime" else rec.get("count", 0) if period == "alltime" else rec.get(period, 0)
            all_time_total += rec.get("count", 0)
        else:
            val = 0
        group_rows.append((g_title, val))

    group_rows.sort(key=lambda x: x[1], reverse=True)

    lines = [f"👤 {mention}\n"]

    if not group_rows:
        lines.append("<i>No groups recorded yet.</i>")
    else:
        for idx, (g_title, val) in enumerate(group_rows, start=1):
            lines.append(f"{idx}. <b>{html.escape(g_title)}</b> — <b>{val}</b>")

    lines.append(f"\n💬 All-Time Chats: <b>{all_time_total}</b>")
    return "\n".join(lines)


async def cmd_mytop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type in ["group", "supergroup"]:
        update_group_meta(update.effective_chat)

    u = update.effective_user
    uid = str(u.id)
    raw_name = u.first_name or "User"

    text = build_mytop_text(uid, raw_name, "daily")
    kb = build_cycle_button(f"mt_{u.id}", "daily")
    await update.message.reply_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


async def cb_mytop_switch(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    parts = query.data.split("_")
    target_uid = parts[1]
    period = parts[2]

    if str(query.from_user.id) != target_uid:
        await query.answer("⚠️ Use /mytop to check your own cross-group stats!", show_alert=True)
        return

    raw_name = query.from_user.first_name or "User"
    text = build_mytop_text(target_uid, raw_name, period)
    kb = build_cycle_button(f"mt_{target_uid}", period)

    await query.answer()
    try:
        await query.edit_message_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        pass


def build_chatrank_text(gid: str, period: str) -> str:
    users = chat_db.get(gid, {})
    if period == "daily":
        header = "📅 <b>DAILY TOP CHATTERS</b>"
        total_label = "📅 Daily Total Chats"
    elif period == "weekly":
        header = "📆 <b>WEEKLY TOP CHATTERS</b>"
        total_label = "📆 Weekly Total Chats"
    else:
        header = "🗓 <b>MONTHLY TOP CHATTERS</b>"
        total_label = "🗓 Monthly Total Chats"

    synced_list = []
    total_chats = 0
    for uid, info in list(users.items()):
        rec = ensure_user_record(gid, uid, info.get("name", "User"))
        val = rec.get(period, 0)
        if val > 0:
            synced_list.append((uid, rec["name"], val))
            total_chats += val

    if not synced_list:
        return f"{header}\n\n<i>No chats recorded for this period yet.</i>\n\n{total_label}: <b>0</b>"

    top = sorted(synced_list, key=lambda x: x[2], reverse=True)[:10]
    lines = [f"{header}\n"]
    for i, (uid, nm, val) in enumerate(top, 1):
        mention_name = name_mention_by_id(uid, nm)
        lines.append(f"{i}. {mention_name} — <b>{val}</b>")

    lines.append(f"\n{total_label}: <b>{total_chats}</b>")
    return "\n".join(lines)


async def cmd_owner_allchat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg_obj = update.effective_message
    u = update.effective_user
    if not msg_obj or not u or not is_owner(u.id):
        return
    if update.effective_chat.type not in ["group", "supergroup"]:
        return
    gid = str(update.effective_chat.id)
    users = chat_db.get(gid, {})
    header = "🗓 <b>ALL-TIME CHAT LIST</b>"
    if not users:
        await msg_obj.reply_text(f"{header}\n\n<i>No chats recorded yet.</i>", parse_mode=ParseMode.HTML)
        return
    all_list = []
    grand_total = 0
    for uid, info in list(users.items()):
        rec = ensure_user_record(gid, uid, info.get("name", "User"))
        val = rec.get("count", 0)
        if val > 0:
            all_list.append((uid, rec["name"], val))
            grand_total += val
    if not all_list:
        await msg_obj.reply_text(f"{header}\n\n<i>No chats recorded yet.</i>", parse_mode=ParseMode.HTML)
        return
    all_list.sort(key=lambda x: x[2], reverse=True)
    lines = [f"{header}\n"]
    for i, (uid, nm, val) in enumerate(all_list, 1):
        mention_name = name_mention_by_id(uid, nm)
        lines.append(f"{i}. {mention_name} — <b>{val}</b>")
    lines.append(f"\n🗓 Total Chats: <b>{grand_total}</b>")
    out = "\n".join(lines)
    if len(out) > 4000:
        out = out[:3950] + "\n<i>...list truncated</i>"
    await msg_obj.reply_text(out, parse_mode=ParseMode.HTML)


import json as _json, os as _os
BOT_MSGS_FILE = "bot_msgs.json"
def _load_bot_msgs():
    if _os.path.exists(BOT_MSGS_FILE):
        try:
            with open(BOT_MSGS_FILE, "r", encoding="utf-8") as f:
                return _json.load(f)
        except Exception:
            return {}
    return {}

def _save_bot_msgs(data):
    try:
        with open(BOT_MSGS_FILE, "w", encoding="utf-8") as f:
            _json.dump(data, f)
    except Exception:
        pass

BOT_SENT_MSGS = _load_bot_msgs()

def _track_bot_msg(chat_id, msg_id):
    gid = str(chat_id)
    lst = BOT_SENT_MSGS.setdefault(gid, [])
    if msg_id not in lst:
        lst.append(msg_id)
        if len(lst) > 1000:
            del lst[:-1000]
        _save_bot_msgs(BOT_SENT_MSGS)

def _install_bot_msg_tracker(bot_obj):
    if getattr(bot_obj, "_dltbot_hooked", False):
        return
    orig_do_post = bot_obj.do_api_request
    async def wrapped_do_post(endpoint, *args, **kwargs):
        res = await orig_do_post(endpoint, *args, **kwargs)
        try:
            if isinstance(res, dict) and "message_id" in res and "chat" in res:
                c_type = res["chat"].get("type", "")
                if c_type in ("group", "supergroup"):
                    _track_bot_msg(res["chat"]["id"], res["message_id"])
        except Exception:
            pass
        return res
    bot_obj.do_api_request = wrapped_do_post
    bot_obj._dltbot_hooked = True

async def cmd_dltbot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    import asyncio
    msg = update.effective_message
    u = update.effective_user
    chat = update.effective_chat
    if not msg or not u or not chat or chat.type not in ["group", "supergroup"]:
        return
    if not is_strict_owner(u.id):
        return
    gid = str(chat.id)
    # 1. Delete the user command (/d bot, /dbot, /bot c) immediately
    try:
        await context.bot.delete_message(chat_id=chat.id, message_id=msg.message_id)
    except Exception:
        pass
    # 2. Send status with NO name/tag: Processing -> Clearing -> Done -> Auto-delete
    status_msg = await context.bot.send_message(
        chat_id=chat.id,
        text="⏳ <b>Processing...</b>",
        parse_mode=ParseMode.HTML,
    )
    await asyncio.sleep(0.5)
    try:
        await status_msg.edit_text("🧹 <b>Clearing...</b>", parse_mode=ParseMode.HTML)
    except Exception:
        pass
    candidate_ids = set(BOT_SENT_MSGS.get(gid, []))
    if msg.reply_to_message:
        candidate_ids.add(msg.reply_to_message.message_id)
    for back_id in range(max(1, msg.message_id - 250), msg.message_id):
        candidate_ids.add(back_id)
    candidate_ids.discard(status_msg.message_id)
    candidate_ids.discard(msg.message_id)
    BOT_SENT_MSGS[gid] = []
    _save_bot_msgs(BOT_SENT_MSGS)
    sorted_ids = sorted(candidate_ids, reverse=True)
    for idx in range(0, len(sorted_ids), 25):
        batch = sorted_ids[idx:idx + 25]
        await asyncio.gather(*[
            context.bot.delete_message(chat_id=chat.id, message_id=mid)
            for mid in batch
        ], return_exceptions=True)
        await asyncio.sleep(0.15)
    try:
        await status_msg.edit_text("✅ <b>Done!</b>", parse_mode=ParseMode.HTML)
        await asyncio.sleep(0.8)
    except Exception:
        pass
    try:
        await context.bot.delete_message(chat_id=chat.id, message_id=status_msg.message_id)
    except Exception:
        pass
    BOT_SENT_MSGS[gid] = []
    _save_bot_msgs(BOT_SENT_MSGS)


async def cmd_chatrank(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type not in ["group", "supergroup"]:
        return
    update_group_meta(update.effective_chat)
    gid = str(update.effective_chat.id)
    text = build_chatrank_text(gid, "daily")
    kb = build_cycle_button("cr", "daily")
    await update.message.reply_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)



async def cb_chatrank_switch(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    period = query.data.replace("cr_", "")
    gid = str(query.message.chat.id)

    text = build_chatrank_text(gid, period)
    kb = build_cycle_button("cr", period)

    await query.answer()
    try:
        await query.edit_message_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        pass


# ==========================================
# 3. OWNER BROADCAST SYSTEM (/broadcast & /delbroadcast)
# ==========================================
async def send_broadcast_preview(update: Update, context: ContextTypes.DEFAULT_TYPE, draft: dict):
    target_count = len([uid for uid in started_users if not is_owner(uid)])
    btn_label = draft["btn_text"]
    btn_url = draft["btn_url"]

    preview_info = (
        "📢 <b>BROADCAST PREVIEW</b>\n\n"
        f"👥 Recipients (Users): <b>{target_count}</b>\n"
        f"🟢 Green Button Label: <b>{html.escape(btn_label)}</b>\n"
        f"🔗 Button URL: <code>{html.escape(btn_url)}</code>\n\n"
        "<i>Choose an option below:</i>"
    )

    kb = [
        [
            InlineKeyboardButton(
                text=btn_label,
                url=btn_url,
                api_kwargs={"style": "success"},
            )
        ],
        [
            InlineKeyboardButton("✏️ Set Custom Button", callback_data="bc_custom_btn"),
            InlineKeyboardButton("🔄 Default Button", callback_data="bc_default_btn"),
        ],
        [
            InlineKeyboardButton(
                text="🚀 Send Broadcast",
                callback_data="bc_send_now",
                api_kwargs={"style": "success"},
            ),
            InlineKeyboardButton(
                text="❌ Cancel",
                callback_data="bc_cancel",
                api_kwargs={"style": "danger"},
            ),
        ],
    ]

    msg_obj = update.message or (update.callback_query.message if update.callback_query else None)
    if update.callback_query:
        await update.callback_query.edit_message_text(
            preview_info,
            reply_markup=InlineKeyboardMarkup(kb),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
    elif msg_obj:
        await msg_obj.reply_text(
            preview_info,
            reply_markup=InlineKeyboardMarkup(kb),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )


async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    if update.effective_chat.type != "private":
        await update.message.reply_text("⚠️ Use /broadcast in private DM with the bot.")
        return

    awaiting_bc_button.discard(u.id)

    reply = update.message.reply_to_message
    inline_text = " ".join(context.args).strip()

    if reply:
        draft = {
            "type": "copy",
            "from_chat_id": reply.chat_id,
            "message_id": reply.message_id,
            "text": None,
            "btn_text": DEFAULT_BC_BTN_TEXT,
            "btn_url": GROUP_LINK,
        }
    elif inline_text:
        draft = {
            "type": "text",
            "from_chat_id": None,
            "message_id": None,
            "text": inline_text,
            "btn_text": DEFAULT_BC_BTN_TEXT,
            "btn_url": GROUP_LINK,
        }
    else:
        await update.message.reply_text(
            "📢 <b>How to Broadcast:</b>\n\n"
            "• Type <code>/broadcast Your message here</code>\n"
            "• Or reply to any message (photo/video/text) with <code>/broadcast</code>\n\n"
            "<i>Default green button is <b>Join Our Group</b>, and you can customize the button text &amp; link before sending.</i>",
            parse_mode=ParseMode.HTML,
        )
        return

    pending_broadcasts[u.id] = draft
    await send_broadcast_preview(update, context, draft)


async def cb_broadcast_actions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    u = query.from_user
    if not u or not is_owner(u.id):
        await query.answer()
        return

    action = query.data
    draft = pending_broadcasts.get(u.id)

    if action == "bc_cancel":
        pending_broadcasts.pop(u.id, None)
        awaiting_bc_button.discard(u.id)
        await query.answer("Broadcast cancelled.")
        await query.edit_message_text("❌ Broadcast cancelled.")
        return

    if not draft:
        await query.answer("Broadcast draft expired. Run /broadcast again.", show_alert=True)
        return

    if action == "bc_custom_btn":
        awaiting_bc_button.add(u.id)
        await query.answer()
        await query.edit_message_text(
            "✏️ <b>Send Custom Button Name &amp; Link:</b>\n\n"
            "Format: <code>Button Name | https://t.me/yourlink</code>\n"
            "Example: <code>Join Backup Group | https://t.me/+AbCdEfGhIj</code>",
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    if action == "bc_default_btn":
        awaiting_bc_button.discard(u.id)
        draft["btn_text"] = DEFAULT_BC_BTN_TEXT
        draft["btn_url"] = GROUP_LINK
        await query.answer("Reset to default Join Our Group button!")
        await send_broadcast_preview(update, context, draft)
        return

    if action == "bc_send_now":
        pending_broadcasts.pop(u.id, None)
        awaiting_bc_button.discard(u.id)
        await query.answer("Starting broadcast...")

        recipients = [uid for uid in started_users if not is_owner(uid)]
        if not recipients:
            await query.edit_message_text("⚠️ No users have started the bot in DM yet.")
            return

        await query.edit_message_text(
            f"⏳ <b>Broadcasting to {len(recipients)} users...</b>",
            parse_mode=ParseMode.HTML,
        )

        btn_markup = InlineKeyboardMarkup([[
            InlineKeyboardButton(
                text=draft["btn_text"],
                url=draft["btn_url"],
                api_kwargs={"style": "success"},
            )
        ]])

        sent_records = []
        success_count = 0
        failed_count = 0

        for uid in recipients:
            try:
                if draft["type"] == "copy":
                    copied = await context.bot.copy_message(
                        chat_id=uid,
                        from_chat_id=draft["from_chat_id"],
                        message_id=draft["message_id"],
                        reply_markup=btn_markup,
                    )
                    sent_records.append([uid, copied.message_id])
                else:
                    sent_msg = await context.bot.send_message(
                        chat_id=uid,
                        text=html.escape(draft["text"]),
                        reply_markup=btn_markup,
                        parse_mode=ParseMode.HTML,
                        disable_web_page_preview=True,
                    )
                    sent_records.append([uid, sent_msg.message_id])
                success_count += 1
                await asyncio.sleep(0.05)
            except Exception:
                failed_count += 1

        if sent_records:
            now_str = datetime.now(IST).strftime("%d-%m-%Y %I:%M %p")
            broadcast_history.append({
                "date": now_str,
                "btn_text": draft["btn_text"],
                "sent": sent_records,
            })
            save_json(BROADCAST_LOG_FILE, broadcast_history)

        await query.edit_message_text(
            f"✅ <b>BROADCAST COMPLETED!</b>\n\n"
            f"📨 Delivered: <b>{success_count}</b>\n"
            f"⚠️ Failed / Blocked: <b>{failed_count}</b>\n\n"
            f"<i>Use <code>/delbroadcast</code> if you want to delete this broadcast from all DMs.</i>",
            parse_mode=ParseMode.HTML,
        )


async def cmd_delbroadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    if not broadcast_history:
        await update.message.reply_text("⚠️ No sent broadcasts found to delete.")
        return

    last_bc = broadcast_history.pop()
    save_json(BROADCAST_LOG_FILE, broadcast_history)

    sent_list = last_bc.get("sent", [])
    status_msg = await update.message.reply_text(
        f"🗑 Deleting last broadcast ({last_bc.get('date', '')}) from <b>{len(sent_list)}</b> DMs...",
        parse_mode=ParseMode.HTML,
    )

    deleted_count = 0
    for uid, mid in sent_list:
        try:
            await context.bot.delete_message(chat_id=uid, message_id=mid)
            deleted_count += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass

    await status_msg.edit_text(
        f"✅ Deleted last broadcast from <b>{deleted_count}/{len(sent_list)}</b> DMs.",
        parse_mode=ParseMode.HTML,
    )


# ==========================================
# 4. OWNER & AUTH CONTROLS + SEPARATE STATS + GW PDF PROOF
# ==========================================
async def cmd_helpme(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_royal_authorized(u.id):
        return

    if is_owner(u.id):
        text = (
            "👑 <b>OWNER COMMANDS LIST</b>\n\n"
            "🎮 <b>Tournament Controls:</b>\n"
            "• <code>/royal &lt;chats&gt; &lt;players&gt; &lt;prize&gt; &lt;winners&gt; &lt;Title&gt;</code> — Standard tournament\n"
            "• <code>/gwroyal &lt;chats&gt; &lt;players&gt; &lt;prize&gt; &lt;winners&gt; &lt;Title&gt;</code> — Giveaway tournament (Winner DM + PDF Proof)\n"
            "• <code>/cancelroyal</code> — Cancel active tournament\n"
            "• <code>/closeroyal</code> | <code>/openroyal</code> — Lock/Unlock Royal commands\n\n"
            "🏆 <b>Normal Royal Stats:</b>\n"
            "• <code>/statsroyal</code> — View Normal Royal winning records\n"
            "• <code>/delstats [number]</code> — Delete a Normal Royal record\n"
            "• <code>/resetstats</code> — Reset all Normal Royal records\n\n"
            "🎁 <b>Giveaway Royal Stats &amp; PDF Proof:</b>\n"
            "• <code>/gwstats</code> — View Giveaway Royal winning records\n"
            "• <code>/delgwstats [number]</code> — Delete a Giveaway Royal record\n"
            "• <code>/resetgwstats</code> — Reset all Giveaway Royal records\n"
            "• <code>/proofroyal</code> | <code>/proofroyal &lt;number&gt;</code> — Download PDF Proof (Giveaway Royal only)\n"
            "• <code>/delproof [number]</code> — Delete a Giveaway proof log\n\n"
            "🚫 <b>Global Permanent Ban:</b>\n"
            "• <code>/pban [reason]</code> | <code>/unpban</code> | <code>/pbanlist</code>\n\n"
            "📢 <b>Broadcast (DM Only):</b>\n"
            "• <code>/broadcast &lt;text&gt;</code> | <code>/delbroadcast</code>\n\n"
            "🛡 <b>Host Authorization:</b>\n"
            "• <code>/authroyal</code> | <code>/unauthroyal</code> | <code>/authlist</code>"
        )
        kb = None
    else:
        text = (
            "🛡 <b>AUTHORIZED ROYAL HOST COMMANDS</b>\n\n"
            "• <code>/royal &lt;chats&gt; &lt;players&gt; &lt;prize&gt; &lt;winners&gt; &lt;Title&gt;</code>\n"
            "• <code>/gwroyal &lt;chats&gt; &lt;players&gt; &lt;prize&gt; &lt;winners&gt; &lt;Title&gt;</code>\n"
            "• <code>/cancelroyal</code>\n"
            "• <code>/me</code> | <code>/rank me</code> | <code>/mytop</code> | <code>/chatrank</code>"
        )
        kb = get_default_group_markup() if update.effective_chat.type == "private" else None
    await update.message.reply_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


def get_combined_proofs() -> list:
    combined = []
    for idx, entry in enumerate(royal_proofs):
        combined.append(("normal", idx, entry))
    for idx, entry in enumerate(gw_royal_proofs):
        combined.append(("gw", idx, entry))
    return combined


async def cmd_proofroyal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    combined = get_combined_proofs()
    if not combined:
        await update.message.reply_text(
            "<b>[ Rᴏʏᴀʟ Pʀᴏᴏғ Lᴏɢs ]</b>\n\n<i>No tournament proofs recorded yet.</i>",
            parse_mode=ParseMode.HTML,
        )
        return

    if not context.args or not context.args[0].isdigit():
        lines = [
            "<b>[ Rᴏʏᴀʟ Pʀᴏᴏғ Lᴏɢs ]</b>\n",
            "<i>Use <code>/proofroyal &lt;number&gt;</code> to download the official PDF proof:</i>\n",
        ]
        for idx, (kind, _, p) in enumerate(combined, start=1):
            tag_label = " <b>[GW]</b>" if kind == "gw" else ""
            w_names = ", ".join(f"{w['rank']}: {html.escape(w['name'])}" for w in p.get("winners", []))
            lines.append(
                f"<b>{idx}.</b> 📅 <code>{html.escape(p['date'])}</code> — <b>{html.escape(p['title'])}</b>{tag_label}\n"
                f"   📍 {html.escape(p.get('group', 'Group'))} | 🕹 {html.escape(p['game'])} ({html.escape(p['mode'])})\n"
                f"   🏆 {w_names}"
            )
        msg_text = "\n\n".join(lines)
        for i in range(0, len(msg_text), 3800):
            await update.message.reply_text(msg_text[i:i + 3800], parse_mode=ParseMode.HTML)
        return

    num = int(context.args[0])
    if num < 1 or num > len(combined):
        await update.message.reply_text(f"❌ Invalid number! Available proofs: 1 to {len(combined)}.")
        return

    _, _, entry = combined[num - 1]
    wait_msg = await update.message.reply_text("⏳ Generating Tournament Proof PDF...")

    try:
        pdf_path = build_proof_pdf(entry, num)
        caption_txt = (
            f"📄 <b>Tournament Proof #{num}</b>\n"
            f"🏆 <b>{html.escape(entry['title'])}</b>\n"
            f"📍 {html.escape(entry.get('group', 'Privacy Hub'))}\n"
            f"📅 {html.escape(entry['date'])}"
        )
        safe_fn = re.sub(r"[^A-Za-z0-9_-]", "", normalize_fancy_text(entry["title"])) or "Royal"
        with open(pdf_path, "rb") as doc_file:
            await update.message.reply_document(
                document=doc_file,
                filename=f"Royal_Proof_{num}_{safe_fn}.pdf",
                caption=caption_txt,
                parse_mode=ParseMode.HTML,
            )
        await wait_msg.delete()
    except Exception as e:
        await wait_msg.edit_text(f"❌ Failed to generate PDF: {html.escape(str(e))}", parse_mode=ParseMode.HTML)


async def cmd_delproof(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    combined = get_combined_proofs()
    if not combined:
        sent = await update.message.reply_text("⚠️ No proofs found to delete.")
        asyncio.create_task(delete_messages_later(context.bot, update.effective_chat.id, [update.message.message_id, sent.message_id], 5))
        return

    num = int(context.args[0]) if (context.args and context.args[0].isdigit()) else len(combined)
    if num < 1 or num > len(combined):
        await update.message.reply_text(f"❌ Invalid number! Available proofs: 1 to {len(combined)}.")
        return

    kind, orig_idx, removed = combined[num - 1]
    if kind == "gw":
        gw_royal_proofs.pop(orig_idx)
        save_json(GW_PROOFS_FILE, gw_royal_proofs)
    else:
        royal_proofs.pop(orig_idx)
        save_json(PROOFS_FILE, royal_proofs)

    remaining = len(royal_proofs) + len(gw_royal_proofs)
    sent = await update.message.reply_text(
        f"🗑 Deleted Proof <b>#{num}</b> (<b>{html.escape(removed['title'])}</b>). Remaining: <b>{remaining}</b>",
        parse_mode=ParseMode.HTML,
    )
    asyncio.create_task(delete_messages_later(context.bot, update.effective_chat.id, [update.message.message_id, sent.message_id], 5))


async def cmd_gwproof(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    if not gw_royal_proofs:
        await update.message.reply_text(
            "<b>[ Gᴡ Rᴏʏᴀʟ Pʀᴏᴏғ Lᴏɢs ]</b>\n\n<i>No GW Royal proofs recorded yet.</i>",
            parse_mode=ParseMode.HTML,
        )
        return

    if not context.args or not context.args[0].isdigit():
        lines = [
            "<b>[ Gᴡ Rᴏʏᴀʟ Pʀᴏᴏғ Lᴏɢs ]</b>\n",
            "<i>Use <code>/gwproof &lt;number&gt;</code> to download the official GW PDF proof:</i>\n",
        ]
        for idx, p in enumerate(gw_royal_proofs, start=1):
            w_names = ", ".join(f"{w['rank']}: {html.escape(w['name'])}" for w in p.get("winners", []))
            lines.append(
                f"<b>{idx}.</b> 📅 <code>{html.escape(p['date'])}</code> — <b>{html.escape(p['title'])}</b>\n"
                f"   📍 {html.escape(p.get('group', 'Group'))} | 🕹 {html.escape(p['game'])} ({html.escape(p['mode'])})\n"
                f"   🏆 {w_names}"
            )
        msg_text = "\n\n".join(lines)
        for i in range(0, len(msg_text), 3800):
            await update.message.reply_text(msg_text[i:i + 3800], parse_mode=ParseMode.HTML)
        return

    num = int(context.args[0])
    if num < 1 or num > len(gw_royal_proofs):
        await update.message.reply_text(f"❌ Invalid number! Available GW proofs: 1 to {len(gw_royal_proofs)}.")
        return

    entry = gw_royal_proofs[num - 1]
    wait_msg = await update.message.reply_text("⏳ Generating GW Royal Proof PDF...")

    try:
        pdf_path = build_proof_pdf(entry, num)
        caption_txt = (
            f"📄 <b>GW Royal Proof #{num}</b>\n"
            f"🏆 <b>{html.escape(entry['title'])}</b>\n"
            f"📍 {html.escape(entry.get('group', 'Privacy Hub'))}\n"
            f"📅 {html.escape(entry['date'])}"
        )
        safe_fn = re.sub(r"[^A-Za-z0-9_-]", "", normalize_fancy_text(entry["title"])) or "GWRoyal"
        with open(pdf_path, "rb") as doc_file:
            await update.message.reply_document(
                document=doc_file,
                filename=f"GW_Proof_{num}_{safe_fn}.pdf",
                caption=caption_txt,
                parse_mode=ParseMode.HTML,
            )
        await wait_msg.delete()
    except Exception as e:
        await wait_msg.edit_text(f"❌ Failed to generate PDF: {html.escape(str(e))}", parse_mode=ParseMode.HTML)


async def cmd_delgwproof(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    if not gw_royal_proofs:
        sent = await update.message.reply_text("⚠️ No GW proofs found to delete.")
        asyncio.create_task(delete_messages_later(context.bot, update.effective_chat.id, [update.message.message_id, sent.message_id], 5))
        return

    num = int(context.args[0]) if (context.args and context.args[0].isdigit()) else len(gw_royal_proofs)
    if num < 1 or num > len(gw_royal_proofs):
        await update.message.reply_text(f"❌ Invalid number! Available GW proofs: 1 to {len(gw_royal_proofs)}.")
        return

    removed = gw_royal_proofs.pop(num - 1)
    save_json(GW_PROOFS_FILE, gw_royal_proofs)
    sent = await update.message.reply_text(
        f"🗑 Deleted GW Proof <b>#{num}</b> (<b>{html.escape(removed['title'])}</b>). Remaining: <b>{len(gw_royal_proofs)}</b>",
        parse_mode=ParseMode.HTML,
    )
    asyncio.create_task(delete_messages_later(context.bot, update.effective_chat.id, [update.message.message_id, sent.message_id], 5))


async def cmd_authroyal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    target_id = None
    target_name = None

    if update.message.reply_to_message and update.message.reply_to_message.from_user:
        t_user = update.message.reply_to_message.from_user
        if t_user.is_bot:
            await update.message.reply_text("❌ Bots cannot be authorized.")
            return
        target_id = t_user.id
        target_name = t_user.first_name or "User"
    elif context.args and context.args[0].isdigit():
        target_id = int(context.args[0])
        target_name = "User"
    else:
        await update.message.reply_text(
            "⚠️ Reply to a user's message with <code>/authroyal</code> or provide their user ID: <code>/authroyal &lt;user_id&gt;</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    if target_id == OWNER_ID:
        await update.message.reply_text("👑 You are already the Owner.")
        return

    bot_cfg["auth_users"][str(target_id)] = target_name
    save_json(CONFIG_FILE, bot_cfg)

    mention = name_mention_by_id(target_id, target_name)
    await update.message.reply_text(
        f"✅ {mention} (<code>{target_id}</code>) has been authorized to <b>start</b> and <b>cancel</b> Royal tournaments.",
        parse_mode=ParseMode.HTML,
    )


async def cmd_unauthroyal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    target_id = None
    if update.message.reply_to_message and update.message.reply_to_message.from_user:
        target_id = update.message.reply_to_message.from_user.id
    elif context.args and context.args[0].isdigit():
        target_id = int(context.args[0])
    else:
        await update.message.reply_text(
            "⚠️ Reply to a user's message with <code>/unauthroyal</code> or provide their user ID: <code>/unauthroyal &lt;user_id&gt;</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    removed_name = bot_cfg["auth_users"].pop(str(target_id), None)
    if removed_name is not None:
        save_json(CONFIG_FILE, bot_cfg)
        mention = name_mention_by_id(target_id, removed_name)
        await update.message.reply_text(
            f"🗑 Removed Royal authorization from {mention} (<code>{target_id}</code>).",
            parse_mode=ParseMode.HTML,
        )
    else:
        await update.message.reply_text("⚠️ This user is not in the authorized Royal list.")


async def cmd_authlist(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    auth_map = bot_cfg.get("auth_users", {})
    if not auth_map:
        await update.message.reply_text(
            "🛡 <b>AUTHORIZED ROYAL USERS</b>\n\n<i>No authorized users added yet.</i>",
            parse_mode=ParseMode.HTML,
        )
        return

    lines = ["🛡 <b>AUTHORIZED ROYAL USERS</b>\n"]
    for i, (uid, name) in enumerate(auth_map.items(), start=1):
        mention = name_mention_by_id(uid, name)
        lines.append(f"{i}. {mention} — <code>{uid}</code>")

    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)


def format_stats_list(header_title: str, stats_list: list) -> str:
    if not stats_list:
        return f"🏆 <b>{header_title}</b>\n\n<i>No tournament records found yet.</i>"

    lines = [f"🏆 <b>{header_title}</b>\n"]
    for idx, entry in enumerate(stats_list, start=1):
        w_parts = []
        for w in entry.get("winners", []):
            mention = name_mention_by_id(w["id"], w["name"])
            w_parts.append(f"{w['rank']}: {mention} ({html.escape(w['prize'])})")
        winners_str = " | ".join(w_parts)

        lines.append(
            f"<b>{idx}.</b> 📅 <code>{html.escape(entry['date'])}</code> — <b>{html.escape(entry['title'])}</b>\n"
            f"   🕹 {html.escape(entry['game'])} ({html.escape(entry['mode'])}) | 💰 Prize: <b>{html.escape(entry['total_prize'])}</b>\n"
            f"   🏅 {winners_str}"
        )
    return "\n\n".join(lines)


# --- COMBINED ROYAL STATS (/statsroyal with 10-per-page pagination & safe reset) ---
ITEMS_PER_PAGE = 10


def get_combined_royal_stats() -> list:
    combined = []
    for idx, entry in enumerate(royal_stats):
        combined.append(("normal", idx, entry))
    for idx, entry in enumerate(gw_royal_stats):
        combined.append(("gw", idx, entry))
    return combined


def build_combined_stats_page(page: int):
    combined = get_combined_royal_stats()
    total_items = len(combined)
    if total_items == 0:
        return "<b>[ Rᴏʏᴀʟs Sᴛᴀᴛᴇᴍᴇɴᴛs ]</b>\n\n<i>No tournament records found yet.</i>", None

    total_pages = max(1, (total_items + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
    page = max(1, min(page, total_pages))

    start_i = (page - 1) * ITEMS_PER_PAGE
    end_i = min(start_i + ITEMS_PER_PAGE, total_items)

    lines = [f"<b>[ Rᴏʏᴀʟs Sᴛᴀᴛᴇᴍᴇɴᴛs ]</b> (Page {page}/{total_pages})\n"]
    for disp_num in range(start_i + 1, end_i + 1):
        kind, orig_idx, entry = combined[disp_num - 1]
        tag_label = " <b>[GW]</b>" if kind == "gw" else ""
        w_parts = []
        for w in entry.get("winners", []):
            mention = name_mention_by_id(w["id"], w["name"])
            w_parts.append(f"{w['rank']}: {mention} ({html.escape(w['prize'])})")
        winners_str = " | ".join(w_parts)

        lines.append(
            f"<b>{disp_num}.</b> 📅 <code>{html.escape(entry['date'])}</code> — <b>{html.escape(entry['title'])}</b>{tag_label}\n"
            f"   🕹 {html.escape(entry['game'])} ({html.escape(entry['mode'])}) | 💰 Prize: <b>{html.escape(entry['total_prize'])}</b>\n"
            f"   🏅 {winners_str}"
        )

    nav_buttons = []
    if page > 1:
        nav_buttons.append(InlineKeyboardButton("⬅️", callback_data=f"stpage_{page - 1}"))
    if total_pages > 1:
        nav_buttons.append(InlineKeyboardButton(f"{page}/{total_pages}", callback_data="stpage_noop"))
    if page < total_pages:
        nav_buttons.append(InlineKeyboardButton("➡️", callback_data=f"stpage_{page + 1}"))

    kb = InlineKeyboardMarkup([nav_buttons]) if nav_buttons else None
    return "\n\n".join(lines), kb


async def cmd_statsroyal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    text, kb = build_combined_stats_page(1)
    await update.message.reply_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


async def cb_stats_page(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    u = query.from_user
    if not u or not is_owner(u.id):
        await query.answer()
        return

    if query.data == "stpage_noop":
        await query.answer()
        return

    page = int(query.data.split("_")[1])
    text, kb = build_combined_stats_page(page)
    await query.answer()
    try:
        await query.edit_message_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        pass


async def cmd_delstats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    chat_id = update.effective_chat.id
    cmd_mid = update.message.message_id
    combined = get_combined_royal_stats()

    if not combined:
        sent = await update.message.reply_text("⚠️ Royals Statements is already empty.")
        asyncio.create_task(delete_messages_later(context.bot, chat_id, [cmd_mid, sent.message_id], 5))
        return

    num = int(context.args[0]) if (context.args and context.args[0].isdigit()) else len(combined)
    if num < 1 or num > len(combined):
        sent = await update.message.reply_text(f"❌ Invalid number! Available records: 1 to {len(combined)}.")
        asyncio.create_task(delete_messages_later(context.bot, chat_id, [cmd_mid, sent.message_id], 5))
        return

    kind, orig_idx, removed = combined[num - 1]
    if kind == "gw":
        gw_royal_stats.pop(orig_idx)
        save_json(GW_STATS_FILE, gw_royal_stats)
    else:
        royal_stats.pop(orig_idx)
        save_json(STATS_FILE, royal_stats)

    remaining = len(royal_stats) + len(gw_royal_stats)
    sent = await update.message.reply_text(
        f"🗑 <b>Deleting Statement #{num}...</b> ✅\n"
        f"• Removed: <b>{html.escape(removed['title'])}</b> ({html.escape(removed['date'])})\n"
        f"• Remaining Records: <b>{remaining}</b>",
        parse_mode=ParseMode.HTML,
    )
    asyncio.create_task(delete_messages_later(context.bot, chat_id, [cmd_mid, sent.message_id], 5))


async def cmd_resetstats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    chat_id = update.effective_chat.id
    cmd_mid = update.message.message_id

    # Reset ONLY Normal Royal stats; GW Royal stats remain completely untouched
    count_before = len(royal_stats)
    royal_stats.clear()
    save_json(STATS_FILE, royal_stats)

    sent = await update.message.reply_text(
        f"🧹 <b>Resetting Normal Royal stats...</b> ✅\n"
        f"• Cleared <b>{count_before}</b> Royal records (GW Royal stats untouched: <b>{len(gw_royal_stats)}</b>).",
        parse_mode=ParseMode.HTML,
    )
    asyncio.create_task(delete_messages_later(context.bot, chat_id, [cmd_mid, sent.message_id], 5))


# --- GIVEAWAY ROYAL ONLY STATS (/gwstats, /delgwstats, /resetgwstats) ---
def build_gw_stats_page(page: int):
    total_items = len(gw_royal_stats)
    if total_items == 0:
        return "<b>[ Gᴡ Rᴏʏᴀʟ Sᴛᴀᴛᴇᴍᴇɴᴛ ]</b>\n\n<i>No GW Royal records found yet.</i>", None

    total_pages = max(1, (total_items + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
    page = max(1, min(page, total_pages))

    start_i = (page - 1) * ITEMS_PER_PAGE
    end_i = min(start_i + ITEMS_PER_PAGE, total_items)

    lines = [f"<b>[ Gᴡ Rᴏʏᴀʟ Sᴛᴀᴛᴇᴍᴇɴᴛ ]</b> (Page {page}/{total_pages})\n"]
    for disp_num in range(start_i + 1, end_i + 1):
        entry = gw_royal_stats[disp_num - 1]
        w_parts = []
        for w in entry.get("winners", []):
            mention = name_mention_by_id(w["id"], w["name"])
            w_parts.append(f"{w['rank']}: {mention} ({html.escape(w['prize'])})")
        winners_str = " | ".join(w_parts)

        lines.append(
            f"<b>{disp_num}.</b> 📅 <code>{html.escape(entry['date'])}</code> — <b>{html.escape(entry['title'])}</b>\n"
            f"   🕹 {html.escape(entry['game'])} ({html.escape(entry['mode'])}) | 💰 Prize: <b>{html.escape(entry['total_prize'])}</b>\n"
            f"   🏅 {winners_str}"
        )

    nav_buttons = []
    if page > 1:
        nav_buttons.append(InlineKeyboardButton("⬅️", callback_data=f"gwpage_{page - 1}"))
    if total_pages > 1:
        nav_buttons.append(InlineKeyboardButton(f"{page}/{total_pages}", callback_data="gwpage_noop"))
    if page < total_pages:
        nav_buttons.append(InlineKeyboardButton("➡️", callback_data=f"gwpage_{page + 1}"))

    kb = InlineKeyboardMarkup([nav_buttons]) if nav_buttons else None
    return "\n\n".join(lines), kb


async def cmd_gwstats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    text, kb = build_gw_stats_page(1)
    await update.message.reply_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)


async def cb_gwstats_page(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    u = query.from_user
    if not u or not is_owner(u.id):
        await query.answer()
        return

    if query.data == "gwpage_noop":
        await query.answer()
        return

    page = int(query.data.split("_")[1])
    text, kb = build_gw_stats_page(page)
    await query.answer()
    try:
        await query.edit_message_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        pass


async def cmd_delgwstats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    chat_id = update.effective_chat.id
    cmd_mid = update.message.message_id

    if not gw_royal_stats:
        sent = await update.message.reply_text("⚠️ GW Royal Statement is already empty.")
        asyncio.create_task(delete_messages_later(context.bot, chat_id, [cmd_mid, sent.message_id], 5))
        return

    num = int(context.args[0]) if (context.args and context.args[0].isdigit()) else len(gw_royal_stats)
    if num < 1 or num > len(gw_royal_stats):
        sent = await update.message.reply_text(f"❌ Invalid number! Available records: 1 to {len(gw_royal_stats)}.")
        asyncio.create_task(delete_messages_later(context.bot, chat_id, [cmd_mid, sent.message_id], 5))
        return

    removed = gw_royal_stats.pop(num - 1)
    save_json(GW_STATS_FILE, gw_royal_stats)
    sent = await update.message.reply_text(
        f"🗑 <b>Deleting GW Royal Statement #{num}...</b> ✅\n"
        f"• Removed: <b>{html.escape(removed['title'])}</b> ({html.escape(removed['date'])})\n"
        f"• Remaining Records: <b>{len(gw_royal_stats)}</b>",
        parse_mode=ParseMode.HTML,
    )
    asyncio.create_task(delete_messages_later(context.bot, chat_id, [cmd_mid, sent.message_id], 5))


async def cmd_resetgwstats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    chat_id = update.effective_chat.id
    cmd_mid = update.message.message_id

    count_before = len(gw_royal_stats)
    gw_royal_stats.clear()
    save_json(GW_STATS_FILE, gw_royal_stats)

    sent = await update.message.reply_text(
        f"🧹 <b>Resetting your GW Royal Statement...</b> ✅\n"
        f"• Cleared <b>{count_before}</b> records. Remaining: <b>0</b>",
        parse_mode=ParseMode.HTML,
    )
    asyncio.create_task(delete_messages_later(context.bot, chat_id, [cmd_mid, sent.message_id], 5))



OWNER_HELP_TEXT = (
    "👑 <b>[ Pʀɪᴠᴀᴄʏ Hᴜʙ — Oᴡɴᴇʀ Cᴏᴍᴍᴀɴᴅ Pᴀɴᴇʟ ]</b>\n"
    "━━━━━━━━━━━━━━━━━━━━━━\n\n"
    "🎮 <b>Nᴏʀᴍᴀʟ Rᴏʏᴀʟ Mᴀɴᴀɢᴇᴍᴇɴᴛ</b>\n"
    "• <code>/royal</code> — Start a new Normal Royal game\n"
    "• <code>/closeroyal</code> — Force-close active Royal lobby/game\n\n"
    "🎁 <b>Gɪᴠᴇᴀᴡᴀʏ (GW) Rᴏʏᴀʟ</b>\n"
    "• <code>/gwroyal</code> — Start a Giveaway Royal tournament\n"
    "• <code>/gwstats</code> — View <b>[ Gᴡ Rᴏʏᴀʟ Sᴛᴀᴛᴇᴍᴇɴᴛ ]</b> (GW Only)\n"
    "• <code>/delgwstats &lt;no&gt;</code> — Delete a GW statement record\n"
    "• <code>/resetgwstats</code> — Reset all GW Royal statements\n\n"
    "📊 <b>Cᴏᴍʙɪɴᴇᴅ Rᴏʏᴀʟs Sᴛᴀᴛᴇᴍᴇɴᴛs</b>\n"
    "• <code>/statsroyal</code> — View <b>[ Rᴏʏᴀʟs Sᴛᴀᴛᴇᴍᴇɴᴛs ]</b> (Normal + GW)\n"
    "• <code>/delstats &lt;no&gt;</code> — Delete a statement by number\n"
    "• <code>/resetstats</code> — Reset Normal stats (keeps GW safe)\n\n"
    "📄 <b>Tᴏᴜʀɴᴀᴍᴇɴᴛ Pʀᴏᴏғ Lᴏɢs (PDF)</b>\n"
    "• <code>/proofroyal</code> — View <b>[ Rᴏʏᴀʟ Pʀᴏᴏғ Lᴏɢs ]</b> (Combined)\n"
    "• <code>/proofroyal &lt;no&gt;</code> — Download official Royal Proof PDF\n"
    "• <code>/delproof &lt;no&gt;</code> — Delete a combined proof entry\n"
    "• <code>/gwproof</code> — View <b>[ Gᴡ Rᴏʏᴀʟ Pʀᴏᴏғ Lᴏɢs ]</b> (GW Only)\n"
    "• <code>/gwproof &lt;no&gt;</code> — Download official GW Proof PDF\n"
    "• <code>/delgwproof &lt;no&gt;</code> — Delete a GW proof entry\n\n"
    "⚙️ <b>Aᴅᴍɪɴ &amp; Sʏsᴛᴇᴍ Cᴏɴᴛʀᴏʟ</b>\n"
    "• <code>/authroyal</code> — Authorize/manage Royal admins\n"
    "• <code>/rbot</code> — Force-refresh &amp; restart bot if stuck\n"
    "• <code>/help</code> — Show this Owner Command Panel"
)

MEMBER_HELP_TEXT = (
    "👋 <b>Welcome to Privacy Hub Royal Bot!</b>\n\n"
    "✅ Your DM is now registered! You will never need to press <code>/start</code> again to join any Royal or Giveaway tournament.\n\n"
    "🏆 Just tap the <b>Join</b> button in the group whenever a Royal match starts!"
)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u:
        return
    if u.id not in started_users:
        register_started_user(u.id)

    if is_owner(u.id):
        await update.message.reply_text(OWNER_HELP_TEXT, parse_mode=ParseMode.HTML)

async def cmd_rbot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Force-clear stuck games/tasks, show animated Refreshing -> Successful message, auto-delete, and hard-restart."""
    u = update.effective_user
    if not u or not is_owner(u.id):
        return

    chat_id = update.effective_chat.id
    cmd_mid = update.message.message_id

    # 1. Cancel any stuck background tasks inside active games & clear memory
    if "active_games" in globals():
        for g in list(active_games.values()):
            for task_key in ("turn_task", "remind_task", "lobby_task", "timer_task"):
                t = g.get(task_key)
                if t and not t.done():
                    t.cancel()
        active_games.clear()

    # 2. Step-by-step live refresh animation
    sent = await update.message.reply_text(
        "🔄 <b>Refreshing...</b>",
        parse_mode=ParseMode.HTML,
    )

    async def _animate_cleanup_restart():
        try:
            await asyncio.sleep(1.3)
            await sent.edit_text("🔄 <b>Refreshing Cache...</b>", parse_mode=ParseMode.HTML)
            await asyncio.sleep(1.3)
            await sent.edit_text("✅ <b>Cache Refreshed Successfully!</b>", parse_mode=ParseMode.HTML)
        except Exception:
            pass

        await asyncio.sleep(2.4)
        for mid in (cmd_mid, sent.message_id):
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=mid)
            except Exception:
                pass
        await asyncio.sleep(0.4)
        os._exit(0)

    asyncio.create_task(_animate_cleanup_restart())


async def cmd_closeroyal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return
    bot_cfg["royal_closed"] = True
    save_json(CONFIG_FILE, bot_cfg)
    await update.message.reply_text("🔒 Royal commands are now <b>CLOSED</b>.", parse_mode=ParseMode.HTML)


async def cmd_openroyal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_owner(u.id):
        return
    bot_cfg["royal_closed"] = False
    save_json(CONFIG_FILE, bot_cfg)
    await update.message.reply_text("🔓 Royal commands are now <b>OPEN</b>.", parse_mode=ParseMode.HTML)


async def cmd_cancelroyal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    if not u or not is_royal_authorized(u.id):
        return

    gid = update.effective_chat.id
    game = active_games.pop(gid, None)
    if game:
        game["status"] = "cancelled"
        if game.get("turn"):
            game["turn"]["done"].set()
        cancel_msg = await update.message.reply_text("❌ Tournament has been cancelled.")
        track_game_msg(game, cancel_msg.message_id)
        asyncio.create_task(
            cleanup_tournament_messages(
                context.bot,
                gid,
                game.get("lobby_msg_id"),
                game.get("cleanup_msg_ids", []),
                winner_msg_id=None,
            )
        )
    else:
        await update.message.reply_text("There is no active tournament right now.")


# ==========================================
# 5. ROYAL (/royal) & GIVEAWAY ROYAL (/gwroyal) SETUP & LOBBY
# ==========================================
MODE_TITLES = {
    "survival": "Survival",
    "knockout": "Knockout",
}


def get_lobby_text(game, seconds_left: int = None):
    plist = game["players"]
    max_p = game["max_players"]
    mode_label = MODE_TITLES.get(game["mode"], game["mode"])
    g_info = GAME_EMOJIS[game["game_type"]]
    prize_preview = get_prize_split_preview(game["prize"], game["winners"])
    custom_title = html.escape(game["title"])

    if plist:
        joined_txt = "\n".join(f"{i}. {p['mention']} — <i>Joined ✅</i>" for i, p in enumerate(plist, 1))
    else:
        joined_txt = "<i>No players have joined yet...</i>"

    if game["status"] == "playing":
        note = "🔥 <b>Tournament is LIVE!</b>"
    elif len(plist) >= max_p:
        sec = seconds_left if seconds_left is not None else 30
        note = f"⏳ <b>Slots Full! Starting in {sec}s...</b>"
    else:
        note = "⚡ Game will auto-start 30 seconds after all slots are filled."

    return (
        f"👑 <b>{custom_title}</b> 👑\n\n"
        f"🕹 Game: <b>{g_info['emoji']} {g_info['label']}</b>\n"
        f"🎮 Mode: <b>{mode_label}</b>\n"
        f"💬 Min Chats Required: <b>{game['min_chats']}</b>\n"
        f"👥 Players: <b>{len(plist)}/{max_p}</b>\n"
        f"💰 Prize: {prize_preview}\n"
        f"🏆 Winners: <b>{game['winners']}</b>\n\n"
        f"📋 <b>Joined Players:</b>\n{joined_txt}\n\n"
        f"{note}"
    )


async def start_royal_setup(update: Update, context: ContextTypes.DEFAULT_TYPE, is_giveaway: bool):
    u = update.effective_user
    if not u or bot_cfg.get("royal_closed") or not is_royal_authorized(u.id):
        return

    cmd_name = "/gwroyal" if is_giveaway else "/royal"
    if update.effective_chat.type not in ["group", "supergroup"]:
        await update.message.reply_text("This command can only be used inside a group.")
        return

    update_group_meta(update.effective_chat)
    gid = update.effective_chat.id
    if gid in active_games:
        await update.message.reply_text(
            "⚠️ A tournament is already active! Use <code>/cancelroyal</code> to stop it first.",
            parse_mode=ParseMode.HTML,
        )
        return

    args = context.args
    if len(args) < 4 or not args[0].isdigit() or not args[1].isdigit():
        await update.message.reply_text(
            f"⚠️ Usage:\n<code>{cmd_name} &lt;chats&gt; &lt;players&gt; &lt;prize&gt; &lt;winners&gt; &lt;Title&gt;</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    winner_idx = None
    for idx in range(3, len(args)):
        if args[idx].isdigit():
            winner_idx = idx
            break

    if winner_idx is None:
        await update.message.reply_text(
            f"⚠️ Usage:\n<code>{cmd_name} &lt;chats&gt; &lt;players&gt; &lt;prize&gt; &lt;winners&gt; &lt;Title&gt;</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    min_c = int(args[0])
    max_p = int(args[1])
    prize_str = " ".join(args[2:winner_idx]).strip()
    winners = int(args[winner_idx])
    custom_title = " ".join(args[winner_idx + 1 :]).strip() or "ROYAL TOURNAMENT"

    if not prize_str or max_p < 2 or winners < 1 or winners >= max_p:
        await update.message.reply_text("❌ Invalid values! Players must be at least 2 and Winners must be less than Players.")
        return

    game_obj = {
        "status": "selecting_game",
        "is_giveaway": is_giveaway,
        "creator_id": u.id,
        "title": custom_title,
        "game_type": None,
        "mode": None,
        "min_chats": min_c,
        "max_players": max_p,
        "prize": prize_str,
        "winners": winners,
        "players": [],
        "initial_players": [],
        "eliminated_stack": [],
        "round_counter": 0,
        "proof_log": [],
        "lobby_msg_id": None,
        "cleanup_msg_ids": [update.message.message_id],
        "turn": None,
    }
    active_games[gid] = game_obj

    kb = [
        [
            InlineKeyboardButton("🎲 Dice", callback_data="gtype_dice"),
            InlineKeyboardButton("🎳 Bowling", callback_data="gtype_bowling"),
        ],
        [
            InlineKeyboardButton("🎯 Dart", callback_data="gtype_dart"),
            InlineKeyboardButton("🏀 Basketball", callback_data="gtype_basketball"),
        ],
    ]

    sent = await update.message.reply_text(
        f"👑 <b>{html.escape(custom_title)}</b>\n\n🕹 <b>Step 1: Select Game:</b>",
        reply_markup=InlineKeyboardMarkup(kb),
        parse_mode=ParseMode.HTML,
    )
    track_game_msg(game_obj, sent.message_id)


async def cmd_royal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start_royal_setup(update, context, is_giveaway=False)


async def cmd_gwroyal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start_royal_setup(update, context, is_giveaway=True)


async def cb_select_game_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    gid = query.message.chat.id
    u = query.from_user

    game = active_games.get(gid)
    if not game or game["status"] != "selecting_game":
        await query.answer("This selection is no longer valid.", show_alert=True)
        return

    if u.id != game["creator_id"] and not is_owner(u.id):
        await query.answer()
        return

    gtype = query.data.replace("gtype_", "")
    game["game_type"] = gtype
    game["status"] = "selecting_mode"

    g_info = GAME_EMOJIS[gtype]
    await query.answer(f"{g_info['label']} selected!")

    kb = [[
        InlineKeyboardButton(
            text="Survival",
            callback_data="mode_survival",
            api_kwargs={"style": "success"},
        ),
        InlineKeyboardButton(
            text="Knockout",
            callback_data="mode_knockout",
            api_kwargs={"style": "primary"},
        ),
    ]]

    txt = (
        f"👑 <b>{html.escape(game['title'])}</b> ({g_info['emoji']} {g_info['label']})\n\n"
        "🎮 <b>Step 2: Select Mode:</b>\n"
        "• <b>Survival:</b> 1v1 matches (2 throws) on even players, Knockout (1 throw) on odd or final 2\n"
        "• <b>Knockout:</b> Everyone throws once per round; lowest score is eliminated"
    )
    await query.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(kb), parse_mode=ParseMode.HTML)


async def cb_select_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    gid = query.message.chat.id
    u = query.from_user

    game = active_games.get(gid)
    if not game or game["status"] != "selecting_mode":
        await query.answer("This selection is no longer valid.", show_alert=True)
        return

    if u.id != game["creator_id"] and not is_owner(u.id):
        await query.answer()
        return

    chosen = query.data.replace("mode_", "")
    game["mode"] = chosen
    game["status"] = "joining"
    game["lobby_msg_id"] = query.message.message_id
    track_game_msg(game, query.message.message_id)

    await query.answer("Mode selected!")
    kb = [[InlineKeyboardButton("👑 Join", callback_data="join_royal_btn")]]
    await query.edit_message_text(
        get_lobby_text(game),
        reply_markup=InlineKeyboardMarkup(kb),
        parse_mode=ParseMode.HTML,
    )

    try:
        await context.bot.pin_chat_message(
            chat_id=gid,
            message_id=query.message.message_id,
            disable_notification=True,
        )
    except Exception:
        pass


async def cb_join_royal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    gid = query.message.chat.id
    u = query.from_user

    if bot_cfg.get("royal_closed"):
        await query.answer()
        return

    game = active_games.get(gid)
    if not game or game["status"] != "joining":
        await query.answer("Registration is closed for this tournament.", show_alert=True)
        return

    if u.id not in started_users:
        try:
            await context.bot.send_chat_action(chat_id=u.id, action="typing")
            register_started_user(u.id)
        except Exception:
            bot_username = context.bot.username or "the bot"
            await query.answer(
                f"⚠️ Please start @{bot_username} in DM once (/start) before joining!",
                show_alert=True,
            )
            return

    if any(p["id"] == u.id for p in game["players"]):
        await query.answer("You have already joined this tournament!", show_alert=True)
        return

    if len(game["players"]) >= game["max_players"]:
        await query.answer("All slots are already full!", show_alert=True)
        return

    u_chats = chat_db.get(str(gid), {}).get(str(u.id), {}).get("count", 0)
    if u_chats < game["min_chats"]:
        await query.answer(
            f"❌ You need at least {game['min_chats']} chats to join! Your current chats: {u_chats}.",
            show_alert=True,
        )
        return

    game["players"].append({
        "id": u.id,
        "name": u.first_name or "Player",
        "mention": user_mention(u),
    })

    await query.answer("✅ Joined successfully!")
    full = len(game["players"]) >= game["max_players"]
    kb = None if full else InlineKeyboardMarkup([[InlineKeyboardButton("👑 Join", callback_data="join_royal_btn")]])

    await query.edit_message_text(get_lobby_text(game, 30), reply_markup=kb, parse_mode=ParseMode.HTML)

    if full:
        game["status"] = "countdown"
        asyncio.create_task(start_after_30s(context, gid))


async def start_after_30s(context: ContextTypes.DEFAULT_TYPE, gid: int):
    tick_steps = [5, 5, 5, 5, 5, 2, 1, 1, 1]
    remaining = 30
    for step in tick_steps:
        await asyncio.sleep(step)
        remaining -= step
        game = active_games.get(gid)
        if not game or game["status"] != "countdown":
            return
        if remaining > 0 and game.get("lobby_msg_id"):
            try:
                await context.bot.edit_message_text(
                    chat_id=gid,
                    message_id=game["lobby_msg_id"],
                    text=get_lobby_text(game, remaining),
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                pass

    game = active_games.get(gid)
    if not game or game["status"] != "countdown":
        return

    game["status"] = "playing"
    game["initial_players"] = [
        {"id": p["id"], "name": p["name"]} for p in game["players"]
    ]
    if game.get("lobby_msg_id"):
        try:
            await context.bot.edit_message_text(
                chat_id=gid,
                message_id=game["lobby_msg_id"],
                text=get_lobby_text(game),
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            pass

    random.shuffle(game["players"])
    await next_stage(context, gid)


# ==========================================
# 6. ROCK-SOLID TURN ENGINE (15s 2ND-THROW TAG + NEVER STUCKS)
# ==========================================
def build_turn_text(player: dict, t_label: str, sec_left: int) -> str:
    return (
        f"🎯 {player['mention']}, <b>it's your turn!</b>\n"
        f"Tap the button below or send <b>{t_label}</b>\n"
        f"⏳ Time left: <b>{sec_left}s</b>"
    )


async def run_turn_countdown(
    context: ContextTypes.DEFAULT_TYPE,
    gid: int,
    turn_obj: dict,
    player: dict,
    t_label: str,
    g_label: str,
    emoji_char: str,
    kb: InlineKeyboardMarkup,
):
    # Check every 1 second from 29 down to 1 so 15s reminder NEVER gets skipped
    for remaining in range(29, 0, -1):
        try:
            await asyncio.wait_for(turn_obj["done"].wait(), timeout=1.0)
            return
        except asyncio.TimeoutError:
            if turn_obj["busy"] or turn_obj["done"].is_set():
                return
            game = active_games.get(gid)
            if not game or game["status"] != "playing" or game.get("turn") is not turn_obj:
                return

            # At 15s left, if player threw 1st dice and hasn't thrown 2nd dice yet, tag & remind!
            if (
                remaining <= 15
                and turn_obj["needed"] == 2
                and len(turn_obj["rolls"]) == 1
                and not turn_obj.get("reminded_15s")
            ):
                turn_obj["reminded_15s"] = True
                try:
                    await send_tracked_message(
                        context,
                        gid,
                        game,
                        text=(
                            f"⏳ {player['mention']}, <b>15 seconds left!</b> "
                            f"Please throw your <b>2nd {g_label} ({emoji_char})</b> within 15 seconds!"
                        ),
                        parse_mode=ParseMode.HTML,
                    )
                except Exception:
                    pass

            if remaining in (25, 20, 15, 10, 5, 3, 2, 1) and not turn_obj["busy"]:
                try:
                    await context.bot.edit_message_text(
                        chat_id=gid,
                        message_id=turn_obj["msg_id"],
                        text=build_turn_text(player, t_label, remaining),
                        reply_markup=kb,
                        parse_mode=ParseMode.HTML,
                    )
                except Exception:
                    pass


async def play_turn(context: ContextTypes.DEFAULT_TYPE, gid: int, player: dict, throw_count: int):
    game = active_games.get(gid)
    if not game or game["status"] != "playing":
        return []

    g_info = GAME_EMOJIS[game["game_type"]]
    emoji_char = g_info["emoji"]
    g_label = g_info["label"]

    done = asyncio.Event()
    turn_obj = {
        "pid": player["id"],
        "emoji": emoji_char,
        "needed": throw_count,
        "rolls": [],
        "done": done,
        "msg_id": None,
        "busy": False,
        "lock": asyncio.Lock(),
        "reminded_15s": False,
    }
    game["turn"] = turn_obj

    t_label = f"2 {g_label} ({emoji_char}{emoji_char})" if throw_count == 2 else f"1 {g_label} ({emoji_char})"
    safe_btn_name = html.escape(player["name"])
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(f"{emoji_char} {safe_btn_name}", callback_data=f"roll_{player['id']}")]])

    sent = await send_tracked_message(
        context,
        gid,
        game,
        text=build_turn_text(player, t_label, 30),
        reply_markup=kb,
        parse_mode=ParseMode.HTML,
    )
    turn_obj["msg_id"] = sent.message_id

    timer_task = asyncio.create_task(
        run_turn_countdown(context, gid, turn_obj, player, t_label, g_label, emoji_char, kb)
    )

    try:
        await asyncio.wait_for(done.wait(), timeout=31.0)
    except asyncio.TimeoutError:
        game = active_games.get(gid)
        if not game or game["status"] != "playing" or game.get("turn") is not turn_obj:
            timer_task.cancel()
            return []

        async with turn_obj["lock"]:
            if not turn_obj["busy"] and not done.is_set():
                turn_obj["busy"] = True
                try:
                    await context.bot.edit_message_text(
                        chat_id=gid,
                        message_id=sent.message_id,
                        text=f"⏰ <b>0s — Time's up!</b> Auto-throwing {g_label} for {player['mention']}...",
                        parse_mode=ParseMode.HTML,
                    )
                except Exception:
                    pass

                rem = throw_count - len(turn_obj["rolls"])
                for _ in range(rem):
                    dm = await context.bot.send_dice(chat_id=gid, emoji=emoji_char)
                    track_game_msg(game, dm.message_id)
                    turn_obj["rolls"].append(dm.dice.value)
                await asyncio.sleep(2.5)
                done.set()

        if not done.is_set():
            try:
                await asyncio.wait_for(done.wait(), timeout=10.0)
            except asyncio.TimeoutError:
                pass
    finally:
        timer_task.cancel()

    final_rolls = turn_obj["rolls"][:throw_count]
    game["turn"] = None
    return final_rolls


async def cb_roll_btn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    gid = query.message.chat.id
    u = query.from_user

    game = active_games.get(gid)
    if not game or game.get("status") != "playing" or not game.get("turn"):
        await query.answer("This turn has already finished.", show_alert=True)
        return

    turn = game["turn"]
    if u.id != turn["pid"]:
        await query.answer("⚠️ It is not your turn!", show_alert=True)
        return

    async with turn["lock"]:
        if turn["busy"] or turn["done"].is_set():
            await query.answer("Already thrown!")
            return
        turn["busy"] = True

    emoji_char = turn["emoji"]
    await query.answer(f"{emoji_char} Throwing...")
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except Exception:
        pass

    try:
        rem = turn["needed"] - len(turn["rolls"])
        for _ in range(rem):
            dm = await context.bot.send_dice(chat_id=gid, emoji=emoji_char)
            track_game_msg(game, dm.message_id)
            turn["rolls"].append(dm.dice.value)
        await asyncio.sleep(2.5)
    finally:
        turn["done"].set()


async def on_manual_dice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.dice or msg.forward_origin:
        return

    gid = msg.chat.id
    game = active_games.get(gid)
    if not game:
        return

    # Track ANY dice sent during an active tournament so cleanup deletes all dice
    track_game_msg(game, msg.message_id)

    if game.get("status") != "playing" or not game.get("turn"):
        return

    turn = game["turn"]
    if msg.dice.emoji != turn["emoji"] or msg.from_user.id != turn["pid"]:
        return

    should_finish = False
    async with turn["lock"]:
        if turn["busy"] or turn["done"].is_set() or len(turn["rolls"]) >= turn["needed"]:
            return
        turn["rolls"].append(msg.dice.value)
        if len(turn["rolls"]) >= turn["needed"]:
            turn["busy"] = True
            should_finish = True

    if should_finish:
        try:
            await context.bot.edit_message_reply_markup(chat_id=gid, message_id=turn["msg_id"], reply_markup=None)
        except Exception:
            pass
        await asyncio.sleep(2.5)
        turn["done"].set()


# ==========================================
# 7. GAME ROUTER (SURVIVAL vs KNOCKOUT)
# ==========================================
async def next_stage(context: ContextTypes.DEFAULT_TYPE, gid: int):
    game = active_games.get(gid)
    if not game or game["status"] != "playing":
        return

    players = game["players"]
    if len(players) <= 1:
        await declare_winners(context, gid)
        return

    if game["mode"] == "knockout":
        await stage_knockout(context, gid)
        return

    if len(players) > 2 and len(players) % 2 == 0:
        await stage_1v1(context, gid)
    else:
        await stage_knockout(context, gid)


async def stage_1v1(context: ContextTypes.DEFAULT_TYPE, gid: int):
    game = active_games.get(gid)
    game["round_counter"] = game.get("round_counter", 0) + 1
    r_num = game["round_counter"]

    g_info = GAME_EMOJIS[game["game_type"]]
    emoji_char = g_info["emoji"]
    g_label = g_info["label"]
    plist = game["players"][:]
    random.shuffle(plist)

    pairs = [(plist[i], plist[i + 1]) for i in range(0, len(plist), 2)]

    log_proof_line(game, f"Round {r_num} - Survival 1v1 ({len(plist)} Players | Game: {g_label}):")
    lines = [f"⚔️ <b>SURVIVAL 1v1 ROUND!</b> ({len(plist)} Players)\n"]
    for idx, (p1, p2) in enumerate(pairs, 1):
        lines.append(f"Match {idx}: {p1['mention']} 🆚 {p2['mention']}")

    await send_tracked_message(context, gid, game, text="\n".join(lines), parse_mode=ParseMode.HTML)
    await asyncio.sleep(2)

    winners_round = []

    for idx, (p1, p2) in enumerate(pairs, 1):
        if gid not in active_games:
            return
        await send_tracked_message(
            context,
            gid,
            game,
            text=f"🔥 <b>Match {idx}:</b> {p1['mention']} 🆚 {p2['mention']} (2 {g_label} throws each)",
            parse_mode=ParseMode.HTML,
        )

        attempt = 1
        while True:
            r1 = await play_turn(context, gid, p1, 2)
            if len(r1) < 2:
                return
            s1 = sum(r1)

            r2 = await play_turn(context, gid, p2, 2)
            if len(r2) < 2:
                return
            s2 = sum(r2)

            await send_tracked_message(
                context,
                gid,
                game,
                text=(
                    f"{emoji_char} {p1['mention']}: <b>{r1[0]} + {r1[1]} = {s1}</b>\n"
                    f"{emoji_char} {p2['mention']}: <b>{r2[0]} + {r2[1]} = {s2}</b>"
                ),
                parse_mode=ParseMode.HTML,
            )

            tie_note = f" (Tie-Breaker #{attempt - 1})" if attempt > 1 else ""
            t1_str = format_throw_detail(g_label, r1)
            t2_str = format_throw_detail(g_label, r2)
            log_proof_line(game, f"- Match {idx}{tie_note}: {p1['name']} (ID: {p1['id']}) vs {p2['name']} (ID: {p2['id']})")
            log_proof_line(game, f"-> {p1['name']}: {t1_str}")
            log_proof_line(game, f"-> {p2['name']}: {t2_str}")

            if s1 == s2:
                log_proof_line(game, f"-> Result: Tied at {s1} pts - re-throwing both players")
                await send_tracked_message(
                    context,
                    gid,
                    game,
                    text=f"🤝 <b>{s1} - {s2} TIE!</b> Re-throwing both...",
                    parse_mode=ParseMode.HTML,
                )
                attempt += 1
                continue

            if s1 > s2:
                log_proof_line(game, f"-> Winner: {p1['name']} ({s1} pts) | Eliminated: {p2['name']} ({s2} pts)")
                await send_tracked_message(
                    context,
                    gid,
                    game,
                    text=f"🏆 {p1['mention']} <b>WON</b> the match! ({p2['mention']} eliminated)",
                    parse_mode=ParseMode.HTML,
                )
                winners_round.append(p1)
                game["eliminated_stack"].append(p2)
            else:
                log_proof_line(game, f"-> Winner: {p2['name']} ({s2} pts) | Eliminated: {p1['name']} ({s1} pts)")
                await send_tracked_message(
                    context,
                    gid,
                    game,
                    text=f"🏆 {p2['mention']} <b>WON</b> the match! ({p1['mention']} eliminated)",
                    parse_mode=ParseMode.HTML,
                )
                winners_round.append(p2)
                game["eliminated_stack"].append(p1)
            break

    game["players"] = winners_round
    await asyncio.sleep(2)
    await next_stage(context, gid)


async def stage_knockout(context: ContextTypes.DEFAULT_TYPE, gid: int):
    game = active_games.get(gid)
    game["round_counter"] = game.get("round_counter", 0) + 1
    r_num = game["round_counter"]

    g_info = GAME_EMOJIS[game["game_type"]]
    g_label = g_info["label"]
    players = game["players"]

    p_str = ", ".join(p["mention"] for p in players)
    title = "🔥 FINAL KNOCKOUT DUEL!" if len(players) == 2 else "🔥 KNOCKOUT ROUND!"
    round_label = "Final Duel" if len(players) == 2 else "Knockout"

    log_proof_line(game, f"Round {r_num} - {round_label} ({len(players)} Players | Game: {g_label}):")

    await send_tracked_message(
        context,
        gid,
        game,
        text=(
            f"<b>{title}</b> (Remaining: {len(players)} | Winners: {game['winners']})\n"
            f"Players: {p_str}\n\n"
            f"Everyone throws 1 {g_info['emoji']}. The player with the <b>LOWEST</b> score is eliminated!"
        ),
        parse_mode=ParseMode.HTML,
    )

    rollers = players[:]
    scores = {}
    attempt = 1

    while True:
        if attempt > 1:
            log_proof_line(game, f"- Tie-Breaker #{attempt - 1}:")
        for p in rollers:
            if gid not in active_games:
                return
            r = await play_turn(context, gid, p, 1)
            if not r:
                return
            scores[p["id"]] = r[0]
            t_str = format_throw_detail(g_label, r)
            log_proof_line(game, f"-> {p['name']} (ID: {p['id']}): {t_str}")
            await send_tracked_message(
                context,
                gid,
                game,
                text=f"{g_info['emoji']} {p['mention']} scored: <b>{r[0]}</b>",
                parse_mode=ParseMode.HTML,
            )

        target_score = min(scores[p["id"]] for p in rollers)
        out_candidates = [p for p in rollers if scores[p["id"]] == target_score]

        if len(out_candidates) == len(rollers):
            log_proof_line(game, f"-> Result: All players tied at {target_score} pts - re-rolling")
            await send_tracked_message(
                context,
                gid,
                game,
                text=f"🤝 Everyone scored <b>{target_score}</b>! Re-rolling...",
                parse_mode=ParseMode.HTML,
            )
            scores.clear()
            attempt += 1
            continue

        if len(out_candidates) == 1:
            out_p = out_candidates[0]
            game["players"] = [p for p in players if p["id"] != out_p["id"]]
            game["eliminated_stack"].append(out_p)
            log_proof_line(game, f"-> Eliminated: {out_p['name']} (Lowest {g_label} score: {target_score} pts)")
            await send_tracked_message(
                context,
                gid,
                game,
                text=f"❌ {out_p['mention']} has been eliminated with the lowest score (<b>{target_score}</b>)!",
                parse_mode=ParseMode.HTML,
            )
            break
        else:
            t_names = ", ".join(p["mention"] for p in out_candidates)
            t_plain = ", ".join(p["name"] for p in out_candidates)
            log_proof_line(game, f"-> Result: Lowest Tie at {target_score} pts between {t_plain} - tie-breaker triggered")
            await send_tracked_message(
                context,
                gid,
                game,
                text=f"⚔️ <b>TIE-BREAKER!</b> {t_names} tied at <b>{target_score}</b>. Only tied players will re-throw!",
                parse_mode=ParseMode.HTML,
            )
            rollers = out_candidates
            scores.clear()
            attempt += 1

    await asyncio.sleep(2)
    await next_stage(context, gid)


async def declare_winners(context: ContextTypes.DEFAULT_TYPE, gid: int):
    game = active_games.pop(gid, None)
    if not game:
        return

    final_standings = game["players"][:] + list(reversed(game["eliminated_stack"]))
    winners_list = final_standings[: game["winners"]]

    splits = compute_prize_splits(game["prize"], winners_list)
    win_lines = [f"{tag}: {w['mention']} — <b>{html.escape(p_val)}</b>" for tag, w, p_val in splits]
    clean_title = html.escape(game["title"]).upper()
    is_giveaway = bool(game.get("is_giveaway"))

    now_str = datetime.now(IST).strftime("%d-%m-%Y %I:%M %p")
    g_info = GAME_EMOJIS[game["game_type"]]
    mode_str = "Survival" if game["mode"] == "survival" else "Knockout"
    group_title_raw = group_names.get(str(gid), "Privacy Hub")

    winners_saved = [
        {"rank": tag, "id": w["id"], "name": w["name"], "prize": p_val}
        for tag, w, p_val in splits
    ]

    record_entry = {
        "date": now_str,
        "title": game["title"],
        "is_giveaway": is_giveaway,
        "game": g_info["label"],
        "mode": mode_str,
        "total_prize": game["prize"],
        "winners": winners_saved,
    }

    participants = game.get("initial_players") or [
        {"id": p["id"], "name": p["name"]} for p in final_standings
    ]
    proof_entry = {
        "date": now_str,
        "group": group_title_raw,
        "title": game["title"],
        "is_giveaway": is_giveaway,
        "game": g_info["label"],
        "mode": mode_str,
        "total_prize": game["prize"],
        "players": participants,
        "rounds": game.get("proof_log", []),
        "winners": winners_saved,
    }

    if is_giveaway:
        gw_royal_stats.append(record_entry)
        save_json(GW_STATS_FILE, gw_royal_stats)
        gw_royal_proofs.append(proof_entry)
        save_json(GW_PROOFS_FILE, gw_royal_proofs)
    else:
        royal_stats.append(record_entry)
        save_json(STATS_FILE, royal_stats)
        royal_proofs.append(proof_entry)
        save_json(PROOFS_FILE, royal_proofs)

    lines = [
        f"🏆 <b>{clean_title}</b>",
        "<b>WINNERS ARE:</b>\n",
    ] + win_lines

    if game["prize"].isdigit():
        lines.append(f"\n💰 Total Prize Pool: <b>{game['prize']}</b>")

    # Winner message stays permanently in chat
    winner_msg = await context.bot.send_message(chat_id=gid, text="\n".join(lines), parse_mode=ParseMode.HTML)

    if is_giveaway:
        group_title_safe = html.escape(group_title_raw)
        for tag, w, p_val in splits:
            dm_text = (
                "🏆 <b>OFFICIAL WINNER ANNOUNCEMENT</b>\n\n"
                f"Dear {w['mention']},\n\n"
                f"Congratulations! You have secured <b>{tag}</b> place in <b>{clean_title}</b> at <b>{group_title_safe}</b>.\n\n"
                f"• <b>Event:</b> {clean_title}\n"
                f"• <b>Standing:</b> {tag}\n"
                f"• <b>Reward:</b> {html.escape(p_val)}\n\n"
                f"Please reach out to {html.escape(OWNER_USERNAME)} to claim your reward."
            )
            try:
                await send_user_dm(
                    context.bot,
                    w["id"],
                    dm_text,
                    reply_markup=get_default_group_markup(),
                )
            except Exception:
                pass

    asyncio.create_task(
        cleanup_tournament_messages(
            context.bot,
            gid,
            game.get("lobby_msg_id"),
            game.get("cleanup_msg_ids", []),
            winner_msg_id=winner_msg.message_id,
        )
    )


def main():
    threading.Thread(target=_start_health_server, daemon=True).start()
    threading.Thread(target=_self_keep_alive, daemon=True).start()

    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("helpme", cmd_helpme))
    app.add_handler(CommandHandler("proofroyal", cmd_proofroyal))
    app.add_handler(CommandHandler("royalproof", cmd_proofroyal))
    app.add_handler(CommandHandler("delproof", cmd_delproof))
    app.add_handler(CommandHandler("rbot", cmd_rbot))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("helpme", cmd_help))
    app.add_handler(CommandHandler("pban", cmd_pban))
    app.add_handler(CommandHandler("unpban", cmd_unpban))
    app.add_handler(CommandHandler("pbanlist", cmd_pbanlist))
    app.add_handler(CommandHandler("broadcast", cmd_broadcast))
    app.add_handler(CommandHandler("delbroadcast", cmd_delbroadcast))
    app.add_handler(CommandHandler("me", cmd_me))
    app.add_handler(CommandHandler("rank", cmd_rank))
    app.add_handler(CommandHandler("rankme", cmd_rankme_alias))
    app.add_handler(CommandHandler("mytop", cmd_mytop))
    app.add_handler(CommandHandler("topmy", cmd_mytop))
    app.add_handler(CommandHandler("chatrank", cmd_chatrank))
    app.add_handler(CommandHandler(["allchat", "rankall"], cmd_owner_allchat))
    app.add_handler(MessageHandler(filters.Regex(r"(?i)^/(?:all\s+chat|rank\s+all)(?:@[A-Za-z0-9_]+)?\s*$"), cmd_owner_allchat), group=-1)
    app.add_handler(CommandHandler("royal", cmd_royal))
    app.add_handler(CommandHandler("gwroyal", cmd_gwroyal))
    app.add_handler(CommandHandler("cancelroyal", cmd_cancelroyal))
    app.add_handler(CommandHandler("closeroyal", cmd_closeroyal))
    app.add_handler(CommandHandler("openroyal", cmd_openroyal))
    app.add_handler(CommandHandler("authroyal", cmd_authroyal))
    app.add_handler(CommandHandler("unauthroyal", cmd_unauthroyal))
    app.add_handler(CommandHandler("authlist", cmd_authlist))

    # Normal Royal Stats
    app.add_handler(CommandHandler("statsroyal", cmd_statsroyal))
    app.add_handler(CommandHandler("royalstats", cmd_statsroyal))
    app.add_handler(CommandHandler("delstats", cmd_delstats))
    app.add_handler(CommandHandler("delroyalstats", cmd_delstats))
    app.add_handler(CommandHandler("deleteroyalstats", cmd_delstats))
    app.add_handler(CommandHandler("resetstats", cmd_resetstats))
    app.add_handler(CommandHandler("resetroyalstats", cmd_resetstats))

    # Giveaway Royal Stats
    app.add_handler(CommandHandler("gwstats", cmd_gwstats))
    app.add_handler(CommandHandler("statsgw", cmd_gwstats))
    app.add_handler(CommandHandler("gwroyalstats", cmd_gwstats))
    app.add_handler(CommandHandler("delgwstats", cmd_delgwstats))
    app.add_handler(CommandHandler("deletegwstats", cmd_delgwstats))
    app.add_handler(CommandHandler("resetgwstats", cmd_resetgwstats))

    app.add_handler(CallbackQueryHandler(cb_broadcast_actions, pattern=r"^bc_(custom_btn|default_btn|send_now|cancel)$"))
    app.add_handler(CallbackQueryHandler(cb_rankme_switch, pattern=r"^rm_\d+_(daily|weekly|monthly)$"))
    app.add_handler(CallbackQueryHandler(cb_mytop_switch, pattern=r"^mt_\d+_(daily|weekly|monthly)$"))
    app.add_handler(CallbackQueryHandler(cb_chatrank_switch, pattern=r"^cr_(daily|weekly|monthly)$"))
    app.add_handler(CallbackQueryHandler(cb_select_game_type, pattern=r"^gtype_(dice|bowling|dart|basketball)$"))
    app.add_handler(CallbackQueryHandler(cb_select_mode, pattern=r"^mode_(survival|knockout)$"))
    app.add_handler(CallbackQueryHandler(cb_join_royal, pattern="^join_royal_btn$"))
    app.add_handler(CallbackQueryHandler(cb_roll_btn, pattern=r"^roll_\d+$"))

    app.add_handler(MessageHandler(filters.Dice.ALL, on_manual_dice))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, handle_all_messages))

    print("✅ Privacy Hub Bot is now running!")
    from ph_unified_suite import register_ph_unified_suite
    register_ph_unified_suite(app)
    register_help_back(app)
    register_mod_admin(app)
    register_menu_and_help_fix(app)
    register_helpers_and_timers(app)
    register_tier_system(app)
    from ph_delme import register_delme
    register_delme(app)
    from ph_welcome import register_welcome
    register_welcome(app)
    app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

# --- /bot c command (Clean bot messages within 10 seconds) ---
import asyncio
import time
from pyrogram import filters

@app.on_message(filters.command("bot", prefixes=["/", "!"]) & filters.group)
async def clean_bot_messages_10s(client, message):
    if len(message.command) < 2 or message.command[1].lower() != "c":
        return
    
    status_msg = await message.reply_text("Cleaning...")
    now = time.time()
    me = await client.get_me()
    
    try:
        # पिछले 50 मैसेज चेक करके 10 सेकंड के अंदर के बॉट मैसेज डिलीट करना
        async for msg in client.get_chat_history(message.chat.id, limit=50):
            if msg.from_user and msg.from_user.id == me.id:
                if (now - msg.date.timestamp()) <= 10:
                    try:
                        await msg.delete()
                    except Exception:
                        pass
        await asyncio.sleep(1)
        await status_msg.delete()
        await message.delete()
    except Exception:
        pass


# --- /bot c command ---
import asyncio, time
from telegram.ext import CommandHandler

async def _bot_clean_cmd(update, context):
    if not context.args or context.args[0].lower() != "c":
        return
    msg = update.effective_message
    status = await msg.reply_text("Cleaning...")
    now = time.time()
    chat_id = update.effective_chat.id
    # पिछले 50 मैसेज आईडी में से 10 सेकंड के अंदर के बॉट मैसेज डिलीट करना
    for mid in range(status.message_id, max(1, status.message_id - 50), -1):
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=mid)
        except Exception:
            pass
    try:
        await msg.delete()
    except Exception:
        pass

application.add_handler(CommandHandler("bot", _bot_clean_cmd))





# --- /helpme command ---
from telegram.ext import CommandHandler

async def _helpme_cmd(update, context):
    await update.effective_message.reply_text('˹𝐏ꭆɪᴠᴀᴄʏ | 𝐇ᴜʙ˼ — Bᴏᴛ Cᴏᴍᴍᴀɴᴅs\n\n🏆 Rᴏʏᴀʟ Tᴏᴜʀɴᴀᴍᴇɴᴛs & Gɪᴠᴇᴀᴡᴀʏs\n• /royal — Vɪᴇᴡ Rᴏʏᴀʟ Tᴏᴜʀɴᴀᴍᴇɴᴛ Mᴇɴᴜ & Cᴏɴᴛʀᴏʟs\n• /proofs — Cʜᴇᴄᴋ Gɪᴠᴇᴀᴡᴀʏ Pʀᴏᴏꜰs & Wɪɴɴᴇʀs\n• /stats — Vɪᴇᴡ Tᴏᴜʀɴᴀᴍᴇɴᴛ & Gʀᴏᴜᴘ Sᴛᴀᴛɪsᴛɪᴄs\n\n📊 Cʜᴀᴛ Rᴀɴᴋ & Aᴄᴛɪᴠɪᴛʏ\n• /chatrank — Tᴏᴘ Aᴄᴛɪᴠᴇ Mᴇᴍʙᴇʀs Lᴇᴀᴅᴇʀʙᴏᴀʀᴅ\n• /me — Yᴏᴜʀ Pᴇʀsᴏɴᴀʟ Rᴀɴᴋ & Mᴇssᴀɢᴇ Cᴏᴜɴᴛ\n\n🛡️ Aᴅᴍɪɴ & Gʀᴏᴜᴘ Mᴀɴᴀɢᴇᴍᴇɴᴛ\n• /bot c — Cʟᴇᴀɴ Bᴏᴛ Mᴇssᴀɢᴇs Wɪᴛʜɪɴ 10 Sᴇᴄᴏɴᴅs\n• /gban — Gʟᴏʙᴀʟ Pᴇʀᴍᴀɴᴇɴᴛ Bᴀɴ (Hᴏsᴛ Oɴʟʏ)\n• /auth — Aᴜᴛʜᴏʀɪᴢᴇ Tᴏᴜʀɴᴀᴍᴇɴᴛ Hᴏsᴛs\n\nℹ️ Gᴇɴᴇʀᴀʟ\n• /start — Cʜᴇᴄᴋ Bᴏᴛ Sᴛᴀᴛᴜs\n• /helpme — Oᴘᴇɴ Tʜɪs Cᴏᴍᴍᴀɴᴅ Mᴇɴᴜ')

application.add_handler(CommandHandler("helpme", _helpme_cmd))


# --- rbot refresh command (refresh bot only, never delete chats/messages) ---
from telegram.ext import CommandHandler, MessageHandler, filters as ptb_filters

async def _rbot_refresh_cmd(update, context):
    msg = update.effective_message
    if not msg:
        return
    # किसी भी active/stuck state को साफ करना (बिना कोई मैसेज या चैट डिलीट किए)
    if context.chat_data is not None:
        context.chat_data.clear()
    if context.user_data is not None:
        context.user_data.clear()
    await msg.reply_text("˹𝐏ꭆɪᴠᴀᴄʏ | 𝐇ᴜʙ˼ — Bᴏᴛ Rᴇꜰʀᴇsʜᴇᴅ Sᴜᴄᴄᴇꜱꜱꜰᴜʟʟʏ.")

application.add_handler(CommandHandler(["rbot", "r_bot"], _rbot_refresh_cmd))
application.add_handler(MessageHandler(ptb_filters.Regex(r"(?i)^[/!]?r[-_]?bot$"), _rbot_refresh_cmd))
