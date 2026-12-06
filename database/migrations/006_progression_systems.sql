
-- BrawlFights 006: equipment catalog, skins, daily wins and drop tracking
CREATE TABLE IF NOT EXISTS player_daily_stats (
 user_id BIGINT PRIMARY KEY REFERENCES players(user_id) ON DELETE CASCADE,
 stat_date DATE NOT NULL DEFAULT CURRENT_DATE,
 wins INTEGER NOT NULL DEFAULT 0 CHECK(wins >= 0),
 daily_drop_claimed BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE TABLE IF NOT EXISTS starr_drops (
 drop_id BIGSERIAL PRIMARY KEY,
 user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
 reward_type TEXT NOT NULL,
 reward_data JSONB NOT NULL DEFAULT '{}'::jsonb,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO equipment_templates(name,description,equipment_type,rarity,base_stats)
VALUES
 ('Простой клинок','Небольшой бонус к атаке.','weapon','common','{"attack":8}'),
 ('Укреплённый клинок','Улучшенное оружие.','weapon','rare','{"attack":15}'),
 ('Эпический клинок','Мощное оружие.','weapon','epic','{"attack":25}'),
 ('Кожаная броня','Небольшой бонус к здоровью.','defense','common','{"health":45}'),
 ('Стальная броня','Предмет второго слота с бонусом к здоровью.','defense','rare','{"health":85}'),
 ('Эпическая броня','Предмет второго слота с большим бонусом к здоровью.','defense','epic','{"health":140}')
ON CONFLICT(name,rarity) DO NOTHING;
INSERT INTO skins(fighter_id,name,description,is_default)
SELECT fighter_id, name || ' — классический', 'Стандартный внешний вид.', TRUE
FROM fighters
ON CONFLICT(fighter_id,name) DO NOTHING;
