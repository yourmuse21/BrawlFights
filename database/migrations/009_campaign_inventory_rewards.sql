-- BrawlFights 009: campaign reward items are stored in the player's inventory.
-- These are inventory collectibles/reward records; no combat stats are inferred here.
INSERT INTO inventory_items(name, description, item_type)
VALUES
    ('Красные шорты', 'Награда за прохождение уровня кампании.', 'campaign'),
    ('Патроны в пыли', 'Награда за прохождение уровня кампании.', 'campaign'),
    ('Новые струны', 'Награда за прохождение уровня кампании.', 'campaign'),
    ('Робо-голова', 'Награда за прохождение уровня кампании.', 'campaign'),
    ('Камера', 'Предмет типа «оружие» из награды кампании. Боевые характеристики пока не заданы.', 'weapon'),
    ('Щит от бака', 'Предмет типа «защита» из награды кампании. Боевые характеристики пока не заданы.', 'defense'),
    ('Рука кайдзю', 'Награда за прохождение уровня кампании.', 'campaign'),
    ('Пластина кайдзю', 'Награда за прохождение уровня кампании.', 'campaign')
ON CONFLICT(name) DO UPDATE SET
    description = EXCLUDED.description,
    item_type = EXCLUDED.item_type;
