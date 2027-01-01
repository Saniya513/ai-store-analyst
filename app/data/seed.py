"""Create Sample Store's tables and fill them with made-up data.

Run it with:  python -m app.data.seed

A fixed random seed means everyone who runs this gets exactly the same data,
so the accuracy test set always has the same right answers.
"""
import bisect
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
N_CUSTOMERS = 3000

# The six tables the AI is allowed to read.
DATA_TABLES = ["customers", "products", "orders", "order_items", "returns", "reviews"]

CITIES = [
    ("Toronto", "ON"), ("Toronto", "ON"), ("Mississauga", "ON"), ("Ottawa", "ON"), ("Hamilton", "ON"),
    ("Waterloo", "ON"), ("Montreal", "QC"), ("Quebec City", "QC"), ("Vancouver", "BC"), ("Victoria", "BC"),
    ("Calgary", "AB"), ("Edmonton", "AB"), ("Winnipeg", "MB"), ("Halifax", "NS"), ("Saskatoon", "SK"),
]

# category: (price range, product nouns)
CATEGORIES = {
    "Electronics": ((40, 400), ["Wireless Earbuds", "Bluetooth Speaker", "Smart Watch", "USB-C Charger",
                                "Laptop Stand", "Webcam", "Keyboard", "Power Bank"]),
    "Home & Kitchen": ((15, 200), ["Coffee Maker", "Knife Set", "Blender", "Bed Sheets", "Desk Lamp",
                                   "Air Fryer", "Water Bottle", "Throw Blanket"]),
    "Clothing": ((15, 120), ["Hoodie", "Rain Jacket", "Jeans", "T-Shirt", "Sneakers", "Wool Socks",
                             "Winter Hat", "Leggings"]),
    "Sports": ((20, 250), ["Yoga Mat", "Dumbbells", "Running Belt", "Bike Light", "Tent", "Backpack",
                           "Resistance Bands", "Hiking Poles"]),
    "Books": ((10, 40), ["Cookbook", "Mystery Novel", "Coding Guide", "Travel Guide", "Kids Story Book",
                         "Journal", "Biography", "Puzzle Book"]),
    "Beauty": ((8, 60), ["Face Cream", "Shampoo", "Lip Balm", "Sunscreen", "Hand Soap", "Body Lotion",
                         "Hair Oil", "Face Mask"]),
    "Toys": ((10, 80), ["Building Blocks", "Puzzle", "Plush Bear", "Board Game", "RC Car", "Art Set",
                        "Science Kit", "Card Game"]),
}
BRANDS = ["Aero", "Nova", "Pulse", "Orbit", "Echo", "Terra", "Luma", "Kite", "Birch", "Summit"]

RETURN_REASONS = ["Changed mind", "Defective", "Not as described", "Arrived late", "Wrong size"]

# Planted patterns, so the demo has something worth finding.
BLACK_FRIDAY = date(2026, 11, 27)
CYBER_MONDAY = date(2026, 11, 30)
PROBLEM_PRODUCT = "Aero Wireless Earbuds"  # returned far more often, mostly as defective


def plain_url(sqlalchemy_url: str) -> str:
    """Turn a SQLAlchemy URL into one psycopg understands."""
    return make_url(sqlalchemy_url).set(drivername="postgresql").render_as_string(hide_password=False)


def rand_date(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randrange((end - start).days + 1))


def day_weight(day: date) -> float:
    """How busy the store is on a given day."""
    if day == BLACK_FRIDAY:
        return 7.0
    if day == CYBER_MONDAY:
        return 3.5
    weight = 1.0 + 0.15 * (day.year - 2025)  # the store grows a little each year
    if day.month == 12:
        weight *= 1.6
    elif day.month == 11:
        weight *= 1.2
    if day.weekday() >= 5:
        weight *= 1.25
    return weight


