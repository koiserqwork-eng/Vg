import asyncio
import os
import json
from datetime import datetime
from html import escape

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage

BOT_TOKEN = os.getenv("9154607070:AAGQMa380LqPrJxq26X4in3LvkvsqF1NW_8")
if not BOT_TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в переменных окружения хостинга.")

CHANNELS = {
    "staff": -1006089339891,
    "archive": -1005907431198,
    "docs": -1005862867379
}


bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


ADMIN_GROUP_ID = -1005639913189

# Доступные должности и права
ADMIN_ROLES = {
    "1": {
        "title": "Rang [1]",

        "permissions": {
            "can_delete_messages": True,
            "can_manage_video_chats": False,
            "can_restrict_members": False,
            "can_promote_members": False,
            "can_change_info": False,
            "can_invite_users": False,
            "can_pin_messages": False,
            "can_manage_topics": False,
            "can_post_messages": True,
            "can_edit_messages": True,
        }
    },
    "2": {
        "title": "Rang [2]",

        "permissions": {
            "can_delete_messages": True,
            "can_manage_video_chats": False,
            "can_restrict_members": False,
            "can_promote_members": False,
            "can_change_info": False,
            "can_invite_users": False,
            "can_pin_messages": False,
            "can_manage_topics": False,
            "can_post_messages": True,
            "can_edit_messages": True,
        }
    },
    "3": {
        "title": "Rang [3]",

        "permissions": {
            "can_delete_messages": True,
            "can_manage_video_chats": False,
            "can_restrict_members": False,
            "can_promote_members": False,
            "can_change_info": False,
            "can_invite_users": False,
            "can_pin_messages": False,
            "can_manage_topics": False,
            "can_post_messages": True,
            "can_edit_messages": True,
        }
    },
    "4": {
        "title": "Zam CEO [4]",

        "permissions": {
            "can_delete_messages": True,
            "can_manage_video_chats": True,
            "can_restrict_members": True,
            "can_promote_members": True,
            "can_change_info": True,
            "can_invite_users": True,
            "can_pin_messages": True,
            "can_manage_topics": True,
            "can_post_messages": True,
            "can_edit_messages": True,
        }
    },
    "5": {
        "title": "VG CEO [5]",

        "permissions": {
            "can_delete_messages": True,
            "can_manage_video_chats": True,
            "can_restrict_members": True,
            "can_promote_members": True,
            "can_change_info": True,
            "can_invite_users": True,
            "can_pin_messages": True,
            "can_manage_topics": True,
            "can_post_messages": True,
            "can_edit_messages": True,
        }
    },
}

# Запоминаем пользователей, которых бот видел
KNOWN_USERS = {}  # username -> user_id
USER_NAMES = {}   # user_id -> full name
USER_ROLES = {}   # user_id -> role number assigned by this bot
ACTION_HISTORY = []
ACTIVITY = {}  # user_id -> количество сообщений в админ-группе
STATS = {"promotions": 0, "demotions": 0}
DATA_FILE = os.getenv("BOT_DATA_FILE", "bot_data.json")


def load_data():
    global USER_ROLES, USER_NAMES, ACTION_HISTORY, ACTIVITY, STATS
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
        USER_ROLES = {int(uid): str(rank) for uid, rank in data.get("user_roles", {}).items()}
        USER_NAMES = {int(uid): name for uid, name in data.get("user_names", {}).items()}
        ACTION_HISTORY = data.get("history", [])[-500:]
        ACTIVITY = {int(uid): int(count) for uid, count in data.get("activity", {}).items()}
        STATS.update(data.get("stats", {}))
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError) as error:
        print(f"Не удалось загрузить данные бота: {error}")


def save_data():
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as file:
            json.dump({
                "user_roles": USER_ROLES,
                "user_names": USER_NAMES,
                "history": ACTION_HISTORY[-500:],
                "activity": ACTIVITY,
                "stats": STATS,
            }, file, ensure_ascii=False, indent=2)
    except OSError as error:
        print(f"Не удалось сохранить данные бота: {error}")


load_data()


def add_history(action, actor, target, details=""):
    ACTION_HISTORY.append({
        "time": datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
        "action": action,
        "actor": actor.full_name if actor else "Неизвестно",
        "target": target.full_name if target else "Неизвестно",
        "details": details,
    })
    # Не даём истории бесконечно расти в памяти.
    if len(ACTION_HISTORY) > 500:
        del ACTION_HISTORY[:-500]
    save_data()


