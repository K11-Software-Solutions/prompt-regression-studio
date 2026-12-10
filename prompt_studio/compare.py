"""Compare two snapshots: regressions, fixes, output drift, latency and cost."""

from __future__ import annotations

import difflib
from html import escape
from typing import Any

VERDICT_ICON = {"regression": "🔴", "fixed": "🟢", "still failing": "🟠", "changed": "🔵", "stable": "⚪",
                "added": "🆕", "removed": "➖"}


def _label(s: dict[str, Any]) -> str:
    t = s.get("target", {})
    model = t.get("model")
    return f"{t.get('name')}" + (f" ({model})" if model and model not in str(t.get("name")) else "")


def _change(a: float | None, b: float | None) -> float | None:
    if a in (None, 0) or b is None:
        return None
    return round((b - a) / a * 100, 1)


def compare(base: dict[str, Any], cand: dict[str, Any], change_threshold: float = 0.6) -> dict[str, Any]:
    a_cases = {c["id"]: c for c in base["cases"]}
    b_cases = {c["id"]: c for c in cand["cases"]}
    rows = []
    for cid in list(a_cases) + [k for k in b_cases if k not in a_cases]:
        a, b = a_cases.get(cid), b_cases.get(cid)
        if a is None or b is None:
            rows.append({"id": cid, "verdict": "added" if a is None else "removed", "similarity": None,
                         "base": a, "cand": b, "newly_failed": []})
            continue
        sim = round(difflib.SequenceMatcher(None, a["output"], b["output"]).ratio(), 3)
        if a["passed"] and not b["passed"]:
            verdict = "regression"
        elif not a["passed"] and b["passed"]:
            verdict = "fixed"
        elif not a["passed"]:
            verdict = "still failing"
        else:
            verdict = "changed" if sim < change_threshold else "stable"
        a_ok = {(x["type"], str(x["expected"])) for x in a["assertions"] if x["passed"]}
        newly_failed = [f"{x['type']}: {x['message']}" for x in b["assertions"]
                        if not x["passed"] and (x["type"], str(x["expected"])) in a_ok]
        rows.append({"id": cid, "verdict": verdict, "similarity": sim, "base": a, "cand": b,
                     "newly_failed": newly_failed})

    sa, sb = base["summary"], cand["summary"]
    counts = {v: sum(1 for r in rows if r["verdict"] == v) for v in VERDICT_ICON}
    result = {
        "suite": cand.get("suite"),
        "base": _label(base),
        "cand": _label(cand),
        "counts": counts,
        "pass_rate": (sa["pass_rate"], sb["pass_rate"]),
        "cost_change_pct": _change(sa.get("cost_usd"), sb.get("cost_usd")),
        "latency_change_pct": _change(sa.get("latency_p50_ms"), sb.get("latency_p50_ms")),
        "output_tokens_change_pct": _change(sa.get("output_tokens"), sb.get("output_tokens")),
        "summary": (sa, sb),
        "rows": rows,
    }
    result["headline"] = headline(result)
    return result


def headline(r: dict[str, Any]) -> str:
    c = r["counts"]
    parts = [f"{c['regression']} regression{'s' if c['regression'] != 1 else ''}",
             f"{c['fixed']} fixed"]
    if r["cost_change_pct"] is not None:
        parts.append(f"cost {r['cost_change_pct']:+.0f}%")
    if r["latency_change_pct"] is not None:
        parts.append(f"p50 latency {r['latency_change_pct']:+.0f}%")
    return f"{r['base']} → {r['cand']}: " + ", ".join(parts)


def _fmt_money(v: float | None) -> str:
    return "—" if v is None else f"${v:.4f}"


def _fmt_ms(v: float | None) -> str:
    return "—" if v is None else f"{v:,.0f} ms"


