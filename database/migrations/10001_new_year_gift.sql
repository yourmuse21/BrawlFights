CREATE TABLE IF NOT EXISTS player_gifts (
    user_id BIGINT NOT NULL REFERENCES players(user_id) ON DELETE CASCADE,
    gift_key TEXT NOT NULL,
    claimed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, gift_key)
);
