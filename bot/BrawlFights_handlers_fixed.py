from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.exceptions import TelegramBadRequest
from database.queries import (register_player,get_player,get_tutorial_progress,set_tutorial_step,
    complete_tutorial,get_owned_fighters,get_campaign_progress,complete_campaign_level,
    purchase_fighter,InsufficientFundsError,get_team,set_team_slot,clear_team_slot,get_equipment,equip_item,upgrade_equipment,record_campaign_win,get_daily_stats,get_pending_campaign_starr_drops,get_pending_daily_starr_drops,open_campaign_starr_drop,get_team_battle_stats,get_skin_catalog,get_fighter_skin_options,purchase_skin,set_active_skin,save_active_battle,load_active_battle,delete_active_battle,get_inventory,reset_player_progress,grant_lucky_starr_drop)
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
    await message.answer("Brawl Fights — пошаговая тактическая RPG. Выбирай бойца, затем действие. Команда /start открывает главное меню.")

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

@router.callback_query(F.data.in_({"placeconfirm", "placement_confirm", "ready"}))
async def confirm_placement(c: CallbackQuery, db_pool):
    """Надёжно завершает расстановку и открывает экран боя.

    Callback подтверждается Telegram сразу, до любых запросов к БД.
    Даже если сохранение снимка или редактирование старого сообщения
    завершится ошибкой, игрок получает экран боя, а ошибка попадает в лог.
    Повторный клик безопасен и не сбрасывает уже сделанные действия.
    """
    import logging
    logger = logging.getLogger(__name__)

    # Важно: Telegram ждёт answerCallbackQuery. Раньше он вызывался ПОСЛЕ
    # обращения к БД, из-за чего при зависшем/ошибочном запросе кнопка
    # визуально "ничего не делала".
    try:
        await c.answer("Запускаю бой…")
    except Exception:
        logger.exception("Не удалось подтвердить callback расстановки")

    try:
        s = await _get_or_restore_session(c.from_user.id, db_pool)
    except Exception:
        logger.exception("Ошибка загрузки боя при подтверждении расстановки user_id=%s", c.from_user.id)
        await c.bot.send_message(
            c.from_user.id,
            "Не удалось загрузить текущий бой. Прогресс не сброшен. "
            "Попробуй ещё раз или используй /cancel_battle для отмены боя."
        )
        return

    if not s:
        await c.bot.send_message(
            c.from_user.id,
            "Активный бой не найден. Прогресс кампании сохранён. "
            "Открой кампанию и запусти уровень заново."
        )
        return

    try:
        if not s.placement_complete:
            s.confirm_placement()

        # Защитная нормализация фазы. После расстановки первым всегда ходит игрок.
        s.placement_complete = True
        s.selected_placement_unit = None
        s.turns.current_side = "player"
        s.turns.acted_unit_ids.clear()

        pending = s.turns.get_pending_units()
        if not pending:
            # Восстанавливаем список действий из живых не-призванных бойцов.
            # Если список всё равно пуст, не показываем ложный экран боя.
            live_players = [
                u for u in s.battle.get_alive_units("player")
                if not getattr(u, "is_summon", False)
            ]
            if live_players:
                s.turns.acted_unit_ids = set()
                pending = s.turns.get_pending_units()

        if not pending:
            raise RuntimeError(
                "После подтверждения расстановки нет доступных бойцов: "
                f"alive_players={len(s.battle.get_alive_units('player'))}, "
                f"battle_finished={s.battle.is_finished}, "
                f"current_side={s.turns.current_side}"
            )

        battle_text = _battle_text(s) + "\n\nВыбери бойца для действия:"
        keyboard = _fighters_keyboard(s)

    except Exception as exc:
        logger.exception("Ошибка подготовки экрана боя user_id=%s", c.from_user.id)
        await c.bot.send_message(
            c.from_user.id,
            "Не удалось подготовить экран боя. Сама расстановка сохранена в памяти. "
            f"Причина: {str(exc)[:300]}"
        )
        return

    # Снимок сохраняем, но ошибка БД не должна блокировать начало боя.
    try:
        await save_active_battle(
            db_pool, c.from_user.id, s.level, sessions.export(c.from_user.id)
        )
    except Exception:
        logger.exception("Не удалось сохранить бой после расстановки user_id=%s", c.from_user.id)
        try:
            await c.bot.send_message(
                c.from_user.id,
                "⚠️ Бой запускается, но не удалось сохранить его снимок в базе. "
                "Не перезапускай бота до устранения ошибки."
            )
        except Exception:
            logger.exception("Не удалось отправить предупреждение о сохранении боя")

    # Старая клавиатура расстановки отключается только как дополнительная мера.
    try:
        await c.message.edit_reply_markup(reply_markup=None)
    except Exception:
        logger.debug("Не удалось убрать старую клавиатуру расстановки", exc_info=True)

    # Отдельное сообщение гарантирует, что экран с боевыми действиями будет виден.
    try:
        await c.bot.send_message(c.from_user.id, battle_text, reply_markup=keyboard)
    except Exception:
        logger.exception("Не удалось отправить экран боя через bot.send_message")
        try:
            await c.message.answer(battle_text, reply_markup=keyboard)
        except Exception:
            logger.exception("Не удалось отправить экран боя через message.answer")
            raise