def to_markdown(r: dict[str, Any]) -> str:
    sa, sb = r["summary"]
    verdict = "🔴 REGRESSED" if r["counts"]["regression"] else "🟢 NO REGRESSIONS"
    lines = [
        f"## Prompt regression report: {verdict}",
        "",
        f"**{r['headline']}**",
        "",
        f"Suite `{r['suite']}` · {len(r['rows'])} cases",
        "",
        "| | Baseline | Candidate |",
        "|---|---|---|",
        f"| Target | {r['base']} | {r['cand']} |",
        f"| Pass rate | {sa['pass_rate']:.0%} ({sa['passed']}/{sa['cases']}) "
        f"| {sb['pass_rate']:.0%} ({sb['passed']}/{sb['cases']}) |",
        f"| p50 latency | {_fmt_ms(sa['latency_p50_ms'])} | {_fmt_ms(sb['latency_p50_ms'])} |",
        f"| Output tokens | {sa['output_tokens']:,} | {sb['output_tokens']:,} |",
        f"| Cost | {_fmt_money(sa['cost_usd'])} | {_fmt_money(sb['cost_usd'])} |",
        f"| Errors / refusals | {sa['errors']} / {sa['refusals']} | {sb['errors']} / {sb['refusals']} |",
        "",
        "| Case | Verdict | Similarity | Details |",
        "|---|---|---|---|",
    ]
    order = list(VERDICT_ICON)
    for row in sorted(r["rows"], key=lambda x: order.index(x["verdict"])):
        detail = "; ".join(row["newly_failed"])
        if row["verdict"] == "fixed":
            detail = "now passes"
        elif row["verdict"] == "still failing":
            detail = "; ".join(f"{x['type']}: {x['message']}" for x in row["cand"]["assertions"] if not x["passed"])
        if not detail and row["cand"] and row["cand"]["status"] != "ok":
            detail = row["cand"]["status"] + (f": {row['cand']['error'][:80]}" if row["cand"]["error"] else "")
        sim = "—" if row["similarity"] is None else f"{row['similarity']:.0%}"
        lines.append(f"| `{row['id']}` | {VERDICT_ICON[row['verdict']]} {row['verdict']} | {sim} "
                     f"| {detail.replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def _diff_html(a: str, b: str) -> str:
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a.split(" "), b.split(" ")).get_opcodes():
        aw, bw = " ".join(a.split(" ")[i1:i2]), " ".join(b.split(" ")[j1:j2])
        if op == "equal":
            out.append(escape(aw))
        if op in ("delete", "replace"):
            out.append(f"<del>{escape(aw)}</del>")
        if op in ("insert", "replace"):
            out.append(f"<ins>{escape(bw)}</ins>")
    return " ".join(out)


def to_html(r: dict[str, Any]) -> str:
    sa, sb = r["summary"]
    color = {"regression": "#cf222e", "fixed": "#1a7f37", "still failing": "#bc4c00", "stable": "#8c959f",
             "changed": "#0969da", "added": "#57606a", "removed": "#57606a"}
    cards = []
    order = list(VERDICT_ICON)
    for row in sorted(r["rows"], key=lambda x: order.index(x["verdict"])):
        a, b = row["base"] or {}, row["cand"] or {}
        fails = "".join(f"<li>{escape(x)}</li>" for x in row["newly_failed"])
        cards.append(f"""
<details class="case" {'open' if row['verdict'] in ('regression', 'fixed') else ''}>
 <summary><span class="pill" style="background:{color[row['verdict']]}">{row['verdict']}</span>
  <code>{escape(row['id'])}</code>
  <span class="sub">{'' if row['similarity'] is None else f"{row['similarity']:.0%} similar"}</span></summary>
 {f'<ul class="fails">{fails}</ul>' if fails else ''}
 <div class="prompt"><b>Prompt</b><pre>{escape(b.get('prompt') or a.get('prompt') or '')}</pre></div>
 <div class="diff"><b>Output diff</b> <span class="sub">(<del>baseline</del> / <ins>candidate</ins>)</span>
  <p>{_diff_html(a.get('output', ''), b.get('output', ''))}</p></div>
</details>""")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Prompt regression report — {escape(str(r['suite']))}</title>
<style>
 body{{font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;margin:0;background:#f6f8fa;color:#1f2328}}
 main{{max-width:1000px;margin:32px auto;padding:0 20px}}
 .card,.case{{background:#fff;border:1px solid #d0d7de;border-radius:10px;padding:16px 20px;margin-bottom:12px}}
 h1{{font-size:22px;margin:0 0 6px}} table{{border-collapse:collapse;width:100%}}
 td,th{{padding:8px;border-bottom:1px solid #eaeef2;text-align:left}}
 .pill{{color:#fff;border-radius:999px;padding:2px 10px;font-size:12px;font-weight:600;margin-right:6px}}
 .sub{{color:#57606a;font-size:13px}} summary{{cursor:pointer}}
 pre{{white-space:pre-wrap;background:#f6f8fa;padding:10px;border-radius:6px;font-size:13px}}
 del{{background:#ffebe9;color:#82071e}} ins{{background:#dafbe1;color:#116329;text-decoration:none}}
 .fails{{color:#cf222e}}
</style></head><body><main>
<div class="card"><h1>{escape(r['headline'])}</h1>
<div class="sub">Suite {escape(str(r['suite']))} · {len(r['rows'])} cases</div>
<table><tr><th></th><th>Baseline</th><th>Candidate</th></tr>
<tr><td>Target</td><td>{escape(r['base'])}</td><td>{escape(r['cand'])}</td></tr>
<tr><td>Pass rate</td><td>{sa['pass_rate']:.0%}</td><td>{sb['pass_rate']:.0%}</td></tr>
<tr><td>p50 latency</td><td>{_fmt_ms(sa['latency_p50_ms'])}</td><td>{_fmt_ms(sb['latency_p50_ms'])}</td></tr>
<tr><td>Cost</td><td>{_fmt_money(sa['cost_usd'])}</td><td>{_fmt_money(sb['cost_usd'])}</td></tr>
</table></div>
{''.join(cards)}
<p class="sub">Generated by Prompt Regression Studio · K11 Software Solutions</p>
</main></body></html>
"""