def get_user_rank(user_id):
    return USER_ROLES.get(user_id)


# =========================
# СНЯТИЕ АДМИНИСТРАТОРА
# =========================

@dp.message(
    Command("del"),
    F.chat.type.in_({"group", "supergroup"}),
    F.chat.id == ADMIN_GROUP_ID
)
async def demote_user(message: Message):

    # Проверяем отправителя
    if not message.from_user:
        return

    # Проверяем права инициатора
    actor = await bot.get_chat_member(
        message.chat.id,
        message.from_user.id
    )

    if actor.status != "creator":
        await message.reply(
            "❌ Только администраторы могут снимать должности."
        )
        return

    # Проверяем ответ на сообщение
    if not message.reply_to_message:
        await message.reply(
            "❌ Используй команду ответом на сообщение пользователя:\n\n"
            "/del"
        )
        return

    target = message.reply_to_message.from_user

    if not target:
        await message.reply(
            "❌ Не удалось определить пользователя."
        )
        return

    # Нельзя снять должность владельца
    target_member = await bot.get_chat_member(
        message.chat.id,
        target.id
    )

    if target_member.status == "creator":
        await message.reply(
            "❌ Нельзя снять должность владельца группы."
        )
        return

    # Проверяем, является ли пользователь администратором
    if target_member.status != "administrator":
        await message.reply(
            "❌ Этот пользователь не является администратором."
        )
        return

    try:
        # Снимаем административные права
        await bot.promote_chat_member(
            chat_id=message.chat.id,
            user_id=target.id,

            can_delete_messages=False,
            can_manage_video_chats=False,
            can_restrict_members=False,
            can_promote_members=False,
            can_change_info=False,
            can_invite_users=False,
            can_pin_messages=False,
            can_manage_topics=False,
            can_post_messages=False,
            can_edit_messages=False
        )

        USER_ROLES.pop(target.id, None)
        USER_NAMES[target.id] = target.full_name
        save_data()
        STATS["demotions"] += 1
        add_history("Снятие должности", message.from_user, target)

        await message.reply(
            f"🔻 С пользователя {target.mention_html()} "
            f"снята административная должность!",
            parse_mode="HTML"
        )

    except Exception as e:
        await message.reply(
            f"❌ Не удалось снять должность.\n\nПричина: {e}"
        )

# =========================
# НАЗНАЧЕНИЕ АДМИНИСТРАТОРОВ
# =========================

@dp.message(
    Command("up"),
    F.chat.type.in_({"group", "supergroup"}),
    F.chat.id == ADMIN_GROUP_ID
)
async def promote_user(message: Message):

    # Проверяем отправителя команды
    if not message.from_user:
        return

    # Проверяем права инициатора
    actor = await bot.get_chat_member(
        message.chat.id,
        message.from_user.id
    )

    actor_rank = get_user_rank(message.from_user.id)
    if actor.status != "creator" and actor_rank not in ("4", "5"):
        await message.reply(
            "❌ Выдавать должности могут только владелец группы и сотрудники 4–5 ранга."
        )
        return

    # Получаем аргументы
    args = message.text.split()

    if message.reply_to_message:
        # Вариант: ответ на сообщение + /up admin
        if len(args) != 2:
            await message.reply(
                "Использование: /up должность"
            )
            return

        target = message.reply_to_message.from_user
        role_name = args[1].lower()

    else:
        # Вариант: /up @username admin
        if len(args) != 3:
            await message.reply(
                "Или ответьте на сообщение: /up admin"
            )
            return

        username = args[1].lstrip("@").lower()
        role_name = args[2].lower()

        target_id = KNOWN_USERS.get(username)

        if target_id is None:
            await message.reply(
                "❌ Пользователь не найден."
            )
            return

        try:
            target_member = await bot.get_chat_member(
                message.chat.id,
                target_id
            )
            target = target_member.user

        except Exception:
            await message.reply(
                "❌ Не удалось найти пользователя в группе."
            )
            return

    if target is None:
        await message.reply(
            "❌ Не удалось определить пользователя."
        )
        return

    # Проверяем должность
    if role_name not in ADMIN_ROLES:
        await message.reply(
            "❌ Неизвестная должность.\n\n"
            "Доступные должности: "
            + ", ".join(ADMIN_ROLES.keys())
        )
        return

    # Нельзя назначить самого себя
    if target.id == message.from_user.id:
        await message.reply(
            "❌ Нельзя назначить администратором самого себя."
        )
        return

    # Нельзя изменить владельца группы
    target_member = await bot.get_chat_member(
        message.chat.id,
        target.id
    )

    if target_member.status == "creator":
        await message.reply(
            "❌ Нельзя изменить права владельца группы."
        )
        return

    # Ранги 4 и 5 могут назначать любые должности, включая 4 и 5.
    if actor.status != "creator" and actor_rank not in ("4", "5"):
        await message.reply("❌ Недостаточно прав для назначения должности.")
        return

    role = ADMIN_ROLES[role_name]

    try:
        # Выдаём административные права
        await bot.promote_chat_member(
            chat_id=message.chat.id,
            user_id=target.id,
            **role["permissions"]
        )

        # Устанавливаем должность
        await bot.set_chat_administrator_custom_title(
            chat_id=message.chat.id,
            user_id=target.id,
            custom_title=role["title"]
        )

        role_title = role["title"]
        USER_ROLES[target.id] = role_name
        USER_NAMES[target.id] = target.full_name

        if target.username:
            KNOWN_USERS[target.username.lower()] = target.id

        STATS["promotions"] += 1
        add_history("Назначение", message.from_user, target, role_title)

        await message.reply(
            f"✅ Пользователь {target.mention_html()} "
            f"назначен на должность {role_title}!",
            parse_mode="HTML"
        )

    except Exception as e:
        await message.reply(
            f"❌ Не удалось назначить администратора.\n"
            f"Причина: {e}"
        )


