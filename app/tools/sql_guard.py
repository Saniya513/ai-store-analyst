"""Checks every SQL query the AI writes before it runs.

The model can make mistakes, and a user can try to trick it, so nothing it writes
is trusted. Each check is small and has its own tests. The read-only database
user is a second line of defence behind all of them.
"""
import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.data.seed import DATA_TABLES

MAX_ROWS = 1000

# Statement types that change data or the database. Any of them anywhere in the
# query (even inside a sub-query) gets it refused.
FORBIDDEN_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Drop, exp.Create, exp.Alter,
    exp.Command, exp.Set, exp.Grant, exp.Into, exp.Copy, exp.TruncateTable, exp.Lock,
)

# Functions that could read files, sleep, or reach other systems.
FORBIDDEN_FUNCTION_PREFIXES = ("pg_", "lo_", "dblink", "set_config", "current_setting", "query_to_xml", "copy")


class GuardError(ValueError):
    """The query was refused. The message is written so the model can fix its query."""


def check_sql(query: str) -> str:
    """Return a safe version of the query, or raise GuardError explaining why it was refused."""
    try:
        statements = [s for s in sqlglot.parse(query, read="postgres") if s is not None]
    except SqlglotError as e:
        raise GuardError(f"The SQL could not be read: {str(e).splitlines()[0]}") from e

    if len(statements) != 1:
        raise GuardError("Send exactly one SQL statement.")
    tree = statements[0]

    if not isinstance(tree, exp.Query):
        raise GuardError("Only SELECT queries are allowed.")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise GuardError("Only SELECT queries are allowed. This query tries to change something.")

    for node in tree.walk():
        node.comments = None  # comments are dropped, so nothing can hide in them

    _check_tables(tree)
    _check_functions(tree)
    tree = _mask_names(tree)
    tree = _limit_rows(tree)
    return tree.sql(dialect="postgres", pretty=True)


def _check_tables(tree: exp.Expression) -> None:
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if table.args.get("db") or table.args.get("catalog"):
            raise GuardError(f"Use the store tables directly, without a schema name: {table.sql()}")
        if name not in DATA_TABLES and name not in cte_names:
            raise GuardError(f"Unknown table '{table.name}'. You can only use: {', '.join(DATA_TABLES)}.")


def _check_functions(tree: exp.Expression) -> None:
    for func in tree.find_all(exp.Func):
        name = (func.name if isinstance(func, exp.Anonymous) else func.sql_name()).lower()
        if name.startswith(FORBIDDEN_FUNCTION_PREFIXES):
            raise GuardError(f"The function {name} is not allowed.")


def _mask_names(tree: exp.Expression) -> exp.Expression:
    """Replace customers' full names with initials everywhere in the query."""
    def mask(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.Column) and node.name.lower() == "full_name":
            masked = exp.Anonymous(this="mask_name", expressions=[node.copy()])
            # Keep the column's name in the results when it was selected without an alias.
            if isinstance(node.parent, exp.Select) and node.arg_key == "expressions":
                return exp.alias_(masked, "full_name")
            return masked
        return node
    return tree.transform(mask, copy=True)


def _limit_rows(tree: exp.Expression) -> exp.Expression:
    """Make sure no more than MAX_ROWS rows can come back."""
    limit = tree.args.get("limit")
    if limit is not None:
        try:
            value = int(limit.expression.name)
        except (ValueError, AttributeError):
            value = MAX_ROWS + 1
        if value <= MAX_ROWS:
            return tree
    return tree.limit(MAX_ROWS, copy=False)
