-- BrawlFights 013: rarity tiers for every regular equipment item.
-- Common is the base value; Rare = +50%; Epic = +100% (both from Common).
-- Campaign equipment keeps its hand-balanced rarity values and fixed effects.

WITH base_items AS (
    SELECT equipment_id, name, description, equipment_type, base_stats,
           catalog_key, effect
    FROM equipment_templates
    WHERE rarity = 'common'
      AND is_available = TRUE
      AND catalog_key IS NOT NULL
), tiers AS (
    SELECT b.*, tier.rarity, tier.multiplier
    FROM base_items b
    CROSS JOIN (VALUES ('rare'::text, 1.5::numeric), ('epic'::text, 2.0::numeric))
         AS tier(rarity, multiplier)
), scaled AS (
    SELECT t.name,
           (t.description || ' Улучшенная редкость.') AS description,
           t.equipment_type,
           t.rarity,
           COALESCE((
               SELECT jsonb_object_agg(stat.key, to_jsonb(round(stat.value::numeric * t.multiplier)::integer))
               FROM jsonb_each_text(t.base_stats) AS stat(key, value)
           ), '{}'::jsonb) AS base_stats,
           t.effect,
           t.catalog_key
    FROM tiers t
)
INSERT INTO equipment_templates
    (name, description, equipment_type, rarity, base_stats, effect, catalog_key, is_available)
SELECT name, description, equipment_type, rarity, base_stats, effect, catalog_key, TRUE
FROM scaled
ON CONFLICT (name, rarity) DO UPDATE SET
    description = EXCLUDED.description,
    equipment_type = EXCLUDED.equipment_type,
    base_stats = EXCLUDED.base_stats,
    effect = EXCLUDED.effect,
    catalog_key = EXCLUDED.catalog_key,
    is_available = TRUE;
