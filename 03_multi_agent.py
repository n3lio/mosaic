"""
Step 3 — Multi-agent system with handoffs.

We split the meeting prep work across specialist agents, each owning a focused
set of tools. A triage agent receives the user's request, decides which
specialist(s) to invoke, and synthesizes the final briefing.

This mirrors how OpenAI's case studies recommend structuring agentic systems
for the enterprise: small focused agents > one giant agent with 20 tools.
Easier to debug, easier to evolve, cheaper to run (smaller context per agent).

Architecture:

    User
      │
      ▼
    ┌────────────────────────┐
    │  Triage Agent          │
    │  (entry + synthesizer) │
    └─────────┬──────────────┘
              │ handoffs
    ┌─────────┼──────────┬───────────┐
    ▼         ▼          ▼           ▼
   Person   History    Comms       (more agents
   Research Agent      Agent       could be added)
   Agent
   │         │          │
   ▼         ▼          ▼
   LinkedIn  Notes      Gmail
   News      Apple      Slack
              Notes

Run: python 03_multi_agent.py
"""

import random
from agents import Agent, Runner, function_tool


# ============================================================
#  TOOLS  (same mocks as step 2, grouped by domain)
# ============================================================

# --- External (LinkedIn, public news) ---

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


# --- History (meeting notes, Apple Notes) ---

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
def search_apple_notes(query: str) -> list[dict]:
    """Searches local Apple Notes for snippets matching the query."""
    return [
        {"date": "2026-05-20", "title": f"{query} prep notes",
         "content": "Key stakeholders: CMO (decision maker), CTO (technical buy-in needed). Watch out for: budget cycle ends June."},
    ]


# --- Comms (Gmail, Slack) ---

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
#  SPECIALIST AGENTS
# ============================================================

person_research_agent = Agent(
    name="Person_Research_Agent",
    handoff_description="Researches a person's background and their company's recent news using public sources (LinkedIn, press).",
    instructions=(
        "You research people and their companies using public sources only. "
        "Given a person and/or company, fetch their LinkedIn profile and "
        "recent company news. Return a concise, structured snapshot. "
        "Do NOT invent data — only use what the tools return."
    ),
    tools=[search_linkedin_profile, get_company_recent_news],
    model="gpt-4o-mini",
)

history_agent = Agent(
    name="History_Agent",
    handoff_description="Surfaces past interaction history with a person or company from internal notes.",
    instructions=(
        "You surface our past interaction history with a person or company. "
        "Search meeting notes and Apple Notes for relevant context. "
        "Highlight previous concerns, commitments, decisions and stakeholders."
    ),
    tools=[search_meeting_notes, search_apple_notes],
    model="gpt-4o-mini",
)

comms_agent = Agent(
    name="Comms_Agent",
    handoff_description="Pulls recent communications (emails, Slack) related to a person or company.",
    instructions=(
        "You pull recent communications about a person or company — emails "
        "and Slack messages. Surface what was discussed in the last 2 weeks "
        "and flag anything time-sensitive or competitive."
    ),
    tools=[search_recent_emails, search_recent_slack_messages],
    model="gpt-4o-mini",
)


# ============================================================
#  TRIAGE AGENT  (entry point + synthesizer)
# ============================================================

triage_agent = Agent(
    name="Meeting_Prep_Triage",
    instructions=(
        "You are the orchestrator of a meeting prep multi-agent system. "
        "When given a meeting prep request, you MUST call ALL THREE specialist "
        "tools (research_person, search_history, search_comms) to gather "
        "complete context — never skip one. "
        "After collecting all three reports, synthesize a final structured "
        "briefing with these sections:\n"
        "  1. Who they are (1-2 lines)\n"
        "  2. Recent context (news, posts, signals)\n"
        "  3. Our history (past meetings, commitments, stakeholders)\n"
        "  4. Red flags & watch-outs\n"
        "  5. Three concrete talking points or questions\n\n"
        "Be concise, actionable, and honest about what we don't know."
    ),
    tools=[
        person_research_agent.as_tool(
            tool_name="research_person",
            tool_description="Research a person and their company using public sources (LinkedIn, news).",
        ),
        history_agent.as_tool(
            tool_name="search_history",
            tool_description="Surface our past interaction history with a person or company.",
        ),
        comms_agent.as_tool(
            tool_name="search_comms",
            tool_description="Pull recent emails and Slack messages about a person or company.",
        ),
    ],
    model="gpt-4o-mini",
)


# ============================================================
#  RUN
# ============================================================

queries = [
    "I have a meeting tomorrow with Jamie Doe from Acme Retail. Prep me.",
]

for q in queries:
    print(f"\n{'=' * 70}")
    print(f"🟣 USER: {q}")
    print('=' * 70)
    result = Runner.run_sync(triage_agent, q)
    print(f"\n🤖 {result.final_output}\n")
    # Bonus: peek at how many turns / handoffs happened
    print(f"--- {len(result.new_items)} agent steps produced ---")
