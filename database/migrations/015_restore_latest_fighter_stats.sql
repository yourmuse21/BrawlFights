-- BrawlFights 015: восстанавливаем последние согласованные базовые характеристики бойцов.
UPDATE fighters AS f
SET base_health = v.base_health,
    base_attack = v.base_attack
FROM (VALUES
    ('Шелли', 520, 75),
    ('Поко', 460, 55),
    ('Пайпер', 380, 105),
    ('Эль Примо', 650, 85),
    ('Динамайк', 420, 95),
    ('Мортис', 480, 90),
    ('Ева', 440, 80),
    ('Фрэнк', 780, 100),
    ('Тик', 350, 90)
) AS v(name, base_health, base_attack)
WHERE f.name = v.name;
