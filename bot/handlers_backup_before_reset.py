from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.exceptions import TelegramBadRequest
from database.queries import (register_player,get_player,get_tutorial_progress,set_tutorial_step,
    complete_tutorial,get_owned_fighters,get_campaign_progress,complete_campaign_level,
    purchase_fighter,InsufficientFundsError,get_team,set_team_slot,clear_team_slot,get_equipment,equip_item,upgrade_equipment,record_campaign_win,claim_daily_starr_drop,get_daily_stats,get_pending_campaign_starr_drops,open_campaign_starr_drop,get_team_battle_stats,get_skin_catalog,purchase_skin,set_active_skin,save_active_battle,load_active_battle,delete_active_battle,get_inventory,reset_player_progress)
from interface.keyboards import main_menu,tutorial_keyboard,campaign_keyboard,targets_keyboard,shop_keyboard
from game.session import sessions
from game.battle_view import format_battle_board
from game.targeting import get_available_targets
from game.narrative import INTRO, get_level_start, get_level_after
from game.tutorial import transition_tutorial_step

router=Router()

async def _transition_tutorial_step(db_pool, user_id: int, expected: str, next_step: str):
    """Однократный переход шага обучения, если он всё ещё ожидается."""
    return await transition_tutorial_step(
        db_pool, user_id, expected, next_step,
        get_tutorial_progress, set_tutorial_step,
    )


async def _advance_tutorial(db_pool, user_id: int, expected: str, next_step: str, text: str):
    """Однократный переход обучения; возвращает текст только при реальном переходе."""
    changed = await _transition_tutorial_step(db_pool, user_id, expected, next_step)
    return text if changed else None

@router.message(CommandStart())
async def start_handler(message:Message,db_pool):
    u=message.from_user
    await register_player(db_pool,u.id,u.username,u.full_name)
    player=await get_player(db_pool,u.id)
    progress=await get_tutorial_progress(db_pool,u.id)
    if progress is None:
        await message.answer("Не удалось загрузить обучение. Проверь миграции базы данных.")
    elif progress["completed_at"] is None:
        step = progress["current_step"]
        if step == "intro":
            await message.answer(INTRO, reply_markup=tutorial_keyboard())
        elif step == "brem_dialogue":
            await message.answer(
                "Брем: Рад знакомству! Добро пожаловать в Brawl Fights.\n\n"
                "Впереди тебя ждут сражения, новые бойцы и множество испытаний.",
                reply_markup=tutorial_keyboard(),
            )
        elif step == "campaign_intro":
            await message.answer(
                "Брем: Теперь пора познакомиться с кампанией!\n\n"
                "Тебя ждут сражения, новые противники и награды. Я помогу тебе освоить основы.",
                reply_markup=tutorial_keyboard(),
            )
        elif step == "await_level1":
            await message.answer(
                "Брем: Твоё первое испытание уже ждёт! Открой «Кампания» и выбери уровень 1.",
                reply_markup=main_menu(),
            )
        else:
            await message.answer(
                "Обучение продолжается. Вернись к текущему сражению.",
                reply_markup=tutorial_keyboard(),
            )
    else:
        await message.answer(f"С возвращением, {player['display_name']}!\n🪙 {player['coins']} монет · 💎 {player['gems']} гемов",reply_markup=main_menu())

@router.message(Command("reset_progress"))
async def reset_progress_command(message: Message):
    user_id = message.from_user.id
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🗑 Да, полностью сбросить",
            callback_data=f"reset_progress:confirm:{user_id}",
        )],
        [InlineKeyboardButton(
            text="Отмена",
            callback_data=f"reset_progress:cancel:{user_id}",
        )],
    ])
    await message.answer(
        "⚠️ ПОЛНЫЙ СБРОС ПРОГРЕССА\n\n"
        "Будут удалены бойцы (кроме стартовой Шелли), команда, экипировка, "
        "инвентарь, награды, валюта, кампания и текущее обучение.\n\n"
        "После сброса ты начнёшь игру заново: 100 монет, 10 гемов, Шелли "
        "и обучение с самого начала. Это действие нельзя отменить.\n\n"
        "Подтверди сброс:",
        reply_markup=keyboard,
    )


