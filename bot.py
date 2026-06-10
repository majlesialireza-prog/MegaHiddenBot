#!/usr/bin/env python3
"""
ربات مافیا برای تلگرام
راهنما: گرداننده بازی رو از گروه مدیریت می‌کنه، ربات نقش‌ها رو خصوصی می‌فرسته
"""

import logging
import random
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# توکن ربات رو اینجا بذار
import os
BOT_TOKEN = os.environ.get("8605201955:AAEKxY2LpuhWcQNbjPzCd4bxUgMrO5F3nTI")
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# نقش‌های پیش‌فرض - هر نقش جدیدی رو می‌تونی اضافه کنی
# ─────────────────────────────────────────────
DEFAULT_ROLES = {
    # ── تیم مافیا ──
    "godfather": {
        "name": "پدرخوانده",
        "team": "mafia",
        "emoji": "🎩",
        "description": "رهبر مافیاست. شب یه نفر رو حذف می‌کنه. اگه کارآگاه بهش نگاه کنه مثل شهروند دیده می‌شه.",
        "night_action": True,
        "action_label": "حذف کردن",
    },
    "mafia": {
        "name": "مافیا",
        "team": "mafia",
        "emoji": "🔫",
        "description": "عضو تیم مافیاست. شب با بقیه مافیا هماهنگ می‌کنه.",
        "night_action": True,
        "action_label": "هدف گرفتن",
    },
    # ── تیم شهروند ──
    "citizen": {
        "name": "شهروند",
        "team": "citizen",
        "emoji": "👤",
        "description": "شهروند عادی. روز رای می‌ده.",
        "night_action": False,
        "action_label": None,
    },
    "detective": {
        "name": "کارآگاه",
        "team": "citizen",
        "emoji": "🔍",
        "description": "هر شب هویت یه نفر رو بررسی می‌کنه.",
        "night_action": True,
        "action_label": "بررسی کردن",
    },
    "doctor": {
        "name": "دکتر",
        "team": "citizen",
        "emoji": "💊",
        "description": "هر شب یه نفر رو نجات می‌ده (می‌تونه خودش رو هم نجات بده).",
        "night_action": True,
        "action_label": "نجات دادن",
    },
    "sniper": {
        "name": "تک‌تیرانداز",
        "team": "citizen",
        "emoji": "🎯",
        "description": "می‌تونه یه بار در کل بازی شلیک کنه. اگه هدف مافیا باشه کار تموم می‌شه، اگه نه خودش حذف می‌شه.",
        "night_action": True,
        "action_label": "شلیک کردن",
    },
}

# ─────────────────────────────────────────────
# ذخیره‌سازی وضعیت بازی‌ها
# ─────────────────────────────────────────────
# ساختار: { chat_id: GameState }
games = {}


class GameState:
    def __init__(self, chat_id: int, host_id: int):
        self.chat_id = chat_id
        self.host_id = host_id
        self.phase = "lobby"  # lobby | night | day | ended
        self.players = {}  # { user_id: {"name": str, "role": str, "alive": bool} }
        self.roles_pool = []  # لیست نقش‌هایی که گرداننده انتخاب کرده
        self.day_number = 0
        self.custom_roles = {}  # نقش‌های سفارشی اضافه‌شده توسط گرداننده
        self.night_actions = {}  # { user_id: target_id }

    def all_roles(self):
        return {**DEFAULT_ROLES, **self.custom_roles}

    def alive_players(self):
        return {uid: p for uid, p in self.players.items() if p["alive"]}


# ─────────────────────────────────────────────
# دستورات
# ─────────────────────────────────────────────

async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎭 *ربات مافیا*\n\n"
        "دستورات گرداننده:\n"
        "/newgame - شروع بازی جدید\n"
        "/addrole - اضافه کردن نقش سفارشی\n"
        "/setroles - تنظیم نقش‌های این دور\n"
        "/startgame - شروع بازی و ارسال نقش‌ها\n"
        "/night - شروع فاز شب\n"
        "/day - شروع فاز روز\n"
        "/eliminate - حذف بازیکن\n"
        "/status - وضعیت بازی\n"
        "/endgame - پایان بازی",
        parse_mode="Markdown",
    )


