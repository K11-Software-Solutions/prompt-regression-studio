"""GitHub Action entry point. Reads INPUT_* env vars set by action.yml."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .cli import _write_report
from .compare import compare
from .runner import load_snapshot, run_suite, save_snapshot
from .suite import load_suite


def _env(name: str, default: str = "") -> str:
    return os.environ.get(f"INPUT_{name}", default).strip()


def _set_output(name: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{name}={value}\n")


def main() -> int:
    suite = load_suite(_env("SUITE"))
    target = _env("TARGET")
    out_dir = Path(_env("OUT_DIR", "prompt-report"))
    concurrency = int(_env("CONCURRENCY", "4") or 4)
    baseline_snapshot = _env("BASELINE_SNAPSHOT")
    from_target = _env("FROM")
    if not target:
        raise ValueError("input 'target' is required")
    if baseline_snapshot:
        base = load_snapshot(baseline_snapshot)
    elif from_target:
        base = run_suite(suite, from_target, concurrency)
        save_snapshot(base, out_dir / "baseline.json")
    else:
        raise ValueError("set 'baseline-snapshot' (a saved snapshot) or 'from' (a target to run as the baseline)")
    cand = run_suite(suite, target, concurrency)
    save_snapshot(cand, out_dir / "candidate.json")

    result = compare(base, cand)
    md = _write_report(result, str(out_dir))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(md)
    print(md)
    _set_output("regressions", str(result["counts"]["regression"]))
    _set_output("fixed", str(result["counts"]["fixed"]))
    _set_output("headline", result["headline"])
    _set_output("report-dir", str(out_dir))
    if _env("FAIL_ON", "regression") == "regression" and result["counts"]["regression"]:
        print(f"::error::{result['counts']['regression']} prompt regression(s): {result['headline']}")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"::error::prompt-studio: {exc}")
        sys.exit(2)
