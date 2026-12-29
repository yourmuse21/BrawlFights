
-- =====================================================
-- BRAWL FIGHTS
-- Migration 003: Equipment and data integrity
-- =====================================================


-- 1. TEAM OWNERSHIP
-- Проверяем, что боец принадлежит владельцу команды.

ALTER TABLE player_fighters
    ADD CONSTRAINT uq_player_fighters_owner
    UNIQUE (user_id, player_fighter_id);

ALTER TABLE battle_units
    ADD CONSTRAINT fk_battle_units_player_fighter_owner
    FOREIGN KEY (user_id, player_fighter_id)
    REFERENCES player_fighters (user_id, player_fighter_id);

ALTER TABLE player_fighters
    ADD CONSTRAINT uq_player_fighters_id_fighter
    UNIQUE (player_fighter_id, fighter_id);

ALTER TABLE battle_units
    ADD CONSTRAINT fk_battle_units_player_fighter_type
    FOREIGN KEY (player_fighter_id, fighter_id)
    REFERENCES player_fighters (player_fighter_id, fighter_id);

ALTER TABLE player_teams
    ADD CONSTRAINT uq_player_teams_owner
    UNIQUE (user_id, team_id);

ALTER TABLE team_slots
    ADD COLUMN user_id BIGINT;

UPDATE team_slots ts
SET user_id = pt.user_id
FROM player_teams pt
WHERE pt.team_id = ts.team_id;

ALTER TABLE team_slots
    ALTER COLUMN user_id SET NOT NULL;

ALTER TABLE team_slots
    ADD CONSTRAINT fk_team_slots_team_owner
    FOREIGN KEY (user_id, team_id)
    REFERENCES player_teams (user_id, team_id)
    ON DELETE CASCADE;

ALTER TABLE team_slots
    ADD CONSTRAINT fk_team_slots_fighter_owner
    FOREIGN KEY (user_id, player_fighter_id)
    REFERENCES player_fighters (user_id, player_fighter_id)
    ON DELETE CASCADE;


-- 2. EQUIPMENT TYPES
-- Разрешаем только оружие и защиту.

ALTER TABLE equipment_templates
    ADD CONSTRAINT chk_equipment_templates_type
    CHECK (equipment_type IN ('weapon', 'defense'));

ALTER TABLE equipment_templates
    ADD CONSTRAINT uq_equipment_templates_id_type
    UNIQUE (equipment_id, equipment_type);


-- 3. PLAYER EQUIPMENT OWNERSHIP
-- Предмет может быть назначен только собственному бойцу.

ALTER TABLE player_equipment
    ADD COLUMN equipment_type TEXT;

UPDATE player_equipment pe
SET equipment_type = et.equipment_type
FROM equipment_templates et
WHERE et.equipment_id = pe.equipment_id;

ALTER TABLE player_equipment
    ALTER COLUMN equipment_type SET NOT NULL;

ALTER TABLE player_equipment
    ADD CONSTRAINT chk_player_equipment_type
    CHECK (equipment_type IN ('weapon', 'defense'));

ALTER TABLE player_equipment
    ADD CONSTRAINT fk_player_equipment_template_type
    FOREIGN KEY (equipment_id, equipment_type)
    REFERENCES equipment_templates (equipment_id, equipment_type);

ALTER TABLE player_equipment
    ADD CONSTRAINT fk_player_equipment_fighter_owner
    FOREIGN KEY (user_id, fighter_id)
    REFERENCES player_fighters (user_id, player_fighter_id)
    ON DELETE CASCADE;


-- 4. EQUIPMENT SLOTS
-- Нельзя экипировать предмет без назначенного бойца.

ALTER TABLE player_equipment
    ADD CONSTRAINT chk_equipped_requires_fighter
    CHECK (NOT is_equipped OR fighter_id IS NOT NULL);

-- У одного бойца может быть только одно оружие
-- и только один предмет защиты одновременно.

CREATE UNIQUE INDEX uq_player_equipment_equipped_slot
    ON player_equipment (fighter_id, equipment_type)
    WHERE is_equipped = TRUE;

-- 5. ONLY ONE ACTIVE TEAM PER PLAYER
CREATE UNIQUE INDEX uq_player_teams_one_active
    ON player_teams (user_id)
    WHERE is_active = TRUE;

-- =====================================================
-- END OF MIGRATION 003
-- =====================================================