def build(rng: random.Random, fake: Faker) -> dict[str, list[tuple]]:
    data: dict[str, list[tuple]] = {t: [] for t in DATA_TABLES}

    # Products
    products = []  # (id, name, category, price, quality)
    pid = 0
    for cat, ((low, high), nouns) in CATEGORIES.items():
        for noun in nouns:
            for brand in rng.sample(BRANDS, 2):
                pid += 1
                name = f"{brand} {noun}"
                price = round(rng.uniform(low, high), 0) - 0.01
                cost = round(price * rng.uniform(0.45, 0.7), 2)
                quality = 0.4 if name == PROBLEM_PRODUCT else rng.uniform(0.75, 1.0)
                data["products"].append((pid, name, cat, price, cost, rand_date(rng, date(2020, 1, 1), date(2025, 6, 30))))
                products.append((pid, name, cat, price, quality))
    if not any(p[1] == PROBLEM_PRODUCT for p in products):
        pid += 1
        data["products"].append((pid, PROBLEM_PRODUCT, "Electronics", 89.99, 41.20, date(2024, 9, 1)))
        products.append((pid, PROBLEM_PRODUCT, "Electronics", 89.99, 0.4))
    by_cat: dict[str, list[tuple]] = {}
    for p in products:
        by_cat.setdefault(p[2], []).append(p)
    cat_names = list(CATEGORIES)

    # Busy-day weights, for picking order dates fairly quickly
    days = [START + timedelta(days=i) for i in range((END - START).days + 1)]
    cum, total = [], 0.0
    for d in days:
        total += day_weight(d)
        cum.append(total)

    def pick_day(first: date) -> date:
        lo = cum[(first - START).days - 1] if first > START else 0.0
        i = bisect.bisect_left(cum, rng.uniform(lo, total))
        return days[min(i, len(days) - 1)]

    oid = item_id = return_id = review_id = 0
    for cid in range(1, N_CUSTOMERS + 1):
        signed_up = rand_date(rng, date(2019, 1, 1), END)
        if signed_up >= date(2026, 1, 1):
            segment = "New"
        else:
            segment = "VIP" if rng.random() < 0.15 else "Regular"
        city, prov = rng.choice(CITIES)
        data["customers"].append((cid, fake.name(), city, prov, signed_up, segment))

        n_orders = {"New": rng.randint(0, 3), "Regular": rng.randint(1, 10), "VIP": rng.randint(10, 28)}[segment]
        first = max(signed_up, START)
        for _ in range(n_orders):
            oid += 1
            day = pick_day(first)
            ordered_at = datetime(day.year, day.month, day.day) + timedelta(minutes=rng.randrange(6 * 60, 24 * 60))
            progress = (day - START).days / (END - START).days
            channel = "Mobile app" if rng.random() < 0.25 + 0.25 * progress else "Website"
            if rng.random() < 0.04:
                status = "Cancelled"
            elif (END - day).days < 5:
                status = "Shipped"
            else:
                status = "Delivered"
            big_sale = day in (BLACK_FRIDAY, CYBER_MONDAY)
            discount = rng.choice([20, 25, 30]) if big_sale else (rng.choice([10, 15]) if rng.random() < 0.12 else 0)

            subtotal = 0.0
            weights = [3, 2, 3, 2, 1, 2, 1 if day.month != 12 else 3]
            for _ in range(rng.choices([1, 2, 3, 4], [50, 28, 14, 8])[0] + (1 if segment == "VIP" else 0)):
                item_id += 1
                _, pname, pcat, price, quality = rng.choice(by_cat[rng.choices(cat_names, weights)[0]])
                pid_ = next(p[0] for p in by_cat[pcat] if p[1] == pname)
                qty = rng.choices([1, 2, 3], [85, 12, 3])[0]
                data["order_items"].append((item_id, oid, pid_, qty, price))
                subtotal += price * qty

                if status != "Delivered":
                    continue
                return_chance = 0.25 if pname == PROBLEM_PRODUCT else (0.12 if pcat == "Clothing" else 0.05)
                if rng.random() < return_chance:
                    return_id += 1
                    if pname == PROBLEM_PRODUCT:
                        reason = rng.choices(RETURN_REASONS, [10, 70, 15, 5, 0])[0]
                    elif pcat == "Clothing":
                        reason = rng.choices(RETURN_REASONS, [25, 5, 15, 5, 50])[0]
                    else:
                        reason = rng.choices(RETURN_REASONS, [45, 20, 25, 10, 0])[0]
                    returned = min(day + timedelta(days=rng.randint(3, 30)), END)
                    refund = round(price * qty * (100 - discount) / 100, 2)
                    data["returns"].append((return_id, item_id, returned, reason, refund))
                elif rng.random() < 0.2:
                    review_id += 1
                    stars = max(1, min(5, round(rng.gauss(1 + 4 * quality, 0.8))))
                    data["reviews"].append((review_id, pid_, cid, stars, min(day + timedelta(days=rng.randint(4, 40)), END)))
            fee = 0.0 if subtotal >= 75 else 7.99
            data["orders"].append((oid, cid, ordered_at, channel, status, fee, discount))
    return data


