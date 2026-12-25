"""Create Sample Bank's tables and fill them with made-up data.

Run it with:  python -m app.data.seed

A fixed random seed means everyone who runs this gets exactly the same data,
so the accuracy test set always has the same right answers.
"""
import io
import random
from datetime import date, datetime, timedelta
from pathlib import Path

import psycopg
from faker import Faker
from psycopg import sql
from sqlalchemy.engine import make_url

from app.config import get_settings

SEED = 42
START = date(2025, 1, 1)
END = date(2026, 12, 24)  # data stops here, so it never changes over time
N_CUSTOMERS = 2000
PAYMENTS_PER_ACCOUNT = (20, 130)

# The six tables the AI is allowed to read.
BANK_TABLES = ["branches", "customers", "accounts", "merchants", "card_payments", "loans"]

BRANCHES = [
    ("Riverside", "Hamilton", "ON"), ("Lakeview", "Toronto", "ON"),
    ("Harbourfront", "Toronto", "ON"), ("Kingsway", "Vancouver", "BC"),
    ("Old Port", "Montreal", "QC"), ("Prairie Gate", "Calgary", "AB"),
    ("Rideau", "Ottawa", "ON"), ("Northgate", "Edmonton", "AB"),
    ("Exchange District", "Winnipeg", "MB"), ("Waterfront", "Halifax", "NS"),
    ("Uptown", "Waterloo", "ON"), ("Westbrook", "Mississauga", "ON"),
]

# category: (typical amount, words used in made-up shop names)
CATEGORIES = {
    "Groceries": (65, ["Fresh Market", "Grocer", "Food Hall"]),
    "Restaurants": (38, ["Kitchen", "Bistro", "Diner"]),
    "Gas": (60, ["Fuel Stop", "Gas Bar"]),
    "Travel": (420, ["Travel", "Airways", "Hotels"]),
    "Electronics": (230, ["Electronics", "Tech Shop"]),
    "Clothing": (85, ["Outfitters", "Apparel"]),
    "Pharmacy": (32, ["Pharmacy", "Drug Mart"]),
    "Entertainment": (45, ["Cinema", "Games", "Tickets"]),
}

# How often each segment shops in each category (same order as CATEGORIES).
SPEND_WEIGHTS = {
    "Student":  [24, 26, 6, 3, 8, 12, 6, 15],
    "Everyday": [32, 18, 16, 4, 6, 9, 9, 6],
    "Premium":  [22, 20, 10, 16, 10, 10, 5, 7],
}

# Planted patterns, so the demo has something worth finding.
FRAUD_WEEKEND = (date(2026, 10, 17), date(2026, 10, 18))  # online declines spike
HIGH_DECLINE_BRANCH = "Riverside"                        # more insufficient funds


def plain_url(sqlalchemy_url: str) -> str:
    """Turn a SQLAlchemy URL into one psycopg understands."""
    return make_url(sqlalchemy_url).set(drivername="postgresql").render_as_string(hide_password=False)


def rand_date(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randrange((end - start).days + 1))