# =========================
# УПОМИНАНИЕ ВСЕХ УЧАСТНИКОВ
# =========================

@dp.message(
    Command("all"),
    F.chat.type.in_({"group", "supergroup"}),
    F.chat.id == -1005639913189
)
async def ping_all(message: Message):

    if not message.from_user:
        return

    actor = await bot.get_chat_member(
        message.chat.id,
        message.from_user.id
    )

    if actor.status not in ("administrator", "creator"):
        await message.reply(
            "❌ Только администраторы могут использовать /all."
        )
        return

    if not KNOWN_USERS:
        await message.reply(
            "❌ Бот пока не знает участников группы."
        )
        return

    mentions = []

    for username, user_id in list(KNOWN_USERS.items()):
        try:
            member = await bot.get_chat_member(
                message.chat.id,
                user_id
            )

            if member.status in ("left", "kicked"):
                continue

            user = member.user
            name = escape(user.full_name)

            mention = (
                f'<a href="tg://user?id={user.id}">'
                f'{name}</a>'
            )

            mentions.append(mention)

        except Exception as e:
            print(
                f"Не удалось получить пользователя "
                f"{username}: {e}"
            )

    if not mentions:
        await message.reply(
            "❌ Не удалось найти участников для упоминания."
        )
        return

    chunks = []
    current = []

    for mention in mentions:
        current.append(mention)

        if len("\n".join(current)) > 3000:
            current.pop()

            if current:
                chunks.append(current)

            current = [mention]

    if current:
        chunks.append(current)

    await message.answer(
        "📢 <b>Внимание, все участники!</b>\n\n"
        + "\n".join(chunks[0]),
        parse_mode="HTML"
    )

    for chunk in chunks[1:]:
        await message.answer(
            "\n".join(chunk),
            parse_mode="HTML"
        )


# =========================
# КОМАНДА /top
# =========================

@dp.message(
    Command("top"),
    F.chat.type.in_({"group", "supergroup"}),
    F.chat.id == ADMIN_GROUP_ID
)
async def top_command(message: Message):

    if not ACTIVITY:
        await message.reply(
            "🏆 <b>Топ активности VG</b>\n\n"
            "Пока нет статистики. Она начнёт собираться "
            "с момента установки этой версии бота.",
            parse_mode="HTML"
        )
        return

    leaders = sorted(
        ACTIVITY.items(),
        key=lambda item: item[1],
        reverse=True
    )[:10]

    lines = [
        "🏆 <b>ТОП-10 самых активных участников VG</b>",
        ""
    ]

    medals = ["🥇", "🥈", "🥉"]

    for position, (user_id, count) in enumerate(leaders, start=1):
        name = escape(USER_NAMES.get(user_id, f"ID {user_id}"))

        medal = (
            medals[position - 1]
            if position <= 3
            else f"{position}."
        )

        lines.append(
            f"{medal} <a href=\"tg://user?id={user_id}\">"
            f"{name}</a> — <b>{count}</b> сообщ."
        )

    lines.append(
        "\n<i>Учитываются сообщения в админ-группе "
        "с момента установки обновления.</i>"
    )

    await message.reply(
        "\n".join(lines),
        parse_mode="HTML"
    )


