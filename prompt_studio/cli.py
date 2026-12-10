"""Command line: prompt-studio run | compare | migrate | regrade"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .compare import compare, to_html, to_markdown
from .runner import load_snapshot, regrade, run_suite, save_snapshot
from .suite import load_suite


def _progress(row: dict[str, Any]) -> None:
    mark = "pass" if row["passed"] else "FAIL"
    print(f"  {mark}  {row['id']}  ({row['latency_ms']:.0f} ms)", file=sys.stderr)


def _write_report(result: dict[str, Any], out_dir: str) -> str:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    md = to_markdown(result)
    (out / "report.md").write_text(md, encoding="utf-8")
    (out / "report.html").write_text(to_html(result), encoding="utf-8")
    slim = {k: v for k, v in result.items() if k != "rows"}
    slim["cases"] = [{"id": r["id"], "verdict": r["verdict"], "similarity": r["similarity"],
                      "newly_failed": r["newly_failed"]} for r in result["rows"]]
    (out / "report.json").write_text(json.dumps(slim, indent=2, ensure_ascii=False), encoding="utf-8")
    return md


def _gate(result: dict[str, Any], fail_on: str) -> int:
    if fail_on == "regression" and result["counts"]["regression"]:
        return 1
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    suite = load_suite(args.suite)
    print(f"running {len(suite.cases)} cases on {args.target}", file=sys.stderr)
    snap = run_suite(suite, args.target, args.concurrency, on_case=_progress)
    out = args.out or f"snapshots/{args.target.replace(':', '_').replace('/', '_')}.json"
    save_snapshot(snap, out)
    s = snap["summary"]
    print(f"{s['passed']}/{s['cases']} passed · wrote {out}")
    return 0 if s["passed"] == s["cases"] or not args.strict else 1


def cmd_compare(args: argparse.Namespace) -> int:
    result = compare(load_snapshot(args.baseline), load_snapshot(args.candidate))
    print(_write_report(result, args.out_dir))
    return _gate(result, args.fail_on)


def cmd_migrate(args: argparse.Namespace) -> int:
    suite = load_suite(args.suite)
    snaps = []
    for target in (args.from_target, args.to_target):
        print(f"running {len(suite.cases)} cases on {target}", file=sys.stderr)
        snap = run_suite(suite, target, args.concurrency, on_case=_progress)
        save_snapshot(snap, Path(args.out_dir) / f"{target.replace(':', '_').replace('/', '_')}.json")
        snaps.append(snap)
    result = compare(*snaps)
    print(_write_report(result, args.out_dir))
    return _gate(result, args.fail_on)


def cmd_regrade(args: argparse.Namespace) -> int:
    snap = regrade(load_snapshot(args.snapshot), load_suite(args.suite))
    save_snapshot(snap, args.out or args.snapshot)
    s = snap["summary"]
    print(f"{s['passed']}/{s['cases']} pass with the current assertions")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="prompt-studio",
                                description="Snapshot prompt suites and replay them across models.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("run", help="run a suite on one target and save a snapshot")
    r.add_argument("suite")
    r.add_argument("--target", required=True, help="target name from the suite, or provider:model")
    r.add_argument("--out", help="snapshot path (default snapshots/<target>.json)")
    r.add_argument("--concurrency", type=int, default=4)
    r.add_argument("--strict", action="store_true", help="exit 1 if any case fails")
    r.set_defaults(func=cmd_run)

    c = sub.add_parser("compare", help="compare two snapshots")
    c.add_argument("baseline")
    c.add_argument("candidate")
    c.add_argument("--out-dir", default="prompt-report")
    c.add_argument("--fail-on", choices=["regression", "never"], default="regression")
    c.set_defaults(func=cmd_compare)

    m = sub.add_parser("migrate", help="run the suite on two targets and compare them (before/after report)")
    m.add_argument("suite")
    m.add_argument("--from", dest="from_target", required=True)
    m.add_argument("--to", dest="to_target", required=True)
    m.add_argument("--out-dir", default="prompt-report")
    m.add_argument("--concurrency", type=int, default=4)
    m.add_argument("--fail-on", choices=["regression", "never"], default="regression")
    m.set_defaults(func=cmd_migrate)

    g = sub.add_parser("regrade", help="re-check a snapshot against edited assertions, without calling a model")
    g.add_argument("suite")
    g.add_argument("snapshot")
    g.add_argument("--out")
    g.set_defaults(func=cmd_regrade)
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError, RuntimeError, KeyError) as exc:
        print(f"prompt-studio: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
