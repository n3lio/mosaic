"""
Step 5 — Market intel use cases.

Four flavors of "give me intel about a company":
    - snapshot   : single-company state of play (revenue, employees, news)
    - benchmark  : target vs N direct competitors, side-by-side table
    - trends     : sector signals, what's shifting right now
    - pitch      : exec-level briefing combining mosaic's meeting-prep agents
                   with fresh market data for a CEO/C-suite meeting

Architecture:
    Layer 1 — RAW SEARCH      : Perplexity sonar with structured JSON output
    Layer 2 — CHEAP DISTILL   : Claude Haiku trims/normalizes (preserves all numbers)
    Layer 3 — STRATEGIC       : Claude Sonnet only sees distilled chunks for synthesis

This split is the key cost optimization: the expensive model never reads fluff.

Run: python 05_market_intel.py
"""

from __future__ import annotations

import argparse
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown

from providers import BudgetTracker, call_perplexity, call_claude, build_company_anchor

console = Console()


# ============================================================
#  SCHEMAS  (force Perplexity to return only what we need)
# ============================================================

COMPANY_SNAPSHOT_SCHEMA = {
    "type": "object",
    "properties": {
        "company": {"type": "string"},
        "industry": {"type": "string"},
        "headquarters": {"type": "string"},
        "annual_revenue": {"type": "string", "description": "Latest known revenue with year"},
        "revenue_yoy_change": {"type": "string"},
        "employee_count": {"type": "string"},
        "key_segments": {"type": "array", "items": {"type": "string"}},
        "recent_news": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "date": {"type": "string"},
                    "headline": {"type": "string"},
                    "impact": {"type": "string"},
                },
            },
        },
        "competitive_signals": {"type": "string"},
    },
}

COMPETITORS_SCHEMA = {
    "type": "object",
    "properties": {
        "competitors": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "why_competitor": {"type": "string"},
                },
            },
        },
    },
}

ENTITY_RESOLVE_SCHEMA = {
    "type": "object",
    "properties": {
        "confirmed_name": {"type": "string"},
        "canonical_domain": {"type": "string"},
        "country": {"type": "string"},
        "industry": {"type": "string"},
        "one_line_description": {"type": "string"},
        "confidence": {"type": "string", "description": "high | medium | low"},
    },
}

TRENDS_SCHEMA = {
    "type": "object",
    "properties": {
        "sector": {"type": "string"},
        "trends": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "summary": {"type": "string"},
                    "signal_strength": {"type": "string", "description": "weak | medium | strong"},
                },
            },
        },
    },
}


# ============================================================
#  Pre-flight entity check — cheap disambiguation before expensive workflows
# ============================================================

def resolve_entity(
    name: str,
    budget: BudgetTracker,
    *,
    domain: str | None = None,
    country: str | None = None,
    industry: str | None = None,
) -> dict:
    """One cheap Perplexity call to resolve who we're really talking about.

    Returns a dict with confirmed_name, canonical_domain, country, industry,
    one_line_description and confidence. Caller can compare with user input
    and bail out before burning tokens on the wrong company.
    """
    anchor = build_company_anchor(name, domain, country, industry)
    raw = call_perplexity(
        query=(
            f"Resolve which real-world company is meant by {anchor}. "
            f"Return: confirmed_name, canonical_domain (the official site), country, "
            f"industry (one short label), one_line_description, and confidence "
            f"(high / medium / low) based on how unambiguous the match is."
        ),
        schema=ENTITY_RESOLVE_SCHEMA,
        max_tokens=200,
        budget=budget,
    )
    return raw


def confirm_entity_or_abort(
    name: str,
    user_country: str | None,
    user_industry: str | None,
    resolved: dict,
) -> bool:
    """Return True if confirmed match, False if mismatch (caller should abort)."""
    confidence = (resolved.get("confidence") or "").lower()
    resolved_country = (resolved.get("country") or "").lower()
    resolved_industry = (resolved.get("industry") or "").lower()

    mismatches = []
    if user_country and user_country.lower() not in resolved_country and resolved_country not in user_country.lower():
        mismatches.append(f"country: you said '{user_country}', Perplexity sees '{resolved.get('country')}'")
    if user_industry and user_industry.lower() not in resolved_industry and resolved_industry not in user_industry.lower():
        mismatches.append(f"industry: you said '{user_industry}', Perplexity sees '{resolved.get('industry')}'")

    if confidence == "low" or mismatches:
        console.print()
        console.print("[yellow bold]⚠  Entity resolution flagged a possible mismatch[/]")
        console.print(f"[dim]Resolved as:[/] [bold]{resolved.get('confirmed_name')}[/]  "
                      f"[dim]({resolved.get('canonical_domain')} · {resolved.get('country')} · "
                      f"{resolved.get('industry')})[/]")
        console.print(f"[dim]Description:[/] {resolved.get('one_line_description')}")
        console.print(f"[dim]Confidence:[/] {resolved.get('confidence')}")
        for m in mismatches:
            console.print(f"  [yellow]•[/] {m}")
        console.print(
            "[red]Aborting before burning tokens on the wrong company.[/] "
            "Re-run with a precise domain, country or industry to anchor the search."
        )
        return False
    return True


