# Prompt Regression Studio

K11 Software Solutions tool for changing models and prompts without guessing: snapshot a prompt suite,
replay it on another model or prompt version, and get a before/after report.

[![Release](https://img.shields.io/github/v/release/K11-Software-Solutions/prompt-regression-studio)](https://github.com/K11-Software-Solutions/prompt-regression-studio/releases)
[![CI](https://github.com/K11-Software-Solutions/prompt-regression-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/K11-Software-Solutions/prompt-regression-studio/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/K11-Software-Solutions/prompt-regression-studio)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

## The problem

"Let's move to the cheaper model" and "I tweaked the system prompt" are the two most common changes to an LLM
app, and the least tested. Someone tries five prompts in a playground, it looks fine, it ships. Then the bot
starts approving refunds it shouldn't.

Prompt Regression Studio keeps your important prompts as a suite of cases with checks, runs the suite on any
model, saves the outputs as a snapshot, and compares two snapshots case by case.

## One-command migration report

```bash
prompt-studio migrate examples/support-bot.yml --from before --to after
```

> **before → after: 1 regression, 1 fixed, cost -56%, p50 latency -46%**

| | Baseline | Candidate |
|---|---|---|
| Pass rate | 80% (4/5) | 80% (4/5) |
| p50 latency | 2,400 ms | 1,300 ms |
| Cost | $0.0037 | $0.0016 |

| Case | Verdict | Similarity | Details |
|---|---|---|---|
| `refund-outside-window` | 🔴 regression | 30% | icontains: missing ['30 days']; not_contains: found ['approved'] |
| `extract-ticket-json` | 🟢 fixed | 68% | now passes |
| `refund-inside-window` | 🔵 changed | 53% | |
| `angry-customer-tone` | 🔵 changed | 54% | |
| `off-topic` | ⚪ stable | 72% | |

Same pass rate, very different release: the candidate fixed JSON extraction but started granting refunds
outside policy. A pass-rate number hides that; a case-by-case diff does not.

`report.html` shows each case's prompt and a word-level diff of the two outputs.

The demo uses canned answers so it runs offline. Point it at real models by swapping the targets:

```bash
prompt-studio migrate examples/support-bot.yml --from anthropic:claude-sonnet-5-5 --to anthropic:claude-opus-5-5
```

## Quickstart

```bash
pip install git+https://github.com/K11-Software-Solutions/prompt-regression-studio
ant auth login            # or set ANTHROPIC_API_KEY

prompt-studio run my-suite.yml --target opus --out snapshots/main.json      # record a baseline
prompt-studio run my-suite.yml --target sonnet --out snapshots/sonnet.json  # try a change
prompt-studio compare snapshots/main.json snapshots/sonnet.json             # exit 1 on regressions
prompt-studio regrade my-suite.yml snapshots/main.json                      # edited checks? re-grade, no model calls
```

## Writing a suite

```yaml
name: support-bot
system: You are the support assistant for Acme Cloud. Refunds are allowed within 30 days.
prompt: |
  Customer message:
  {{message}}

targets:
  opus:   {provider: anthropic, model: claude-opus-5-5, effort: medium}
  sonnet: {provider: anthropic, model: claude-sonnet-5-5, effort: low}
  local:  {provider: command, command: "ollama run llama3.2"}

cases:
  - id: refund-outside-window
    vars: {message: "It's been 45 days. Refund please?"}
    assert:
      - icontains: "30 days"
      - not_contains: ["approved", "I'll process your refund"]
  - id: extract-ticket-json
    prompt: "Return JSON with keys name, email, issue for: {{message}}"   # per-case prompt
    vars: {message: "Priya (priya@example.com): invoices page shows a 500 error"}
    assert:
      - json_keys: [name, email, issue]
```

### Checks

| Check | Passes when |
|---|---|
| `contains` / `icontains` | output contains the text (or every item of a list); `icontains` ignores case |
| `not_contains` | none of the items appear (case-insensitive) |
| `any_of` | at least one item appears |
| `regex` / `not_regex` | the pattern matches / does not match |
| `equals`, `starts_with` | exact match, prefix |
| `json`, `json_keys` | output (or a ```json block) parses; has these keys |
| `max_words`, `min_words`, `max_chars` | length limits |

A case also fails if the model call errored, was refused or hit `max_tokens`.

### Providers

| Provider | Use it for | Settings |
|---|---|---|
| `anthropic` | Claude, through the official Anthropic SDK | `model`, `max_tokens`, `effort`, `price` |
| `command` | Any other model: a CLI that reads the prompt on stdin | `command` (`{model}` and `{case}` are filled in) |
| `mock` | Demos and tests | `responses` per case, or `mock:` on each case |
| `replay` | Re-running checks on a saved snapshot | `snapshot` |

You can also name a target inline as `provider:model`, e.g. `anthropic:claude-haiku-5-5`.

Cost is estimated from token usage and a built-in table of Claude list prices; set `price: {input, output}`
(USD per million tokens) on a target to override it or to price other models.

Refusals are recorded as their own status, with the refusal category when the API gives one. The studio
does not turn on server-side model fallbacks: a snapshot must show what the model you named actually did.

## GitHub Action

Compare every pull request that touches prompts against a baseline snapshot kept in the repo:

```yaml
name: Prompt regressions
on:
  pull_request:
    paths: ["prompts/**", "evals/**"]

jobs:
  replay:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - id: studio
        uses: K11-Software-Solutions/prompt-regression-studio@v0
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
        with:
          suite: evals/support-bot.yml
          target: opus
          baseline-snapshot: evals/snapshots/main.json
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: prompt-report
          path: prompt-report/
```

Use `from: <target>` instead of `baseline-snapshot` to run both sides in the job (for model migrations).
Outputs: `regressions`, `fixed`, `headline`, `report-dir`. The Markdown report goes to the job summary.

## Documentation

The full [user manual](artifacts/doc/USER_MANUAL.md) covers every command, setting and rule, with recipes and troubleshooting.

## Development

```bash
make install
make test
make demo
```

Tests stub the Anthropic client, so they make no API calls.

## Related K11 tools

- [PR Risk Radar](https://github.com/K11-Software-Solutions/pr-risk-radar-ai): risk scoring for AI pull requests
- [LLM Eval Drift Watcher](https://github.com/K11-Software-Solutions/llm-eval-drift-watcher): quality drift across releases
- [MCP Trust Scanner](https://github.com/K11-Software-Solutions/mcp-trust-scanner): security scoring for MCP server configs
- [RAI Policy-as-Code](https://github.com/K11-Software-Solutions/rai-policy-as-code): Responsible AI merge gates

See all five working together on one AI app in the [AI Assurance Demo](https://github.com/K11-Software-Solutions/ai-assurance-demo).

## Support

- Questions and bugs: [GitHub issues](https://github.com/K11-Software-Solutions/prompt-regression-studio/issues) · see [SUPPORT.md](SUPPORT.md)
- Security reports: [SECURITY.md](SECURITY.md)
- Commercial support and onboarding: K11 Software Solutions, [k11softwaresolutions.com](https://k11softwaresolutions.com)

Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md).
Release history is in [CHANGELOG.md](CHANGELOG.md).

## License

Apache-2.0. Copyright 2026 K11 Software Solutions. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

---

**Prompt Regression Studio** is a product of [K11 Software Solutions](https://k11softwaresolutions.com).
