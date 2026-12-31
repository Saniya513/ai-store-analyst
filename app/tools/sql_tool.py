"""The run_sql tool: checks the AI's query, then runs it as the read-only user."""
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import readonly_engine
from app.tools.sql_guard import MAX_ROWS, GuardError, check_sql


@dataclass
class SqlResult:
    sql: str
    columns: list[str]
    rows: list[list] = field(default_factory=list)
    truncated: bool = False


def _plain(value):
    """Turn database values into plain JSON-friendly ones."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


HINTS = [
    ("does not exist", " Hint: check the table and column names in the schema you were given."),
    ("must appear in the group by", " Hint: every selected column that isn't inside COUNT/SUM/AVG must be in GROUP BY."),
    ("division by zero", " Hint: use NULLIF(denominator, 0)."),
]


def _hint(message: str) -> str:
    lower = message.lower()
    return next((hint for key, hint in HINTS if key in lower), "")


def run_sql(query: str) -> SqlResult:
    """Run one SELECT query safely. Raises GuardError with a message the model can act on."""
    safe_sql = check_sql(query)
    try:
        with readonly_engine().connect() as conn:
            result = conn.execute(text(safe_sql))
            columns = list(result.keys())
            rows = [[_plain(v) for v in row] for row in result.fetchmany(MAX_ROWS + 1)]
    except DBAPIError as e:
        message = str(e.orig).splitlines()[0] if e.orig else str(e)
        if "statement timeout" in message:
            message = "The query took longer than 5 seconds. Try a simpler query."
        message += _hint(message)
        raise GuardError(f"The database refused the query: {message}") from e
    return SqlResult(sql=safe_sql, columns=columns, rows=rows[:MAX_ROWS], truncated=len(rows) > MAX_ROWS)
