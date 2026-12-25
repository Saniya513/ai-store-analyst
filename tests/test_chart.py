import pytest

from app.agent.agent import RUN_SQL, Agent
from app.tools.chart_tool import MAKE_CHART, ChartParams, build_chart
from app.tools.sql_guard import GuardError
from tests.fakes import ScriptedModel, say, sql_call, tool_call

COLUMNS = ["branch", "declined"]
ROWS = [["Riverside", 412], ["Lakeview", 300]]


def test_bar_chart_uses_the_real_numbers():
    fig = build_chart(ChartParams(kind="bar", x="branch", y="declined"), COLUMNS, ROWS)
    assert fig["data"][0]["x"] == ["Riverside", "Lakeview"]
    assert fig["data"][0]["y"] == [412, 300]


def test_pie_and_line_charts():
    assert build_chart(ChartParams(kind="pie", x="branch", y="declined"), COLUMNS, ROWS)["data"][0]["type"] == "pie"
    assert build_chart(ChartParams(kind="line", x="branch", y="declined"), COLUMNS, ROWS)["data"][0]["mode"] == "lines+markers"


def test_unknown_column_is_refused():
    with pytest.raises(GuardError, match="no column"):
        build_chart(ChartParams(kind="bar", x="city", y="declined"), COLUMNS, ROWS)


def test_text_column_cannot_be_charted_as_numbers():
    with pytest.raises(GuardError, match="numbers"):
        build_chart(ChartParams(kind="bar", x="declined", y="branch"), COLUMNS, ROWS)


def test_agent_draws_a_chart_after_a_query():
    model = ScriptedModel(
        sql_call("SELECT type, count(*) AS n FROM loans GROUP BY type ORDER BY type"),
        tool_call("make_chart", {"kind": "bar", "x": "type", "y": "n"}, "c2"),
        say("Car loans are the most common."),
    )
    result = Agent(model, tools=[RUN_SQL, MAKE_CHART]).answer("Loans by type")
    assert result.chart["data"][0]["x"] == ["Car", "Mortgage", "Personal", "Student"]
    assert result.tools_used == ["run_sql", "make_chart"]


def test_chart_before_any_query_is_refused():
    model = ScriptedModel(tool_call("make_chart", {"kind": "bar", "x": "a", "y": "b"}), say("ok"))
    Agent(model, tools=[RUN_SQL, MAKE_CHART]).answer("Chart something")
    assert "Run a query" in model.calls[1][-1]["content"]
