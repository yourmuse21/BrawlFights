-- У бойцов нет отдельной характеристики «защита».
-- Тип предмета defense остаётся категорией экипировки/слотом, а не статом бойца.
ALTER TABLE fighters DROP COLUMN IF EXISTS base_defense;
UPDATE equipment_templates
SET base_stats = base_stats - 'defense'
WHERE base_stats ? 'defense';