# ============================================================
#  USE CASE 1 — Company snapshot
# ============================================================

def snapshot(
    company: str,
    budget: BudgetTracker,
    *,
    domain: str | None = None,
    country: str | None = None,
    industry: str | None = None,
) -> str:
    console.rule(f"[bold cyan]SNAPSHOT — {company}")

    # Pre-flight: cheap entity resolution to catch confusion before burning tokens
    resolved = resolve_entity(company, budget, domain=domain, country=country, industry=industry)
    if not confirm_entity_or_abort(company, country, industry, resolved):
        return "Aborted: entity mismatch (see warning above)."

    # Use the canonical anchor going forward (more accurate than the user's free-form input)
    anchor = build_company_anchor(
        resolved.get("confirmed_name") or company,
        resolved.get("canonical_domain") or domain,
        resolved.get("country") or country,
        resolved.get("industry") or industry,
    )

    # Layer 1: structured Perplexity search
    raw = call_perplexity(
        query=(
            f"For {anchor}, provide a current state-of-play with: "
            f"latest annual revenue (with year), YoY change, employee count, key business "
            f"segments, top 3 recent news (last 6 months) with date and impact "
            f"(positive/neutral/negative), and competitive signals. Be factual and concise."
        ),
        schema=COMPANY_SNAPSHOT_SCHEMA,
        max_tokens=900,
        budget=budget,
    )

    # Layer 3 directly: snapshot is small enough that we don't need a distill pass
    analysis = call_claude(
        system=(
            "You are a senior strategist briefing a Solutions Engineer ahead of a "
            "client meeting. Turn the raw company data into a punchy markdown briefing: "
            "key numbers up top, then 'What this tells us', then '3 questions to lead with'. "
            "Preserve all numbers, dates and names verbatim."
        ),
        user=f"Raw data:\n```json\n{raw}\n```",
        model="anthropic/claude-sonnet-4.5",
        max_tokens=900,
        budget=budget,
    )
    return analysis


# ============================================================
#  USE CASE 2 — Competitive benchmark
# ============================================================

def benchmark(
    target: str,
    budget: BudgetTracker,
    n_competitors: int = 3,
    *,
    domain: str | None = None,
    country: str | None = None,
    industry: str | None = None,
) -> str:
    console.rule(f"[bold cyan]BENCHMARK — {target} vs competitors")

    # Pre-flight: resolve target before fanning out to competitors (we don't want
    # to enrich Nokia/Huawei/ZTE because we mistakenly anchored on a telecom DBI)
    resolved = resolve_entity(target, budget, domain=domain, country=country, industry=industry)
    if not confirm_entity_or_abort(target, country, industry, resolved):
        return "Aborted: target entity mismatch (see warning above)."

    # Use canonical values for the rest of the run
    target_name = resolved.get("confirmed_name") or target
    target_country = resolved.get("country") or country
    target_industry = resolved.get("industry") or industry
    target_anchor = build_company_anchor(
        target_name,
        resolved.get("canonical_domain") or domain,
        target_country,
        target_industry,
    )

    # Step 1: identify competitors via Perplexity (anchor on target only — competitors are unknown)
    competitors_data = call_perplexity(
        query=(
            f"List the top {n_competitors} direct competitors of {target_anchor}. "
            f"For each, give a one-line reason why they compete."
        ),
        schema=COMPETITORS_SCHEMA,
        max_tokens=300,
        budget=budget,
    )
    competitor_names = [c["name"] for c in competitors_data.get("competitors", [])][:n_competitors]
    if not competitor_names:
        return "Could not identify competitors."

    console.print(f"[dim]Identified competitors: {', '.join(competitor_names)}[/]")

    # Step 2: fetch snapshot for target + each competitor.
    # The target uses the full anchor; competitors use country+industry only
    # (we don't know their domain, but country+industry still helps disambiguate).
    raw_snapshots = []
    for i, c in enumerate([target_name] + competitor_names):
        console.print(f"[dim]→ fetching {c}…[/]")
        c_anchor = (
            target_anchor if i == 0
            else build_company_anchor(c, country=target_country, industry=target_industry)
        )
        raw = call_perplexity(
            query=(
                f"For {c_anchor}, list: latest annual revenue (with year), YoY change, "
                f"employee count, top 3 product/service segments. Be factual, no commentary."
            ),
            schema=COMPANY_SNAPSHOT_SCHEMA,
            max_tokens=500,
            budget=budget,
        )
        raw_snapshots.append({"company": c, "data": raw})

    # Step 3: distill with Haiku — collapse each snapshot into 1-2 lines, preserving numbers
    distilled = call_claude(
        system=(
            "You normalize raw company data into a compact markdown table. "
            "Columns: Company | Revenue (year) | YoY | Employees | Top segments. "
            "Preserve all numbers, dates and names verbatim. "
            "No prose outside the table."
        ),
        user=f"Snapshots:\n```json\n{raw_snapshots}\n```",
        model="anthropic/claude-haiku-4.5",
        max_tokens=600,
        budget=budget,
    )

    # Step 4: strategic synthesis with Sonnet
    synthesis = call_claude(
        system=(
            "You are a senior strategist. Given a competitive benchmark table, write: "
            "(1) the table as-is, (2) a 'So what?' section calling out who's leading on "
            "what dimension, (3) a 'Watch-outs for our deal' section with 2-3 bullets, "
            "(4) three sharp questions to ask the prospect that leverage this intel."
        ),
        user=f"Target: {target}\n\nBenchmark table:\n{distilled}",
        model="anthropic/claude-sonnet-4.5",
        max_tokens=1200,
        budget=budget,
    )
    return synthesis


