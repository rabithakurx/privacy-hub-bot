from html import escape
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ApplicationHandlerStop, CommandHandler, ContextTypes


def _sc(text: str) -> str:
    src = "abcdefghijklmnopqrstuvwxyz"
    dst = "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ"
    tbl = str.maketrans(src, dst)
    return text.lower().translate(tbl)


HELP_HTML = (
    f"<b>{escape(_sc('privacy hub — command menu'))}</b>\n"
    f"<blockquote>"
    f"<b>{escape(_sc('chat & rank'))}</b>\n"
    f"• <code>/chat</code> — {_sc('top chatters leaderboard')}\n"
    f"• <code>/rank me</code> — {_sc('your rank & total chats')}\n"
    f"• <code>/rank all</code> — {_sc('all members chat count')}\n\n"
    f"<b>{escape(_sc('non-admin mod & muter'))}</b>\n"
    f"• <code>/mod</code> / <code>/unmod</code> — {_sc('grant or remove mod power')}\n"
    f"• <code>/muter</code> / <code>/unmuter</code> — {_sc('grant or remove muter power')}\n"
    f"• <code>.ban</code> / <code>.unban</code> — {_sc('mod only (no admin needed)')}\n"
    f"• <code>.mute</code> / <code>.unmute</code> / <code>.warn</code> — {_sc('mod & muter')}\n\n"
    f"<b>{escape(_sc('admin levels (owner)'))}</b>\n"
    f"• <code>/padmin 0</code> — {_sc('speak permission title only')}\n"
    f"• <code>/padmin 1</code> — {_sc('delete messages only')}\n"
    f"• <code>/padmin 2</code> — {_sc('all except ban, info & add admins')}\n"
    f"• <code>/padmin 3</code> — {_sc('all except info & add admins')}\n"
    f"• <code>/padmin 4</code> — {_sc('all except add admins')}\n"
    f"• <code>/padmin 5</code> — {_sc('full admin powers')}\n\n"
    f"<b>{escape(_sc('global security & games'))}</b>\n"
    f"• <code>/pban</code> / <code>/unpban</code> / <code>/pbanlist</code> — {_sc('global ban')}\n"
    f"• <code>/royal</code> / <code>/join</code> / <code>/fstart</code> — {_sc('royal match')}\n"
    f"• <code>/proofroyal</code> — {_sc('official pdf proof')}\n"
    f"• <code>/update</code> — {_sc('latest bot updates')}"
    f"</blockquote>\n"
    f"<i>{escape(_sc('created by @rabithakurx'))}</i>"
)


async def cmd_helpme(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        raise ApplicationHandlerStop
    await update.message.reply_text(
        HELP_HTML,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )
    raise ApplicationHandlerStop


def register_help_override(application) -> None:
    application.add_handler(CommandHandler("helpme", cmd_helpme), group=-2)
