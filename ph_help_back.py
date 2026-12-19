import os
from html import escape
from telegram import (
    BotCommand,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
    BotCommandScopeDefault,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonCommands,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import ApplicationHandlerStop, CallbackQueryHandler, CommandHandler, ContextTypes

OWNER_ID = int(os.getenv("OWNER_ID", "8707763476"))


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


# ── NORMAL HELP GUIDE (NO OWNER/ADMIN COMMANDS) ──
HELP_GUIDE_HTML = (
    _quote(
        "Royal And Gw Royal Guide",
        f"• <b>{escape(_sc('how to play royal:'))}</b> {escape(_sc('join the active lobby with /join and roll when the bot mentions your turn.'))}\n"
        f"• <b>{escape(_sc('how to play gw royal:'))}</b> {escape(_sc('live giveaway dice tournament. join fast and stay active until final round.'))}",
    )
    + "\n"
    + _quote(
        "Proof Check",
        f"• <code>/proofroyal</code> — {escape(_sc('view royal logs with ph codes'))}\n"
        f"• <code>/proofroyal 1</code> — {escape(_sc('download latest royal audit pdf'))}\n"
        f"• <code>/proofgw</code> — {escape(_sc('view gw royal logs'))}\n"
        f"• <code>/verify PH-CODE</code> — {escape(_sc('verify any match pdf proof'))}",
    )
    + "\n"
    + _quote(
        "Chat And Rank",
        f"• <code>/rankme</code> / <code>/rank me</code> — {escape(_sc('check your own rank'))}\n"
        f"• <code>/chatrank</code> — {escape(_sc('group chat leaderboard'))}",
    )
)

# ── /start FIRST INTERFACE ──
START_HOME_HTML = _quote(
    "Welcome To Privacy Hub Bot",
    f"{escape(_sc('use the buttons below to view the royal and gw royal guide, check proofs, or see chat rankings.'))}",
)

HELP_KB = InlineKeyboardMarkup([
    [InlineKeyboardButton("« Back", callback_data="phhb:back")],
])

HOME_KB = InlineKeyboardMarkup([
    [InlineKeyboardButton("Help Guide", callback_data="phhb:help")],
])


async def cmd_helpme_only(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    await update.message.reply_text(
        HELP_GUIDE_HTML,
        parse_mode=ParseMode.HTML,
        reply_markup=HELP_KB,
        disable_web_page_preview=True,
    )
    raise ApplicationHandlerStop


async def cb_help_back(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not q or not q.data.startswith("phhb:"):
        return
    await q.answer()
    if q.data == "phhb:back":
        await q.edit_message_text(
            START_HOME_HTML,
            parse_mode=ParseMode.HTML,
            reply_markup=HOME_KB,
            disable_web_page_preview=True,
        )
    else:
        await q.edit_message_text(
            HELP_GUIDE_HTML,
            parse_mode=ParseMode.HTML,
            reply_markup=HELP_KB,
            disable_web_page_preview=True,
        )
    raise ApplicationHandlerStop


async def _setup_menu_only(application) -> None:
    normal_cmds = [
        BotCommand("start", "Start the bot"),
        BotCommand("helpme", "Royal & GW guide"),
        BotCommand("chatrank", "Group chat leaderboard"),
        BotCommand("rankme", "Check your own rank"),
        BotCommand("proofroyal", "Royal logs & PDF proof"),
        BotCommand("proofgw", "GW Royal logs & PDF"),
        BotCommand("verify", "Verify PH code PDF"),
    ]
    owner_cmds = normal_cmds + [
        BotCommand("admin", "Owner DM panel"),
        BotCommand("pmod", "Grant mod power"),
        BotCommand("pmuter", "Grant muter power"),
        BotCommand("padmin", "Set admin level 0-5"),
        BotCommand("pban", "Global ban"),
    ]
    try:
        await application.bot.set_my_commands(normal_cmds, scope=BotCommandScopeDefault())
        await application.bot.set_my_commands(normal_cmds, scope=BotCommandScopeAllPrivateChats())
        await application.bot.set_my_commands(owner_cmds, scope=BotCommandScopeChat(chat_id=OWNER_ID))
        await application.bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    except Exception:
        pass


def register_help_back(application) -> None:
    application.add_handler(CommandHandler(["helpme", "help"], cmd_helpme_only), group=-15)
    application.add_handler(CallbackQueryHandler(cb_help_back, pattern=r"^phhb:"), group=-15)
    old_pi = application.post_init

    async def _combined_pi(app):
        if old_pi:
            await old_pi(app)
        await _setup_menu_only(app)

    application.post_init = _combined_pi
