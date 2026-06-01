"""
Step 4 — Branch a real MCP server (Apple Notes) into the multi-agent system.

This replaces the mocked `search_apple_notes` tool from step 3 with a real
MCP server that reads notes from the user's actual Apple Notes app via
AppleScript/JXA.

Key concepts demonstrated:
    - MCPServerStdio: connect to an MCP server running as a subprocess
      over stdin/stdout (the standard transport for local MCP servers)
    - mcp_servers=[...]: pass MCP servers to an Agent — its tools become
      callable just like @function_tool decorated functions
    - The History agent now has BOTH a Python tool (meeting notes mock)
      AND a real MCP tool (Apple Notes)

Run: python 04_mcp.py

Note: macOS will likely prompt for permission to access Notes the first
time you run this. Grant it in System Settings → Privacy & Security.
"""

import asyncio
import random
from agents import Agent, Runner, function_tool
from agents.mcp import MCPServerStdio
from mcp_servers import apple_notes_stdio_params


# ============================================================
#  TOOLS  (mocks kept for non-MCP sources)
# ============================================================

@function_tool
def search_linkedin_profile(person_name: str) -> dict:
    """Returns a public LinkedIn profile snapshot."""
    return {
        "name": person_name,
        "headline": "Chief Marketing Officer @ Acme Retail",
        "location": "Paris, France",
        "tenure_in_role": "2.5 years",
        "previous_roles": ["VP Marketing @ Globex", "Brand Director @ Initech"],
        "recent_posts": [
            "Excited about our latest in-store experience pilot",
            "Why omnichannel retail is no longer optional",
        ],
        "education": "ESCP Business School, MBA",
    }


@function_tool
def get_company_recent_news(company_name: str) -> list[dict]:
    """Returns recent press / news items about a company (last 60 days)."""
    return [
        {"date": "2026-05-26", "title": f"{company_name} launches AI-powered customer recommendations", "source": "Les Échos"},
        {"date": "2026-05-12", "title": f"{company_name} reports 8% YoY growth in Q1", "source": "LSA Conso"},
        {"date": "2026-04-28", "title": f"{company_name} appoints new Chief Digital Officer", "source": "Press release"},
    ]


@function_tool
def search_meeting_notes(query: str) -> list[dict]:
    """Searches past meeting notes (Google Docs / Notion) matching a query."""
    return [
        {"date": "2026-05-15", "title": f"Workshop with {query} — platform demo", "key_points": [
            "Discussed retail use cases for the new feature set",
            "Concerns raised about data privacy & on-prem deployment",
            "Next step: technical deep-dive in 2 weeks",
        ]},
        {"date": "2026-04-20", "title": f"Discovery call with {query}", "key_points": [
            "CMO interested in personalization at scale",
            "Budget signaled for FY27: ~€500K AI initiatives",
        ]},
    ][: random.randint(1, 2)]


@function_tool
def search_recent_emails(person_or_company: str, days: int = 14) -> list[dict]:
    """Searches recent emails (Gmail) from/to a person or company."""
    return [
        {"date": "2026-05-28", "from": person_or_company, "subject": "Re: Pricing proposal — questions",
         "excerpt": "Thanks for the detailed proposal. Can we revisit the support package?"},
        {"date": "2026-05-22", "from": "you", "to": person_or_company, "subject": "Pricing proposal v2",
         "excerpt": "Please find attached our updated pricing for the planned rollout..."},
    ]


@function_tool
def search_recent_slack_messages(query: str) -> list[dict]:
    """Searches recent Slack messages mentioning the query."""
    return [
        {"channel": "#account-krys", "date": "2026-05-29", "user": "alex.account",
         "text": f"FYI {query} CMO mentioned they're evaluating a competing vendor — worth addressing in next meeting"},
        {"channel": "#deals-eu", "date": "2026-05-25", "user": "manager",
         "text": f"{query} deal moved to Stage 4 — congrats team"},
    ]


# ============================================================
#  MAIN  (async, because MCPServerStdio is async-native)
# ============================================================

