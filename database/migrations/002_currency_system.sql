CREATE TABLE IF NOT EXISTS currency_transactions (
    transaction_id BIGSERIAL PRIMARY KEY,

    user_id BIGINT NOT NULL
        REFERENCES players(user_id) ON DELETE CASCADE,

    currency TEXT NOT NULL
        CHECK (currency IN ('coins', 'gems')),

    operation TEXT NOT NULL
        CHECK (operation IN ('credit', 'debit')),

    amount INTEGER NOT NULL
        CHECK (amount > 0),

    balance_after INTEGER NOT NULL
        CHECK (balance_after >= 0),

    reason TEXT NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_currency_transactions_user
ON currency_transactions (user_id, created_at DESC);