# =========================
# СОХРАНЕНИЕ USERNAME И АКТИВНОСТИ
# =========================

@dp.message(
    F.chat.type.in_({"group", "supergroup"}),
    F.chat.id == -1005639913189
)
async def remember_group_users(message: Message):

    if message.from_user:
        user = message.from_user

        USER_NAMES[user.id] = user.full_name

        if user.username:
            KNOWN_USERS[user.username.lower()] = user.id

        ACTIVITY[user.id] = ACTIVITY.get(user.id, 0) + 1
        save_data()

        print(
            f"Получено сообщение от: "
            f"{user.full_name} | ID: {user.id}"
        )
# =========================
# RP-КОМАНДЫ
# =========================

# ID специальной группы
RP_GROUP_ID = -1005639913189

# Список RP-команд
RP_ACTIONS = {
    "обнять": "🤗 обнял(а)",
    "поцеловать": "💋 поцеловал(а)",
    "ударить": "👊 ударил(а)",
    "погладить": "❤️ погладил(а)",
    "пожать руку": "🤝 пожал(а) руку",
    "дать пять": "✋ дал(а) пять",
    "пнуть": "🦶 пнул(а)",
    "укусить": "🦷 укусил(а)",
    "подмигнуть": "😉 подмигнул(а)",
    "похлопать": "👏 похлопал(а)"
}


@dp.message(
    F.chat.type.in_({"group", "supergroup"}),
    F.chat.id == RP_GROUP_ID,
    F.text
)
async def rp_commands(message: Message):

    if not message.reply_to_message:
        return

    command = message.text.strip().lower()

    if command not in RP_ACTIONS:
        return

    if not message.from_user:
        return

    target = message.reply_to_message.from_user

    if not target:
        await message.reply(
            "❌ Не удалось определить пользователя."
        )
        return

    if target.id == message.from_user.id:
        await message.reply(
            "❌ Нельзя использовать RP-команды на себе!"
        )
        return

    actor_name = message.from_user.mention_html()
    target_name = target.mention_html()

    action = RP_ACTIONS[command]

    text = f"{actor_name} {action} {target_name}!"

    await message.answer(
        text,
        parse_mode="HTML"
    )


# =========================
# СОСТОЯНИЯ БОТА
# =========================

class StaffForm(StatesGroup):
    add_name = State()
    add_username = State()
    delete_member = State()
    warning = State()
    announcement = State()


class ArchiveForm(StatesGroup):
    file = State()
    text = State()


class DocsForm(StatesGroup):
    file = State()
    text = State()


# =========================
# ГЛАВНОЕ МЕНЮ
# =========================

def main_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="VG | Список персонала",
                callback_data="channel_staff"
            )
        ],
        [
            InlineKeyboardButton(
                text="VG | Архивация",
                callback_data="channel_archive"
            )
        ],
        [
            InlineKeyboardButton(
                text="VG | Документация",
                callback_data="channel_docs"
            )
        ]
    ])


# =========================
# МЕНЮ ПЕРСОНАЛА
# =========================

def staff_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="Добавить члена персонала",
                callback_data="staff_add"
            )
        ],
        [
            InlineKeyboardButton(
                text="Удалить члена персонала",
                callback_data="staff_delete"
            )
        ],
        [
            InlineKeyboardButton(
                text="Выдать предупреждение",
                callback_data="staff_warning"
            )
        ],
        [
            InlineKeyboardButton(
                text="Сделать объявление для члена персонала",
                callback_data="staff_announcement"
            )
        ],
        [
            InlineKeyboardButton(
                text="⬅ Назад",
                callback_data="back"
            )
        ]
    ])


# =========================
# МЕНЮ АРХИВАЦИИ
# =========================