async def new_game(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user

    if update.effective_chat.type == "private":
        await update.message.reply_text("❌ این دستور باید توی گروه استفاده بشه.")
        return

    games[chat_id] = GameState(chat_id, user.id)
    await update.message.reply_text(
        f"🎮 بازی جدید مافیا توسط {user.first_name} شروع شد!\n\n"
        "بازیکن‌ها با /join وارد بازی می‌شن.\n"
        f"گرداننده: {user.first_name}\n\n"
        "وقتی همه وارد شدن، گرداننده با /setroles نقش‌ها رو تنظیم می‌کنه."
    )


async def join(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user

    if chat_id not in games:
        await update.message.reply_text("❌ هنوز بازی‌ای شروع نشده. گرداننده باید /newgame بزنه.")
        return

    game = games[chat_id]
    if game.phase != "lobby":
        await update.message.reply_text("❌ بازی شروع شده و دیگه نمی‌شه وارد شد.")
        return

    if user.id in game.players:
        await update.message.reply_text(f"{user.first_name}، قبلاً وارد بازی شدی! ✅")
        return

    game.players[user.id] = {"name": user.first_name, "role": None, "alive": True}
    count = len(game.players)
    await update.message.reply_text(
        f"✅ {user.first_name} وارد بازی شد! ({count} نفر)"
    )


async def set_roles(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user

    if chat_id not in games:
        await update.message.reply_text("❌ بازی‌ای پیدا نشد.")
        return

    game = games[chat_id]
    if user.id != game.host_id:
        await update.message.reply_text("❌ فقط گرداننده می‌تونه نقش‌ها رو تنظیم کنه.")
        return

    all_roles = game.all_roles()
    keyboard = []
    for role_id, role in all_roles.items():
        count = game.roles_pool.count(role_id)
        keyboard.append([
            InlineKeyboardButton(
                f"{role['emoji']} {role['name']} ({count}x)",
                callback_data=f"role_info_{role_id}"
            ),
            InlineKeyboardButton("➕", callback_data=f"role_add_{role_id}"),
            InlineKeyboardButton("➖", callback_data=f"role_remove_{role_id}"),
        ])

    keyboard.append([InlineKeyboardButton("✅ تایید نقش‌ها", callback_data="roles_confirm")])

    player_count = len(game.players)
    role_count = len(game.roles_pool)

    await update.message.reply_text(
        f"🃏 *تنظیم نقش‌ها*\n"
        f"تعداد بازیکن: {player_count}\n"
        f"تعداد نقش انتخابی: {role_count}\n\n"
        "نقش‌ها رو انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown",
    )


async def role_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    chat_id = query.message.chat_id
    user = query.from_user

    if chat_id not in games:
        return

    game = games[chat_id]
    if user.id != game.host_id:
        await query.answer("فقط گرداننده می‌تونه نقش‌ها رو تغییر بده.", show_alert=True)
        return

    data = query.data
    all_roles = game.all_roles()

    if data.startswith("role_add_"):
        role_id = data[len("role_add_"):]
        game.roles_pool.append(role_id)

    elif data.startswith("role_remove_"):
        role_id = data[len("role_remove_"):]
        if role_id in game.roles_pool:
            game.roles_pool.remove(role_id)

    elif data.startswith("role_info_"):
        role_id = data[len("role_info_"):]
        role = all_roles.get(role_id)
        if role:
            await query.answer(
                f"{role['emoji']} {role['name']}\nتیم: {'مافیا' if role['team'] == 'mafia' else 'شهروند'}\n{role['description']}",
                show_alert=True
            )
        return

    elif data == "roles_confirm":
        player_count = len(game.players)
        role_count = len(game.roles_pool)
        if role_count != player_count:
            await query.answer(
                f"❌ تعداد نقش‌ها ({role_count}) با تعداد بازیکن‌ها ({player_count}) برابر نیست!",
                show_alert=True
            )
            return
        await query.edit_message_text(
            f"✅ {role_count} نقش تنظیم شد!\n"
            "حالا گرداننده با /startgame بازی رو شروع می‌کنه."
        )
        return

    # آپدیت کیبورد
    keyboard = []
    for role_id, role in all_roles.items():
        count = game.roles_pool.count(role_id)
        keyboard.append([
            InlineKeyboardButton(
                f"{role['emoji']} {role['name']} ({count}x)",
                callback_data=f"role_info_{role_id}"
            ),
            InlineKeyboardButton("➕", callback_data=f"role_add_{role_id}"),
            InlineKeyboardButton("➖", callback_data=f"role_remove_{role_id}"),
        ])
    keyboard.append([InlineKeyboardButton("✅ تایید نقش‌ها", callback_data="roles_confirm")])

    player_count = len(game.players)
    role_count = len(game.roles_pool)

    await query.edit_message_text(
        f"🃏 *تنظیم نقش‌ها*\n"
        f"تعداد بازیکن: {player_count}\n"
        f"تعداد نقش انتخابی: {role_count}\n\n"
        "نقش‌ها رو انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown",
    )


async def start_game(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user

    if chat_id not in games:
        await update.message.reply_text("❌ بازی‌ای پیدا نشد.")
        return

    game = games[chat_id]
    if user.id != game.host_id:
        await update.message.reply_text("❌ فقط گرداننده می‌تونه بازی رو شروع کنه.")
        return

    if len(game.players) < 3:
        await update.message.reply_text("❌ حداقل ۳ نفر لازمه.")
        return

    if len(game.roles_pool) != len(game.players):
        await update.message.reply_text(
            f"❌ تعداد نقش‌ها ({len(game.roles_pool)}) با تعداد بازیکن‌ها ({len(game.players)}) برابر نیست!\n"
            "با /setroles نقش‌ها رو تنظیم کن."
        )
        return

    # تخصیص تصادفی نقش‌ها
    shuffled_roles = game.roles_pool.copy()
    random.shuffle(shuffled_roles)

    all_roles = game.all_roles()
    failed_sends = []

    for (uid, player), role_id in zip(game.players.items(), shuffled_roles):
        player["role"] = role_id
        role = all_roles[role_id]
        try:
            await ctx.bot.send_message(
                chat_id=uid,
                text=(
                    f"🎭 *نقش تو در بازی مافیا:*\n\n"
                    f"{role['emoji']} *{role['name']}*\n"
                    f"تیم: {'🔴 مافیا' if role['team'] == 'mafia' else '🔵 شهروند'}\n\n"
                    f"{role['description']}"
                ),
                parse_mode="Markdown",
            )
        except Exception:
            failed_sends.append(player["name"])

    game.phase = "day"
    game.day_number = 1

    msg = (
        f"🎮 *بازی مافیا شروع شد!*\n\n"
        f"👥 بازیکن‌ها ({len(game.players)} نفر):\n"
    )
    for p in game.players.values():
        msg += f"• {p['name']}\n"

    msg += "\nنقش‌ها خصوصی فرستاده شد ✅"

    if failed_sends:
        msg += f"\n\n⚠️ ارسال نقش به این بازیکن‌ها ناموفق بود (باید اول به ربات پیام بدن):\n"
        msg += "\n".join(f"• {n}" for n in failed_sends)

    await update.message.reply_text(msg, parse_mode="Markdown")


async def night(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user

    if chat_id not in games:
        return
    game = games[chat_id]
    if user.id != game.host_id:
        return

    game.phase = "night"
    game.night_actions = {}
    alive = game.alive_players()
    all_roles = game.all_roles()

    await update.message.reply_text(
        f"🌙 *شب {game.day_number} فرا رسید*\n\n"
        "همه چشماشون رو ببندن 👁️\n"
        "بازیکن‌هایی که اکشن شبانه دارن پیام خصوصی دریافت می‌کنن.",
        parse_mode="Markdown",
    )

    # ارسال اکشن به بازیکن‌های دارای اکشن شبانه
    for uid, player in alive.items():
        role_id = player["role"]
        role = all_roles.get(role_id)
        if not role or not role.get("night_action"):
            continue

        # ساخت لیست هدف‌ها
        targets = [(tid, p) for tid, p in alive.items() if tid != uid]
        if not targets:
            continue

        keyboard = []
        for tid, tp in targets:
            keyboard.append([
                InlineKeyboardButton(
                    tp["name"],
                    callback_data=f"nightaction_{uid}_{tid}"
                )
            ])

        try:
            await ctx.bot.send_message(
                chat_id=uid,
                text=f"🌙 *شب {game.day_number}*\n\n"
                     f"{role['emoji']} {role['action_label']} کی رو می‌خوای؟",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode="Markdown",
            )
        except Exception:
            pass


async def night_action_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    data = query.data  # nightaction_{actor_id}_{target_id}
    parts = data.split("_")
    if len(parts) != 3:
        return

    actor_id = int(parts[1])
    target_id = int(parts[2])

    # پیدا کردن بازی مربوطه
    game = None
    for g in games.values():
        if actor_id in g.players:
            game = g
            break

    if not game or game.phase != "night":
        return

    game.night_actions[actor_id] = target_id
    target_name = game.players.get(target_id, {}).get("name", "؟")

    await query.edit_message_text(
        f"✅ اکشن ثبت شد: *{target_name}* انتخاب شد.\n"
        "منتظر پایان شب باش.",
        parse_mode="Markdown",
    )

    # اطلاع به گرداننده
    all_roles = game.all_roles()
    actor = game.players.get(actor_id, {})
    role = all_roles.get(actor.get("role", ""), {})
    try:
        await ctx.bot.send_message(
            chat_id=game.host_id,
            text=f"🔔 *اکشن شب:*\n{actor.get('name')} ({role.get('name','')}) → {target_name}",
            parse_mode="Markdown",
        )
    except Exception:
        pass


async def day_phase(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user

    if chat_id not in games:
        return
    game = games[chat_id]
    if user.id != game.host_id:
        return

    game.phase = "day"
    game.day_number += 1
    alive_count = len(game.alive_players())

    await update.message.reply_text(
        f"☀️ *روز {game.day_number} شروع شد*\n\n"
        f"👥 بازیکن‌های زنده: {alive_count} نفر\n\n"
        "بحث کنید و رای بدید! گرداننده با /eliminate [نام] کسی رو حذف می‌کنه.",
        parse_mode="Markdown",
    )


async def eliminate(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user

    if chat_id not in games:
        return
    game = games[chat_id]
    if user.id != game.host_id:
        await update.message.reply_text("❌ فقط گرداننده می‌تونه حذف کنه.")
        return

    if not ctx.args:
        await update.message.reply_text("استفاده: /eliminate [نام بازیکن]")
        return

    target_name = " ".join(ctx.args)
    target_id = None
    for uid, p in game.players.items():
        if p["name"].lower() == target_name.lower() and p["alive"]:
            target_id = uid
            break

    if not target_id:
        alive_names = [p["name"] for p in game.alive_players().values()]
        await update.message.reply_text(
            f"❌ بازیکن '{target_name}' پیدا نشد.\n"
            f"بازیکن‌های زنده: {', '.join(alive_names)}"
        )
        return

    game.players[target_id]["alive"] = False
    all_roles = game.all_roles()
    role = all_roles.get(game.players[target_id]["role"], {})

    await update.message.reply_text(
        f"💀 *{target_name}* از بازی حذف شد!\n"
        f"نقشش: {role.get('emoji','')} {role.get('name','؟')} "
        f"({'مافیا' if role.get('team') == 'mafia' else 'شهروند'})",
        parse_mode="Markdown",
    )

    # چک پایان بازی
    alive = game.alive_players()
    mafia_count = sum(1 for p in alive.values() if game.all_roles().get(p["role"], {}).get("team") == "mafia")
    citizen_count = len(alive) - mafia_count

    if mafia_count == 0:
        await update.message.reply_text("🎉 *شهروندها بردن!* همه مافیاها حذف شدن.", parse_mode="Markdown")
        game.phase = "ended"
    elif mafia_count >= citizen_count:
        await update.message.reply_text("😈 *مافیا برد!* تعداد مافیا از شهروند بیشتر شد.", parse_mode="Markdown")
        game.phase = "ended"


async def status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id not in games:
        await update.message.reply_text("❌ بازی‌ای در جریان نیست.")
        return

    game = games[chat_id]
    alive = game.alive_players()
    dead = {uid: p for uid, p in game.players.items() if not p["alive"]}

    msg = f"📊 *وضعیت بازی - {'شب' if game.phase == 'night' else 'روز'} {game.day_number}*\n\n"
    msg += f"✅ زنده ({len(alive)} نفر):\n"
    for p in alive.values():
        msg += f"  • {p['name']}\n"

    if dead:
        all_roles = game.all_roles()
        msg += f"\n💀 حذف‌شده ({len(dead)} نفر):\n"
        for p in dead.values():
            role = all_roles.get(p["role"], {})
            msg += f"  • {p['name']} ({role.get('emoji','')} {role.get('name','؟')})\n"

    await update.message.reply_text(msg, parse_mode="Markdown")


async def add_role(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """
    اضافه کردن نقش سفارشی
    استفاده: /addrole id|نام|تیم|توضیح|اکشن_شبانه|برچسب_اکشن
    مثال: /addrole witch|جادوگر|citizen|می‌تونه یه بار نجات بده|true|نجات دادن
    """
    chat_id = update.effective_chat.id
    user = update.effective_user

    if chat_id not in games:
        await update.message.reply_text("❌ بازی‌ای پیدا نشد.")
        return

    game = games[chat_id]
    if user.id != game.host_id:
        await update.message.reply_text("❌ فقط گرداننده می‌تونه نقش اضافه کنه.")
        return

    if not ctx.args:
        await update.message.reply_text(
            "فرمت:\n`/addrole id|نام|تیم|توضیح|اکشن_شبانه|برچسب_اکشن`\n\n"
            "مثال:\n`/addrole witch|جادوگر|citizen|یه بار نجات می‌ده|true|نجات دادن`\n\n"
            "تیم: mafia یا citizen",
            parse_mode="Markdown"
        )
        return

    parts = " ".join(ctx.args).split("|")
    if len(parts) < 4:
        await update.message.reply_text("❌ فرمت اشتباهه. حداقل ۴ بخش لازمه: id|نام|تیم|توضیح")
        return

    role_id = parts[0].strip()
    name = parts[1].strip()
    team = parts[2].strip()
    description = parts[3].strip()
    night_action = len(parts) > 4 and parts[4].strip().lower() == "true"
    action_label = parts[5].strip() if len(parts) > 5 else None

    if team not in ("mafia", "citizen"):
        await update.message.reply_text("❌ تیم باید mafia یا citizen باشه.")
        return

    game.custom_roles[role_id] = {
        "name": name,
        "team": team,
        "emoji": "⭐",
        "description": description,
        "night_action": night_action,
        "action_label": action_label,
    }

    await update.message.reply_text(
        f"✅ نقش *{name}* اضافه شد!\n"
        f"تیم: {'مافیا' if team == 'mafia' else 'شهروند'}\n"
        f"اکشن شبانه: {'دارد' if night_action else 'ندارد'}",
        parse_mode="Markdown"
    )


async def end_game(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user = update.effective_user

    if chat_id not in games:
        return
    game = games[chat_id]
    if user.id != game.host_id:
        return

    # نمایش نقش‌های همه
    all_roles = game.all_roles()
    msg = "🏁 *بازی پایان یافت!*\n\nنقش همه بازیکن‌ها:\n"
    for p in game.players.values():
        role = all_roles.get(p["role"], {})
        status_icon = "✅" if p["alive"] else "💀"
        msg += f"{status_icon} {p['name']}: {role.get('emoji','')} {role.get('name','؟')}\n"

    del games[chat_id]
    await update.message.reply_text(msg, parse_mode="Markdown")


# ─────────────────────────────────────────────
# اجرای ربات
# ─────────────────────────────────────────────

def main():
    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("newgame", new_game))
    app.add_handler(CommandHandler("join", join))
    app.add_handler(CommandHandler("setroles", set_roles))
    app.add_handler(CommandHandler("startgame", start_game))
    app.add_handler(CommandHandler("night", night))
    app.add_handler(CommandHandler("day", day_phase))
    app.add_handler(CommandHandler("eliminate", eliminate))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("addrole", add_role))
    app.add_handler(CommandHandler("endgame", end_game))

    app.add_handler(CallbackQueryHandler(role_callback, pattern="^role_"))
    app.add_handler(CallbackQueryHandler(role_callback, pattern="^roles_confirm"))
    app.add_handler(CallbackQueryHandler(night_action_callback, pattern="^nightaction_"))

    print("🤖 ربات مافیا در حال اجراست...")
    app.run_polling()


if __name__ == "__main__":
    main()
