import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from prompt_studio.cli import main
from prompt_studio.compare import compare, to_html, to_markdown
from prompt_studio.providers import AnthropicProvider, Completion, cost_usd
from prompt_studio.runner import regrade, run_suite
from prompt_studio.suite import check, load_suite, render

SUITE = Path(__file__).resolve().parents[1] / "examples" / "support-bot.yml"


@pytest.mark.parametrize("assertion,output,ok", [
    ({"contains": "30 days"}, "within 30 days", True),
    ({"contains": ["a", "b"]}, "only a", False),
    ({"icontains": "REFUND"}, "refund ok", True),
    ({"not_contains": "approved"}, "Approved!", False),
    ({"any_of": ["sorry", "apolog"]}, "We apologise", True),
    ({"regex": r"\d{3}"}, "error 500", True),
    ({"not_regex": "(?i)garbage"}, "Garbage", False),
    ({"equals": "yes"}, " yes \n", True),
    ({"starts_with": "Hi"}, "Hello", False),
    ({"json": True}, '{"a": 1}', True),
    ({"json": True}, "name: x", False),
    ({"json_keys": ["a", "b"]}, '```json\n{"a": 1, "b": 2}\n```', True),
    ({"json_keys": ["a", "c"]}, '{"a": 1}', False),
    ({"max_words": 3}, "one two three four", False),
    ({"min_words": 2}, "one two", True),
    ({"max_chars": 5}, "123456", False),
])
def test_assertions(assertion, output, ok):
    assert check(assertion, output)[0] is ok


def test_unknown_assertion_and_missing_var():
    with pytest.raises(ValueError):
        check({"nope": 1}, "x")
    with pytest.raises(ValueError):
        render("Hi {{name}}", {})
    assert render("Hi {{ name }}", {"name": "Pat"}) == "Hi Pat"


def test_demo_migration_has_one_regression_and_one_fix():
    suite = load_suite(SUITE)
    result = compare(run_suite(suite, "before"), run_suite(suite, "after"))
    verdicts = {r["id"]: r["verdict"] for r in result["rows"]}
    assert verdicts["refund-outside-window"] == "regression"
    assert verdicts["extract-ticket-json"] == "fixed"
    assert result["counts"]["regression"] == 1
    assert result["cost_change_pct"] < 0
    assert "regression" in to_markdown(result)
    assert "<del>" in to_html(result)


def test_non_ok_status_fails_the_case():
    suite = load_suite(SUITE)

    class Broken:
        def complete(self, case_id, prompt, system):
            return Completion("", "error", error="boom")

    snap = run_suite(suite, "before", provider=Broken())
    assert snap["summary"]["passed"] == 0 and snap["summary"]["errors"] == len(suite.cases)


def test_regrade_uses_recorded_outputs(tmp_path):
    suite = load_suite(SUITE)
    snap = run_suite(suite, "after")
    suite.cases[0]["assert"] = [{"contains": "this text is not there"}]
    again = regrade(snap, suite)
    assert again["cases"][0]["passed"] is False
    assert again["cases"][0]["output"] == snap["cases"][0]["output"]


def test_cost_uses_price_table_or_override():
    c = Completion("x", input_tokens=1_000_000, output_tokens=1_000_000)
    assert cost_usd({"model": "claude-opus-5-5"}, c) == 24.0
    assert cost_usd({"model": "other", "price": {"input": 1, "output": 2}}, c) == 3.0
    assert cost_usd({"model": "unknown-model"}, c) is None


def _fake_anthropic(monkeypatch, stop_reason="end_turn"):
    captured = {}
    response = SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text="Hello")],
        stop_reason=stop_reason,
        stop_details=SimpleNamespace(category="cyber") if stop_reason == "refusal" else None,
        usage=SimpleNamespace(input_tokens=12, output_tokens=3),
    )

    def create(**params):
        captured.update(params)
        return response

    provider = AnthropicProvider.__new__(AnthropicProvider)
    import anthropic
    provider.anthropic = anthropic
    provider.client = SimpleNamespace(messages=SimpleNamespace(create=create))
    provider.model, provider.max_tokens, provider.effort = "claude-opus-5-5", 1024, "low"
    return provider, captured


def test_anthropic_provider_builds_request_and_reads_text(monkeypatch):
    provider, captured = _fake_anthropic(monkeypatch)
    c = provider.complete("case", "Hi", "Be brief")
    assert c.text == "Hello" and c.status == "ok" and c.output_tokens == 3
    assert captured["model"] == "claude-opus-5-5"
    assert captured["system"] == "Be brief"
    assert captured["output_config"] == {"effort": "low"}
    assert captured["messages"] == [{"role": "user", "content": "Hi"}]


def test_anthropic_provider_records_refusals(monkeypatch):
    provider, _ = _fake_anthropic(monkeypatch, "refusal")
    c = provider.complete("case", "Hi", None)
    assert c.status == "refusal" and c.meta["refusal_category"] == "cyber"


def test_cli_run_compare_and_migrate(tmp_path):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    assert main(["run", str(SUITE), "--target", "before", "--out", str(a)]) == 0
    assert main(["run", str(SUITE), "--target", "after", "--out", str(b)]) == 0
    assert main(["compare", str(a), str(b), "--out-dir", str(tmp_path / "r")]) == 1
    assert main(["compare", str(a), str(a), "--out-dir", str(tmp_path / "r2")]) == 0
    assert json.loads((tmp_path / "r" / "report.json").read_text(encoding="utf-8"))["counts"]["regression"] == 1
    assert main(["migrate", str(SUITE), "--from", "before", "--to", "after", "--out-dir", str(tmp_path / "m"),
                 "--fail-on", "never"]) == 0
    assert (tmp_path / "m" / "report.html").exists()


def test_cli_unknown_target_is_a_clean_error(capsys):
    assert main(["run", str(SUITE), "--target", "nope"]) == 2
    assert "unknown target" in capsys.readouterr().err
