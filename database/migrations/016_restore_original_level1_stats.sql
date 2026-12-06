-- Возвращаем согласованные исходные характеристики бойцов 1-го уровня.
UPDATE fighters AS f
SET base_health = v.base_health,
    base_attack = v.base_attack
FROM (VALUES
    ('Шелли', 285, 32),
    ('Поко', 250, 22),
    ('Пайпер', 195, 30),
    ('Эль Примо', 375, 27),
    ('Динамайк', 225, 31),
    ('Мортис', 260, 34),
    ('Ева', 240, 24),
    ('Фрэнк', 430, 30),
    ('Тик', 150, 19)
) AS v(name, base_health, base_attack)
WHERE f.name = v.name;
