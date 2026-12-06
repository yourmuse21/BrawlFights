
-- =====================================================
-- BRAWL FIGHTS
-- Migration 004: Tutorial progress
-- =====================================================

CREATE TABLE IF NOT EXISTS tutorial_progress (
    user_id BIGINT PRIMARY KEY
        REFERENCES players(user_id) ON DELETE CASCADE,

    current_step TEXT NOT NULL DEFAULT 'intro',

    completed_at TIMESTAMPTZ,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- =====================================================
-- END OF MIGRATION 004
-- =====================================================