def archive_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="Отправить файл",
                callback_data="archive_file"
            )
        ],
        [
            InlineKeyboardButton(
                text="Отправить текст",
                callback_data="archive_text"
            )
        ],
        [
            InlineKeyboardButton(
                text="⬅ Назад",
                callback_data="back"
            )
        ]
    ])


# =========================
# МЕНЮ ДОКУМЕНТАЦИИ
# =========================

def docs_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="Отправить Файл Документ",
                callback_data="docs_file"
            )
        ],
        [
            InlineKeyboardButton(
                text="Отправить текст",
                callback_data="docs_text"
            )
        ],
        [
            InlineKeyboardButton(
                text="⬅ Назад",
                callback_data="back"
            )
        ]
    ])


# =========================
# КОМАНДА /active
# =========================

@dp.message(Command("active", "acitve"))
async def active(message: Message):

    await message.answer(
        "Привет! Панель управления VG.\n\n"
        "Выберите канал для работы:",
        reply_markup=main_menu()
    )


# =========================
# ВОЗВРАТ В ГЛАВНОЕ МЕНЮ
# =========================

@dp.callback_query(F.data == "back")
async def back(callback: CallbackQuery, state: FSMContext):

    await state.clear()

    await callback.message.edit_text(
        "Выберите канал для работы:",
        reply_markup=main_menu()
    )

    await callback.answer()


# =========================
# ВЫБОР КАНАЛА ПЕРСОНАЛА
# =========================

@dp.callback_query(F.data == "channel_staff")
async def channel_staff(callback: CallbackQuery):

    await callback.message.edit_text(
        "VG | Список персонала\n\n"
        "Выберите действие:",
        reply_markup=staff_menu()
    )

    await callback.answer()


# =========================
# ВЫБОР АРХИВАЦИИ
# =========================

@dp.callback_query(F.data == "channel_archive")
async def channel_archive(callback: CallbackQuery):

    await callback.message.edit_text(
        "VG | Архивация\n\n"
        "Выберите действие:",
        reply_markup=archive_menu()
    )

    await callback.answer()


# =========================
# ВЫБОР ДОКУМЕНТАЦИИ
# =========================

@dp.callback_query(F.data == "channel_docs")
async def channel_docs(callback: CallbackQuery):

    await callback.message.edit_text(
        "VG | Документация\n\n"
        "Выберите действие:",
        reply_markup=docs_menu()
    )

    await callback.answer()


# =========================
# ДОБАВЛЕНИЕ СОТРУДНИКА
# =========================

@dp.callback_query(F.data == "staff_add")
async def staff_add(callback: CallbackQuery, state: FSMContext):

    await state.set_state(StaffForm.add_name)

    await callback.message.answer(
        "Введите имя нового члена персонала:"
    )

    await callback.answer()


@dp.message(StaffForm.add_name)
async def add_name(message: Message, state: FSMContext):

    await state.update_data(name=message.text)

    await state.set_state(StaffForm.add_username)

    await message.answer(
        "Теперь введите Telegram Username:"
    )


@dp.message(StaffForm.add_username)
async def add_username(message: Message, state: FSMContext):

    username = message.text.strip().lstrip("@")

    if not username or " " in username:
        await message.answer(
            "Введите корректный Username."
        )
        return

    data = await state.get_data()

    text = (
        "❗Внимание, у нас новый член в персонале!\n\n"
        f"• Имя: {data['name']}\n"
        f"• Username: @{username}"
    )

    try:
        await bot.send_message(
            CHANNELS["staff"],
            text
        )

        await message.answer(
            "Член персонала успешно добавлен!\n\n"
            "Вернитесь в меню /active"
        )

    except Exception as e:
        await message.answer(
            f"Ошибка отправки: {e}"
        )

    await state.clear()


# =========================
# УДАЛЕНИЕ СОТРУДНИКА
# =========================

@dp.callback_query(F.data == "staff_delete")
async def staff_delete(callback: CallbackQuery, state: FSMContext):

    await state.set_state(StaffForm.delete_member)

    await callback.message.answer(
        "Введите имя или Username сотрудника, "
        "которого нужно удалить:"
    )

    await callback.answer()


