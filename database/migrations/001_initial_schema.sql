
-- =====================================================
-- BRAWL FIGHTS
-- Migration 001: Initial database schema
-- =====================================================


-- 1. PLAYERS
-- Основные данные игроков

ALTER TABLE players
    ADD COLUMN IF NOT EXISTS display_name TEXT,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();


-- 2. FIGHTERS
-- Каталог всех бойцов игры

CREATE TABLE IF NOT EXISTS fighters (
    fighter_id SERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT,
    rarity TEXT NOT NULL DEFAULT 'common',
    base_health INTEGER NOT NULL DEFAULT 100,
    base_attack INTEGER NOT NULL DEFAULT 10,
    is_available BOOLEAN NOT NULL DEFAULT TRUE
);


-- 3. PLAYER FIGHTERS
-- Бойцы, принадлежащие игрокам

CREATE TABLE IF NOT EXISTS player_fighters (
    player_fighter_id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
    fighter_id INTEGER NOT NULL REFERENCES fighters(fighter_id),
    level INTEGER NOT NULL DEFAULT 1,
    experience INTEGER NOT NULL DEFAULT 0,
    obtained_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, fighter_id),
    CHECK(level >= 1),
    CHECK(experience >= 0)
);


-- 4. SKINS
-- Каталог скинов

CREATE TABLE IF NOT EXISTS skins (
    skin_id SERIAL PRIMARY KEY,
    fighter_id INTEGER NOT NULL REFERENCES fighters(fighter_id),
    name TEXT NOT NULL,
    description TEXT,
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE(fighter_id, name)
);


-- 5. PLAYER SKINS
-- Скины, принадлежащие игрокам

CREATE TABLE IF NOT EXISTS player_skins (
    user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
    skin_id INTEGER NOT NULL REFERENCES skins(skin_id),
    obtained_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(user_id, skin_id)
);


-- 6. PLAYER TEAMS
-- Команды игроков

