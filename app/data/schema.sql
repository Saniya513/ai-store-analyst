-- Sample Bank: a made-up bank. Every name, account and amount is fake.

DROP TABLE IF EXISTS card_payments, loans, accounts, merchants, customers, branches CASCADE;

CREATE TABLE branches (
    id          serial PRIMARY KEY,
    name        text NOT NULL UNIQUE,
    city        text NOT NULL,
    province    char(2) NOT NULL,
    opened_on   date NOT NULL
);

CREATE TABLE customers (
    id          serial PRIMARY KEY,
    full_name   text NOT NULL,
    branch_id   int NOT NULL REFERENCES branches(id),
    birth_year  int NOT NULL,
    joined_on   date NOT NULL,
    segment     text NOT NULL CHECK (segment IN ('Student', 'Everyday', 'Premium'))
);

CREATE TABLE accounts (
    id          serial PRIMARY KEY,
    customer_id int NOT NULL REFERENCES customers(id),
    type        text NOT NULL CHECK (type IN ('Chequing', 'Savings')),
    opened_on   date NOT NULL,
    balance     numeric(18,2) NOT NULL,
    status      text NOT NULL CHECK (status IN ('Active', 'Frozen', 'Closed'))
);

CREATE TABLE merchants (
    id          serial PRIMARY KEY,
    name        text NOT NULL,
    category    text NOT NULL,
    city        text NOT NULL
);

CREATE TABLE card_payments (
    id              bigserial PRIMARY KEY,
    account_id      int NOT NULL REFERENCES accounts(id),
    merchant_id     int NOT NULL REFERENCES merchants(id),
    amount          numeric(12,2) NOT NULL CHECK (amount > 0),
    paid_at         timestamp NOT NULL,
    channel         text NOT NULL CHECK (channel IN ('In store', 'Online')),
    status          text NOT NULL CHECK (status IN ('Approved', 'Declined')),
    decline_reason  text CHECK ((status = 'Declined') = (decline_reason IS NOT NULL))
);

CREATE TABLE loans (
    id          serial PRIMARY KEY,
    customer_id int NOT NULL REFERENCES customers(id),
    type        text NOT NULL CHECK (type IN ('Car', 'Mortgage', 'Personal', 'Student')),
    principal   numeric(12,2) NOT NULL,
    rate        numeric(5,2) NOT NULL,
    start_on    date NOT NULL,
    status      text NOT NULL CHECK (status IN ('Active', 'Paid off')),
    days_late   int NOT NULL DEFAULT 0
);

-- Turns 'Jane Doe' into 'J. D.' so the AI never shows full names.
CREATE OR REPLACE FUNCTION mask_name(full_name text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    SELECT string_agg(left(part, 1) || '.', ' ')
    FROM unnest(string_to_array(full_name, ' ')) AS part
$$;

CREATE INDEX ON customers (branch_id);
CREATE INDEX ON accounts (customer_id);
CREATE INDEX ON card_payments (account_id);
CREATE INDEX ON card_payments (paid_at);
CREATE INDEX ON loans (customer_id);

COMMENT ON TABLE branches IS 'Sample Bank branches (made up).';
COMMENT ON TABLE customers IS 'Made-up customers. segment: Student, Everyday or Premium.';
COMMENT ON TABLE accounts IS 'Chequing or Savings accounts. status: Active, Frozen or Closed.';
COMMENT ON TABLE merchants IS 'Shops where cards are used. category e.g. Groceries, Travel.';
COMMENT ON TABLE card_payments IS 'Card payments. channel: In store or Online. status: Approved or Declined, with decline_reason when declined.';
COMMENT ON TABLE loans IS 'Loans. type: Car, Mortgage, Personal or Student. days_late is 0 when on time.';
