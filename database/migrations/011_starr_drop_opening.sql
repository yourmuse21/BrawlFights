-- BrawlFights 011: Starr Drop opening and reward delivery
ALTER TABLE starr_drops
    ADD COLUMN IF NOT EXISTS opened_at TIMESTAMPTZ;

-- Старые ежедневные записи уже содержат выданную награду и не должны
-- повторно появляться в очереди открываемых Starr Drop.
UPDATE starr_drops
SET opened_at = created_at
WHERE opened_at IS NULL AND reward_type <> 'campaign';

CREATE INDEX IF NOT EXISTS idx_starr_drops_pending
    ON starr_drops(user_id, created_at, drop_id)
    WHERE opened_at IS NULL;
