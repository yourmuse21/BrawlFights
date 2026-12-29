-- BrawlFights: PvP trophies, leagues and one-time Trophy Road claims.
ALTER TABLE players
    ADD COLUMN IF NOT EXISTS trophies INTEGER NOT NULL DEFAULT 0 CHECK (trophies BETWEEN 0 AND 500),
    ADD COLUMN IF NOT EXISTS pvp_wins INTEGER NOT NULL DEFAULT 0 CHECK (pvp_wins >= 0),
    ADD COLUMN IF NOT EXISTS pvp_losses INTEGER NOT NULL DEFAULT 0 CHECK (pvp_losses >= 0);

CREATE TABLE IF NOT EXISTS player_trophy_claims (
    user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
    milestone INTEGER NOT NULL CHECK (milestone BETWEEN 10 AND 500),
    claimed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, milestone)
);

CREATE INDEX IF NOT EXISTS idx_players_trophies ON players(trophies DESC);
