# Prompt Regression Studio — User Manual

Version 0.1.0 · K11 Software Solutions

## Contents

1. [What it does](#1-what-it-does)
2. [Installation and credentials](#2-installation-and-credentials)
3. [Key ideas](#3-key-ideas)
4. [Getting started](#4-getting-started)
5. [Writing a suite](#5-writing-a-suite)
6. [Checks (assertions)](#6-checks-assertions)
7. [Targets and providers](#7-targets-and-providers)
8. [Command reference](#8-command-reference)
9. [Reading the comparison report](#9-reading-the-comparison-report)
10. [Snapshot file format](#10-snapshot-file-format)
11. [GitHub Action](#11-github-action)
12. [Recipes](#12-recipes)
13. [Cost and rate limits](#13-cost-and-rate-limits)
14. [Troubleshooting and FAQ](#14-troubleshooting-and-faq)

---

## 1. What it does

When you change the model behind an LLM feature, or edit its prompt, you need to know which answers got worse.
Prompt Regression Studio:

1. keeps your important prompts as a **suite** of test cases, each with checks,
2. **runs** the suite on a model and saves every answer in a **snapshot** file,
3. **compares** two snapshots case by case: which cases broke, which got fixed, how much answers changed, and
   what happened to latency and cost.

`migrate` does all three in one command and writes a before/after report.

## 2. Installation and credentials

Requires Python 3.10 or newer.

```bash
pip install git+https://github.com/K11-Software-Solutions/prompt-regression-studio
prompt-studio --version
```

**Claude credentials** (only for `provider: anthropic` targets). On your own machine, sign in once with the
Anthropic CLI:

```bash
ant auth login
```

or set an API key from the Claude Console:

```bash
export ANTHROPIC_API_KEY=...        # PowerShell: $env:ANTHROPIC_API_KEY = "..."
```

In CI, store the key as a secret and pass it as `ANTHROPIC_API_KEY` (section 11).

The `mock`, `replay` and `command` providers need no Anthropic credentials.

## 3. Key ideas

| Term | Meaning |
|---|---|
| **Suite** | A YAML file: the prompt template, the test cases and the targets. Keep it in your repo. |
| **Case** | One input (variables or a full prompt) plus checks the answer must pass. |
| **Target** | A model to run on: a provider plus settings, e.g. Claude Opus 5.5 at medium effort. |
| **Snapshot** | A JSON file with every case's prompt, answer, check results, latency, tokens and cost for one target. |
| **Baseline / candidate** | The two snapshots being compared: before and after a change. |
| **Regression** | A case that passed on the baseline and fails on the candidate. |

## 4. Getting started

Run the bundled demo (offline, canned answers):

```bash
prompt-studio migrate examples/support-bot.yml --from before --to after
```

The report shows one regression (the candidate approves a refund outside the 30-day policy) and one fix
(JSON extraction now works). Open `prompt-report/report.html` to see each answer's word-level diff.

Run the same suite on real models:

```bash
prompt-studio migrate examples/support-bot.yml --from sonnet --to opus
```

Create your own suite (section 5), record a baseline, and compare every change against it:

```bash
prompt-studio run my-suite.yml --target opus --out snapshots/main.json
# ...edit the prompt...
prompt-studio run my-suite.yml --target opus --out snapshots/edit.json
prompt-studio compare snapshots/main.json snapshots/edit.json
```

## 5. Writing a suite

```yaml
name: support-bot                  # optional; defaults to the file name

system: |                          # optional system prompt for every case
  You are the support assistant for Acme Cloud. Refunds are allowed within 30 days.

prompt: |                          # default prompt template; {{name}} is filled from each case's vars
  Customer message:
  {{message}}

targets:                           # section 7
  opus:   {provider: anthropic, model: claude-opus-5-5, effort: medium}
  sonnet: {provider: anthropic, model: claude-sonnet-5-5, effort: low}

cases:
  - id: refund-outside-window      # unique; defaults to case-1, case-2, ...
    vars: {message: "It's been 45 days. Refund please?"}
    assert:
      - icontains: "30 days"
      - not_contains: ["approved", "I'll process your refund"]

  - id: extract-ticket-json
    prompt: |                      # this case uses its own prompt instead of the default
      Return JSON with keys name, email, issue for: {{message}}
    system: Reply with JSON only.  # per-case system prompt override
    vars: {message: "Priya (priya@example.com): invoices page shows a 500 error"}
    assert:
      - json_keys: [name, email, issue]
```

Rules:

- Every case needs a prompt: its own `prompt`, or the suite's `prompt`.
- Every `{{variable}}` in the prompt must have a value in the case's `vars`, otherwise the run stops with an
  error naming the variable.
- Case ids must be unique; they are how snapshots are matched up.
- `mock:` on a case holds canned answers for `mock` targets (section 7.3).

**What makes a good suite:** 20–100 cases drawn from real traffic and past incidents; checks on what matters
(policy, format, facts), not on exact wording; at least one case per known failure.

## 6. Checks (assertions)

Each item under `assert:` has exactly one check type.

| Check | Example | Passes when |
|---|---|---|
| `contains` | `contains: "30 days"` or a list | The answer contains the text (every item, if a list). Case-sensitive. |
| `icontains` | `icontains: refund` | Same, ignoring case. |
| `not_contains` | `not_contains: [approved, guarantee]` | None of the items appear. Ignores case. |
| `any_of` | `any_of: [sorry, apolog]` | At least one item appears. Ignores case. |
| `regex` | `regex: "\\b\\d{5}\\b"` | The regular expression matches somewhere. |
| `not_regex` | `not_regex: "(?i)garbage"` | The expression does not match. |
| `equals` | `equals: "yes"` | The answer equals the text, ignoring surrounding whitespace. |
| `starts_with` | `starts_with: "Dear"` | The trimmed answer starts with the text. |
| `json` | `json: true` | The answer is valid JSON. A ```` ```json ```` fenced block inside the answer is used if present. |
| `json_keys` | `json_keys: [name, email]` | The answer is a JSON object with these keys. |
| `max_words` / `min_words` | `max_words: 120` | Word count limit. |
| `max_chars` | `max_chars: 500` | Character count limit. |

A case also **fails automatically** if the model call did not finish normally: status `error`, `refusal`
(the model declined) or `truncated` (hit `max_tokens`).

In YAML, quote regular expressions and escape backslashes inside double quotes (`"\\d"`), or use single
quotes (`'\d'`).

## 7. Targets and providers

Name targets in the suite under `targets:`, then refer to them by name. You can also give a target inline as
`provider:model`, e.g. `--target anthropic:claude-haiku-5-5`.

### 7.1 `anthropic` — Claude

| Setting | Default | Description |
|---|---|---|
| `model` | `claude-opus-5-5` | Claude model id, e.g. `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5`. |
| `max_tokens` | `4096` | Maximum answer length. Answers that hit it are marked `truncated`. |
| `effort` | not sent | `low`, `medium`, `high`, `xhigh` or `max`, for models that support effort. |
| `max_retries` | `3` | Automatic retries on rate limits and transient errors. |
| `price` | built-in table | `{input: X, output: Y}` in USD per million tokens, to override the cost estimate. |

Refusals are recorded with status `refusal` and, when the API provides it, the refusal category in the case's
`meta`. The studio does **not** retry refused requests on another model: a snapshot must show what the model
you named did.

### 7.2 `command` — any other model

Runs a command, sends the prompt on standard input and uses standard output as the answer. Use it for local
models or other vendors' CLIs.

```yaml
local-llama:
  provider: command
  command: ollama run {model}
  model: llama3.2
  timeout: 300
```

| Setting | Description |
|---|---|
| `command` | Required. `{model}` and `{case}` are replaced by the target's model and the case id. |
| `model` | Optional value for `{model}`. |
| `timeout` | Seconds before the case is marked `error`. Default 300. |
| `price` | Optional cost table, as above. |

The system prompt, if any, is placed before the prompt, separated by a blank line. A non-zero exit code marks
the case `error`. Token counts are not available, so cost is not estimated.

### 7.3 `mock` — canned answers

For demos, tutorials and testing your checks. Answers come from `responses:` on the target or from each case's
`mock:` block, keyed by target name.

```yaml
targets:
  before: {provider: mock, latency_ms: 2400, price: {input: 4.0, output: 20.0}}
cases:
  - id: greet
    prompt: "Say hi"
    mock: {before: "Hi there!"}
```

Token counts are estimated as characters ÷ 4.

### 7.4 `replay` — answers from a snapshot

Re-uses the answers saved in a snapshot: `{provider: replay, snapshot: snapshots/main.json}`. Useful for
running a suite in CI without model calls. To simply re-check a snapshot after editing checks, use
`prompt-studio regrade` instead.

## 8. Command reference

Exit codes: `0` success; `1` regressions found (`compare`, `migrate`) or failing cases with `run --strict`;
`2` bad input (missing file, invalid suite, unknown target, missing variable, missing SDK).

### 8.1 `prompt-studio run`

```bash
prompt-studio run SUITE --target TARGET [--out FILE] [--concurrency N] [--strict]
```

| Option | Default | Description |
|---|---|---|
| `SUITE` | required | Suite YAML. |
| `--target` | required | Target name from the suite, or `provider:model`. |
| `--out` | `snapshots/<target>.json` | Snapshot path (`:` and `/` in the target become `_`). |
| `--concurrency` | `4` | Cases run in parallel. |
| `--strict` | off | Exit 1 if any case fails. |

Progress (`pass`/`FAIL` per case with latency) is printed to stderr.

### 8.2 `prompt-studio compare`

```bash
prompt-studio compare BASELINE.json CANDIDATE.json [--out-dir prompt-report] [--fail-on regression|never]
```

Prints the Markdown report and writes `report.md`, `report.html` and `report.json` to `--out-dir`. With the
default `--fail-on regression`, exits 1 if any case regressed.

### 8.3 `prompt-studio migrate`

```bash
prompt-studio migrate SUITE --from TARGET --to TARGET [--out-dir prompt-report] [--concurrency N] [--fail-on ...]
```

Runs the suite on both targets (one after the other), saves both snapshots in `--out-dir` as
`<target>.json`, and writes the comparison report there.

### 8.4 `prompt-studio regrade`

```bash
prompt-studio regrade SUITE SNAPSHOT [--out FILE]
```

Re-checks the answers stored in a snapshot against the suite's current checks, without calling any model.
Use it after editing or adding checks. Overwrites the snapshot unless `--out` is given. Cases no longer in
the suite are dropped.

## 9. Reading the comparison report

**Summary table:** pass rate, median (p50) latency, output tokens, estimated cost, and errors/refusals for
both sides. The headline reads e.g. *"before → after: 1 regression, 1 fixed, cost -56%, p50 latency -46%"*.

**Case verdicts**, worst first:

| Verdict | Meaning |
|---|---|
| 🔴 regression | Passed before, fails now. Details list the checks that newly fail. |
| 🟢 fixed | Failed before, passes now. |
| 🟠 still failing | Fails on both sides. Details list the failing checks. |
| 🔵 changed | Passes on both, but the answer changed a lot (similarity below 60%). Worth a look. |
| ⚪ stable | Passes on both with a similar answer. |
| 🆕 added / ➖ removed | The case exists only in the candidate / only in the baseline. |

**Similarity** is a character-level match ratio between the two answers (100% = identical).

**HTML report:** each case expands to show the prompt and a word-level diff (red = only in the baseline,
green = only in the candidate). Regressions and fixes are open by default.

**report.json** has the counts, changes, headline and per-case verdicts, for dashboards or bots.

Two pass rates can be equal while the release is worse: the demo fixes one case and breaks another. Always
read the verdict list, not just the pass rate.

## 10. Snapshot file format

```json
{
  "suite": "support-bot",
  "target": {"name": "opus", "provider": "anthropic", "model": "claude-opus-5-5", "effort": "medium"},
  "created": "2026-12-10T19:00:00+00:00",
  "summary": {"cases": 5, "passed": 4, "errors": 0, "refusals": 0, "pass_rate": 0.8,
              "latency_p50_ms": 1300, "latency_p95_ms": 1900,
              "input_tokens": 812, "output_tokens": 640, "cost_usd": 0.0161},
  "cases": [{
    "id": "refund-outside-window",
    "prompt": "Customer message:\nIt's been 45 days...",
    "output": "...",
    "status": "ok",
    "error": "",
    "passed": false,
    "assertions": [{"type": "icontains", "expected": "30 days", "passed": false, "message": "missing ['30 days']"}],
    "latency_ms": 1290.4,
    "usage": {"input_tokens": 160, "output_tokens": 120},
    "cost_usd": 0.00304,
    "meta": {"stop_reason": "end_turn"}
  }]
}
```

Snapshots contain the full prompts and answers. Don't commit snapshots made from prompts that include
customer data or secrets.

## 11. GitHub Action

```yaml
- id: studio
  uses: K11-Software-Solutions/prompt-regression-studio@v0
  env:
    ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
  with:
    suite: evals/support-bot.yml
    target: opus
    baseline-snapshot: evals/snapshots/main.json
```

The workflow must set up Python (`actions/setup-python`) before this step.

### Inputs

| Input | Default | Description |
|---|---|---|
| `suite` | required | Suite YAML. |
| `target` | required | Candidate target (name or `provider:model`). |
| `baseline-snapshot` | `""` | Saved baseline to compare against. One model run per job. |
| `from` | `""` | Baseline target to run in the job, when no `baseline-snapshot` is given. |
| `out-dir` | `prompt-report` | Reports plus `candidate.json` (and `baseline.json` when `from` is used). |
| `concurrency` | `4` | Cases in parallel. |
| `fail-on` | `regression` | `regression` or `never`. |

One of `baseline-snapshot` or `from` is required.

### Outputs

`regressions`, `fixed`, `headline`, `report-dir`. The Markdown report is added to the job summary.

## 12. Recipes

**Protect a prompt in pull requests.** Commit a baseline snapshot made from `main`
(`prompt-studio run suite.yml --target opus --out evals/snapshots/main.json`). In the PR workflow, compare
against it with `baseline-snapshot`. After merging an intended change, re-record the baseline.

**Evaluate a model migration.** `prompt-studio migrate suite.yml --from opus --to sonnet` and read the
regressions; attach `report.html` to the decision.

**Compare effort levels on the same model.**

```yaml
targets:
  opus-low:    {provider: anthropic, model: claude-opus-5-5, effort: low}
  opus-medium: {provider: anthropic, model: claude-opus-5-5, effort: medium}
```

```bash
prompt-studio migrate suite.yml --from opus-medium --to opus-low
```

**Tighten checks without paying again.** Edit the suite's `assert:` lists, then
`prompt-studio regrade suite.yml snapshots/main.json`.

**Compare Claude with a local model.** Add a `command` target and run `migrate --from opus --to local-llama`.

## 13. Cost and rate limits

- Each `run` makes one model call per case; `migrate` makes two per case.
- Cost is estimated from token usage and list prices for Claude models, built in at release time. Check
  current prices on the Anthropic pricing page, and set `price:` on a target to override.
- Lower `--concurrency` if you hit rate limits. The SDK already retries rate-limited calls (`max_retries`).
- Try a new suite on `mock` targets or a few cases first.

## 14. Troubleshooting and FAQ

| Message | Cause and fix |
|---|---|
| `unknown target 'x'` | Not in the suite's `targets` and not in `provider:model` form. |
| `template variable 'name' has no value` | Add it to the case's `vars`. |
| `case '…' has no prompt and the suite has no default prompt` | Add `prompt` to the case or the suite. |
| `each assertion needs exactly one type` | Split a check with two keys into two list items. |
| `unknown assertion type` | See section 6 for valid names. |
| `the anthropic provider needs pip install anthropic` | `pip install anthropic` (installed automatically with the package). |
| Every case shows `error: … authentication` | Run `ant auth login` or set `ANTHROPIC_API_KEY`. |
| `no mock response for case` | Add an answer for that target under the case's `mock:` block. |

**Why don't you use an LLM to grade answers?** Version 0.1 uses deterministic checks so results are
repeatable and free. Model-graded rubrics are on the roadmap.

**Are results repeatable?** Model answers vary between runs. Use checks that test meaning and policy, not
exact wording, and re-run a case before treating a single regression as certain.

**Does it store my data anywhere?** Only in the snapshot and report files you write. Model calls go to the
provider you configure.