# ============================================================
#  USE CASE 3 — Trends
# ============================================================

def trends(sector: str, budget: BudgetTracker) -> str:
    console.rule(f"[bold cyan]TRENDS — {sector}")

    raw = call_perplexity(
        query=(
            f"What are the strongest signals shaping the '{sector}' sector right now "
            f"(last 90 days)? Look for: M&A, regulatory shifts, tech adoption, "
            f"shifting customer behavior, new entrants. Rate each signal weak / medium / strong."
        ),
        schema=TRENDS_SCHEMA,
        max_tokens=900,
        budget=budget,
    )

    analysis = call_claude(
        system=(
            "You are a sector analyst. From the raw trend data, produce a markdown briefing "
            "structured as: 'Strong signals' (2-3 items, each with title, evidence, so-what), "
            "'Watch list' (1-2 weaker signals worth tracking), 'Implication for solution selling' "
            "(2 bullets). Preserve facts and dates verbatim."
        ),
        user=f"Raw trends:\n```json\n{raw}\n```",
        model="anthropic/claude-sonnet-4.5",
        max_tokens=1000,
        budget=budget,
    )
    return analysis


# ============================================================
#  USE CASE 4 — Pitch context (combines snapshot + trends)
# ============================================================

def pitch(
    company: str,
    sector: str,
    budget: BudgetTracker,
    *,
    domain: str | None = None,
    country: str | None = None,
    industry: str | None = None,
) -> str:
    console.rule(f"[bold cyan]PITCH CONTEXT — {company} ({sector})")

    # Get both in parallel-ish (sequential here for simplicity)
    company_brief = snapshot(company, budget, domain=domain, country=country, industry=industry)
    sector_brief = trends(sector, budget)

    # Final exec synthesis
    exec_brief = call_claude(
        system=(
            "You are preparing a Solutions Engineer for a C-suite meeting. "
            "Combine the company brief and the sector brief into a 1-page exec briefing: "
            "(1) 30-second elevator on where the company stands, (2) 'Why now' linking sector "
            "signals to their situation, (3) three opening lines tuned for a CEO/CMO/CTO depending "
            "on context, (4) anticipated objections and rebuttals. Be tight, no fluff."
        ),
        user=(
            f"## Company brief — {company}\n{company_brief}\n\n"
            f"## Sector brief — {sector}\n{sector_brief}"
        ),
        model="anthropic/claude-sonnet-4.5",
        max_tokens=1500,
        budget=budget,
    )
    return exec_brief


# ============================================================
#  CLI runner — all 4 use cases as a demo
# ============================================================

def run(mode: str, target: str, sector: str | None = None) -> None:
    budget = BudgetTracker(soft_cap_usd=0.05, hard_cap_usd=0.20)

    if mode == "snapshot":
        out = snapshot(target, budget)
    elif mode == "benchmark":
        out = benchmark(target, budget)
    elif mode == "trends":
        out = trends(sector or target, budget)
    elif mode == "pitch":
        out = pitch(target, sector or "general")
    else:
        raise ValueError(f"Unknown mode: {mode}")

    console.print(Panel(Markdown(out), title=f"Result — {mode}", border_style="cyan"))
    console.print(Panel(budget.summary(), title="Cost", border_style="green"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["snapshot", "benchmark", "trends", "pitch"])
    parser.add_argument("target", help="Company name (or sector for trends mode)")
    parser.add_argument("--sector", help="Sector (used for trends + pitch)")
    args = parser.parse_args()
    run(args.mode, args.target, args.sector)