CREATE TABLE IF NOT EXISTS player_teams (
    team_id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
    name TEXT NOT NULL DEFAULT 'Основная команда',
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


-- 7. TEAM SLOTS
-- Состав команды (максимум 3 бойца)

CREATE TABLE IF NOT EXISTS team_slots (
    team_id BIGINT NOT NULL REFERENCES player_teams(team_id) ON DELETE CASCADE,
    slot INTEGER NOT NULL,
    player_fighter_id BIGINT NOT NULL REFERENCES player_fighters(player_fighter_id),
    PRIMARY KEY(team_id, slot),
    UNIQUE(team_id, player_fighter_id),
    CHECK(slot BETWEEN 1 AND 3)
);


-- 8. EQUIPMENT TEMPLATES
-- Каталог предметов экипировки

CREATE TABLE IF NOT EXISTS equipment_templates (
    equipment_id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    equipment_type TEXT NOT NULL,
    rarity TEXT NOT NULL CHECK (
        rarity IN ('common', 'rare', 'epic')
    ),
    base_stats JSONB NOT NULL DEFAULT '{}'::jsonb,
    effect JSONB,
    UNIQUE(name, rarity)
);


-- 9. PLAYER EQUIPMENT
-- Предметы экипировки игроков

CREATE TABLE IF NOT EXISTS player_equipment (
    player_equipment_id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
    equipment_id INTEGER NOT NULL REFERENCES equipment_templates(equipment_id),
    fighter_id BIGINT REFERENCES player_fighters(player_fighter_id),
    is_equipped BOOLEAN NOT NULL DEFAULT FALSE,
    obtained_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


-- 10. INVENTORY ITEMS
-- Каталог остальных предметов

CREATE TABLE IF NOT EXISTS inventory_items (
    item_id SERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT,
    item_type TEXT NOT NULL
);


-- 11. PLAYER INVENTORY
-- Инвентарь игроков

CREATE TABLE IF NOT EXISTS player_inventory (
    user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES inventory_items(item_id),
    quantity INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(user_id, item_id),
    CHECK(quantity >= 0)
);


-- 12. CAMPAIGN PROGRESS
-- Прогресс прохождения кампании

CREATE TABLE IF NOT EXISTS campaign_progress (
    user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
    level_number INTEGER NOT NULL,
    is_completed BOOLEAN NOT NULL DEFAULT FALSE,
    stars INTEGER NOT NULL DEFAULT 0,
    completed_at TIMESTAMPTZ,
    PRIMARY KEY(user_id, level_number),
    CHECK(level_number BETWEEN 1 AND 25),
    CHECK(stars BETWEEN 0 AND 3)
);


-- 13. BATTLES
-- Общая информация о сражениях

CREATE TABLE IF NOT EXISTS battles (
    battle_id BIGSERIAL PRIMARY KEY,
    battle_type TEXT NOT NULL CHECK (
        battle_type IN ('campaign', 'pvp', 'test')
    ),
    status TEXT NOT NULL DEFAULT 'waiting' CHECK (
        status IN ('waiting', 'active', 'completed', 'cancelled')
    ),
    campaign_level INTEGER,
    current_turn INTEGER NOT NULL DEFAULT 0,
    winner_player_id BIGINT REFERENCES players(user_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);


-- 14. BATTLE PARTICIPANTS
-- Участники сражения

CREATE TABLE IF NOT EXISTS battle_participants (
    participant_id BIGSERIAL PRIMARY KEY,
    battle_id BIGINT NOT NULL REFERENCES battles(battle_id) ON DELETE CASCADE,
    user_id BIGINT REFERENCES players(user_id),
    side INTEGER NOT NULL CHECK(side IN (1, 2)),
    is_bot BOOLEAN NOT NULL DEFAULT FALSE,

    CHECK (
        (is_bot = TRUE AND user_id IS NULL)
        OR
        (is_bot = FALSE AND user_id IS NOT NULL)
    ),
    UNIQUE(battle_id, participant_id),
    UNIQUE(participant_id, user_id)
);

CREATE UNIQUE INDEX uq_battle_participants_player
    ON battle_participants (battle_id, user_id)
    WHERE user_id IS NOT NULL;

CREATE UNIQUE INDEX uq_battle_participants_bot
    ON battle_participants (battle_id, side)
    WHERE is_bot = TRUE;


-- 15. BATTLE UNITS
-- Бойцы внутри конкретного сражения

CREATE TABLE IF NOT EXISTS battle_units (
    battle_unit_id BIGSERIAL PRIMARY KEY,

    battle_id BIGINT NOT NULL
        REFERENCES battles(battle_id) ON DELETE CASCADE,

    participant_id BIGINT NOT NULL
        REFERENCES battle_participants(participant_id),

    user_id BIGINT REFERENCES players(user_id),

    player_fighter_id BIGINT
        REFERENCES player_fighters(player_fighter_id),

    fighter_id INTEGER NOT NULL
        REFERENCES fighters(fighter_id),

    position INTEGER NOT NULL CHECK(position BETWEEN 1 AND 25),

    current_health INTEGER NOT NULL,
    current_super_charge INTEGER NOT NULL DEFAULT 0,

    is_alive BOOLEAN NOT NULL DEFAULT TRUE,

    stats_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,

    UNIQUE(battle_id, position),
    UNIQUE(battle_id, battle_unit_id),

    CHECK(current_health >= 0),
    CHECK(current_super_charge BETWEEN 0 AND 100),

    CHECK (
        (user_id IS NULL AND player_fighter_id IS NULL)
        OR
        (user_id IS NOT NULL AND player_fighter_id IS NOT NULL)
    ),
    FOREIGN KEY (battle_id, participant_id)
        REFERENCES battle_participants(battle_id, participant_id),

    FOREIGN KEY (participant_id, user_id)
        REFERENCES battle_participants(participant_id, user_id),

    FOREIGN KEY (user_id, player_fighter_id)
        REFERENCES player_fighters(user_id, player_fighter_id)
);


-- 16. BATTLE ACTIONS
-- История действий во время боя

CREATE TABLE IF NOT EXISTS battle_actions (
    action_id BIGSERIAL PRIMARY KEY,

    battle_id BIGINT NOT NULL
        REFERENCES battles(battle_id) ON DELETE CASCADE,

    turn_number INTEGER NOT NULL,

    battle_unit_id BIGINT,

    action_type TEXT NOT NULL,

    action_data JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    FOREIGN KEY (battle_id, battle_unit_id)
        REFERENCES battle_units(battle_id, battle_unit_id)
);


-- 17. PLAYER REWARDS
-- История полученных наград

CREATE TABLE IF NOT EXISTS player_rewards (
    reward_id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
    reward_type TEXT NOT NULL,
    reward_data JSONB NOT NULL DEFAULT '{}'::jsonb,
    source TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


-- 18. INDEXES
-- Индексы для ускорения запросов

CREATE INDEX IF NOT EXISTS idx_player_fighters_user
    ON player_fighters(user_id);

CREATE INDEX IF NOT EXISTS idx_player_equipment_user
    ON player_equipment(user_id);

CREATE INDEX IF NOT EXISTS idx_player_inventory_user
    ON player_inventory(user_id);

CREATE INDEX IF NOT EXISTS idx_battles_type_status
    ON battles(battle_type, status);

CREATE INDEX IF NOT EXISTS idx_battle_participants_user
    ON battle_participants(user_id);

CREATE INDEX IF NOT EXISTS idx_battle_actions_battle
    ON battle_actions(battle_id, turn_number);

CREATE INDEX IF NOT EXISTS idx_player_rewards_user
    ON player_rewards(user_id, created_at);