@router.callback_query(F.data.startswith("reset_progress:"))
async def reset_progress_callback(c: CallbackQuery, db_pool):
    try:
        _, action, owner_id = c.data.split(":", 2)
        owner_id = int(owner_id)
    except (ValueError, TypeError):
        return await c.answer("Некорректный запрос.", show_alert=True)

    if c.from_user.id != owner_id:
        return await c.answer("Эта кнопка предназначена не тебе.", show_alert=True)

    if action == "cancel":
        await c.answer("Сброс отменён.")
        return await c.message.edit_text("Сброс прогресса отменён.")

    if action != "confirm":
        return await c.answer("Неизвестное действие.", show_alert=True)

    try:
        await reset_player_progress(db_pool, owner_id)
    except Exception as e:
        await c.answer("Не удалось выполнить сброс.", show_alert=True)
        await c.message.answer(f"Ошибка сброса: {e}")
        return

    # Удаляем сессию из оперативной памяти, если она была загружена.
    try:
        sessions.remove(owner_id)
    except (KeyError, ValueError):
        pass

    await c.answer("Прогресс полностью сброшен!")
    await c.message.edit_text(
        "✅ Прогресс сброшен.\n\n"
        "Отправь /start, чтобы начать Brawl Fights заново."
    )


@router.message(Command("help"))
async def help_handler(message:Message):
    await message.answer("Brawl Fights — пошаговая тактическая RPG. Выбирай бойца, затем цель атаки. Команда /start открывает главное меню.")

@router.message(F.text=="Продолжить")
async def tutorial_continue(message:Message,db_pool):
    p=await get_tutorial_progress(db_pool,message.from_user.id)
    if p is None:
        return await message.answer("Прогресс обучения не найден. Отправь /start.")
    if p["completed_at"] is not None:
        return await message.answer("Обучение уже завершено.",reply_markup=main_menu())
    if p["current_step"] == "intro":
        await set_tutorial_step(db_pool, message.from_user.id, "brem_dialogue")
        return await message.answer(
            "Брем: Рад знакомству! Добро пожаловать в Brawl Fights.\n\n"
            "Впереди тебя ждут сражения, новые бойцы и множество испытаний.",
            reply_markup=tutorial_keyboard(),
        )
    elif p["current_step"] == "brem_dialogue":
        await set_tutorial_step(db_pool, message.from_user.id, "campaign_intro")
        return await message.answer(
            "Брем: Теперь пора познакомиться с кампанией!\n\n"
            "Тебя ждут сражения, новые противники и награды. Я помогу тебе освоить основы.",
            reply_markup=tutorial_keyboard(),
        )
    elif p["current_step"] == "campaign_intro":
        await set_tutorial_step(db_pool, message.from_user.id, "await_level1")
        return await message.answer(
            "Брем: Ну что, пора начинать твоё первое испытание!\n\n"
            "Открой «Кампания» и выбери уровень 1.",
            reply_markup=main_menu(),
        )
    elif p["current_step"] == "await_level1":
        return await message.answer(
            "Брем: Твоё первое испытание уже ждёт! Открой «Кампания» и выбери уровень 1.",
            reply_markup=main_menu(),
        )
    await message.answer("Продолжи обучение в текущем сражении.",reply_markup=tutorial_keyboard())

@router.message(F.text=="Профиль")
async def profile(message:Message,db_pool):
    p=await get_player(db_pool,message.from_user.id)
    if not p: return await message.answer("Профиль не найден. Отправь /start.")
    await message.answer(f"👤 ПРОФИЛЬ\nИмя: {p['display_name']}\nID: {p['user_id']}\n\n🪙 Монеты: {p['coins']}\n💎 Гемы: {p['gems']}\n🏆 Следующий уровень кампании: {min(p['campaign_level'],25)}")

@router.message(F.text=="Кампания")
async def campaign(message:Message,db_pool):
    p=await get_player(db_pool,message.from_user.id)
    if not p: return await message.answer("Сначала отправь /start.")
    await message.answer(f"КАМПАНИЯ\nОткрыто до уровня {min(p['campaign_level'],25)}. Выбери испытание:",reply_markup=campaign_keyboard(min(p['campaign_level'],25)))

@router.callback_query(F.data=="locked")
async def locked(c:CallbackQuery):
    await c.answer("Сначала пройди предыдущие уровни.",show_alert=True)

@router.callback_query(F.data.startswith("level:"))
async def start_level(c:CallbackQuery,db_pool):
    level=int(c.data.split(":")[1])
    # Не перезаписываем незавершённую сессию при повторном выборе уровня.
    # Сначала предлагаем продолжить сохранённый бой.
    active_session = await _get_or_restore_session(c.from_user.id, db_pool)
    if active_session is not None:
        return await c.answer(
            "У тебя уже есть незавершённый бой. Нажми «Продолжить бой».",
            show_alert=True,
        )
    p=await get_player(db_pool,c.from_user.id)
    if not p or level>min(p["campaign_level"],25):
        return await c.answer("Этот уровень ещё закрыт.",show_alert=True)
    fighters=await get_team_battle_stats(db_pool,c.from_user.id)
    if not fighters: return await c.answer("У тебя нет бойцов.",show_alert=True)
    try: s=sessions.create(c.from_user.id,level,fighters)
    except ValueError as e: return await c.answer(str(e),show_alert=True)
    await save_active_battle(db_pool,c.from_user.id,level,sessions.export(c.from_user.id))
    await c.answer()
    opening = get_level_start(level)
    if opening:
        await c.message.answer(opening)
    if level == 1:
        await set_tutorial_step(db_pool, c.from_user.id, "level1_wait_select")
    elif level == 2:
        await set_tutorial_step(db_pool, c.from_user.id, "level2_wait_damage")
    elif level == 3:
        await set_tutorial_step(db_pool, c.from_user.id, "level3_wait_charge")
    await save_active_battle(db_pool,c.from_user.id,level,sessions.export(c.from_user.id))
    await _edit_message(
        c.message,
        _placement_text(s) + "\n\nВыбери бойца, затем свободную клетку в нижних двух рядах. Когда закончишь — нажми «Готово».",
        reply_markup=_placement_keyboard(s),
    )

