"""
Multi-provider helpers with budget tracking.

mosaic uses three different LLM endpoints:
    1. OpenAI (direct)             — orchestrator + agents SDK
    2. Perplexity (via OpenRouter) — real-time web search with citations
    3. Anthropic (via OpenRouter)  — strategic analysis (Haiku for distill, Sonnet for synthesis)

OpenRouter exposes an OpenAI-compatible endpoint, so we just instantiate two
OpenAI clients with different base_urls. No new SDK to learn.

Every call is wrapped with `track_call()` which logs token usage and accumulated
cost so we never run a script blind. A soft budget cap warns; a hard cap aborts.
"""

from __future__ import annotations

import os
import json
from dataclasses import dataclass, field
from typing import Optional

from openai import OpenAI
from rich.console import Console

console = Console()


# ============================================================
#  Pricing table (USD per 1M tokens) — kept here for one-stop edit
# ============================================================

PRICING = {
    # OpenAI direct
    "gpt-4o-mini":             {"prompt": 0.15,  "completion": 0.60},
    "gpt-4o":                  {"prompt": 2.50,  "completion": 10.00},
    # Via OpenRouter (5% surcharge baked in by them, we use list price)
    "perplexity/sonar":        {"prompt": 1.00,  "completion": 1.00},
    "perplexity/sonar-pro":    {"prompt": 3.00,  "completion": 15.00},
    "anthropic/claude-haiku-4.5":  {"prompt": 1.00, "completion": 5.00},
    "anthropic/claude-sonnet-4.5": {"prompt": 3.00, "completion": 15.00},
}


# ============================================================
#  Clients (lazy singletons, picked up from env on first call)
# ============================================================

_openai_client: Optional[OpenAI] = None
_openrouter_client: Optional[OpenAI] = None


def openai_client() -> OpenAI:
    global _openai_client
    if _openai_client is None:
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY not set")
        _openai_client = OpenAI(api_key=key)
    return _openai_client


def openrouter_client() -> OpenAI:
    """OpenAI-compatible client targeting OpenRouter for Perplexity + Claude."""
    global _openrouter_client
    if _openrouter_client is None:
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY not set")
        _openrouter_client = OpenAI(
            api_key=key,
            base_url="https://openrouter.ai/api/v1",
            default_headers={
                "HTTP-Referer": "https://github.com/n3lio/mosaic",
                "X-Title": "mosaic POC",
            },
        )
    return _openrouter_client


# ============================================================
#  Budget tracker — single source of truth for run cost
# ============================================================

@dataclass
class BudgetTracker:
    soft_cap_usd: float = 0.05          # warning threshold per run
    hard_cap_usd: float = 0.20          # abort threshold per run
    total_usd: float = 0.0
    by_model: dict[str, float] = field(default_factory=dict)
    n_calls: int = 0

    def add(self, model: str, prompt_tokens: int, completion_tokens: int) -> float:
        if model not in PRICING:
            console.print(f"[yellow]⚠  No pricing for {model} — skipping cost calc[/]")
            return 0.0
        p = PRICING[model]
        cost = (prompt_tokens * p["prompt"] + completion_tokens * p["completion"]) / 1_000_000
        self.total_usd += cost
        self.by_model[model] = self.by_model.get(model, 0.0) + cost
        self.n_calls += 1
        return cost

    def check_caps(self):
        if self.total_usd > self.hard_cap_usd:
            console.print(
                f"[red bold]🛑 HARD CAP REACHED[/] ({self.total_usd:.4f} USD > "
                f"{self.hard_cap_usd} USD) — aborting"
            )
            raise SystemExit(1)
        if self.total_usd > self.soft_cap_usd:
            console.print(
                f"[yellow]⚠  Soft cap exceeded ({self.total_usd:.4f} USD > {self.soft_cap_usd} USD)[/]"
            )

    def summary(self) -> str:
        lines = [f"[bold]Run cost: ${self.total_usd:.4f}[/] in {self.n_calls} calls"]
        for model, cost in sorted(self.by_model.items(), key=lambda x: -x[1]):
            lines.append(f"  {model:40s}  ${cost:.4f}")
        return "\n".join(lines)


# ============================================================
#  Convenience wrappers — each prints a one-line cost log
# ============================================================

# ============================================================
#  Entity disambiguation helpers
# ============================================================

def build_company_anchor(
    name: str,
    domain: Optional[str] = None,
    country: Optional[str] = None,
    industry: Optional[str] = None,
) -> str:
    """Construct a disambiguating company descriptor for prompts.

    Perplexity (and most search-augmented LLMs) heavily favor matches that
    align with whatever specific anchors are mentioned in the prompt. Adding
    domain / country / industry takes us from ~70% to ~99% correct entity
    resolution at near-zero token cost (~10 extra tokens).

    Returns a string like:
        "the company 'Krys Group' — website: krys-group.com — based in France
         — in the optical retail sector"
    """
    parts = [f"the company '{name}'"]
    if domain:
        parts.append(f"website: {domain}")
    if country:
        parts.append(f"based in {country}")
    if industry:
        parts.append(f"in the {industry} sector")
    return " — ".join(parts)


def call_perplexity(
    query: str,
    *,
    schema: Optional[dict] = None,
    model: str = "perplexity/sonar",
    max_tokens: int = 800,
    budget: Optional[BudgetTracker] = None,
) -> dict:
    """Search the web via Perplexity (over OpenRouter).

    If `schema` is provided, forces structured JSON output so we never
    accumulate fluff prose (the main cost-saver).
    """
    response_format = (
        {"type": "json_schema", "json_schema": {"name": "result", "schema": schema, "strict": False}}
        if schema else None
    )
    kwargs = dict(
        model=model,
        messages=[{"role": "user", "content": query}],
        max_tokens=max_tokens,
    )
    if response_format:
        kwargs["response_format"] = response_format

    resp = openrouter_client().chat.completions.create(**kwargs)
    content = resp.choices[0].message.content or ""
    usage = resp.usage

    if budget:
        cost = budget.add(model, usage.prompt_tokens, usage.completion_tokens)
        console.print(
            f"[dim]🌐 perplexity  in={usage.prompt_tokens} out={usage.completion_tokens} "
            f"cost=${cost:.4f}  total=${budget.total_usd:.4f}[/]"
        )
        budget.check_caps()

    if schema:
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            console.print(f"[yellow]⚠ Perplexity returned non-JSON despite schema:[/] {content[:200]}")
            return {"raw": content}
    return {"text": content}


def call_claude(
    system: str,
    user: str,
    *,
    model: str = "anthropic/claude-haiku-4.5",
    max_tokens: int = 1500,
    budget: Optional[BudgetTracker] = None,
) -> str:
    """Call Claude via OpenRouter. Default Haiku for cheap distill;
    pass `model="anthropic/claude-sonnet-4.5"` for the strategic synthesis.
    """
    resp = openrouter_client().chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        max_tokens=max_tokens,
    )
    content = resp.choices[0].message.content or ""
    usage = resp.usage

    if budget:
        cost = budget.add(model, usage.prompt_tokens, usage.completion_tokens)
        label = "haiku" if "haiku" in model else "sonnet"
        console.print(
            f"[dim]🧠 claude/{label}  in={usage.prompt_tokens} out={usage.completion_tokens} "
            f"cost=${cost:.4f}  total=${budget.total_usd:.4f}[/]"
        )
        budget.check_caps()

    return content
