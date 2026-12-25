"""The make_chart tool: draws the last SQL result as a chart.

The model only picks the kind of chart and which columns to use. The numbers come
straight from the query result, so a chart can never show made-up values.
"""
from typing import Literal

from pydantic import BaseModel, Field

from app.agent.agent import AgentState, Tool
from app.tools.sql_guard import GuardError


class ChartParams(BaseModel):
    kind: Literal["bar", "line", "pie"]
    x: str = Field(description="Column for the labels (bar/line x-axis, pie slices)")
    y: str = Field(description="Column with the numbers")
    title: str = ""


def build_chart(params: ChartParams, columns: list[str], rows: list[list]) -> dict:
    """Return a Plotly figure (as plain JSON) for the given result."""
    for col in (params.x, params.y):
        if col not in columns:
            raise GuardError(f"There is no column '{col}' in the last result. Columns are: {', '.join(columns)}.")
    xi, yi = columns.index(params.x), columns.index(params.y)
    labels = [row[xi] for row in rows]
    values = [row[yi] for row in rows]
    if not all(isinstance(v, (int, float)) or v is None for v in values):
        raise GuardError(f"Column '{params.y}' must hold numbers to be charted.")

    if params.kind == "pie":
        trace = {"type": "pie", "labels": labels, "values": values, "hole": 0.4}
    elif params.kind == "line":
        trace = {"type": "scatter", "mode": "lines+markers", "x": labels, "y": values, "line": {"color": "#0a5cff"}}
    else:
        trace = {"type": "bar", "x": labels, "y": values, "marker": {"color": "#0a5cff"}}
    layout = {"title": {"text": params.title}, "xaxis": {"title": {"text": params.x}},
              "yaxis": {"title": {"text": params.y}}}
    return {"data": [trace], "layout": layout}


def _make_chart(params: ChartParams, state: AgentState) -> str:
    if state.result is None:
        raise GuardError("Run a query with run_sql first, then chart its result.")
    rows = state.result.rows[:50]
    state.chart = build_chart(params, state.result.columns, rows)
    return f"Chart drawn: {params.kind} of {params.y} by {params.x} ({len(rows)} points)."


MAKE_CHART = Tool(
    name="make_chart",
    description="Draw the last run_sql result as a bar, line or pie chart.",
    params=ChartParams,
    run=_make_chart,
    rule="- When a result has several rows to compare, call make_chart after run_sql: line for "
         "dates over time, pie for shares of a whole (up to 6 slices), bar for everything else.",
)