def _placement_text(s):
    return _battle_text(s) + "\n\nРАССТАНОВКА: твои бойцы должны находиться в рядах 4–5."

def _placement_keyboard(s):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    rows = []
    for unit in s.battle.get_alive_units("player"):
        rows.append([InlineKeyboardButton(
            text=f"📍 {unit.fighter_name} · ряд {(unit.position-1)//5+1}, клетка {(unit.position-1)%5+1}",
            callback_data=f"place:{unit.unit_id}")])
    rows.append([InlineKeyboardButton(text="✅ Готово", callback_data="placeconfirm")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

@router.callback_query(F.data.startswith("place:"))
async def select_placement_unit(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s or s.placement_complete:
        return await c.answer("Этап расстановки уже завершён.", show_alert=True)
    uid = int(c.data.split(":", 1)[1])
    unit = s.battle.get_unit(uid)
    if unit is None or unit.side != "player" or not unit.is_alive:
        return await c.answer("Боец не найден.", show_alert=True)
    s.selected_placement_unit = uid
    await save_active_battle(db_pool, c.from_user.id, s.level, sessions.export(c.from_user.id))
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    occupied_by_others = {cell for u in s.battle.get_alive_units("player") if u.unit_id != uid for cell in u.occupied_positions}
    rows = []
    for row in (4, 5):
        cells = []
        for col in range(1, 6):
            pos = (row - 1) * 5 + col
            if pos not in occupied_by_others:
                cells.append(InlineKeyboardButton(text=f"{row}:{col}", callback_data=f"placecell:{uid}:{pos}"))
        rows.append(cells)
    rows.append([InlineKeyboardButton(text="↩ Назад", callback_data="placeback")])
    await c.answer()
    await _edit_message(
        c.message,
        f"Выбери клетку для {unit.fighter_name}:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )

@router.callback_query(F.data.startswith("placecell:"))
async def move_placement_unit(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s or s.placement_complete:
        return await c.answer("Расстановка уже завершена.", show_alert=True)
    _, uid, pos = c.data.split(":")
    uid, pos = int(uid), int(pos)
    unit = s.battle.get_unit(uid)
    if s.selected_placement_unit != uid or unit is None:
        return await c.answer("Сначала выбери бойца.", show_alert=True)
    if pos not in s.battle.PLAYER_POSITIONS or s.battle.get_unit_at(pos) not in (None, unit):
        return await c.answer("Эта клетка занята или недоступна.", show_alert=True)
    if not s.battle.move_unit(uid, pos):
        return await c.answer("Не удалось переместить бойца.", show_alert=True)
    s.selected_placement_unit = None
    await save_active_battle(db_pool, c.from_user.id, s.level, sessions.export(c.from_user.id))
    await c.answer("Позиция установлена.")
    await _edit_message(
        c.message,
        _placement_text(s) + "\n\nМожешь переставить других бойцов или нажать «Готово».",
        reply_markup=_placement_keyboard(s),
    )

@router.callback_query(F.data == "placeback")
async def placement_back(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    s.selected_placement_unit = None
    await c.answer()
    await _edit_message(c.message, _placement_text(s), reply_markup=_placement_keyboard(s))

@router.callback_query(F.data == "placeconfirm")
async def confirm_placement(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    if s.placement_complete:
        return await c.answer("Расстановка уже подтверждена.")
    s.placement_complete = True
    s.selected_placement_unit = None
    await save_active_battle(db_pool, c.from_user.id, s.level, sessions.export(c.from_user.id))
    await c.answer("Бой начинается!")
    await _edit_message(
        c.message,
        _battle_text(s) + "\n\nВыбери бойца для атаки:",
        reply_markup=_fighters_keyboard(s),
    )

def _fighters_keyboard(s):
    if not s.placement_complete:
        return _placement_keyboard(s)
    from aiogram.types import InlineKeyboardMarkup,InlineKeyboardButton
    rows=[]
    for u in s.turns.get_pending_units():
        rows.append([InlineKeyboardButton(text=f"⚔️ {u.fighter_name} ({u.current_health}/{u.max_health})",callback_data=f"choose:{u.unit_id}")])
        ability_id = {
            "Шелли": "shelly_super", "Эль Примо": "el_primo_super",
            "Пайпер": "piper_super", "Поко": "poco_super",
            "Фрэнк": "frank_super", "Динамайк": "dynamike_super",
            "Мортис": "mortis_super", "Ева": "eve_super", "Тик": "tick_super",
        }.get(u.fighter_name)
        if u.super_charge >= 100 and ability_id in s.executor.ability_handlers:
            rows.append([InlineKeyboardButton(text=f"✨ Супер {u.fighter_name}",callback_data=f"super:{u.unit_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None

def _battle_text(s):
    b=s.battle
    current_side = "игрока" if s.turns.current_side == "player" else "противников"
    lines=[f"⚔️ УРОВЕНЬ {s.level} · Раунд {s.turns.round_number}", f"Ход: {current_side}", "", format_battle_board(b)]
    last = s.last_action
    if last:
        actor = b.get_unit(int(last.get("unit_id", 0)))
        actor_name = actor.fighter_name if actor else "Боец"
        kind = last.get("kind")
        if last.get("skipped"):
            action_text = "пропустил действие" if kind != "wait" else "не смог выполнить действие"
        elif kind == "attack":
            action_text = "совершил атаку"
        elif kind == "ability":
            action_text = "применил суперспособность"
        elif kind == "defend":
            action_text = "применил защиту"
        else:
            action_text = "совершил действие"
        targets = [
            b.get_unit(int(target_id)).fighter_name
            for target_id in last.get("affected_target_ids", [])
            if b.get_unit(int(target_id)) is not None
        ]
        if targets:
            action_text += " → " + ", ".join(targets)
        damage = int(last.get("damage", 0) or 0)
        if damage > 0:
            action_text += f" · урон {damage}"
        elif damage < 0:
            action_text += f" · лечение {abs(damage)}"
        lines.append(f"Последнее действие: {actor_name} {action_text}")
    for side,title in (("player","ТВОЯ КОМАНДА"),("enemy","ПРОТИВНИКИ")):
        lines.append("\n"+title)
        for u in b.get_alive_units(side):
            statuses = []
            if u.rage_active:
                statuses.append("ЯРОСТЬ (+10% урона)")
            for effect in u.effects.values():
                if effect.name == "percent_shield":
                    statuses.append(f"ЩИТ −{effect.power}% урона · {effect.duration} ход.")
                elif effect.name == "poison":
                    statuses.append(f"ЯД · {effect.duration} ход.")
                elif effect.name == "stun":
                    statuses.append(f"ОГЛУШЕНИЕ · {effect.duration} ход.")
            status = " · " + " · ".join(statuses) if statuses else ""
            lines.append(f"• {u.fighter_name}: {u.current_health}/{u.max_health} HP{status}")
    return "\n".join(lines)

async def _get_or_restore_session(user_id, db_pool):
    session = sessions.get(user_id)
    if session is not None:
        return session
    saved = await load_active_battle(db_pool, user_id)
    if saved is None:
        return None
    data = saved["session_data"]
    if isinstance(data, str):
        import json
        data = json.loads(data)
    try:
        return sessions.restore(user_id, saved["campaign_level"], data)
    except (KeyError, TypeError, ValueError):
        await delete_active_battle(db_pool, user_id)
        return None


async def _edit_message(message: Message, text: str, reply_markup=None):
    """Редактирует существующее сообщение; игнорирует только отсутствие изменений."""
    try:
        await message.edit_text(text, reply_markup=reply_markup)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise


async def _resolve_finished_battle(message: Message, user_id: int, db_pool, s):
    """Сохраняет завершённый бой, выдаёт награды и показывает итог на месте поля."""
    await save_active_battle(db_pool, user_id, s.level, sessions.export(user_id))

    if s.battle.winner == "player":
        reward_result = await complete_campaign_level(db_pool, user_id, s.level, 25)
        daily = await record_campaign_win(db_pool, user_id)
        extra = (
            "\n🎁 Уже доступен Starr Drop! Нажми «Награды»."
            if daily["wins"] >= 3 and not daily["daily_drop_claimed"]
            else f"\nПобед сегодня: {daily['wins']}/3"
        )
        reward_lines = (
            [f"Монеты: +{reward_result['coins_awarded']} 🪙"]
            if reward_result["coins_awarded"] else []
        )
        if reward_result.get("fighter"):
            reward_lines.append(f"Новый боец: {reward_result['fighter']}")
        if reward_result.get("item"):
            reward_lines.append(f"Предмет: {reward_result['item']}")
        if reward_result.get("starr_drops"):
            reward_lines.append(f"Starr Drop: ×{reward_result['starr_drops']}")
        reward_text = (
            "\n".join(reward_lines)
            if reward_lines else "Дополнительная награда не предусмотрена."
        )
        result_text = (
            f"🏆 ПОБЕДА! Уровень {s.level} пройден.\n"
            f"{reward_text}\n"
            f"Баланс: {reward_result['balance']} 🪙{extra}"
        )
        after_scene = get_level_after(s.level)
        if s.level == 5:
            await complete_tutorial(db_pool, user_id)

        sessions.remove(user_id)
        await delete_active_battle(db_pool, user_id)
        await _edit_message(message, result_text, reply_markup=main_menu())

        # Сюжетные сцены оставляем отдельными сообщениями, как и было задумано,
        # чтобы не рисковать превысить лимит длины одного сообщения Telegram.
        if after_scene:
            await message.answer(after_scene)
        if s.level == 5:
            await message.answer(
                "Добро пожаловать в Brawl Fights! "
                "Сражайся ради славы и покажи, какой ты стратег.",
                reply_markup=main_menu(),
            )
        return

    sessions.remove(user_id)
    await delete_active_battle(db_pool, user_id)
    await _edit_message(
        message,
        "Поражение. Попробуй изменить состав и тактику.",
        reply_markup=main_menu(),
    )


async def _update_battle_screen(message: Message, db_pool, user_id: int, s, extra_text=None):
    """Сохраняет бой и редактирует текущий экран; завершённый бой переводит в итог."""
    if s.battle.is_finished:
        await _resolve_finished_battle(message, user_id, db_pool, s)
        return
    await save_active_battle(db_pool, user_id, s.level, sessions.export(user_id))
    text = _battle_text(s)
    if extra_text:
        text += "\n\n" + extra_text
    text += "\n\nТвой ход:"
    await _edit_message(message, text, reply_markup=_fighters_keyboard(s))


@router.callback_query(F.data.startswith("choose:"))
async def choose_attacker(c:CallbackQuery,db_pool):
    s=await _get_or_restore_session(c.from_user.id,db_pool)
    if not s: return await c.answer("Бой не найден.",show_alert=True)
    if not s.placement_complete:
        return await c.answer("Сначала заверши расстановку бойцов.", show_alert=True)
    uid=int(c.data.split(":")[1])
    unit=s.battle.get_unit(uid)
    if not unit or unit.side!="player" or uid not in [x.unit_id for x in s.turns.get_pending_units()]:
        return await c.answer("Этот боец сейчас не может действовать.",show_alert=True)
    targets=get_available_targets(s.battle,unit)
    if not targets: return await c.answer("Нет доступных целей.",show_alert=True)
    await c.answer()
    tutorial_text = None
    if s.level == 1:
        tutorial_text = await _advance_tutorial(
            db_pool, c.from_user.id, "level1_wait_select", "level1_wait_attack",
            "Шелли: Отлично, здесь ты можешь выбрать, что мне сделать, но сперва нам нужно атаковать!\nИспользуй кнопку «Атака», затем выбери цель и я ее атакую",
        )
    if s.level == 3 and unit.super_charge >= 100:
        tutorial_text = await _advance_tutorial(
            db_pool, c.from_user.id, "level3_wait_charge", "level3_wait_super",
            "Шелли: Отлично, выбери меня!\nКогда суперспособность заряжена, ты можешь использовать на любом бойце, после чего копить ее заново.\nИспользуй супер на мне и я атакую бойца с самым большим здоровьем тут!",
        )
    prompt = f"Кого атакует {unit.fighter_name}?"
    if tutorial_text:
        prompt = tutorial_text + "\n\n" + prompt
    await _edit_message(c.message, prompt, reply_markup=targets_keyboard(uid, targets))

@router.callback_query(F.data.startswith("super:"))
async def use_super_callback(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    if not s.placement_complete:
        return await c.answer("Сначала заверши расстановку бойцов.", show_alert=True)

    try:
        unit_id = int(c.data.split(":", 1)[1])
        result, s = sessions.use_super(c.from_user.id, unit_id)
    except (ValueError, RuntimeError) as e:
        return await c.answer(str(e), show_alert=True)

    await c.answer("Супер применён!")
    if s.level == 3:
        await _transition_tutorial_step(
            db_pool, c.from_user.id, "level3_wait_super", "level3_fighting"
        )
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("hit:"))
async def hit_target(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    if not s.placement_complete:
        return await c.answer("Сначала заверши расстановку бойцов.", show_alert=True)

    _, uid, tid = c.data.split(":")
    try:
        result, s = sessions.act(c.from_user.id, int(uid), int(tid))
    except (ValueError, RuntimeError) as e:
        return await c.answer(str(e), show_alert=True)

    await c.answer()
    tutorial_messages = []

    if s.level == 1:
        text = await _advance_tutorial(
            db_pool, c.from_user.id, "level1_wait_attack", "level1_fighting",
            "Шелли: Отлично, враг даже получил больше урона, потому что я не люблю тех, кто стоит на моем пути.\nПобеди этого врага!",
        )
        if text:
            tutorial_messages.append(text)

    if s.level == 2:
        shelly = next(
            (u for u in s.battle.get_alive_units("player") if u.fighter_name == "Шелли"),
            None,
        )
        if shelly and shelly.current_health < shelly.max_health:
            text = await _advance_tutorial(
                db_pool, c.from_user.id, "level2_wait_damage", "level2_wait_defense",
                "Шелли: Эти роботы сильные, но у меня есть аптечка.\n"
                "Это моя Защитная способность.\n"
                "Выбери меня.\n"
                "Ты можешь использовать у бойцов их защитные способности, чтоб защитить себя или своих союзников.\n"
                "Защитная способность пока не подключена в этой версии. Продолжай бой обычными атаками; "
                "защитное действие появится после согласования его параметров.",
            )
            if text:
                tutorial_messages.append(text)

    extra_text = "\n\n".join(tutorial_messages) if tutorial_messages else None
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s, extra_text)


@router.message(F.text=="Бойцы")
async def fighters(message:Message,db_pool):
    owned=await get_owned_fighters(db_pool,message.from_user.id)
    if not owned: return await message.answer("Коллекция пуста.")
    lines=["🧩 ТВОИ БОЙЦЫ"]
    for f in owned:
        lines.append(f"• {f['name']} — ур. {f['level']} | ❤️ {f['base_health']} | ⚔️ {f['base_attack']}")
    await message.answer("\n".join(lines))

@router.message(F.text=="Магазин")
async def shop(message:Message,db_pool):
    p=await get_player(db_pool,message.from_user.id)
    await message.answer(f"МАГАЗИН\nТвои гемы: {p['gems']} 💎\nПокупка бойца: 100 💎",reply_markup=shop_keyboard())

@router.callback_query(F.data.startswith("buy:"))
async def buy(c:CallbackQuery,db_pool):
    name=c.data.split(":",1)[1]
    try:
        await purchase_fighter(db_pool,c.from_user.id,name,100)
        await c.answer("Боец добавлен в коллекцию!",show_alert=True)
    except (ValueError,InsufficientFundsError) as e:
        await c.answer(str(e),show_alert=True)

@router.message(F.text=="Закрыто")
async def pvp_locked(message:Message):
    await message.answer("PvP пока закрыто. Этот режим появится в будущей версии.")


@router.message(F.text=="Команда")
async def team_screen(message:Message,db_pool):
    team=await get_team(db_pool,message.from_user.id)
    owned=await get_owned_fighters(db_pool,message.from_user.id)
    lines=["🛡 ОСНОВНАЯ КОМАНДА"]
    for slot in (1,2,3):
        item=next((x for x in team if x["slot"]==slot),None)
        lines.append(f"{slot}. {item['name']} (ур. {item['level']})" if item else f"{slot}. — пусто")
    lines.append("\nЧтобы изменить слот, выбери бойца:")
    from aiogram.types import InlineKeyboardMarkup,InlineKeyboardButton
    rows=[]
    for slot in (1,2,3):
        for f in owned:
            rows.append([InlineKeyboardButton(text=f"Слот {slot}: {f['name']}",callback_data=f"teamset:{slot}:{f['player_fighter_id']}")])
        rows.append([InlineKeyboardButton(text=f"Очистить слот {slot}",callback_data=f"teamclear:{slot}")])
    await message.answer("\n".join(lines),reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith("teamset:"))
async def team_set_callback(c:CallbackQuery,db_pool):
    try:
        _,slot,fighter_id=c.data.split(":")
        await set_team_slot(db_pool,c.from_user.id,int(slot),int(fighter_id))
        await c.answer("Состав обновлён!")
        team=await get_team(db_pool,c.from_user.id)
        await c.message.answer("🛡 Команда:\n"+"\n".join(f"{x['slot']}. {x['name']}" for x in team))
    except (ValueError,RuntimeError) as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data.startswith("teamclear:"))
async def team_clear_callback(c:CallbackQuery, db_pool):
    try:
        slot = int(c.data.split(":", 1)[1])
        removed = await clear_team_slot(db_pool, c.from_user.id, slot)
        await c.answer("Слот очищен." if removed else "Слот уже пуст.")
        team = await get_team(db_pool, c.from_user.id)
        lines = [f"{x['slot']}. {x['name']}" for x in team]
        await c.message.answer("🛡 Команда:\n" + ("\n".join(lines) if lines else "Команда пока пуста."))
    except (ValueError, RuntimeError) as e:
        await c.answer(str(e), show_alert=True)

@router.message(F.text=="Инвентарь")
async def inventory_screen(message:Message,db_pool):
    items=await get_inventory(db_pool,message.from_user.id)
    if not items:
        return await message.answer("🎒 Инвентарь пока пуст. Предметы будут появляться здесь после получения наград кампании.")
    labels={"weapon":"Оружие","defense":"Броня","campaign":"Предмет кампании"}
    lines=["🎒 ИНВЕНТАРЬ"]
    for item in items:
        lines.append(f"• {item['name']} ×{item['quantity']} — {labels.get(item['item_type'], 'Предмет')}")
        if item["description"]:
            lines.append(f"  {item['description']}")
    lines.append("\nПредметы с типом «оружие» и «броня» здесь пока являются наградами кампании. Чтобы они влияли на бой, им нужны отдельные шаблоны экипировки с подтверждёнными характеристиками.")
    await message.answer("\n".join(lines))


@router.message(F.text=="Экипировка")
async def equipment_screen(message:Message,db_pool):
    items=await get_equipment(db_pool,message.from_user.id)
    owned=await get_owned_fighters(db_pool,message.from_user.id)
    if not items:
        return await message.answer("🎒 Экипировка пока не получена. Обычные предметы можно получить из Starr Drop в разделе «Награды».")
    from aiogram.types import InlineKeyboardMarkup,InlineKeyboardButton
    rows=[]; lines=["🎒 ЭКИПИРОВКА"]
    rarity_names={"common":"Обычная","rare":"Редкая","epic":"Эпическая"}
    stat_names={"attack":"атака","health":"здоровье"}
    for item in items:
        stats=item["base_stats"] or {}
        if isinstance(stats,str):
            import json
            try: stats=json.loads(stats)
            except (TypeError,ValueError): stats={}
        lines.append(f"\n• {item['name']} — {rarity_names.get(item['rarity'], item['rarity'])}"+(" · надето" if item["is_equipped"] else ""))
        if stats:
            stat_text=[f"+{value} {stat_names[key]}" for key,value in stats.items() if key in stat_names and isinstance(value,(int,float)) and value]
            if stat_text: lines.append("  Бонусы: "+", ".join(stat_text))
        effect=item["effect"]
        if effect:
            lines.append(f"  Эффект: {effect}")
        for fighter in owned:
            rows.append([InlineKeyboardButton(text=f"Надеть {item['name']} → {fighter['name']}",callback_data=f"equip:{item['player_equipment_id']}:{fighter['player_fighter_id']}")])
        if item["rarity"]!="epic":
            next_cost=250 if item["rarity"]=="common" else 400
            rows.append([InlineKeyboardButton(text=f"Улучшить {item['name']} · {next_cost} 🪙",callback_data=f"upgrade:{item['player_equipment_id']}")])
    lines.append("\nУ каждого бойца может быть надето не больше одного оружия и одной брони. Броня увеличивает максимальное здоровье, оружие — итоговый прямой урон.")
    await message.answer("\n".join(lines),reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith("equip:"))
async def equip_callback(c:CallbackQuery,db_pool):
    try:
        _,item_id,fighter_id=c.data.split(":")
        await equip_item(db_pool,c.from_user.id,int(item_id),int(fighter_id))
        await c.answer("Экипировка надета")
        await c.message.answer("Предмет успешно назначен бойцу. Его характеристики будут учтены в следующем бою.")
    except (ValueError,RuntimeError) as e:
        await c.answer(str(e),show_alert=True)

@router.callback_query(F.data.startswith("upgrade:"))
async def upgrade_callback(c:CallbackQuery,db_pool):
    try:
        item_id=int(c.data.split(":")[1])
        rarity,balance=await upgrade_equipment(db_pool,c.from_user.id,item_id)
        await c.answer(f"Улучшено до {rarity}!",show_alert=True)
        await c.message.answer(f"Экипировка улучшена. Остаток: {balance} 🪙")
    except (ValueError,InsufficientFundsError) as e:
        await c.answer(str(e),show_alert=True)

@router.message(F.text=="Награды")
async def rewards_screen(message:Message,db_pool):
    stats=await get_daily_stats(db_pool,message.from_user.id)
    wins=stats["wins"] if stats else 0
    claimed=stats["daily_drop_claimed"] if stats else False
    pending=await get_pending_campaign_starr_drops(db_pool,message.from_user.id)
    from aiogram.types import InlineKeyboardMarkup,InlineKeyboardButton
    rows=[]
    if not claimed and wins>=3:
        rows.append([InlineKeyboardButton(text="Открыть ежедневный Starr Drop",callback_data="claim_drop")])
    for drop in pending[:10]:
        data=drop["reward_data"] or {}
        level=data.get("level") if isinstance(data,dict) else None
        label=f"Открыть Starr Drop · уровень {level}" if level else "Открыть Starr Drop кампании"
        rows.append([InlineKeyboardButton(text=label,callback_data=f"campaign_drop:{drop['drop_id']}")])
    status="уже получен сегодня" if claimed else ("готов к открытию!" if wins>=3 else "ещё не доступен")
    text=(f"🎁 НАГРАДЫ\nПобеды сегодня: {wins}/3\nЕжедневный Starr Drop: {status}\n"
          f"Неоткрытые кампанийные Starr Drop: {len(pending)}")
    await message.answer(text,reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None)


def _starr_drop_reward_text(reward):
    if reward["type"]=="fighter":
        return f"🎉 Новый боец: {reward['name']}!"
    if reward["type"]=="equipment":
        rarity_names={"common":"обычная","rare":"редкая","epic":"эпическая"}
        rarity=rarity_names.get(reward["rarity"],reward["rarity"])
        return f"🎉 Новая экипировка: {reward['name']} — {rarity}!\nОткрой раздел «Экипировка», чтобы назначить предмет бойцу."
    return f"🎉 Ты получил {reward['amount']} монет!"


@router.callback_query(F.data=="claim_drop")
async def claim_drop_callback(c:CallbackQuery,db_pool):
    try:
        reward=await claim_daily_starr_drop(db_pool,c.from_user.id)
        await c.answer("Starr Drop открыт!")
        await c.message.answer(_starr_drop_reward_text(reward),reply_markup=main_menu())
    except ValueError as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data.startswith("campaign_drop:"))
async def campaign_drop_callback(c:CallbackQuery,db_pool):
    try:
        drop_id=int(c.data.split(":",1)[1])
        reward=await open_campaign_starr_drop(db_pool,c.from_user.id,drop_id)
        await c.answer("Starr Drop открыт!")
        await c.message.answer(_starr_drop_reward_text(reward),reply_markup=main_menu())
    except (ValueError,TypeError) as e:
        await c.answer(str(e),show_alert=True)


@router.message(F.text=="Скины")
async def skins_screen(message:Message,db_pool):
    skins=await get_skin_catalog(db_pool,message.from_user.id)
    if not skins:
        return await message.answer("🎨 Пока нет доступных скинов. Сначала открой новых бойцов.")
    from aiogram.types import InlineKeyboardMarkup,InlineKeyboardButton
    rows=[]; lines=["🎨 СКИНЫ БОЙЦОВ", "Покупка нового скина — 50 💎"]
    for skin in skins:
        status="приобретён" if skin["is_owned"] else "50 💎"
        lines.append(f"• {skin['fighter_name']}: {skin['name']} — {status}")
        if skin["is_owned"]:
            rows.append([InlineKeyboardButton(text=f"Надеть: {skin['name']}",callback_data=f"skinuse:{skin['skin_id']}")])
        else:
            rows.append([InlineKeyboardButton(text=f"Купить: {skin['name']} · 50 💎",callback_data=f"skinbuy:{skin['skin_id']}")])
    await message.answer("\n".join(lines),reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith("skinbuy:"))
async def skin_buy_callback(c:CallbackQuery,db_pool):
    try:
        skin_id=int(c.data.split(":",1)[1])
        balance=await purchase_skin(db_pool,c.from_user.id,skin_id,50)
        await c.answer("Скин куплен!")
        await c.message.answer(f"🎨 Скин добавлен в коллекцию. Остаток: {balance} 💎")
    except (ValueError,InsufficientFundsError) as e:
        await c.answer(str(e),show_alert=True)

@router.callback_query(F.data.startswith("skinuse:"))
async def skin_use_callback(c:CallbackQuery,db_pool):
    try:
        skin_id=int(c.data.split(":",1)[1])
        await set_active_skin(db_pool,c.from_user.id,skin_id)
        await c.answer("Внешний вид бойца изменён!")
        await c.message.answer("🎨 Скин экипирован.")
    except ValueError as e:
        await c.answer(str(e),show_alert=True)


@router.message(F.text=="Продолжить бой")
async def continue_battle_handler(message: Message, db_pool):
    session = await _get_or_restore_session(message.from_user.id, db_pool)
    if session is None:
        return await message.answer("Активного боя нет.", reply_markup=main_menu())

    if session.battle.is_finished:
        battle_message = await message.answer(_battle_text(session))
        return await _resolve_finished_battle(
            battle_message, message.from_user.id, db_pool, session
        )

    if not session.placement_complete:
        return await message.answer(
            _placement_text(session),
            reply_markup=_placement_keyboard(session),
        )

    await message.answer(
        _battle_text(session) + "\n\nТвой ход:",
        reply_markup=_fighters_keyboard(session),
    )