def copy_rows(cur: psycopg.Cursor, table: str, rows: list[tuple]) -> None:
    with cur.copy(sql.SQL("COPY {} FROM STDIN").format(sql.Identifier(table))) as cp:
        for row in rows:
            cp.write_row(row)


def setup_readonly_role(cur: psycopg.Cursor, url: str, password: str) -> None:
    """Create the database user that the AI's SQL runs as. It can only read the six store tables."""
    user = make_url(url).username
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,))
    if cur.fetchone():
        cur.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(user), sql.Literal(password)))
    else:
        cur.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(user), sql.Literal(password)))
    role = sql.Identifier(user)
    cur.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(role))
    cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
    for table in DATA_TABLES:
        cur.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(sql.Identifier(table), role))
    # Safety nets inside the database itself.
    cur.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role))
    cur.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '5s'").format(role))


def already_loaded(url: str) -> bool:
    """True when the store tables and the app's users are already there (a restart of the hosted demo)."""
    with psycopg.connect(url) as conn, conn.cursor() as cur:
        cur.execute("SELECT to_regclass('orders') IS NOT NULL AND to_regclass('users') IS NOT NULL")
        if not cur.fetchone()[0]:
            return False
        cur.execute("SELECT EXISTS (SELECT 1 FROM orders)")
        return cur.fetchone()[0]


def main() -> None:
    settings = get_settings()
    url = plain_url(settings.database_url)
    if settings.seed_if_empty and already_loaded(url):
        print("Sample Store data is already loaded, so it was kept (SEED_IF_EMPTY=true).")
        data = None
    else:
        data = load_store_data(url)
    with psycopg.connect(url) as conn, conn.cursor() as cur:
        setup_readonly_role(cur, settings.readonly_database_url, settings.readonly_password)
    # The app's own tables (users, chats, question log, documents) and the two demo users.
    from app.auth import ensure_demo_users
    from app.store import create_tables
    create_tables()
    ensure_demo_users()

    # The policy documents, for document answers.
    from app.rag.documents import reindex
    from app.rag.embeddings import default_embedder
    pieces = reindex(default_embedder())
    print(f"{'doc_chunks':14} {pieces:>8,} pieces from the policy documents")

    for table in DATA_TABLES if data else []:
        print(f"{table:14} {len(data[table]):>8,} rows")


def load_store_data(url: str) -> dict:
    """Make the made-up data and replace the six store tables with it."""
    rng = random.Random(SEED)
    fake = Faker("en_CA")
    fake.seed_instance(SEED)

    data = build(rng, fake)
    schema = (Path(__file__).parent / "schema.sql").read_text()
    with psycopg.connect(url) as conn, conn.cursor() as cur:
        cur.execute(schema)
        for table in DATA_TABLES:
            copy_rows(cur, table, data[table])
            cur.execute(sql.SQL("SELECT setval(pg_get_serial_sequence({}, 'id'), (SELECT max(id) FROM {}))")
                        .format(sql.Literal(table), sql.Identifier(table)))
        cur.execute("ANALYZE")
    return data


if __name__ == "__main__":
    main()
