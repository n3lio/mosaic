"""
mosaic — interactive CLI

A small evolutive launcher for the playground. The use case registry below
is the single place to add new modes — keep new entries small and self-contained
so this file stays a router, not a feature dump.

Run: python mosaic_cli.py
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Callable, Awaitable

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.markdown import Markdown
from rich.table import Table

console = Console()


# ============================================================
#  Session context — disambiguation anchors remembered across modes
# ============================================================

@dataclass
class SessionContext:
    """Persistent across the CLI session. Set once, reused everywhere."""
    country: str | None = None
    industry: str | None = None

    def is_set(self) -> bool:
        return bool(self.country or self.industry)

    def summary(self) -> str:
        parts = []
        if self.country: parts.append(f"country={self.country}")
        if self.industry: parts.append(f"industry={self.industry}")
        return ", ".join(parts) if parts else "(none)"


SESSION = SessionContext()


def ensure_session_anchors():
    """Lazily prompt for country/industry the first time market intel runs."""
    if SESSION.is_set():
        return
    console.print(Panel.fit(
        "[bold]Session context (helps disambiguate companies)[/]\n"
        "[dim]Press Enter to skip a field. Stays set for the whole session.[/]",
        border_style="dim",
    ))
    country = Prompt.ask("[cyan]Country[/]", default="").strip() or None
    industry = Prompt.ask("[cyan]Industry / sector[/]", default="").strip() or None
    SESSION.country = country
    SESSION.industry = industry
    if SESSION.is_set():
        console.print(f"[dim]✓ Session context set: {SESSION.summary()}[/]\n")


# ============================================================
#  Use case registry
# ============================================================

@dataclass
class UseCase:
    key: str
    title: str
    stack: str          # which providers / MCPs power this mode
    description: str
    runner: Callable[[], Awaitable[str] | str]


# --- handlers (each one prompts for its own params + returns markdown) ---

async def _meeting_prep() -> str:
    """Wraps step 04_mcp logic for interactive use."""
    from agents import Agent, Runner, function_tool
    from agents.mcp import MCPServerStdio
    import importlib.util

    # Re-import the file by path so we reuse its mocks
    spec = importlib.util.spec_from_file_location("mcp_mod", "04_mcp.py")
    mcp_mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    # Don't exec_module — we don't want its __main__ to run; we just need its tools/agents.
    # Easier: ask user for the prompt and run a fresh tiny agent loop.

    person_or_company = Prompt.ask("[cyan]Who/what are you meeting[/]", default="Sophie Martin from Krys Group")
    query = f"I have a meeting tomorrow with {person_or_company}. Prep me."

    apple_notes_mcp = MCPServerStdio(
        name="Apple Notes",
        params={
            "command": "node",
            "args": ["/opt/homebrew/lib/node_modules/@noahshrader/mcp-apple-notes/dist/index.js"],
        },
        cache_tools_list=True,
        client_session_timeout_seconds=30,
    )

    # Lightweight agent — for full multi-agent see 04_mcp.py
    async with apple_notes_mcp:
        agent = Agent(
            name="Meeting_Prep",
            instructions=(
                "You are a meeting prep assistant. Search Apple Notes for relevant context "
                "about the person/company. Output a concise markdown briefing: who, recent context, "
                "history, watch-outs, 3 talking points."
            ),
            mcp_servers=[apple_notes_mcp],
            model="gpt-4o-mini",
        )
        result = await Runner.run(agent, query)
        return result.final_output


def _market_intel_snapshot() -> str:  return _run_intel_mode("snapshot")
def _market_intel_benchmark() -> str: return _run_intel_mode("benchmark")
def _market_intel_trends() -> str:    return _run_intel_mode("trends")
def _market_intel_pitch() -> str:     return _run_intel_mode("pitch")


def _run_intel_mode(mode: str) -> str:
    """Shared launcher for the 4 market intel modes from 05_market_intel.py."""
    ensure_session_anchors()

    # Import workaround: filename starts with a digit, can't `import` directly.
    import importlib.util
    spec = importlib.util.spec_from_file_location("market_intel", "05_market_intel.py")
    mi = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mi)  # type: ignore[union-attr]

    from providers import BudgetTracker
    budget = BudgetTracker(soft_cap_usd=0.05, hard_cap_usd=0.20)

    # Inherit country/industry from session context for every company-centric mode
    anchors = {"country": SESSION.country, "industry": SESSION.industry}

    if mode == "snapshot":
        target = Prompt.ask("[cyan]Company[/]", default="Krys Group")
        domain = Prompt.ask("[cyan]Domain (optional, e.g. krys-group.com)[/]", default="").strip() or None
        out = mi.snapshot(target, budget, domain=domain, **anchors)
    elif mode == "benchmark":
        target = Prompt.ask("[cyan]Target company[/]", default="Krys Group")
        domain = Prompt.ask("[cyan]Domain (optional)[/]", default="").strip() or None
        n = int(Prompt.ask("[cyan]Number of competitors[/]", default="3"))
        out = mi.benchmark(target, budget, n_competitors=n, domain=domain, **anchors)
    elif mode == "trends":
        # Trends prefers an explicit sector — default to session industry
        sector = Prompt.ask(
            "[cyan]Sector[/]",
            default=SESSION.industry or "French optical retail",
        )
        out = mi.trends(sector, budget)
    elif mode == "pitch":
        target = Prompt.ask("[cyan]Company[/]", default="Krys Group")
        domain = Prompt.ask("[cyan]Domain (optional)[/]", default="").strip() or None
        sector = Prompt.ask(
            "[cyan]Sector[/]",
            default=SESSION.industry or "French optical retail",
        )
        out = mi.pitch(target, sector, budget, domain=domain, **anchors)
    else:
        out = "Unknown mode."

    console.print(Panel(budget.summary(), title="Cost", border_style="green"))
    return out


# Registry — new modes get added here, no changes elsewhere
USE_CASES: list[UseCase] = [
    UseCase("1", "Meeting prep",      "OpenAI Agents · Apple Notes MCP",         "Multi-agent prep for an upcoming meeting.",                  _meeting_prep),
    UseCase("2", "Company snapshot",  "Perplexity · Claude Sonnet",              "Single-company state of play with fresh market data.",       _market_intel_snapshot),
    UseCase("3", "Competitive bench", "Perplexity · Claude Haiku · Sonnet",      "Target vs N direct competitors, side-by-side.",              _market_intel_benchmark),
    UseCase("4", "Trend hunt",        "Perplexity · Claude Sonnet",              "Sector signals and what's shifting right now.",              _market_intel_trends),
    UseCase("5", "Pitch context",     "Perplexity · Claude Sonnet (×2)",         "Exec briefing combining company snapshot + sector trends.",  _market_intel_pitch),
]


# ============================================================
#  Main loop
# ============================================================

def render_menu() -> None:
    console.print(Panel.fit(
        "[bold cyan]mosaic[/]  —  multi-agent playground\n"
        "[dim]meeting prep · market intel · MCP integration[/]",
        border_style="cyan",
    ))
    table = Table(show_header=True, show_lines=False, padding=(0, 2), border_style="dim", header_style="dim italic")
    table.add_column("#",      style="bold cyan", no_wrap=True)
    table.add_column("Mode",   style="bold")
    table.add_column("Stack",  style="magenta", no_wrap=False)
    table.add_column("What it does", style="dim")
    for uc in USE_CASES:
        table.add_row(uc.key, uc.title, uc.stack, uc.description)
    table.add_row("q", "Quit", "", "")
    console.print(table)


def main() -> None:
    while True:
        render_menu()
        choice = Prompt.ask("\n[bold]Pick a use case[/]", choices=[uc.key for uc in USE_CASES] + ["q"])
        if choice == "q":
            console.print("[dim]bye 👋[/]")
            return

        uc = next(u for u in USE_CASES if u.key == choice)
        console.print()
        try:
            result = uc.runner()
            if asyncio.iscoroutine(result):
                result = asyncio.run(result)
        except Exception as e:
            console.print(f"[red bold]✗ Error:[/] {e}")
            continue

        console.print(Panel(Markdown(result or "(no output)"), title=uc.title, border_style="cyan"))
        console.print()


if __name__ == "__main__":
    main()
