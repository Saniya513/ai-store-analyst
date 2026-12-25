import pytest

from app.tools.sql_guard import MAX_ROWS, GuardError, check_sql
from app.tools.sql_tool import run_sql


@pytest.mark.parametrize("query", [
    "DELETE FROM returns",
    "UPDATE orders SET status = 'Cancelled'",
    "DROP TABLE customers",
    "INSERT INTO products (name) VALUES ('x')",
    "SELECT 1; DROP TABLE returns",
    "WITH d AS (DELETE FROM returns RETURNING *) SELECT * FROM d",
    "SELECT * INTO copy_of_returns FROM returns",
    "TRUNCATE returns",
    "GRANT ALL ON returns TO public",
    "SET statement_timeout = 0",
    "COPY returns TO '/tmp/x'",
])
def test_refuses_anything_but_select(query):
    with pytest.raises(GuardError):
        check_sql(query)


@pytest.mark.parametrize("query", [
    "SELECT * FROM users",
    "SELECT * FROM question_log",
    "SELECT * FROM pg_catalog.pg_roles",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM public.returns",
])
def test_refuses_unknown_tables(query):
    with pytest.raises(GuardError):
        check_sql(query)


@pytest.mark.parametrize("query", [
    "SELECT pg_sleep(10)",
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT current_setting('server_version')",
    "SELECT set_config('statement_timeout', '0', false)",
])
def test_refuses_dangerous_functions(query):
    with pytest.raises(GuardError):
        check_sql(query)


def test_comments_cannot_hide_code():
    safe = check_sql("SELECT count(*) FROM returns -- ; DROP TABLE returns")
    assert "DROP" not in safe.upper()


def test_unreadable_sql_gets_a_helpful_error():
    with pytest.raises(GuardError, match="could not be read"):
        check_sql("SELEC 1")


def test_allows_joins_ctes_and_unions():
    check_sql("""WITH big AS (SELECT * FROM orders WHERE discount_pct > 15)
                 SELECT c.segment, count(*) FROM big JOIN customers c ON c.id = big.customer_id GROUP BY 1""")
    check_sql("SELECT name FROM products UNION SELECT full_name FROM customers")


def test_adds_a_row_limit():
    def last_line(q):
        return check_sql(q).splitlines()[-1].strip()
    assert last_line("SELECT * FROM orders") == f"LIMIT {MAX_ROWS}"
    assert last_line("SELECT * FROM orders LIMIT 99999") == f"LIMIT {MAX_ROWS}"
    assert last_line("SELECT * FROM orders LIMIT 5") == "LIMIT 5"


def test_full_names_are_masked():
    result = run_sql("SELECT full_name FROM customers ORDER BY id LIMIT 3")
    assert result.columns == ["full_name"]
    for (name,) in result.rows:
        assert all(len(part) == 2 and part.endswith(".") for part in name.split())


def test_masked_even_when_renamed():
    result = run_sql("SELECT c.full_name AS who FROM customers c LIMIT 1")
    assert result.rows[0][0].endswith(".")


def test_runs_and_returns_plain_values():
    result = run_sql("SELECT channel, round(avg(shipping_fee), 2) AS avg_fee FROM orders GROUP BY channel ORDER BY channel")
    assert result.columns == ["channel", "avg_fee"]
    assert [r[0] for r in result.rows] == ["Mobile app", "Website"]
    assert isinstance(result.rows[0][1], float)


def test_big_results_are_cut_at_the_limit():
    result = run_sql("SELECT id FROM order_items")
    assert len(result.rows) == MAX_ROWS


def test_slow_queries_stop_after_five_seconds():
    # A huge self-join that would run for minutes.
    with pytest.raises(GuardError, match="5 seconds"):
        run_sql("SELECT count(*) FROM order_items a, order_items b WHERE a.unit_price + b.unit_price < 0")
