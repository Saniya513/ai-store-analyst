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
    assert len(a["order_items"]) == len(b["order_items"])
    assert a["order_items"][-1] == b["order_items"][-1]


def test_black_friday_is_the_busiest_day():
    with admin_engine().connect() as conn:
        day = conn.execute(text("SELECT ordered_at::date FROM orders GROUP BY 1 ORDER BY count(*) DESC LIMIT 1")).scalar()
    assert day == seed.BLACK_FRIDAY


def test_problem_product_has_the_most_returns():
    with admin_engine().connect() as conn:
        name = conn.execute(text("""
            SELECT p.name FROM order_items oi JOIN products p ON p.id = oi.product_id
            LEFT JOIN returns r ON r.order_item_id = oi.id
            GROUP BY p.name ORDER BY count(r.id)::float / count(*) DESC LIMIT 1""")).scalar()
    assert name == seed.PROBLEM_PRODUCT


def test_reader_can_read_store_tables():
    with readonly_engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM customers")).scalar() == seed.N_CUSTOMERS


@pytest.mark.parametrize("statement", [
    "DELETE FROM returns",
    "UPDATE orders SET status = 'Cancelled'",
    "CREATE TABLE hack (id int)",
])
def test_reader_cannot_write(statement):
    with readonly_engine().connect() as conn:
        with pytest.raises(Exception):
            conn.execute(text(statement))


def test_reader_has_a_time_limit():
    with readonly_engine().connect() as conn:
        assert conn.execute(text("SHOW statement_timeout")).scalar() == "5s"
