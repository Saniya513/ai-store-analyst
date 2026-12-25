import random

import pytest
from faker import Faker
from sqlalchemy import text

from app.data import seed
from app.db import admin_engine, readonly_engine


def build_once():
    rng = random.Random(seed.SEED)
    fake = Faker("en_CA")
    fake.seed_instance(seed.SEED)
    return seed.build(rng, fake)


def test_same_seed_gives_same_data():
    a, b = build_once(), build_once()
    assert a["customers"][:50] == b["customers"][:50]
    assert len(a["card_payments"]) == len(b["card_payments"])
    assert a["card_payments"][-1] == b["card_payments"][-1]


def test_planted_fraud_weekend_stands_out():
    with admin_engine().connect() as conn:
        rows = conn.execute(text("""
            SELECT paid_at::date AS day, count(*) FROM card_payments
            WHERE channel = 'Online' AND decline_reason = 'Suspected fraud'
              AND paid_at >= '2026-10-01' AND paid_at < '2026-11-01'
            GROUP BY 1 ORDER BY 2 DESC LIMIT 2""")).all()
    assert {r.day.isoformat() for r in rows} == {"2026-10-17", "2026-10-18"}


def test_reader_can_read_bank_tables():
    with readonly_engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM branches")).scalar() == len(seed.BRANCHES)


@pytest.mark.parametrize("statement", [
    "DELETE FROM loans",
    "UPDATE accounts SET balance = 0",
    "CREATE TABLE hack (id int)",
])
def test_reader_cannot_write(statement):
    with readonly_engine().connect() as conn:
        with pytest.raises(Exception):
            conn.execute(text(statement))


def test_reader_has_a_time_limit():
    with readonly_engine().connect() as conn:
        assert conn.execute(text("SHOW statement_timeout")).scalar() == "5s"
