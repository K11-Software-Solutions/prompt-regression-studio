"""Model providers. Each takes a rendered prompt and returns a Completion.

- anthropic: Claude through the official Anthropic SDK
- command:   any CLI that reads the prompt on stdin and prints the answer (local models, other vendors)
- mock:      canned answers from the suite, for demos and tests
- replay:    answers recorded in an earlier snapshot, for CI runs with no API key
"""

from __future__ import annotations

import json
import shlex
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

# USD per million tokens (input, output). Override per target with `price: {input: x, output: y}`.
# Snapshot of published list prices; check https://www.anthropic.com/pricing before relying on cost numbers.
CLAUDE_PRICES: dict[str, tuple[float, float]] = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-haiku-4-5": (1.0, 5.0),
}


@dataclass
class Completion:
    text: str
    status: str = "ok"  # ok | error | refusal | truncated
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    error: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


class Provider(Protocol):
    def complete(self, case_id: str, prompt: str, system: str | None) -> Completion: ...


def _price(target: dict[str, Any]) -> tuple[float, float] | None:
    if isinstance(target.get("price"), dict):
        return float(target["price"].get("input", 0)), float(target["price"].get("output", 0))
    return CLAUDE_PRICES.get(str(target.get("model", "")))


def cost_usd(target: dict[str, Any], c: Completion) -> float | None:
    price = _price(target)
    if price is None:
        return None
    return round((c.input_tokens * price[0] + c.output_tokens * price[1]) / 1_000_000, 6)


class AnthropicProvider:
    """Claude via the Anthropic SDK. Credentials come from ANTHROPIC_API_KEY or an `ant auth login` profile."""

    def __init__(self, target: dict[str, Any]):
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - depends on the environment
            raise RuntimeError("the anthropic provider needs `pip install anthropic`") from exc
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(max_retries=int(target.get("max_retries", 3)))
        self.model = str(target.get("model") or "claude-opus-5-5")
        self.max_tokens = int(target.get("max_tokens", 4096))
        self.effort = target.get("effort")  # low | medium | high | xhigh | max, for models that support it

    def complete(self, case_id: str, prompt: str, system: str | None) -> Completion:
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            params["system"] = system
        if self.effort:
            params["output_config"] = {"effort": self.effort}
        start = time.perf_counter()
        a = self.anthropic
        try:
            response = self.client.messages.create(**params)
        except a.RateLimitError as exc:
            return Completion("", "error", error=f"rate limited: {exc}")
        except a.BadRequestError as exc:
            return Completion("", "error", error=f"bad request: {exc}")
        except a.APIStatusError as exc:
            return Completion("", "error", error=f"API error {exc.status_code}: {exc}")
        except a.APIConnectionError as exc:
            return Completion("", "error", error=f"connection error: {exc}")
        latency = (time.perf_counter() - start) * 1000
        text = "".join(block.text for block in response.content if block.type == "text")
        status = {"refusal": "refusal", "max_tokens": "truncated"}.get(response.stop_reason or "", "ok")
        meta: dict[str, Any] = {"stop_reason": response.stop_reason}
        details = getattr(response, "stop_details", None)
        if status == "refusal" and details is not None:
            meta["refusal_category"] = getattr(details, "category", None)
        return Completion(
            text=text,
            status=status,
            latency_ms=round(latency, 1),
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            meta=meta,
        )


class CommandProvider:
    """Runs `command` with the prompt on stdin. {model} and {case} in the command are substituted."""

    def __init__(self, target: dict[str, Any]):
        if not target.get("command"):
            raise ValueError("command provider needs a 'command'")
        self.command = str(target["command"])
        self.model = str(target.get("model", ""))
        self.timeout = float(target.get("timeout", 300))

    def complete(self, case_id: str, prompt: str, system: str | None) -> Completion:
        cmd = self.command.replace("{model}", self.model).replace("{case}", case_id)
        full = f"{system}\n\n{prompt}" if system else prompt
        start = time.perf_counter()
        try:
            proc = subprocess.run(shlex.split(cmd), input=full, capture_output=True, text=True,
                                  timeout=self.timeout, encoding="utf-8")
        except (OSError, subprocess.TimeoutExpired) as exc:
            return Completion("", "error", error=str(exc))
        latency = (time.perf_counter() - start) * 1000
        if proc.returncode != 0:
            return Completion(proc.stdout, "error", round(latency, 1), error=proc.stderr.strip()[:500])
        return Completion(proc.stdout.strip(), "ok", round(latency, 1))


class MockProvider:
    """Answers from `responses: {case_id: text}` on the target, or `mock: {target: text}` on each case."""

    def __init__(self, target: dict[str, Any], name: str, cases: list[dict[str, Any]]):
        self.responses = dict(target.get("responses") or {})
        for case in cases:
            mock = case.get("mock") or {}
            if name in mock:
                self.responses.setdefault(case["id"], mock[name])
        self.latency = float(target.get("latency_ms", 0))

    def complete(self, case_id: str, prompt: str, system: str | None) -> Completion:
        if case_id not in self.responses:
            return Completion("", "error", error=f"no mock response for case '{case_id}'")
        text = str(self.responses[case_id])
        return Completion(text, "ok", self.latency, input_tokens=len(prompt) // 4, output_tokens=len(text) // 4)


class ReplayProvider:
    """Returns outputs from a saved snapshot, so assertions can be re-checked without calling a model."""

    def __init__(self, target: dict[str, Any]):
        path = target.get("snapshot")
        if not path:
            raise ValueError("replay provider needs a 'snapshot' path")
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.cases = {c["id"]: c for c in data.get("cases", [])}

    def complete(self, case_id: str, prompt: str, system: str | None) -> Completion:
        c = self.cases.get(case_id)
        if c is None:
            return Completion("", "error", error=f"case '{case_id}' is not in the snapshot")
        usage = c.get("usage") or {}
        return Completion(c.get("output", ""), c.get("status", "ok"), c.get("latency_ms", 0.0),
                          usage.get("input_tokens", 0), usage.get("output_tokens", 0), c.get("error", ""))


def make_provider(name: str, target: dict[str, Any], cases: list[dict[str, Any]]) -> Provider:
    kind = str(target.get("provider", "anthropic")).lower()
    if kind == "anthropic":
        return AnthropicProvider(target)
    if kind == "command":
        return CommandProvider(target)
    if kind == "mock":
        return MockProvider(target, name, cases)
    if kind == "replay":
        return ReplayProvider(target)
    raise ValueError(f"target '{name}': unknown provider '{kind}' (anthropic, command, mock, replay)")
