import asyncio
import html
import logging
import os
import random
import sqlite3
from datetime import datetime, timezone
from typing import Optional

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.client.default import DefaultBotProperties


# -------------------- CONFIG --------------------

BOT_TOKEN = os.getenv("9154607070:AAGQMa380LqPrJxq26X4in3LvkvsqF1NW_8", "9154607070:AAGQMa380LqPrJxq26X4in3LvkvsqF1NW_8")
OWNER_IDS = {
    int(x.strip())
    for x in os.getenv("OWNER_IDS", "8900000395").split(",")
    if x.strip().isdigit()
}

STAFF_CHANNEL_ID = int(os.getenv("STAFF_CHANNEL_ID", "-1006089339891"))
ARCHIVE_CHANNEL_ID = int(os.getenv("ARCHIVE_CHANNEL_ID", "-1005907431198"))
DOCS_CHANNEL_ID = int(os.getenv("DOCS_CHANNEL_ID", "-1005862867379"))

GROUP_IDS = {
    int(x.strip())
    for x in os.getenv("GROUP_IDS", "").split(",")
    if x.strip().lstrip("-").isdigit()
}
DB_PATH = os.getenv("DB_PATH", "vg_bot.sqlite3")

RANKS = {
    0: "Active",
    1: "Mod",
    2: "Mod",
    3: "Admin",
    4: "Zam CEO",
    5: "VG CEO",
}


# -------------------- DATABASE --------------------