def build(rng: random.Random, fake: Faker) -> dict[str, list[tuple]]:
    data: dict[str, list[tuple]] = {t: [] for t in BANK_TABLES}

    for i, (name, city, prov) in enumerate(BRANCHES, start=1):
        data["branches"].append((i, name, city, prov, rand_date(rng, date(1995, 1, 1), date(2018, 12, 31))))

    merchant_id = 0
    merchants_by_cat: dict[str, list[int]] = {}
    for cat, (_, words) in CATEGORIES.items():
        for _ in range(30):
            merchant_id += 1
            name = f"{fake.last_name()} {rng.choice(words)}"
            city = rng.choice(BRANCHES)[1]
            data["merchants"].append((merchant_id, name, cat, city))
            merchants_by_cat.setdefault(cat, []).append(merchant_id)
    categories = list(CATEGORIES)

    account_id = 0
    loan_id = 0
    payment_id = 0
    for cid in range(1, N_CUSTOMERS + 1):
        segment = rng.choices(["Student", "Everyday", "Premium"], [25, 60, 15])[0]
        birth_year = rng.randint(1998, 2007) if segment == "Student" else rng.randint(1950, 1997)
        branch_id = rng.randint(1, len(BRANCHES))
        branch_name = BRANCHES[branch_id - 1][0]
        joined = rand_date(rng, date(2010, 1, 1), END)
        data["customers"].append((cid, fake.name(), branch_id, birth_year, joined, segment))

        # Every customer has a chequing account; most also have savings.
        kinds = ["Chequing"] + (["Savings"] if rng.random() < 0.6 else [])
        for kind in kinds:
            account_id += 1
            scale = {"Student": 900, "Everyday": 4500, "Premium": 38000}[segment]
            if kind == "Savings":
                scale *= 3
            balance = round(rng.lognormvariate(0, 0.8) * scale, 2)
            status = rng.choices(["Active", "Frozen", "Closed"], [95, 2, 3])[0]
            opened = rand_date(rng, joined, END)
            data["accounts"].append((account_id, cid, kind, opened, balance, status))

            if kind != "Chequing" or status == "Closed":
                continue
            first_day = max(opened, START)
            if first_day > END:
                continue
            for _ in range(rng.randint(*PAYMENTS_PER_ACCOUNT)):
                payment_id += 1
                cat = rng.choices(categories, SPEND_WEIGHTS[segment])[0]
                typical = CATEGORIES[cat][0] * (1.8 if segment == "Premium" else 1)
                amount = round(max(1.0, rng.lognormvariate(0, 0.6) * typical), 2)
                day = rand_date(rng, first_day, END)
                paid_at = datetime(day.year, day.month, day.day) + timedelta(minutes=rng.randrange(7 * 60, 23 * 60))
                online = rng.random() < (0.85 if cat == "Travel" else 0.35)
                channel = "Online" if online else "In store"

                reason = None
                decline_chance = 0.07 if branch_name == HIGH_DECLINE_BRANCH else 0.03
                if status == "Frozen":
                    reason = "Account frozen"
                elif online and day in FRAUD_WEEKEND and rng.random() < 0.35:
                    reason = "Suspected fraud"
                elif rng.random() < decline_chance:
                    options = ["Insufficient funds", "Suspected fraud", "Card expired", "Limit exceeded"]
                    weights = [60, 15, 10, 15]
                    if not online:
                        options.append("Wrong PIN")
                        weights.append(20)
                    reason = rng.choices(options, weights)[0]
                data["card_payments"].append((
                    payment_id, account_id, rng.choice(merchants_by_cat[cat]), amount, paid_at, channel,
                    "Declined" if reason else "Approved", reason,
                ))

        # About a third of customers have a loan.
        if rng.random() < 0.35:
            loan_id += 1
            ltype = rng.choices(["Car", "Mortgage", "Personal", "Student"],
                                [35, 20, 30, 15] if segment != "Student" else [10, 0, 20, 70])[0]
            principal = {"Car": 32000, "Mortgage": 450000, "Personal": 12000, "Student": 25000}[ltype]
            principal = round(principal * rng.uniform(0.5, 1.6), -2)
            rate = round({"Car": 6.9, "Mortgage": 4.8, "Personal": 9.5, "Student": 6.2}[ltype] + rng.uniform(-1, 1.5), 2)
            start = rand_date(rng, date(2018, 1, 1), END)
            paid_off = rng.random() < 0.2
            late_chance = 0.12 if ltype == "Car" else 0.06
            days_late = 0 if paid_off or rng.random() > late_chance else rng.choice([5, 15, 35, 45, 65, 95])
            data["loans"].append((loan_id, cid, ltype, principal, rate, start,
                                  "Paid off" if paid_off else "Active", days_late))
    return data


def copy_rows(cur: psycopg.Cursor, table: str, rows: list[tuple]) -> None:
    with cur.copy(sql.SQL("COPY {} FROM STDIN").format(sql.Identifier(table))) as cp:
        for row in rows:
            cp.write_row(row)


def setup_readonly_role(cur: psycopg.Cursor, url: str, password: str) -> None:
    """Create the database user that the AI's SQL runs as. It can only read the six bank tables."""
    user = make_url(url).username
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,))
    if cur.fetchone():
        cur.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(user), sql.Literal(password)))
    else:
        cur.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(user), sql.Literal(password)))
    role = sql.Identifier(user)
    cur.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(role))
    cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
    for table in BANK_TABLES:
        cur.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(sql.Identifier(table), role))
    # Safety nets inside the database itself.
    cur.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role))
    cur.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(role))


def main() -> None:
    settings = get_settings()
    rng = random.Random(SEED)
    fake = Faker("en_CA")
    fake.seed_instance(SEED)

    data = build(rng, fake)
    schema = (Path(__file__).parent / "schema.sql").read_text()
    with psycopg.connect(plain_url(settings.database_url)) as conn, conn.cursor() as cur:
        cur.execute(schema)
        for table in BANK_TABLES:
            copy_rows(cur, table, data[table])
            cur.execute(sql.SQL("SELECT setval(pg_get_serial_sequence({}, 'id'), (SELECT max(id) FROM {}))")
                        .format(sql.Literal(table), sql.Identifier(table)))
        cur.execute("ANALYZE")
        setup_readonly_role(cur, settings.readonly_database_url, settings.readonly_password)
    # The app's own tables (users, chats, question log) and the two demo users.
    from app.auth import ensure_demo_users
    from app.store import create_tables
    create_tables()
    ensure_demo_users()

    for table in BANK_TABLES:
        print(f"{table:14} {len(data[table]):>8,} rows")


if __name__ == "__main__":
    main()