async def main():
    # Real MCP server connection: Apple Notes (community implementation).
    # `apple_notes_stdio_params()` resolves the install path dynamically — see
    # mcp_servers.py for the resolution order (env override → npm global root).
    # Note: invoking the bin shim (`mcp-apple-notes`) directly fails on stdio
    # under stdin pipes — npm wrapper closes streams unexpectedly. We always
    # invoke `node` with the dist entry instead.
    apple_notes_mcp = MCPServerStdio(
        name="Apple Notes",
        params=apple_notes_stdio_params(),
        cache_tools_list=True,
        client_session_timeout_seconds=30,  # Apple Notes scans can take time on large libraries
    )

    # Use the MCP server as an async context manager so it boots and shuts down cleanly
    async with apple_notes_mcp:

        # ----- Specialist agents -----

        person_research_agent = Agent(
            name="Person_Research_Agent",
            handoff_description="Researches a person's background and their company's recent news using public sources.",
            instructions=(
                "You research people and their companies using public sources only "
                "(LinkedIn, press). Return a concise structured snapshot. "
                "Never invent data — only use what the tools return."
            ),
            tools=[search_linkedin_profile, get_company_recent_news],
            model="gpt-4o-mini",
        )

        # The History agent now talks to BOTH a Python mock AND a real MCP server.
        # The agent doesn't know the difference — it just sees more tools.
        history_agent = Agent(
            name="History_Agent",
            handoff_description="Surfaces past interaction history from internal notes (mock) and real Apple Notes (live).",
            instructions=(
                "You surface past interaction history with a person or company. "
                "Always check BOTH: (1) the meeting notes archive, (2) the user's "
                "Apple Notes via the available MCP tools. "
                "Highlight previous concerns, commitments, decisions and stakeholders."
            ),
            tools=[search_meeting_notes],
            mcp_servers=[apple_notes_mcp],
            model="gpt-4o-mini",
        )

        comms_agent = Agent(
            name="Comms_Agent",
            handoff_description="Pulls recent communications (emails, Slack) related to a person or company.",
            instructions=(
                "You pull recent communications about a person or company. "
                "Surface what was discussed in the last 2 weeks and flag anything "
                "time-sensitive or competitive."
            ),
            tools=[search_recent_emails, search_recent_slack_messages],
            model="gpt-4o-mini",
        )

        # ----- Triage / synthesizer -----

        triage_agent = Agent(
            name="Meeting_Prep_Triage",
            instructions=(
                "You orchestrate a meeting prep multi-agent system. "
                "When given a meeting prep request, you MUST call ALL THREE specialist "
                "tools (research_person, search_history, search_comms) — never skip one. "
                "After collecting all reports, synthesize a final structured briefing:\n"
                "  1. Who they are\n"
                "  2. Recent context\n"
                "  3. Our history (be sure to mention if Apple Notes had relevant info)\n"
                "  4. Red flags & watch-outs\n"
                "  5. Three concrete talking points or questions\n\n"
                "Be concise, actionable, and honest about what we don't know."
            ),
            tools=[
                person_research_agent.as_tool(
                    tool_name="research_person",
                    tool_description="Research a person and their company using public sources.",
                ),
                history_agent.as_tool(
                    tool_name="search_history",
                    tool_description="Surface past history from meeting notes AND live Apple Notes.",
                ),
                comms_agent.as_tool(
                    tool_name="search_comms",
                    tool_description="Pull recent emails and Slack messages.",
                ),
            ],
            model="gpt-4o-mini",
        )

        # ----- Run -----

        # Try with a query that matches something in your real Apple Notes,
        # so the MCP integration shows real value. Replace below with a name
        # or topic you have actual notes about.
        query = "I have a meeting tomorrow with Jamie Doe from Acme Retail. Prep me."

        print(f"\n{'=' * 70}")
        print(f"🟣 USER: {query}")
        print('=' * 70)
        result = await Runner.run(triage_agent, query)
        print(f"\n🤖 {result.final_output}\n")
        print(f"--- {len(result.new_items)} agent steps produced ---")


if __name__ == "__main__":
    asyncio.run(main())