db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row
db.execute("PRAGMA journal_mode=WAL")
db.executescript("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    full_name TEXT,
    rank INTEGER NOT NULL DEFAULT 0,
    joined_at TEXT,
    messages INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS group_members (
    group_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    joined_at TEXT,
    PRIMARY KEY (group_id, user_id)
);
CREATE TABLE IF NOT EXISTS staff_records (
    username TEXT PRIMARY KEY COLLATE NOCASE,
    full_name TEXT NOT NULL,
    rank INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL
);
""")
db.commit()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_user(user_id: int, username: Optional[str], full_name: str):
    db.execute(
        """INSERT INTO users(user_id, username, full_name)
           VALUES (?, ?, ?)
           ON CONFLICT(user_id) DO UPDATE SET
             username=excluded.username, full_name=excluded.full_name""",
        (user_id, username, full_name),
    )
    db.commit()


def get_user(user_id: int):
    return db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()


def rank_label(rank: int) -> str:
    return f"{RANKS.get(rank, 'Unknown')} [{rank}]"


def display_user(row, include_rank: bool = True) -> str:
    if row["username"]:
        name = f"@{html.escape(row['username'])}"
    else:
        name = html.escape(row["full_name"] or str(row["user_id"]))
    if include_rank and "rank" in row.keys():
        name += f" — <b>{rank_label(row['rank'])}</b>"
    return name


def can_manage_ranks(user_id: int) -> bool:
    if is_owner(user_id):
        return True
    row = get_user(user_id)
    return bool(row and row["rank"] >= 4)


def can_manage_target(actor_id: int, target_rank: int, new_rank: int) -> bool:
    if is_owner(actor_id):
        return True
    actor = get_user(actor_id)
    # Rank 4 can manage ranks 0-3; rank 5 can manage ranks 0-4.
    return bool(actor and actor["rank"] >= 4 and target_rank < actor["rank"] and new_rank < actor["rank"])


async def apply_telegram_rank(chat_id: int, user_id: int, rank: int):
    """Apply Telegram admin status. Ranks 1-5 receive only can_manage_chat."""
    is_admin = rank > 0
    await bot.promote_chat_member(
        chat_id=chat_id,
        user_id=user_id,
        can_manage_chat=is_admin,
        can_delete_messages=False,
        can_manage_video_chats=False,
        can_restrict_members=False,
        can_promote_members=False,
        can_change_info=False,
        can_invite_users=False,
        can_pin_messages=False,
        can_post_messages=False,
        can_edit_messages=False,
        can_post_stories=False,
        can_edit_stories=False,
        can_delete_stories=False,
        can_manage_topics=False,
    )
    if is_admin:
        await bot.set_chat_administrator_custom_title(
            chat_id=chat_id,
            user_id=user_id,
            custom_title=rank_label(rank),
        )


def is_owner(user_id: int) -> bool:
    return user_id in OWNER_IDS


def allowed_group(message: Message) -> bool:
    return message.chat.type in ("group", "supergroup") and (
        not GROUP_IDS or message.chat.id in GROUP_IDS
    )


# -------------------- BOT / FSM --------------------

bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()


class StaffFlow(StatesGroup):
    add_name = State()
    add_username = State()
    delete_person = State()
    warning_person = State()
    warning_text = State()
    announcement_person = State()
    announcement_text = State()


class ChannelFlow(StatesGroup):
    archive_text = State()
    archive_file = State()
    docs_text = State()
    docs_file = State()


def kb(rows):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=data) for label, data in row]
            for row in rows
        ]
    )


def main_channels_kb():
    return kb([
        [("VG | Список персонала", "channel:staff")],
        [("VG | Архивация", "channel:archive")],
        [("VG | Документация", "channel:docs")],
    ])


def staff_kb():
    return kb([
        [("Добавить члена персонала", "staff:add")],
        [("Удалить члена персонала", "staff:delete")],
        [("Выдать предупреждение", "staff:warning")],
        [("Сделать объявление для члена персонала", "staff:announce")],
        [("⬅️ К выбору канала", "back:channels")],
    ])


def archive_kb():
    return kb([
        [("Отправить файл", "archive:file"), ("Отправить текст", "archive:text")],
        [("⬅️ К выбору канала", "back:channels")],
    ])


def docs_kb():
    return kb([
        [("Отправить Файл Документ", "docs:file"), ("Отправить текст", "docs:text")],
        [("⬅️ К выбору канала", "back:channels")],
    ])


async def private_owner_check(message: Message) -> bool:
    if message.chat.type != "private" or not is_owner(message.from_user.id):
        await message.answer("У вас нет доступа к панели управления.")
        return False
    return True


# Accept both the requested typo /acitve and the likely intended /active.
@dp.message(Command("active", "acitve"))
async def active_panel(message: Message, state: FSMContext):
    if not await private_owner_check(message):
        return
    await state.clear()
    await message.answer("Выберите канал, с которым хотите работать:", reply_markup=main_channels_kb())


@dp.callback_query(F.data == "back:channels")
async def back_channels(call: CallbackQuery, state: FSMContext):
    if not is_owner(call.from_user.id):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    await call.message.edit_text("Выберите канал:", reply_markup=main_channels_kb())
    await call.answer()


@dp.callback_query(F.data.startswith("channel:"))
async def choose_channel(call: CallbackQuery, state: FSMContext):
    if not is_owner(call.from_user.id):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    channel = call.data.split(":", 1)[1]
    if channel == "staff":
        await call.message.edit_text("Управление каналом «VG | Список персонала»:",
                                     reply_markup=staff_kb())
    elif channel == "archive":
        await call.message.edit_text("Что отправить в «VG | Архивация»?",
                                     reply_markup=archive_kb())
    elif channel == "docs":
        await call.message.edit_text("Что отправить в «VG | Документация»?",
                                     reply_markup=docs_kb())
    await call.answer()


# -------------------- STAFF CHANNEL --------------------

@dp.callback_query(F.data == "staff:add")
async def staff_add_start(call: CallbackQuery, state: FSMContext):
    if not is_owner(call.from_user.id):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(StaffFlow.add_name)
    await call.message.answer("Введите имя нового члена персонала:")
    await call.answer()


@dp.message(StaffFlow.add_name)
async def staff_add_name(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        return
    name = message.text.strip() if message.text else ""
    if not name:
        await message.answer("Имя должно быть текстом. Попробуйте ещё раз.")
        return
    await state.update_data(staff_name=name)
    await state.set_state(StaffFlow.add_username)
    await message.answer("Введите юзернейм (например, @username):")


@dp.message(StaffFlow.add_username)
async def staff_add_username(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        return
    username = (message.text or "").strip().lstrip("@")
    if not username or " " in username:
        await message.answer("Введите корректный юзернейм без пробелов.")
        return
    data = await state.get_data()
    text = (
        " <b>❗Внимание, у нас новый сотрудник!</b>\n\n"
        f"• Имя: {html.escape(data['staff_name'])}\n"
        f"•  Юзернейм: @{html.escape(username)}\n"
        f"• Ранг: <b>{rank_label(0)}</b>"
    )
    db.execute(
        """INSERT INTO staff_records(username, full_name, rank, added_at)
           VALUES (?, ?, 0, ?)
           ON CONFLICT(username) DO UPDATE SET full_name=excluded.full_name""",
        (username, data['staff_name'], now_iso()),
    )
    db.commit()
    await bot.send_message(STAFF_CHANNEL_ID, text)
    await state.clear()
    await message.answer("Готово! Информация отправлена в канал.")


@dp.callback_query(F.data == "staff:delete")
async def staff_delete_start(call: CallbackQuery, state: FSMContext):
    if not is_owner(call.from_user.id):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(StaffFlow.delete_person)
    await call.message.answer("Укажите имя или @юзернейм сотрудника, которого нужно удалить:")
    await call.answer()


@dp.message(StaffFlow.delete_person)
async def staff_delete_finish(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        return
    person = html.escape((message.text or "").strip())
    if not person:
        await message.answer("Введите имя или юзернейм.")
        return
    clean_person = (message.text or "").strip().lstrip("@")
    db.execute(
        "DELETE FROM staff_records WHERE username=? COLLATE NOCASE OR full_name=? COLLATE NOCASE",
        (clean_person, clean_person),
    )
    db.commit()
    await bot.send_message(
        STAFF_CHANNEL_ID,
        f"🔴 <b>Изменение в составе персонала</b>\n\n"
        f"Член персонала {person} удалён из списка.",
    )
    await state.clear()
    await message.answer("Уведомление об удалении отправлено в канал.")


@dp.callback_query(F.data == "staff:warning")
async def staff_warning_start(call: CallbackQuery, state: FSMContext):
    if not is_owner(call.from_user.id):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(StaffFlow.warning_person)
    await call.message.answer("Кому выдать предупреждение? Укажите имя или @юзернейм:")
    await call.answer()


@dp.message(StaffFlow.warning_person)
async def staff_warning_person(message: Message, state: FSMContext):
    await state.update_data(person=(message.text or "").strip())
    await state.set_state(StaffFlow.warning_text)
    await message.answer("Введите причину/текст предупреждения:")


@dp.message(StaffFlow.warning_text)
async def staff_warning_text(message: Message, state: FSMContext):
    data = await state.get_data()
    person = html.escape(data.get("person", ""))
    reason = html.escape((message.text or "").strip())
    if not reason:
        await message.answer("Текст предупреждения не может быть пустым.")
        return
    await bot.send_message(
        STAFF_CHANNEL_ID,
        f"⚠️ <b>Предупреждение сотруднику</b>\n\n"
        f"👤 Сотрудник: {person}\n📝 Причина: {reason}",
    )
    await state.clear()
    await message.answer("Предупреждение опубликовано.")


@dp.callback_query(F.data == "staff:announce")
async def staff_announce_start(call: CallbackQuery, state: FSMContext):
    if not is_owner(call.from_user.id):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(StaffFlow.announcement_person)
    await call.message.answer("Для кого объявление? Укажите имя или @юзернейм:")
    await call.answer()


@dp.message(StaffFlow.announcement_person)
async def staff_announce_person(message: Message, state: FSMContext):
    await state.update_data(person=(message.text or "").strip())
    await state.set_state(StaffFlow.announcement_text)
    await message.answer("Введите текст объявления:")


@dp.message(StaffFlow.announcement_text)
async def staff_announce_text(message: Message, state: FSMContext):
    data = await state.get_data()
    person = html.escape(data.get("person", ""))
    body = html.escape((message.text or "").strip())
    if not body:
        await message.answer("Текст не может быть пустым.")
        return
    await bot.send_message(
        STAFF_CHANNEL_ID,
        f"📢 <b>Объявление для члена персонала</b>\n\n"
        f"👤 Кому: {person}\n\n{body}",
    )
    await state.clear()
    await message.answer("Объявление опубликовано.")


# -------------------- ARCHIVE / DOCUMENTATION --------------------

@dp.callback_query(F.data == "archive:text")
async def archive_text_start(call: CallbackQuery, state: FSMContext):
    if not is_owner(call.from_user.id):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(ChannelFlow.archive_text)
    await call.message.answer("Отправьте текст, который нужно разместить в архиве:")
    await call.answer()


@dp.message(ChannelFlow.archive_text)
async def archive_text_finish(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        return
    if not message.text:
        await message.answer("Нужен текст. Попробуйте ещё раз.")
        return
    await bot.send_message(ARCHIVE_CHANNEL_ID, message.text)
    await state.clear()
    await message.answer("Текст отправлен в «VG | Архивация».")


@dp.callback_query(F.data == "archive:file")
async def archive_file_start(call: CallbackQuery, state: FSMContext):
    if not is_owner(call.from_user.id):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(ChannelFlow.archive_file)
    await call.message.answer("Отправьте файл, который нужно переслать в архив:")
    await call.answer()


@dp.message(ChannelFlow.archive_file)
async def archive_file_finish(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        return
    if not message.document and not message.photo and not message.video and not message.audio:
        await message.answer("Отправьте документ, фото, видео или аудио.")
        return
    await bot.copy_message(ARCHIVE_CHANNEL_ID, message.chat.id, message.message_id)
    await state.clear()
    await message.answer("Файл отправлен в «VG | Архивация».")


@dp.callback_query(F.data == "docs:text")
async def docs_text_start(call: CallbackQuery, state: FSMContext):
    if not is_owner(call.from_user.id):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(ChannelFlow.docs_text)
    await call.message.answer("Отправьте текст документа:")
    await call.answer()


@dp.message(ChannelFlow.docs_text)
async def docs_text_finish(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        return
    if not message.text:
        await message.answer("Нужен текст. Попробуйте ещё раз.")
        return
    await bot.send_message(DOCS_CHANNEL_ID, f"📄 <b>Новый документ</b>\n\n{html.escape(message.text)}")
    await state.clear()
    await message.answer("Документ отправлен в «VG | Документация».")


@dp.callback_query(F.data == "docs:file")
async def docs_file_start(call: CallbackQuery, state: FSMContext):
    if not is_owner(call.from_user.id):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(ChannelFlow.docs_file)
    await call.message.answer("Отправьте файл документа:")
    await call.answer()


@dp.message(ChannelFlow.docs_file)
async def docs_file_finish(message: Message, state: FSMContext):
    if not is_owner(message.from_user.id):
        return
    if not message.document:
        await message.answer("Для этого раздела отправьте именно файл-документ.")
        return
    caption = "📄 <b>Новый документ</b>"
    await bot.copy_message(
        DOCS_CHANNEL_ID, message.chat.id, message.message_id,
        caption=caption,
        parse_mode=ParseMode.HTML,
    )
    await state.clear()
    await message.answer("Документ отправлен в «VG | Документация».")




@dp.message(Command("every"))
async def every_announcement(message: Message):
    """Ping members the bot has recorded in this group."""
    if not allowed_group(message):
        return

    rows = db.execute(
        """SELECT u.user_id, u.username, u.full_name
           FROM users u
           JOIN group_members g ON g.user_id = u.user_id
           WHERE g.group_id = ?
           ORDER BY COALESCE(u.username, u.full_name) COLLATE NOCASE""",
        (message.chat.id,),
    ).fetchall()

    if not rows:
        await message.reply(
            "Пока нет сохранённых участников для общего собрания. "
            "Бот сможет отмечать участников по мере того, как они будут писать в группе "
            "или заходить в неё после добавления бота."
        )
        return

    # Telegram limits message length. Split mentions across multiple messages.
    header = "📢 <b>ОБЩЕЕ СОБРАНИЕ</b>\\n\\n"
    footer = "\\n\\nПросьба всем участникам присутствовать на общем собрании."
    chunks = []
    current = header

    for row in rows:
        name = row["username"]
        if name:
            mention = f"@{html.escape(name)}"
        else:
            label = html.escape(row["full_name"] or str(row["user_id"]))
            mention = f'<a href="tg://user?id={row["user_id"]}">{label}</a>'

        line = mention + "\\n"
        if len(current) + len(line) + len(footer) > 3900 and current != header:
            chunks.append(current.rstrip() + footer)
            current = ""
        current += line

    if current.strip():
        chunks.append(current.rstrip() + footer)

    # Delete the command so the visible announcement is sent by the bot.
    try:
        await message.delete()
    except Exception:
        pass

    for chunk in chunks:
        await bot.send_message(
            chat_id=message.chat.id,
            text=chunk,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )


# -------------------- GROUP TRACKING --------------------

@dp.message(
    F.chat.type.in_({"group", "supergroup"}),
    lambda m: not ((m.text or "").startswith("/") or (m.caption or "").startswith("/")),
)
async def group_tracker(message: Message):
    if not allowed_group(message) or not message.from_user or message.from_user.is_bot:
        return
    user = message.from_user
    full_name = user.full_name or str(user.id)
    ensure_user(user.id, user.username, full_name)
    db.execute(
        "UPDATE users SET messages=messages+1 WHERE user_id=?",
        (user.id,),
    )
    db.execute(
        """INSERT OR IGNORE INTO group_members(group_id,user_id,joined_at)
           VALUES(?,?,?)""",
        (message.chat.id, user.id, now_iso()),
    )
    db.commit()


@dp.chat_member()
async def member_joined(event):
    if event.chat.type not in ("group", "supergroup"):
        return
    if GROUP_IDS and event.chat.id not in GROUP_IDS:
        return
    member = event.new_chat_member.user
    if member.is_bot:
        return
    ensure_user(member.id, member.username, member.full_name)
    if event.new_chat_member.status in ("member", "administrator"):
        db.execute(
            """INSERT OR IGNORE INTO group_members(group_id,user_id,joined_at)
               VALUES(?,?,?)""",
            (event.chat.id, member.id, now_iso()),
        )
        db.commit()


def resolve_user(target: str):
    target = (target or "").strip()
    if target.startswith("@"):
        return db.execute(
            "SELECT * FROM users WHERE lower(username)=lower(?)",
            (target[1:],),
        ).fetchone()
    if target.isdigit():
        return get_user(int(target))
    return None


@dp.message(Command("up"))
async def rank_up(message: Message, command: CommandObject):
    if not allowed_group(message):
        return
    if not can_manage_ranks(message.from_user.id):
        await message.reply("Недостаточно прав. Повышать ранги могут VG CEO [5], Zam CEO [4] и владелец бота.")
        return

    parts = (command.args or "").split()
    target = None
    rank_text = None
    if message.reply_to_message and message.reply_to_message.from_user and len(parts) == 1:
        target = get_user(message.reply_to_message.from_user.id)
        rank_text = parts[0]
    elif len(parts) == 2:
        target = resolve_user(parts[0])
        rank_text = parts[1]

    if target is None or not rank_text or not rank_text.isdigit() or int(rank_text) not in RANKS:
        await message.reply(
            "Формат: <code>/up @username 3</code> или ответом на сообщение: <code>/up 3</code>."
        )
        return

    new_rank = int(rank_text)
    old_rank = int(target["rank"])
    if not can_manage_target(message.from_user.id, old_rank, new_rank):
        await message.reply("Нельзя изменять равный или более высокий ранг. Ранг 4 управляет рангами 0–3, ранг 5 — 0–4.")
        return

    try:
        await apply_telegram_rank(message.chat.id, target["user_id"], new_rank)
    except Exception as exc:
        logging.exception("Telegram rank update failed")
        await message.reply(
            "Не удалось изменить права в Telegram. Проверьте, что бот — администратор "
            "группы с правом «Добавление администраторов», а пользователь состоит в группе."
        )
        return

    db.execute("UPDATE users SET rank=? WHERE user_id=?", (new_rank, target["user_id"]))
    if target["username"]:
        db.execute(
            "UPDATE staff_records SET rank=? WHERE username=? COLLATE NOCASE",
            (new_rank, target["username"]),
        )
    db.commit()
    fresh = get_user(target["user_id"])
    await message.reply(f"⬆️ Ранг обновлён: {display_user(fresh)}.")


@dp.message(Command("down"))
async def rank_down(message: Message, command: CommandObject):
    if not allowed_group(message):
        return
    if not can_manage_ranks(message.from_user.id):
        await message.reply("Недостаточно прав. Понижать ранги могут VG CEO [5], Zam CEO [4] и владелец бота.")
        return

    arg = (command.args or "").strip()
    if message.reply_to_message and message.reply_to_message.from_user and not arg:
        row = get_user(message.reply_to_message.from_user.id)
    else:
        row = resolve_user(arg)
    if row is None:
        await message.reply("Формат: <code>/down @username</code> или ответьте на сообщение командой <code>/down</code>.")
        return
    if not can_manage_target(message.from_user.id, int(row["rank"]), 0):
        await message.reply("Нельзя понизить равный или более высокий ранг.")
        return

    try:
        await apply_telegram_rank(message.chat.id, row["user_id"], 0)
    except Exception:
        logging.exception("Telegram demotion failed")
        await message.reply("Не удалось снять статус администратора. Проверьте права бота в группе.")
        return

    db.execute("UPDATE users SET rank=0 WHERE user_id=?", (row["user_id"],))
    if row["username"]:
        db.execute("UPDATE staff_records SET rank=0 WHERE username=? COLLATE NOCASE", (row["username"],))
    db.commit()
    fresh = get_user(row["user_id"])
    await message.reply(f"⬇️ Ранг сброшен: {display_user(fresh)}.")


@dp.message(Command("my"))
async def my_stats(message: Message):
    if not allowed_group(message):
        return
    user = message.from_user
    ensure_user(user.id, user.username, user.full_name)
    row = get_user(user.id)
    joined = db.execute(
        "SELECT joined_at FROM group_members WHERE group_id=? AND user_id=?",
        (message.chat.id, user.id),
    ).fetchone()
    joined_text = joined["joined_at"] if joined else "Нет данных"
    await message.reply(
        f"👤 <b>{html.escape(user.full_name)}</b>\n"
        f"🏷 Ранг: <b>{rank_label(row['rank'])}</b>\n"
        f"💬 Сообщений учтено: <b>{row['messages']}</b>\n"
        f"📅 В группе с: <code>{html.escape(joined_text)}</code>"
    )


@dp.message(Command("whois"))
async def whois(message: Message, command: CommandObject):
    if not allowed_group(message):
        return
    arg = (command.args or "").strip()
    target_id = None
    if message.reply_to_message and message.reply_to_message.from_user:
        target_id = message.reply_to_message.from_user.id
    elif arg.startswith("@"):
        row = db.execute("SELECT * FROM users WHERE lower(username)=lower(?)",
                         (arg[1:],)).fetchone()
    elif arg.isdigit():
        row = get_user(int(arg))
    else:
        row = None
    if target_id:
        row = get_user(target_id)
    if row is None:
        await message.reply("Пользователь не найден. Ответьте на его сообщение или укажите ID/@username.")
        return
    joined = db.execute(
        "SELECT joined_at FROM group_members WHERE group_id=? AND user_id=?",
        (message.chat.id, row["user_id"]),
    ).fetchone()
    await message.reply(
        f"🔎 <b>Информация о пользователе</b>\n\n"
        f"👤 {display_user(row, include_rank=False)}\n"
        f"🆔 <code>{row['user_id']}</code>\n"
        f"🏷 Ранг: <b>{rank_label(row['rank'])}</b>\n"
        f"💬 Сообщений: <b>{row['messages']}</b>\n"
        f"📅 В группе с: <code>{html.escape(joined['joined_at'] if joined else 'Нет данных')}</code>"
    )


@dp.message(Command("top"))
async def top_users(message: Message):
    if not allowed_group(message):
        return
    rows = db.execute(
        """SELECT user_id,username,full_name,messages,rank
           FROM users ORDER BY messages DESC LIMIT 10"""
    ).fetchall()
    if not rows:
        await message.reply("Пока нет статистики.")
        return
    lines = ["🏆 <b>Общий топ активности VG</b>\n"]
    for i, row in enumerate(rows, 1):
        lines.append(f"{i}. {display_user(row, include_rank=False)} — <b>{row['messages']}</b> сообщ. · <b>{rank_label(row['rank'])}</b>")
    await message.reply("\n".join(lines))


@dp.message(Command("rd"))
async def random_number(message: Message, command: CommandObject):
    if not allowed_group(message):
        return
    arg = (command.args or "").strip()
    if not arg.isdigit() or int(arg) < 0:
        await message.reply("Укажите верхнюю границу: <code>/rd 100</code>")
        return
    await message.reply(f"🎲 Выпало число: <b>{random.randint(0, int(arg))}</b>")


@dp.message(Command("staff"))
async def staff_list(message: Message):
    if not allowed_group(message):
        return
    rows = db.execute(
        """SELECT s.username, s.full_name, COALESCE(u.rank, s.rank) AS rank
           FROM staff_records s
           LEFT JOIN users u ON lower(u.username)=lower(s.username)
           ORDER BY rank DESC, s.full_name COLLATE NOCASE"""
    ).fetchall()
    if not rows:
        await message.reply("Список персонала пока пуст.")
        return
    lines = ["👥 <b>Список персонала VG</b>\n"]
    for row in rows:
        person = f"@{html.escape(row['username'])}" if row['username'] else html.escape(row['full_name'])
        lines.append(f"• {person} — <b>{rank_label(row['rank'])}</b>")
    await message.reply("\n".join(lines))


@dp.message(Command("vi"))
async def important_announcement(message: Message, command: CommandObject):
    if not allowed_group(message):
        return
    if not is_owner(message.from_user.id):
        await message.reply("Недостаточно прав.")
        return
    body = (command.args or "").strip()
    if not body:
        await message.reply("Формат: <code>/vi Текст важного объявления</code>")
        return
    try:
        await message.delete()
    except Exception:
        pass
    await bot.send_message(
        message.chat.id,
        f"🚨 <b>ВАЖНОЕ ОБЪЯВЛЕНИЕ</b> 🚨\n\n"
        f"{html.escape(body)}\n\n"
        f"— <b>Администрация VG</b>",
    )


async def main():
    if BOT_TOKEN == "PUT_YOUR_BOT_TOKEN_HERE":
        raise RuntimeError("Укажите BOT_TOKEN в переменных окружения.")
    logging.basicConfig(level=logging.INFO)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
