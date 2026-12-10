"""Run a suite against one target and write a snapshot."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .providers import Provider, cost_usd, make_provider
from .suite import Suite, case_prompt, grade


def resolve_target(suite: Suite, spec: str) -> tuple[str, dict[str, Any]]:
    """A target is a name from the suite's `targets`, or `provider:model` (e.g. anthropic:claude-opus-5-5)."""
    if spec in suite.targets:
        return spec, dict(suite.targets[spec])
    if ":" in spec:
        provider, model = spec.split(":", 1)
        return spec, {"provider": provider, "model": model}
    known = ", ".join(suite.targets) or "none defined"
    raise ValueError(f"unknown target '{spec}' (suite targets: {known}; or use provider:model)")


def run_suite(
    suite: Suite,
    target_spec: str,
    concurrency: int = 4,
    provider: Provider | None = None,
    on_case: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    name, target = resolve_target(suite, target_spec)
    provider = provider or make_provider(name, target, suite.cases)

    def one(case: dict[str, Any]) -> dict[str, Any]:
        prompt = case_prompt(suite, case)
        c = provider.complete(case["id"], prompt, case.get("system", suite.system))
        assertions = grade(case, c.text, c.status)
        row = {
            "id": case["id"],
            "prompt": prompt,
            "output": c.text,
            "status": c.status,
            "error": c.error,
            "passed": all(a["passed"] for a in assertions),
            "assertions": assertions,
            "latency_ms": c.latency_ms,
            "usage": {"input_tokens": c.input_tokens, "output_tokens": c.output_tokens},
            "cost_usd": cost_usd(target, c),
            "meta": c.meta,
        }
        if on_case:
            on_case(row)
        return row

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        rows = list(pool.map(one, suite.cases))

    public_target = {k: v for k, v in target.items() if k not in ("responses",)}
    return {
        "suite": suite.name,
        "target": {"name": name, **public_target},
        "created": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "summary": summarize(rows),
        "cases": rows,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    latencies = sorted(r["latency_ms"] for r in rows if r["status"] == "ok")
    costs = [r["cost_usd"] for r in rows if r.get("cost_usd") is not None]

    def pct(p: float) -> float | None:
        if not latencies:
            return None
        return latencies[min(len(latencies) - 1, int(round(p * (len(latencies) - 1))))]

    return {
        "cases": len(rows),
        "passed": sum(1 for r in rows if r["passed"]),
        "errors": sum(1 for r in rows if r["status"] == "error"),
        "refusals": sum(1 for r in rows if r["status"] == "refusal"),
        "pass_rate": round(sum(1 for r in rows if r["passed"]) / len(rows), 4) if rows else 0.0,
        "latency_p50_ms": pct(0.5),
        "latency_p95_ms": pct(0.95),
        "input_tokens": sum(r["usage"]["input_tokens"] for r in rows),
        "output_tokens": sum(r["usage"]["output_tokens"] for r in rows),
        "cost_usd": round(sum(costs), 6) if costs else None,
    }


def save_snapshot(snapshot: dict[str, Any], path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")


def load_snapshot(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def regrade(snapshot: dict[str, Any], suite: Suite) -> dict[str, Any]:
    """Re-check a snapshot's recorded outputs against the suite's current assertions."""
    by_id = {c["id"]: c for c in suite.cases}
    rows = []
    for row in snapshot["cases"]:
        case = by_id.get(row["id"])
        if case is None:
            continue
        row = dict(row)
        row["assertions"] = grade(case, row["output"], row["status"])
        row["passed"] = all(a["passed"] for a in row["assertions"])
        rows.append(row)
    return {**snapshot, "cases": rows, "summary": summarize(rows)}