@dp.message(StaffForm.delete_member)
async def delete_member(message: Message, state: FSMContext):

    await bot.send_message(
        CHANNELS["staff"],
        "❗К сожалению, один из наших членов персонала "
        "был уволен.\n\n"
        f"• Сотрудник и причина: {message.text}"
    )

    await message.answer(
        "Сообщение об удалении опубликовано."
    )

    await state.clear()


# =========================
# ВЫДАЧА ПРЕДУПРЕЖДЕНИЯ
# =========================

@dp.callback_query(F.data == "staff_warning")
async def staff_warning(callback: CallbackQuery, state: FSMContext):

    await state.set_state(StaffForm.warning)

    await callback.message.answer(
        "Укажите Username сотрудника и причину предупреждения:"
    )

    await callback.answer()


@dp.message(StaffForm.warning)
async def send_warning(message: Message, state: FSMContext):

    await bot.send_message(
        CHANNELS["staff"],
        "⚠️ К сожалению, один из наших членов персонала "
        "получил выговор.\n\n"
        f"• Сотрудник и причина: {message.text}"
    )

    await message.answer(
        "Предупреждение опубликовано."
    )

    await state.clear()


# =========================
# ОБЪЯВЛЕНИЕ СОТРУДНИКУ
# =========================

@dp.callback_query(F.data == "staff_announcement")
async def staff_announcement(callback: CallbackQuery, state: FSMContext):

    await state.set_state(StaffForm.announcement)

    await callback.message.answer(
        "Введите текст объявления:"
    )

    await callback.answer()


@dp.message(StaffForm.announcement)
async def send_announcement(message: Message, state: FSMContext):

    await bot.send_message(
        CHANNELS["staff"],
        "📢 <b>Объявление для персонала VG</b>\n\n"
        f"{escape(message.text or '')}",
        parse_mode="HTML"
    )

    await message.answer(
        "✅ Объявление опубликовано."
    )

    await state.clear()
# =========================
# АРХИВАЦИЯ
# =========================

@dp.callback_query(F.data == "archive_file")
async def archive_file(callback: CallbackQuery, state: FSMContext):
    await state.set_state(ArchiveForm.file)

    await callback.message.answer("Отправьте файл для архивации.")
    await callback.answer()


@dp.message(ArchiveForm.file, F.document)
async def archive_send_file(message: Message, state: FSMContext):
    await bot.copy_message(
        chat_id=CHANNELS["archive"],
        from_chat_id=message.chat.id,
        message_id=message.message_id
    )

    await message.answer("Файл отправлен в архив!")
    await state.clear()


@dp.callback_query(F.data == "archive_text")
async def archive_text(callback: CallbackQuery, state: FSMContext):
    await state.set_state(ArchiveForm.text)

    await callback.message.answer("Отправьте текст для архивации.")
    await callback.answer()


@dp.message(ArchiveForm.text, F.text)
async def archive_send_text(message: Message, state: FSMContext):
    await bot.send_message(
        CHANNELS["archive"],
        message.text
    )

    await message.answer("Текст отправлен в архив!")
    await state.clear()


# =========================
# ДОКУМЕНТАЦИЯ
# =========================

@dp.callback_query(F.data == "docs_file")
async def docs_file(callback: CallbackQuery, state: FSMContext):
    await state.set_state(DocsForm.file)

    await callback.message.answer(
        "Отправьте документ для документации."
    )
    await callback.answer()


@dp.message(DocsForm.file, F.document)
async def docs_send_file(message: Message, state: FSMContext):
    await bot.send_document(
        chat_id=CHANNELS["docs"],
        document=message.document.file_id,
        caption="Новый документ"
    )

    await message.answer("Документ отправлен!")
    await state.clear()


@dp.callback_query(F.data == "docs_text")
async def docs_text(callback: CallbackQuery, state: FSMContext):
    await state.set_state(DocsForm.text)

    await callback.message.answer(
        "Отправьте текст для документации."
    )
    await callback.answer()


@dp.message(DocsForm.text, F.text)
async def docs_send_text(message: Message, state: FSMContext):
    await bot.send_message(
        chat_id=CHANNELS["docs"],
        text="Новый документ\n\n" + message.text
    )

    await message.answer("Текст добавлен в документацию!")
    await state.clear()


# =========================
# ЗАПУСК
# =========================

async def main():
    print("Удаляем старый Webhook...")

    await bot.delete_webhook(
        drop_pending_updates=True
    )

    print("Бот успешно запущен!")

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())  
