-- BrawlFights 007: usable skins and resumable battle snapshots.
ALTER TABLE player_fighters
    ADD COLUMN IF NOT EXISTS active_skin_id INTEGER REFERENCES skins(skin_id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS active_battle_sessions (
    user_id BIGINT PRIMARY KEY REFERENCES players(user_id) ON DELETE CASCADE,
    campaign_level INTEGER NOT NULL CHECK (campaign_level BETWEEN 1 AND 25),
    session_data JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Seed one purchasable appearance for every catalog fighter. These are names/metadata
-- only; Telegram text UI does not pretend to render custom artwork.
INSERT INTO skins(fighter_id, name, description, is_default)
SELECT fighter_id, name || ' — альтернативный', 'Альтернативный внешний вид бойца.', FALSE
FROM fighters
ON CONFLICT (fighter_id, name) DO NOTHING;

-- Give every existing player fighter its default appearance.
UPDATE player_fighters pf
SET active_skin_id = s.skin_id
FROM skins s
WHERE s.fighter_id = pf.fighter_id AND s.is_default = TRUE
  AND pf.active_skin_id IS NULL;

-- Default appearances are included in ownership so the collection is consistent.
INSERT INTO player_skins(user_id, skin_id)
SELECT pf.user_id, s.skin_id
FROM player_fighters pf
JOIN skins s ON s.fighter_id = pf.fighter_id AND s.is_default = TRUE
ON CONFLICT (user_id, skin_id) DO NOTHING;