def _fighters_keyboard(s):
    if not s.placement_complete:
        return _placement_keyboard(s)
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    rows = [
        [InlineKeyboardButton(text=f"⚔️ {u.fighter_name} ({u.current_health}/{u.max_health})", callback_data=f"choose:{u.unit_id}")]
        for u in s.turns.get_pending_units()
    ]
    rows.append([InlineKeyboardButton(text="ℹ️ Инфо о бойцах", callback_data="info")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _fighter_action_keyboard(s, unit):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    from game.character_info import SKIN_ABILITIES, PLAYER_ABILITIES
    skin_actions = SKIN_ABILITIES.get(unit.skin_name, {})
    base_actions = PLAYER_ABILITIES.get(unit.fighter_name, {})
    attack_label = skin_actions.get("attack_name", base_actions.get("attack_name", "Атака"))
    defense_label = skin_actions.get("defense_name", base_actions.get("defense_name", "Защитная способность"))
    rows = [[InlineKeyboardButton(text=f"⚔️ {attack_label}", callback_data=f"attack:{unit.unit_id}")]]
    if s.level >= 2:
        rows.append([InlineKeyboardButton(text=f"🛡 {defense_label}", callback_data=f"defend:{unit.unit_id}")])
    if s.level >= 3:
        super_names = {
            "Шелли": "Суперобстрел", "Эль Примо": "Могучий локоть",
            "Пайпер": "Мерри Поппинс", "Поко": "Музыкальный аккорд",
            "Динамайк": "Большой взрыв", "Мортис": "Порождение ночи",
            "Ева": "В атаку, дети!", "Фрэнк": "Гроссмейстерский удар",
            "Тик": "Головоломка",
        }
        super_id = {
            "Шелли": "shelly_super", "Эль Примо": "el_primo_super",
            "Пайпер": "piper_super", "Поко": "poco_super",
            "Динамайк": "dynamike_super", "Мортис": "mortis_super",
            "Ева": "eve_super", "Фрэнк": "frank_super", "Тик": "tick_super",
        }.get(unit.fighter_name)
        if super_id and super_id in s.executor.ability_handlers:
            rows.append([InlineKeyboardButton(text=f"✨ {super_names.get(unit.fighter_name, 'Супер')} ({s.battle.get_team_super_charge()}%)", callback_data=f"super:{unit.unit_id}")])
    rows.append([InlineKeyboardButton(text="ℹ️ Инфо", callback_data="info")])
    rows.append([InlineKeyboardButton(text="↩️ Назад к бойцам", callback_data="battleback")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _ally_targets_keyboard(s, actor):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    rows = [[InlineKeyboardButton(text=f"{u.fighter_name} · {u.current_health}/{u.max_health} HP", callback_data=f"dtarget:{actor.unit_id}:{u.unit_id}")]
            for u in s.battle.get_alive_units(actor.side)]
    rows.append([InlineKeyboardButton(text="↩️ Назад", callback_data=f"choose:{actor.unit_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _info_keyboard(s):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    rows = []
    for side, label in (("player", "🟦"), ("enemy", "🔴")):
        for u in s.battle.get_alive_units(side):
            rows.append([InlineKeyboardButton(text=f"{label} {u.fighter_name} · {u.current_health}/{u.max_health} HP", callback_data=f"info:{u.unit_id}")])
    rows.append([InlineKeyboardButton(text="↩️ Назад к бою", callback_data="battleback")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _info_text(s, unit):
    from game.character_info import ability_lines
    lines = [
        f"ℹ️ {unit.fighter_name}",
        f"Сторона: {'твоя команда' if unit.side == 'player' else 'противники'}",
        f"Здоровье: {unit.current_health}/{unit.max_health} HP",
    ]
    lines.extend(ability_lines(
        unit.fighter_name, unit.attack, unit.attack_hits,
        enemy=(unit.side == "enemy"), skin_name=unit.skin_name,
    ))
    if unit.fighter_name == "Робот из прошлого" and unit.side == "enemy":
        lines.append(f"Текущий накопленный урон: {unit.past_robot_damage}")
    if unit.fighter_name == "Робот из прошлого" and unit.unit_id in s.battle.special_turn_limits:
        lines.append(f"Особое правило уровня: исчезает через ограниченное число ходов (лимит: {s.battle.special_turn_limits[unit.unit_id]}).")
    if unit.damage_bonus:
        lines.append(f"Бонус экипировки к урону: +{unit.damage_bonus}")
    if unit.side == "player":
        lines.append(f"Общий заряд суперспособности команды: {s.battle.get_team_super_charge()}%")
    if unit.effects:
        lines.append("Активные эффекты:")
        effect_names = {
            "percent_shield": "Снижение входящего урона",
            "damage_intercept": "Перенаправление урона на защитника",
            "damage_vampirism": "Вампиризм",
            "venom_guard": "Ядовитая защита",
            "damage_reflect": "Отражение урона",
            "negative_immunity": "Иммунитет к отрицательным эффектам",
            "weakness": "Снижение атаки",
            "damage_boost": "Усиление урона",
            "damage_taken_up": "Уязвимость к урону",
            "dodge_chance": "Шанс уклонения",
            "silence": "Запрет суперспособности",
            "skin_charge_dynamike": "Зарядка магической защиты",
            "poison": "Яд",
            "stun": "Оглушение",
        }
        for effect in unit.effects.values():
            lines.append(f"• {effect_names.get(effect.name, effect.name)}: {effect.duration} ход. · сила {effect.power}")
    return "\n".join(lines)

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
        elif kind == "defensive":
            action_text = "применил защитную способность"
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
                elif effect.name == "damage_intercept":
                    statuses.append(f"ПЕРЕХВАТ УРОНА {effect.power}% · {effect.duration} ход.")
                elif effect.name == "damage_vampirism":
                    statuses.append(f"ВАМПИРИЗМ {effect.power}% · {effect.duration} ход.")
                elif effect.name == "venom_guard":
                    statuses.append(f"ЯДОВИТАЯ ЗАЩИТА · {effect.duration} ход.")
                elif effect.name == "damage_reflect":
                    statuses.append(f"ОТРАЖЕНИЕ {effect.power} урона · {effect.duration} ход.")
                elif effect.name == "negative_immunity":
                    statuses.append(f"ИММУНИТЕТ · {effect.duration} ход.")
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
        import logging
        logging.getLogger(__name__).exception(
            "Не удалось восстановить сохранённый бой пользователя %s; запись оставлена в БД",
            user_id,
        )
        return None


async def _edit_message(message: Message, text: str, reply_markup=None):
    """Редактирует существующее сообщение; игнорирует только отсутствие изменений."""
    try:
        await message.edit_text(text, reply_markup=reply_markup)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise


async def _show_battle_result(message: Message, text: str):
    """Показывает итог боя и отдельным сообщением прикрепляет Reply-клавиатуру.

    Telegram не разрешает использовать ReplyKeyboardMarkup в edit_text:
    редактируемое сообщение поддерживает только InlineKeyboardMarkup.
    """
    await _edit_message(message, text)
    await message.answer("Главное меню:", reply_markup=main_menu())


async def _resolve_finished_battle(message: Message, user_id: int, db_pool, s):
    """Показывает итог и только после успешного редактирования закрывает сессию.

    completion_result сохраняется в снимке боя. Если Telegram временно не
    принял edit_text, игрок сможет нажать «Продолжить бой»: награды повторно
    не начисляются, а показ итогового экрана будет повторён.
    """
    # Если награды уже выданы, не выполняем их повторно.
    if s.completion_result:
        await _show_battle_result(message, s.completion_result)
        sessions.remove(user_id)
        await delete_active_battle(db_pool, user_id)
        return

    await save_active_battle(db_pool, user_id, s.level, sessions.export(user_id))

    if s.battle.winner == "player":
        reward_result = await complete_campaign_level(db_pool, user_id, s.level, 25)
        if s.battle.lucky_drop_earned:
            await grant_lucky_starr_drop(db_pool, user_id, s.level)
        daily = await record_campaign_win(db_pool, user_id)
        extra = (
            "\n🎁 За эту победу получен Starr Drop! Нажми «Награды»."
            if daily["drop_earned"]
            else f"\nПобед, дающих Starr Drop, сегодня: {min(daily['wins'], 3)}/3"
        )
        reward_lines = (
            [f"Монеты: +{reward_result['coins_awarded']} 🪙"]
            if reward_result["coins_awarded"] else []
        )
        if reward_result.get("fighter"):
            reward_lines.append(f"Новый боец: {reward_result['fighter']}")
        if reward_result.get("item"):
            reward_lines.append(f"Новая экипировка: {reward_result['item']} (раздел «Экипировка»)")
        if reward_result.get("starr_drops"):
            reward_lines.append(f"Starr Drop: ×{reward_result['starr_drops']}")
        if s.battle.lucky_drop_earned:
            reward_lines.append("Везучий удар: получен дополнительный Starr Drop!")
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

        # Сначала фиксируем итог, затем пытаемся показать его в Telegram.
        # Если edit_text завершится ошибкой, снимок останется доступен.
        s.completion_result = result_text
        await save_active_battle(db_pool, user_id, s.level, sessions.export(user_id))
        await _show_battle_result(message, result_text)

        sessions.remove(user_id)
        await delete_active_battle(db_pool, user_id)

        if after_scene:
            await message.answer(after_scene)
        if s.level == 5:
            await message.answer(
                "Добро пожаловать в Brawl Fights! "
                "Сражайся ради славы и покажи, какой ты стратег.",
                reply_markup=main_menu(),
            )
        return

    result_text = "Поражение. Попробуй изменить состав и тактику."
    s.completion_result = result_text
    await save_active_battle(db_pool, user_id, s.level, sessions.export(user_id))
    await _show_battle_result(message, result_text)
    sessions.remove(user_id)
    await delete_active_battle(db_pool, user_id)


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
async def choose_attacker(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    if not s.placement_complete:
        return await c.answer("Сначала заверши расстановку бойцов.", show_alert=True)
    uid = int(c.data.split(":", 1)[1])
    unit = s.battle.get_unit(uid)
    if not unit or unit.side != "player" or uid not in [x.unit_id for x in s.turns.get_pending_units()]:
        return await c.answer("Этот боец сейчас не может действовать.", show_alert=True)
    await c.answer()
    prompt = f"Выбран {unit.fighter_name}. Какое действие выполнить?"
    if s.level == 1:
        tutorial_text = await _advance_tutorial(
            db_pool, c.from_user.id, "level1_wait_select", "level1_wait_attack",
            "Шелли: Сначала нам доступна только обычная атака. Нажми «Атака», а затем выбери цель!",
        )
        if tutorial_text:
            prompt = tutorial_text + "\n\n" + prompt
    elif s.level == 2 and unit.fighter_name == "Шелли":
        tutorial_text = await _advance_tutorial(
            db_pool, c.from_user.id, "level2_wait_defense", "level2_select_defense",
            "Шелли: Теперь можно использовать мою аптечку! Выбери «Защитная способность», а затем союзника, которого нужно вылечить на 55 HP.",
        )
        if tutorial_text:
            prompt = tutorial_text + "\n\n" + prompt
    elif s.level == 3 and s.battle.get_team_super_charge() >= 100:
        tutorial_text = await _advance_tutorial(
            db_pool, c.from_user.id, "level3_wait_charge", "level3_wait_super",
            "Шелли: Супер полностью заряжен! Выбери суперспособность, чтобы применить её.",
        )
        if tutorial_text:
            prompt = tutorial_text + "\n\n" + prompt
    await _edit_message(c.message, prompt, reply_markup=_fighter_action_keyboard(s, unit))


@router.callback_query(F.data == "battleback")
async def battle_back(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    await c.answer()
    await _edit_message(c.message, _battle_text(s) + "\n\nТвой ход:", reply_markup=_fighters_keyboard(s))


@router.callback_query(F.data == "info")
async def battle_info(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    await c.answer()
    await _edit_message(c.message, "ℹ️ Информация о бойцах и противниках. Выбери персонажа:", reply_markup=_info_keyboard(s))


@router.callback_query(F.data.startswith("info:"))
async def battle_info_unit(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    unit = s.battle.get_unit(int(c.data.split(":", 1)[1]))
    if unit is None:
        return await c.answer("Персонаж не найден.", show_alert=True)
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    await c.answer()
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="↩️ К списку", callback_data="info")], [InlineKeyboardButton(text="⚔️ Назад к бою", callback_data="battleback")]])
    await _edit_message(c.message, _info_text(s, unit), reply_markup=markup)


@router.callback_query(F.data.startswith("attack:"))
async def select_attack(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    uid = int(c.data.split(":", 1)[1])
    unit = s.battle.get_unit(uid)
    if unit is None or uid not in [x.unit_id for x in s.turns.get_pending_units()]:
        return await c.answer("Этот боец уже не может действовать.", show_alert=True)
    targets = get_available_targets(s.battle, unit)
    if not targets:
        return await c.answer("Нет доступных целей.", show_alert=True)
    await c.answer()
    from game.character_info import SKIN_ABILITIES
    attack_name = SKIN_ABILITIES.get(unit.skin_name, {}).get("attack_name", "обычную атаку")
    await _edit_message(c.message, f"{unit.fighter_name} применяет «{attack_name}». Выбери цель:", reply_markup=targets_keyboard(uid, targets))


@router.callback_query(F.data.startswith("defend:"))
async def select_defensive(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    if s.level < 2:
        return await c.answer("Защитные способности откроются со 2-го уровня.", show_alert=True)
    uid = int(c.data.split(":", 1)[1])
    unit = s.battle.get_unit(uid)
    if unit is None or uid not in [x.unit_id for x in s.turns.get_pending_units()]:
        return await c.answer("Этот боец уже не может действовать.", show_alert=True)
    if (unit.fighter_name == "Поко" and unit.skin_name != "Фантом Поко") or unit.skin_name == "Яблочная Ева":
        try:
            _, s = sessions.use_defensive(c.from_user.id, uid)
        except (ValueError, RuntimeError) as exc:
            return await c.answer(str(exc), show_alert=True)
        await c.answer("Защитная способность применена!")
        await _update_battle_screen(c.message, db_pool, c.from_user.id, s)
        return
    await c.answer()
    from game.character_info import SKIN_ABILITIES
    defense_name = SKIN_ABILITIES.get(unit.skin_name, {}).get("defense_name", "защитной способности")
    await _edit_message(c.message, f"{unit.fighter_name} применяет «{defense_name}». Выбери союзника:", reply_markup=_ally_targets_keyboard(s, unit))


@router.callback_query(F.data.startswith("dtarget:"))
async def apply_defensive_target(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    _, uid, tid = c.data.split(":")
    try:
        _, s = sessions.use_defensive(c.from_user.id, int(uid), int(tid))
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Защитная способность применена!")
    if s.level == 2 and s.battle.get_unit(int(uid)).fighter_name == "Шелли":
        await _transition_tutorial_step(db_pool, c.from_user.id, "level2_select_defense", "level2_fighting")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("super:"))
async def use_super_callback(c: CallbackQuery, db_pool):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    if not s.placement_complete:
        return await c.answer("Сначала заверши расстановку бойцов.", show_alert=True)
    unit_id = int(c.data.split(":", 1)[1])
    unit = s.battle.get_unit(unit_id)
    if unit is None or unit_id not in [u.unit_id for u in s.turns.get_pending_units()]:
        return await c.answer("Этот боец уже не может действовать.", show_alert=True)
    if s.level < 3:
        return await c.answer("Суперспособности откроются с 3-го уровня кампании.", show_alert=True)
    # Суперы выбирают цель и дополнительные действия автоматически по правилам способности.
    # Игрок выбирает только бойца, который применяет общий супер.
    await _perform_super(c, db_pool, unit_id, None)


async def _perform_super(c: CallbackQuery, db_pool, unit_id: int, target_id: int | None):
    s = await _get_or_restore_session(c.from_user.id, db_pool)
    if not s:
        return await c.answer("Бой не найден.", show_alert=True)
    try:
        _, s = sessions.use_super(c.from_user.id, unit_id, target_id)
    except (ValueError, RuntimeError) as exc:
        return await c.answer(str(exc), show_alert=True)
    await c.answer("Супер применён!")
    if s.level == 3:
        await _transition_tutorial_step(db_pool, c.from_user.id, "level3_wait_super", "level3_fighting")
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s)


@router.callback_query(F.data.startswith("supertarget:"))
async def super_target_callback(c: CallbackQuery, db_pool):
    _, uid, tid = c.data.split(":")
    await _perform_super(c, db_pool, int(uid), int(tid))


@router.callback_query(F.data.startswith("supercell:"))
async def super_cell_callback(c: CallbackQuery, db_pool):
    _, uid, position = c.data.split(":")
    await _perform_super(c, db_pool, int(uid), int(position))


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
                "Защитная способность позволяет каждому бойцу применить собственный эффект на союзника. "
                "Выбери Шелли, нажми «Защитная способность» и выбери союзника для лечения на 55 HP.",
            )
            if text:
                tutorial_messages.append(text)

    extra_text = "\n\n".join(tutorial_messages) if tutorial_messages else None
    await _update_battle_screen(c.message, db_pool, c.from_user.id, s, extra_text)


def _owned_fighters_keyboard(owned):
    rows = [
        [InlineKeyboardButton(
            text=f"{fighter['name']} · ур. {fighter['level']}",
            callback_data=f"fightercard:{fighter['fighter_id']}",
        )]
        for fighter in owned
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _fighter_card_content(db_pool, user_id, fighter_id):
    owned = await get_owned_fighters(db_pool, user_id)
    fighter = next((f for f in owned if int(f["fighter_id"]) == fighter_id), None)
    if fighter is None:
        raise ValueError("Этого бойца нет в твоей коллекции.")
    from game.character_info import ability_lines
    rarity_names = {"common": "обычная", "rare": "редкая", "epic": "эпическая"}
    lines = [
        f"🧩 {fighter['name']}",
        f"Редкость: {rarity_names.get(fighter['rarity'], fighter['rarity'])}",
        f"Уровень: {fighter['level']} · опыт: {fighter['experience']}",
        f"Здоровье: {fighter['base_health']} HP",
        f"Атака: {fighter['base_attack']} урона за попадание",
        f"Описание: {fighter['description']}",
        "",
        "СПОСОБНОСТИ",
    ]
    lines.extend(ability_lines(
        fighter["name"], int(fighter["base_attack"]), 1, enemy=False,
        skin_name=fighter.get("active_skin_name"),
    ))
    skins = await get_fighter_skin_options(db_pool, user_id, fighter_id)
    lines.extend(["", "🎨 СКИНЫ", "Скин меняет обычную атаку A и защитную способность Z. Суперспособность S остаётся прежней."])
    if not skins:
        lines.append("Для этого бойца пока нет скинов.")
    else:
        for skin in skins:
            status = "надет" if skin["is_active"] else ("есть" if skin["is_owned"] else "50 💎")
            lines.append(f"• {skin['name']} — {status}")
            if skin["description"]:
                lines.append(f"  {skin['description']}")
    rows = []
    for skin in skins:
        if skin["is_owned"] and not skin["is_active"]:
            rows.append([InlineKeyboardButton(
                text=f"Надеть: {skin['name']}",
                callback_data=f"fighter_skin_use:{fighter_id}:{skin['skin_id']}",
            )])
        elif not skin["is_owned"] and not skin["is_default"]:
            rows.append([InlineKeyboardButton(
                text=f"Купить: {skin['name']} · 50 💎",
                callback_data=f"fighter_skin_buy:{fighter_id}:{skin['skin_id']}",
            )])
    rows.append([InlineKeyboardButton(text="↩️ К списку бойцов", callback_data="fightersback")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(F.text=="Бойцы")
async def fighters(message:Message,db_pool):
    owned=await get_owned_fighters(db_pool,message.from_user.id)
    if not owned:
        return await message.answer("Коллекция пуста.")
    await message.answer("🧩 ТВОИ БОЙЦЫ\nВыбери персонажа, чтобы посмотреть характеристики, способности и сменить скин:", reply_markup=_owned_fighters_keyboard(owned))


@router.callback_query(F.data.startswith("fightercard:"))
async def fighter_card_callback(c:CallbackQuery,db_pool):
    try:
        fighter_id=int(c.data.split(":",1)[1])
        text,keyboard=await _fighter_card_content(db_pool,c.from_user.id,fighter_id)
        await c.answer()
        await _edit_message(c.message,text,reply_markup=keyboard)
    except (ValueError,TypeError) as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data=="fightersback")
async def fighters_back_callback(c:CallbackQuery,db_pool):
    owned=await get_owned_fighters(db_pool,c.from_user.id)
    await c.answer()
    await _edit_message(c.message,"🧩 ТВОИ БОЙЦЫ\nВыбери персонажа, чтобы посмотреть характеристики, способности и сменить скин:",reply_markup=_owned_fighters_keyboard(owned))


@router.callback_query(F.data.startswith("fighter_skin_use:"))
async def fighter_skin_use_callback(c:CallbackQuery,db_pool):
    try:
        _,fighter_id,skin_id=c.data.split(":",2)
        fighter_id,skin_id=int(fighter_id),int(skin_id)
        await set_active_skin(db_pool,c.from_user.id,skin_id)
        text,keyboard=await _fighter_card_content(db_pool,c.from_user.id,fighter_id)
        await c.answer("Скин надет!")
        await _edit_message(c.message,text,reply_markup=keyboard)
    except (ValueError,TypeError) as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data.startswith("fighter_skin_buy:"))
async def fighter_skin_buy_callback(c:CallbackQuery,db_pool):
    try:
        _,fighter_id,skin_id=c.data.split(":",2)
        fighter_id,skin_id=int(fighter_id),int(skin_id)
        await purchase_skin(db_pool,c.from_user.id,skin_id,50)
        text,keyboard=await _fighter_card_content(db_pool,c.from_user.id,fighter_id)
        await c.answer("Скин куплен! Теперь его можно надеть.")
        await _edit_message(c.message,text,reply_markup=keyboard)
    except (ValueError,TypeError,InsufficientFundsError) as e:
        await c.answer(str(e),show_alert=True)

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
    equipment=await get_equipment(db_pool,message.from_user.id)
    other_items=await get_inventory(db_pool,message.from_user.id)
    if not equipment and not other_items:
        return await message.answer("🎒 Инвентарь пока пуст. Экипировку можно получить из Starr Drop и наград кампании.")
    rows=[]
    lines=["🎒 ИНВЕНТАРЬ ЭКИПИРОВКИ", "Выбери предмет, чтобы посмотреть характеристики и улучшить его за монеты."]
    rarity={"common":"Обычное","rare":"Редкое","epic":"Эпическое"}
    for item in equipment:
        stats=item["base_stats"] or {}
        if isinstance(stats,str):
            import json
            try: stats=json.loads(stats)
            except (TypeError,ValueError): stats={}
        key="attack" if item["equipment_type"]=="weapon" else "health"
        bonus=int(stats.get(key,0) or 0)
        slot="Оружие" if key=="attack" else "Броня"
        equipped=" · надето" if item["is_equipped"] else ""
        lines.append(f"• {item['name']} — {rarity.get(item['rarity'],item['rarity'])} {slot} +{bonus}{' атаки' if key=='attack' else ' HP'}{equipped}")
        rows.append([InlineKeyboardButton(text=f"{item['name']} · {rarity.get(item['rarity'],item['rarity'])}"[:64],callback_data=f"bagitem:{item['player_equipment_id']}")])
    if other_items:
        lines.append("\n📦 Прочие предметы:")
        labels={"weapon":"Оружие","defense":"Броня","campaign":"Предмет кампании"}
        for item in other_items:
            lines.append(f"• {item['name']} ×{item['quantity']} — {labels.get(item['item_type'], 'Предмет')}")
            if item["description"]:
                lines.append(f"  {item['description']}")
    await message.answer("\n".join(lines),reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None)


async def _equipment_inventory_item_view(db_pool,user_id,item_id):
    items=await get_equipment(db_pool,user_id)
    item=next((x for x in items if int(x["player_equipment_id"])==item_id),None)
    if item is None:
        raise ValueError("Предмет не найден в инвентаре.")
    def as_dict(value):
        if isinstance(value,str):
            import json
            try: value=json.loads(value)
            except (TypeError,ValueError): value={}
        return value if isinstance(value,dict) else {}
    stats=as_dict(item["base_stats"])
    next_stats=as_dict(item["next_base_stats"])
    key="attack" if item["equipment_type"]=="weapon" else "health"
    stat_name="атаки" if key=="attack" else "HP"
    slot="Оружие" if key=="attack" else "Броня"
    rarity={"common":"Обычное","rare":"Редкое","epic":"Эпическое"}
    current=int(stats.get(key,0) or 0)
    lines=[f"🎒 {item['name']}",f"{slot} · {rarity.get(item['rarity'],item['rarity'])}",f"Характеристика: +{current} {stat_name}"]
    if item["is_equipped"]:
        owned=await get_owned_fighters(db_pool,user_id)
        fighter=next((f for f in owned if f["player_fighter_id"]==item["fighter_id"]),None)
        lines.append(f"Надето на: {fighter['name']}" if fighter else "Надето на бойце")
    else:
        lines.append("Не надето на бойца")
    effect=as_dict(item["effect"])
    if effect.get("name"):
        lines.append(f"Эффект: {effect['name']} (не меняется при улучшении)")
    keyboard=[]
    if item["has_next"]:
        next_value=int(next_stats.get(key,0) or 0)
        next_rarity=rarity.get(item["next_rarity"],item["next_rarity"])
        cost=250 if item["rarity"]=="common" else 400
        lines.extend(["",f"Следующая редкость: {next_rarity}",f"После улучшения: +{next_value} {stat_name}",f"Стоимость: {cost} 🪙"])
        keyboard.append([InlineKeyboardButton(text=f"⬆️ Улучшить за {cost} 🪙",callback_data=f"upgrade:{item_id}")])
    else:
        lines.append("\nМаксимальная редкость достигнута.")
    keyboard.append([InlineKeyboardButton(text="↩️ Назад в инвентарь",callback_data="bagback")])
    return "\n".join(lines),InlineKeyboardMarkup(inline_keyboard=keyboard)


@router.callback_query(F.data.startswith("bagitem:"))
async def inventory_item_callback(c:CallbackQuery,db_pool):
    try:
        item_id=int(c.data.split(":",1)[1])
        text,keyboard=await _equipment_inventory_item_view(db_pool,c.from_user.id,item_id)
        await c.answer()
        await c.message.edit_text(text,reply_markup=keyboard)
    except (ValueError,RuntimeError) as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data=="bagback")
async def inventory_back_callback(c:CallbackQuery,db_pool):
    equipment=await get_equipment(db_pool,c.from_user.id)
    rows=[]
    rarity={"common":"Обычное","rare":"Редкое","epic":"Эпическое"}
    for item in equipment:
        rows.append([InlineKeyboardButton(text=f"{item['name']} · {rarity.get(item['rarity'],item['rarity'])}"[:64],callback_data=f"bagitem:{item['player_equipment_id']}")])
    await c.answer()
    await c.message.edit_text("🎒 ИНВЕНТАРЬ ЭКИПИРОВКИ\nВыбери предмет:",reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None)


@router.message(F.text=="Экипировка")
async def equipment_screen(message:Message,db_pool):
    owned=await get_owned_fighters(db_pool,message.from_user.id)
    if not owned:
        return await message.answer("🥊 У тебя пока нет бойцов, которым можно назначить экипировку.")
    rows=[[InlineKeyboardButton(text=f"{fighter['name']} · выбрать", callback_data=f"gear_fighter:{fighter['player_fighter_id']}")]
          for fighter in owned]
    await message.answer(
        "🎒 ЭКИПИРОВКА\n\nВыбери бойца, которому хочешь назначить оружие или броню:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


async def _equipment_fighter_text(db_pool, user_id, fighter_id):
    owned=await get_owned_fighters(db_pool,user_id)
    fighter=next((f for f in owned if f["player_fighter_id"]==fighter_id),None)
    if fighter is None:
        raise ValueError("Боец не найден в твоей коллекции.")
    items=await get_equipment(db_pool,user_id)
    weapon=next((i for i in items if i["fighter_id"]==fighter_id and i["is_equipped"] and i["equipment_type"]=="weapon"),None)
    defense=next((i for i in items if i["fighter_id"]==fighter_id and i["is_equipped"] and i["equipment_type"]=="defense"),None)
    def item_label(item):
        if not item: return "— не надето —"
        rarity={"common":"Обычное","rare":"Редкое","epic":"Эпическое"}.get(item["rarity"],item["rarity"])
        stats=item["base_stats"] or {}
        if isinstance(stats,str):
            import json
            try: stats=json.loads(stats)
            except (TypeError,ValueError): stats={}
        bonus=""
        if stats:
            key="attack" if item["equipment_type"]=="weapon" else "health"
            if stats.get(key): bonus=f" (+{stats[key]} {'атаки' if key=='attack' else 'HP'})"
        return f"{item['name']} · {rarity}{bonus}"
    text=(f"🎒 ЭКИПИРОВКА БОЙЦА: {fighter['name']}\n\n"
          f"⚔️ Оружие: {item_label(weapon)}\n"
          f"🛡 Броня: {item_label(defense)}\n\n"
          "Выбери слот, который хочешь заполнить или заменить.")
    keyboard=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⚔️ Выбрать оружие",callback_data=f"gear_slot:{fighter_id}:weapon")],
        [InlineKeyboardButton(text="🛡 Выбрать броню",callback_data=f"gear_slot:{fighter_id}:defense")],
        [InlineKeyboardButton(text="↩️ К списку бойцов",callback_data="gear_back")],
    ])
    return text,keyboard


@router.callback_query(F.data.startswith("gear_fighter:"))
async def equipment_fighter_callback(c:CallbackQuery,db_pool):
    try:
        fighter_id=int(c.data.split(":",1)[1])
        text,keyboard=await _equipment_fighter_text(db_pool,c.from_user.id,fighter_id)
        await c.answer()
        await c.message.edit_text(text,reply_markup=keyboard)
    except (ValueError,RuntimeError) as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data.startswith("gear_slot:"))
async def equipment_slot_callback(c:CallbackQuery,db_pool):
    try:
        _,fighter_id,slot_type=c.data.split(":")
        fighter_id=int(fighter_id)
        if slot_type not in ("weapon","defense"):
            raise ValueError("Неизвестный слот экипировки.")
        owned=await get_owned_fighters(db_pool,c.from_user.id)
        fighter=next((f for f in owned if f["player_fighter_id"]==fighter_id),None)
        if fighter is None:
            raise ValueError("Боец не найден в твоей коллекции.")
        items=await get_equipment(db_pool,c.from_user.id)
        available=[i for i in items if i["equipment_type"]==slot_type]
        slot_name="оружие" if slot_type=="weapon" else "броню"
        if not available:
            await c.answer(f"У тебя пока нет предметов: {slot_name}.",show_alert=True)
            return
        rarity={"common":"Обычное","rare":"Редкое","epic":"Эпическое"}
        stat_key="attack" if slot_type=="weapon" else "health"
        rows=[]
        detail_lines=[]
        for item in available:
            stats=item["base_stats"] or {}
            if isinstance(stats,str):
                import json
                try: stats=json.loads(stats)
                except (TypeError,ValueError): stats={}
            bonus=stats.get(stat_key,0)
            label=f"{item['name']} · {rarity.get(item['rarity'],item['rarity'])} · +{bonus} {'атаки' if stat_key=='attack' else 'HP'}"
            effect=item["effect"]
            if isinstance(effect,str):
                import json
                try: effect=json.loads(effect)
                except (TypeError,ValueError): effect={"name":effect}
            effect_name=effect.get("name") if isinstance(effect,dict) else None
            detail=f"• {item['name']}: +{bonus} {'атаки' if stat_key=='attack' else 'HP'}"
            if effect_name: detail+=f" · эффект: {effect_name}"
            if item["fighter_id"]==fighter_id and item["is_equipped"]:
                label="✅ " + label + " · надето"
                detail+=" · сейчас надето"
            elif item["fighter_id"] is not None and item["fighter_id"]!=fighter_id:
                current=next((f for f in owned if f["player_fighter_id"]==item["fighter_id"]),None)
                label="Перенести: " + label + (f" · с {current['name']}" if current else "")
                detail+=f" · сейчас у {current['name']}" if current else " · назначено другому бойцу"
            detail_lines.append(detail)
            rows.append([InlineKeyboardButton(text=label[:64],callback_data=f"equip:{item['player_equipment_id']}:{fighter_id}")])
        rows.append([InlineKeyboardButton(text="↩️ Назад к бойцу",callback_data=f"gear_fighter:{fighter_id}")])
        await c.answer()
        await c.message.edit_text(
            f"Выбери {slot_name} для бойца {fighter['name']}.\n\n"+
            "\n".join(detail_lines)+"\n\n"+
            "Если слот уже занят, новый предмет автоматически заменит предыдущий.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )
    except (ValueError,RuntimeError) as e:
        await c.answer(str(e),show_alert=True)


@router.callback_query(F.data=="gear_back")
async def equipment_back_callback(c:CallbackQuery,db_pool):
    owned=await get_owned_fighters(db_pool,c.from_user.id)
    rows=[[InlineKeyboardButton(text=f"{fighter['name']} · выбрать",callback_data=f"gear_fighter:{fighter['player_fighter_id']}")]
          for fighter in owned]
    await c.answer()
    await c.message.edit_text(
        "🎒 ЭКИПИРОВКА\n\nВыбери бойца, которому хочешь назначить оружие или броню:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None,
    )


@router.callback_query(F.data.startswith("equip:"))
async def equip_callback(c:CallbackQuery,db_pool):
    try:
        _,item_id,fighter_id=c.data.split(":")
        fighter_id=int(fighter_id)
        await equip_item(db_pool,c.from_user.id,int(item_id),fighter_id)
        text,keyboard=await _equipment_fighter_text(db_pool,c.from_user.id,fighter_id)
        await c.answer("Экипировка надета!")
        await c.message.edit_text(text,reply_markup=keyboard)
    except (ValueError,RuntimeError) as e:
        await c.answer(str(e),show_alert=True)

@router.callback_query(F.data.startswith("upgrade:"))
async def upgrade_callback(c:CallbackQuery,db_pool):
    try:
        item_id=int(c.data.split(":",1)[1])
        rarity,balance=await upgrade_equipment(db_pool,c.from_user.id,item_id)
        text,keyboard=await _equipment_inventory_item_view(db_pool,c.from_user.id,item_id)
        await c.answer(f"Улучшено до {rarity}! Остаток: {balance} 🪙",show_alert=True)
        await c.message.edit_text(text,reply_markup=keyboard)
    except (ValueError,InsufficientFundsError) as e:
        await c.answer(str(e),show_alert=True)

@router.message(F.text=="Награды")
async def rewards_screen(message:Message,db_pool):
    stats=await get_daily_stats(db_pool,message.from_user.id)
    wins=stats["wins"] if stats else 0
    daily_pending=await get_pending_daily_starr_drops(db_pool,message.from_user.id)
    campaign_pending=await get_pending_campaign_starr_drops(db_pool,message.from_user.id)
    from aiogram.types import InlineKeyboardMarkup,InlineKeyboardButton
    rows=[]
    for drop in daily_pending[:3]:
        data=drop["reward_data"] or {}
        win_number=data.get("win") if isinstance(data,dict) else None
        label=f"Открыть ежедневный Starr Drop · победа {win_number}" if win_number else "Открыть ежедневный Starr Drop"
        rows.append([InlineKeyboardButton(text=label,callback_data=f"daily_drop:{drop['drop_id']}")])
    for drop in campaign_pending[:10]:
        data=drop["reward_data"] or {}
        level=data.get("level") if isinstance(data,dict) else None
        label=f"Открыть Starr Drop · уровень {level}" if level else "Открыть Starr Drop кампании"
        rows.append([InlineKeyboardButton(text=label,callback_data=f"campaign_drop:{drop['drop_id']}")])
    text=(f"🎁 НАГРАДЫ\nПобеды сегодня: {wins}\n"
          f"Победы с ежедневным Starr Drop: {min(wins, 3)}/3\n"
          f"Неоткрытые ежедневные Starr Drop: {len(daily_pending)}\n"
          f"Неоткрытые Starr Drop кампании и боя: {len(campaign_pending)}")
    await message.answer(text,reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None)


def _starr_drop_reward_text(reward):
    if reward["type"]=="fighter":
        return f"🎉 Новый боец: {reward['name']}!"
    if reward["type"]=="equipment":
        rarity_names={"common":"обычная","rare":"редкая","epic":"эпическая"}
        rarity=rarity_names.get(reward["rarity"],reward["rarity"])
        effect = reward.get("effect")
        effect_text = f"\nЭффект: {effect['name']}" if isinstance(effect, dict) and effect.get("name") else ""
        return f"🎉 Новая экипировка: {reward['name']} — {rarity}!{effect_text}\nОткрой раздел «Экипировка», чтобы назначить предмет бойцу."
    return f"🎉 Ты получил {reward['amount']} монет!"


@router.callback_query(F.data.startswith("daily_drop:"))
async def daily_drop_callback(c:CallbackQuery,db_pool):
    import logging
    logger = logging.getLogger(__name__)
    try:
        drop_id=int(c.data.split(":",1)[1])
    except (ValueError, TypeError):
        return await c.answer("Не удалось определить Starr Drop.",show_alert=True)
    # Подтверждаем нажатие до обращения к БД, чтобы Telegram не оставлял кнопку в ожидании.
    await c.answer("Открываю Starr Drop…")
    try:
        reward=await open_campaign_starr_drop(db_pool,c.from_user.id,drop_id)
        await c.message.answer(_starr_drop_reward_text(reward),reply_markup=main_menu())
    except Exception:
        logger.exception("Не удалось открыть ежедневный Starr Drop: user_id=%s drop_id=%s", c.from_user.id, drop_id)
        if c.message:
            await c.message.answer("Не удалось открыть Starr Drop из-за ошибки. Награда не должна быть потеряна. Попробуй ещё раз через раздел «Награды».")


@router.callback_query(F.data.startswith("campaign_drop:"))
async def campaign_drop_callback(c:CallbackQuery,db_pool):
    import logging
    logger = logging.getLogger(__name__)
    try:
        drop_id=int(c.data.split(":",1)[1])
    except (ValueError, TypeError):
        return await c.answer("Не удалось определить Starr Drop.",show_alert=True)
    # Подтверждаем нажатие до обращения к БД, чтобы Telegram не оставлял кнопку в ожидании.
    await c.answer("Открываю Starr Drop…")
    try:
        reward=await open_campaign_starr_drop(db_pool,c.from_user.id,drop_id)
        await c.message.answer(_starr_drop_reward_text(reward),reply_markup=main_menu())
    except Exception:
        logger.exception("Не удалось открыть кампанийный Starr Drop: user_id=%s drop_id=%s", c.from_user.id, drop_id)
        if c.message:
            await c.message.answer("Не удалось открыть Starr Drop из-за ошибки. Награда не должна быть потеряна. Попробуй ещё раз через раздел «Награды».")


@router.message(F.text=="Скины")
async def skins_screen(message:Message,db_pool):
    skins=await get_skin_catalog(db_pool,message.from_user.id)
    if not skins:
        return await message.answer("🎨 Пока нет доступных скинов. Сначала открой новых бойцов.")
    from aiogram.types import InlineKeyboardMarkup,InlineKeyboardButton
    rows=[]; lines=["🎨 СКИНЫ БОЙЦОВ", "Покупка нового скина — 50 💎", "Скин меняет атаку A и защиту Z; супер S остаётся базовым."]
    for skin in skins:
        status="приобретён" if skin["is_owned"] else "50 💎"
        lines.append(f"\n• {skin['fighter_name']}: {skin['name']} — {status}")
        if skin["description"]:
            lines.append(f"  {skin['description']}")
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
