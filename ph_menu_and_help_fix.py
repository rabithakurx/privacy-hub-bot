import os
from html import escape
from telegram import (
    BotCommand,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
    BotCommandScopeDefault,
    MenuButtonCommands,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import ApplicationHandlerStop, CommandHandler, ContextTypes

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


NORMAL_HELP_HTML = (
    _quote(
        "Royal Tournament",
        f"• <code>/royal</code> — {escape(_sc('start royal match'))}\n"
        f"• <code>/fstart</code> — {escape(_sc('force start skip 30s delay'))}\n"
        f"• <code>/closeroyal</code> — {escape(_sc('close active royal match'))}\n"
        f"• <code>/proofroyal</code> — {escape(_sc('view royal logs with ph codes'))}\n"
        f"• <code>/proofroyal 1</code> — {escape(_sc('download latest royal audit pdf'))}",
    )
    + "\n"
    + _quote(
        "Gw Royal Tournament",
        f"• <code>/gwroyal</code> — {escape(_sc('start giveaway royal match'))}\n"
        f"• <code>/proofgw</code> — {escape(_sc('view gw royal logs with ph codes'))}\n"
        f"• <code>/proofgw 1</code> — {escape(_sc('download latest gw royal pdf'))}",
    )
    + "\n"
    + _quote(
        "Verify And Pdf Audit",
        f"• <code>/verify PH-69XGH</code> — {escape(_sc('get full match pdf proof'))}\n"
        f"• <code>/update</code> — {escape(_sc('latest bot updates'))}",
    )
)

OWNER_EXTRA_HELP_HTML = "\n" + _quote(
    "Owner Admin And Mod Controls",
    f"• <code>/pmod</code> / <code>/punmod</code> — {escape(_sc('grant or remove mod power'))}\n"
    f"• <code>/pmuter</code> / <code>/punmuter</code> — {escape(_sc('grant or remove muter power'))}\n"
    f"• <code>.pban</code> / <code>.punban</code> / <code>.pmute</code> / <code>.punmute</code> / <code>.pwarn</code>\n"
    f"• <code>/padmin @username 0-5</code> — {escape(_sc('set telegram admin level'))}\n"
    f"• <code>/pban</code> / <code>/unpban</code> / <code>/pbanlist</code> — {escape(_sc('global ban'))}\n"
    f"• <code>/chatrank</code> / <code>/rank me</code> / <code>/rank all</code> — {escape(_sc('chat ranking'))}",
)


async def cmd_helpme_scoped(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    u = update.effective_user
    is_owner = bool(u and int(u.id) == OWNER_ID)
    text = NORMAL_HELP_HTML + (OWNER_EXTRA_HELP_HTML if is_owner else "")
    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )
    raise ApplicationHandlerStop


async def setup_scoped_menu(application) -> None:
    # 1. Normal Users Menu (No /admin, No Owner Commands, WITH /start!)
    normal_cmds = [
        BotCommand("start", "Start the bot"),
        BotCommand("helpme", "Royal & GW guide"),
        BotCommand("royal", "Start Royal tournament"),
        BotCommand("gwroyal", "Start GW Royal match"),
        BotCommand("proofroyal", "Royal logs & PDF audit"),
        BotCommand("proofgw", "GW Royal logs & PDF audit"),
        BotCommand("verify", "Verify PH code PDF"),
        BotCommand("update", "Bot updates changelog"),
    ]
    # 2. Owner-Only Menu (Shows extra owner/mod/admin commands only in your DM)
    owner_cmds = normal_cmds + [
        BotCommand("admin", "Owner DM panel"),
        BotCommand("pmod", "Grant mod power"),
        BotCommand("pmuter", "Grant muter power"),
        BotCommand("padmin", "Set admin level 0-5"),
        BotCommand("pban", "Global ban across groups"),
    ]
    try:
        await application.bot.set_my_commands(normal_cmds, scope=BotCommandScopeDefault())
        await application.bot.set_my_commands(normal_cmds, scope=BotCommandScopeAllPrivateChats())
        await application.bot.set_my_commands(owner_cmds, scope=BotCommandScopeChat(chat_id=OWNER_ID))
        await application.bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    except Exception:
        pass


def register_menu_and_help_fix(application) -> None:
    application.add_handler(CommandHandler(["helpme", "help"], cmd_helpme_scoped), group=-10)
    old_post_init = application.post_init

    async def _combined_post_init(app):
        if old_post_init:
            await old_post_init(app)
        await setup_scoped_menu(app)

    application.post_init = _combined_post_init
