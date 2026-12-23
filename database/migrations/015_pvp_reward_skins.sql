-- BrawlFights 015: три новых скина, задуманных как будущие PvP-награды.
WITH skin_data(fighter_name, skin_name, skin_description) AS (
    VALUES
    ('Шелли', 'Звёздная Шелли',
     'A: Звездопад — 32 урона ближайшему врагу; шанс 15%, что остальные враги получат по 16 урона. Z: Звёздная пыль — поглощающий щит на 23 HP выбранному союзнику.'),
    ('Эль Примо', 'Эль Рудо Примо',
     'A: Устрашение — 25 урона и −25% атаки цели на 2 хода. Z: Ответный удар — выбранный союзник защищён 2 хода; Эль Примо контратакует атакующего на 50% своей атаки, один раз за вражескую атаку.'),
    ('Поко', 'Поко Старр',
     'A: Приветствующая музыка — 20 урона врагам в выбранной горизонтальной или вертикальной линии; союзник с наименьшим текущим HP лечится на 8 HP за каждого врага на линии. Z: Шапочка Старр — снижает входящий урон союзника на 60% на 1 ход.')
)
INSERT INTO skins(fighter_id, name, description, is_default)
SELECT f.fighter_id, d.skin_name, d.skin_description, FALSE
FROM fighters f
JOIN skin_data d ON d.fighter_name = f.name
WHERE NOT EXISTS (
    SELECT 1
    FROM skins existing
    WHERE existing.fighter_id = f.fighter_id
      AND existing.name = d.skin_name
);
