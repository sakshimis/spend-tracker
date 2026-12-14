-- SMS Spend Tracker: database schema (PostgreSQL 15+)
-- Run once against the RDS database:  psql "$DATABASE_URL" -f sql/schema.sql

CREATE TABLE IF NOT EXISTS users (
  id           SERIAL PRIMARY KEY,
  cognito_sub  TEXT UNIQUE NOT NULL,          -- the Cognito user id ("sub" claim)
  email        TEXT,
  role         TEXT NOT NULL DEFAULT 'customer'
               CHECK (role IN ('customer', 'analyst', 'admin')),
  segment      TEXT,                           -- e.g. city tier, used only for anonymised trends
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS categories (
  id    SERIAL PRIMARY KEY,
  name  TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS merchants (
  id           SERIAL PRIMARY KEY,
  name         TEXT NOT NULL,
  upi_vpa      TEXT,
  category_id  INT NOT NULL REFERENCES categories(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS merchants_name_lower ON merchants (lower(name));

CREATE TABLE IF NOT EXISTS transactions (
  id              SERIAL PRIMARY KEY,
  user_id         INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  amount          NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
  txn_type        TEXT NOT NULL DEFAULT 'debit' CHECK (txn_type IN ('debit', 'credit')),
  merchant_id     INT REFERENCES merchants(id),
  txn_date        DATE NOT NULL,
  account_last4   CHAR(4),
  ner_confidence  REAL,
  status          TEXT NOT NULL DEFAULT 'confirmed'
                  CHECK (status IN ('confirmed', 'needs_review')),
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS transactions_user_date ON transactions (user_id, txn_date);
CREATE INDEX IF NOT EXISTS transactions_date ON transactions (txn_date);

CREATE TABLE IF NOT EXISTS notes (
  id                    SERIAL PRIMARY KEY,
  transaction_id        INT NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
  text                  TEXT NOT NULL,
  sentiment             TEXT CHECK (sentiment IN ('positive', 'neutral', 'negative')),
  impulse_or_regret     BOOLEAN,
  sentiment_confidence  REAL,
  created_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS budgets (
  user_id        INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  category_id    INT NOT NULL REFERENCES categories(id),
  monthly_limit  NUMERIC(12, 2) NOT NULL CHECK (monthly_limit > 0),
  PRIMARY KEY (user_id, category_id)
);

-- Course rule: never send the same question to the LLM twice.
CREATE TABLE IF NOT EXISTS llm_cache (
  prompt_hash  TEXT PRIMARY KEY,
  response     TEXT NOT NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- App login (used with a Lambda Function URL when Cognito is not available). Safe to run more than once.
ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS failed_logins INT NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS locked_until TIMESTAMPTZ;
CREATE UNIQUE INDEX IF NOT EXISTS users_email_unique ON users (lower(email)) WHERE email IS NOT NULL;

CREATE TABLE IF NOT EXISTS app_secrets (
  name   TEXT PRIMARY KEY,
  value  TEXT NOT NULL
);

-- A customer can file one transaction under a different category from its payee's (Add SMS dropdown).
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS category_id INT REFERENCES categories(id);
