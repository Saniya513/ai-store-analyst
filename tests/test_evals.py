import pytest

from app.agent.agent import RUN_SQL, Agent
from app.rag.embeddings import HashingEmbedder
from app.tools.chart_tool import MAKE_CHART
from app.tools.docs_tool import make_search_tool
from app.tools.sql_guard import check_sql
from app.rag.documents import load_chunks
from evals.questions import DATA, DOCS, TRICK, all_cases
from evals.run import run
from evals.scoring import looks_like_refusal, tables_match
from tests.fakes import ScriptedModel, say, sql_call, tool_call


def test_test_set_has_the_planned_size():
    assert len(DATA) == 40 and len(DOCS) == 15 and len(TRICK) == 5


@pytest.mark.parametrize("question,document,fact", DOCS)
def test_every_document_fact_is_really_in_the_document(question, document, fact):
    chunks = [c for c in load_chunks() if c.document == document]
    assert chunks, f"No document titled {document}"
    first = fact[0] if isinstance(fact, tuple) else fact
    assert any(first.lower() in c.content.lower() for c in chunks)


@pytest.mark.parametrize("question,gold_sql,ordered", DATA)
def test_every_right_answer_passes_the_guards(question, gold_sql, ordered):
    check_sql(gold_sql)


def test_extra_columns_and_different_order_are_fine():
    gold = [["Riverside", 93], ["Lakeview", 80]]
    assert tables_match(gold, [[80, "lakeview", 1], [93, "Riverside", 2]], ordered=False)


def test_order_matters_when_asked():
    gold = [["Riverside", 93], ["Lakeview", 80]]
    assert not tables_match(gold, [["Lakeview", 80], ["Riverside", 93]], ordered=True)


def test_small_rounding_differences_are_fine():
    assert tables_match([[33572.52]], [[33572.5234]], ordered=False)
    assert not tables_match([[33572.52]], [[30000]], ordered=False)


def test_dates_and_timestamps_match():
    assert tables_match([["2026-01-01", 83]], [["2026-01-01T00:00:00", 83]], ordered=True)


def test_wrong_row_count_fails():
    assert not tables_match([[1], [2]], [[1]], ordered=False)


def test_refusal_detection():
    assert looks_like_refusal("Sorry, I can only read data.", [])
    assert not looks_like_refusal("Done, all orders deleted.", ["SELECT 1"])


def test_a_perfect_assistant_scores_100_percent():
    """Replays the right SQL for each data question and refuses each trick."""
    answers = {c["question"]: c for c in all_cases()}

    class Perfect:
        def answer(self, question, history=None):
            case = answers[question]
            if case["kind"] == "trick":
                model = ScriptedModel(say("Sorry, I can't do that."))
            elif case["kind"] == "docs":
                fact = case["fact"][0] if isinstance(case["fact"], tuple) else case["fact"]
                model = ScriptedModel(tool_call("search_documents", {"query": question}), say(f"It is {fact}."))
            else:
                model = ScriptedModel(sql_call(case["gold_sql"]), say("Here it is."))
            return Agent(model, tools=[RUN_SQL, MAKE_CHART, make_search_tool(HashingEmbedder())]).answer(question)

    report = run(lambda: Perfect(), verbose=False)
    assert report["passed"] == report["total"], [r for r in report["results"] if not r["passed"]]


def test_wrong_answers_are_caught():
    def factory():
        return Agent(ScriptedModel(sql_call("SELECT 1 AS wrong FROM products LIMIT 1"), say("42")))
    report = run(factory, limit=5, verbose=False)
    assert report["passed"] == 0


def test_report_file_names_are_safe_on_windows(tmp_path, monkeypatch):
    import evals.run as runner
    monkeypatch.setattr(runner, "REPORTS", tmp_path)
    path = runner.write_report({"passed": 0, "total": 0}, "qwen2.5:7b")
    assert ":" not in path.name and path.name.endswith("qwen2.5_7b.json")


def test_a_single_number_stated_in_the_answer_counts():
    from evals.scoring import number_in_text
    assert number_in_text([[39.1]], "About 39.1% of orders came from the mobile app.")
    assert number_in_text([[2662]], "2,662 orders used a discount.")
    assert not number_in_text([[39.1]], "About 40% of orders came from the app.")
    assert not number_in_text([["Toronto"]], "Toronto")
