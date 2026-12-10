"""Suite loading, prompt templating and deterministic assertions."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

VAR = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


@dataclass
class Suite:
    name: str
    prompt: str
    system: str | None
    cases: list[dict[str, Any]]
    targets: dict[str, dict[str, Any]]
    path: str = ""


def load_suite(path: str | Path) -> Suite:
    p = Path(path)
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: suite must be a mapping")
    cases = data.get("cases") or []
    if not cases:
        raise ValueError(f"{path}: suite has no cases")
    seen: set[str] = set()
    for i, case in enumerate(cases):
        case.setdefault("id", f"case-{i + 1}")
        if case["id"] in seen:
            raise ValueError(f"{path}: duplicate case id '{case['id']}'")
        seen.add(case["id"])
        if not case.get("prompt") and not data.get("prompt"):
            raise ValueError(f"{path}: case '{case['id']}' has no prompt and the suite has no default prompt")
    return Suite(
        name=str(data.get("name") or p.stem),
        prompt=str(data.get("prompt") or ""),
        system=data.get("system"),
        cases=cases,
        targets=data.get("targets") or {},
        path=str(p),
    )


def render(template: str, variables: dict[str, Any]) -> str:
    def sub(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in variables:
            raise ValueError(f"template variable '{key}' has no value")
        return str(variables[key])

    return VAR.sub(sub, template)


def case_prompt(suite: Suite, case: dict[str, Any]) -> str:
    return render(str(case.get("prompt") or suite.prompt), case.get("vars") or {})


def _json_body(text: str) -> Any:
    body = text.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", body, re.S)
    if fence:
        body = fence.group(1).strip()
    return json.loads(body)


def check(assertion: dict[str, Any], output: str) -> tuple[bool, str]:
    if len(assertion) != 1:
        raise ValueError(f"each assertion needs exactly one type, got {list(assertion)}")
    kind, expected = next(iter(assertion.items()))
    low = output.lower()
    words = len(output.split())
    if kind == "contains":
        items = expected if isinstance(expected, list) else [expected]
        missing = [e for e in items if str(e) not in output]
        return not missing, f"missing {missing}" if missing else "ok"
    if kind == "icontains":
        items = expected if isinstance(expected, list) else [expected]
        missing = [e for e in items if str(e).lower() not in low]
        return not missing, f"missing {missing}" if missing else "ok"
    if kind == "not_contains":
        items = expected if isinstance(expected, list) else [expected]
        found = [e for e in items if str(e).lower() in low]
        return not found, f"found {found}" if found else "ok"
    if kind == "any_of":
        ok = any(str(e).lower() in low for e in expected)
        return ok, "ok" if ok else f"none of {expected}"
    if kind == "regex":
        ok = re.search(str(expected), output, re.S) is not None
        return ok, "ok" if ok else f"no match for /{expected}/"
    if kind == "not_regex":
        m = re.search(str(expected), output, re.S)
        return m is None, "ok" if m is None else f"matched '{m.group(0)[:40]}'"
    if kind == "equals":
        ok = output.strip() == str(expected).strip()
        return ok, "ok" if ok else "output differs"
    if kind == "starts_with":
        ok = output.strip().startswith(str(expected))
        return ok, "ok" if ok else f"does not start with '{expected}'"
    if kind in ("json", "json_keys"):
        try:
            obj = _json_body(output)
        except (json.JSONDecodeError, ValueError):
            return False, "not valid JSON"
        if kind == "json":
            return True, "ok"
        missing = [k for k in expected if not isinstance(obj, dict) or k not in obj]
        return not missing, f"missing keys {missing}" if missing else "ok"
    if kind == "max_words":
        return words <= int(expected), f"{words} words (max {expected})"
    if kind == "min_words":
        return words >= int(expected), f"{words} words (min {expected})"
    if kind == "max_chars":
        return len(output) <= int(expected), f"{len(output)} chars (max {expected})"
    raise ValueError(f"unknown assertion type '{kind}'")


def grade(case: dict[str, Any], output: str, status: str) -> list[dict[str, Any]]:
    results = []
    if status != "ok":
        results.append({"type": "status", "expected": "ok", "passed": False, "message": status})
    for a in case.get("assert") or []:
        passed, message = check(a, output)
        kind, expected = next(iter(a.items()))
        results.append({"type": kind, "expected": expected, "passed": passed, "message": message})
    return results
