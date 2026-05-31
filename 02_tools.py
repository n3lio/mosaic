"""
Step 2 — Single agent with custom tools (Meeting Prep use case).

We're building a meeting prep assistant. In Step 3 we'll split this into a
multi-agent system; here we keep it as ONE agent with multiple tools to focus
on the core "agentic" pattern: the LLM decides which tools to call, in what
order, based on the user's question.

Tools (all mocked for now):
    - search_linkedin_profile(person)         → public profile, recent posts
    - get_company_recent_news(company)        → press releases, market signals
    - search_meeting_notes(person | company)  → past meetings notes
    - search_recent_emails(person)            → email thread excerpts
    - search_recent_slack_messages(channel)   → slack snippets
    - search_apple_notes(query)               → quick notes & jots

In Step 4 we'll replace some of these mocks with real MCP servers.

Run: python 02_tools.py
"""

import datetime
import random
from agents import Agent, Runner, function_tool


# === External sources (LinkedIn, public news) ====================

@function_tool
def search_linkedin_profile(person_name: str) -> dict:
    """Returns a public LinkedIn profile snapshot.

    Args:
        person_name: Full name of the person.
    """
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
    """Returns recent press / news items about a company (last 60 days).

    Args:
        company_name: The company name.
    """
    return [
        {"date": "2026-05-26", "title": f"{company_name} launches AI-powered customer recommendations", "source": "Les Échos"},
        {"date": "2026-05-12", "title": f"{company_name} reports 8% YoY growth in Q1", "source": "LSA Conso"},
        {"date": "2026-04-28", "title": f"{company_name} appoints new Chief Digital Officer", "source": "Press release"},
    ]


# === Personal sources (Gmail, GCal, Slack, Apple Notes) ==========

@function_tool
def search_meeting_notes(query: str) -> list[dict]:
    """Searches past meeting notes (Apple Notes / GDocs) matching a query.

    Args:
        query: A person name, company name, or topic.
    """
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
    """Searches recent emails (Gmail) from/to a person or company.

    Args:
        person_or_company: Person name, email or company name.
        days: How many days back to search (default 14).
    """
    return [
        {"date": "2026-05-28", "from": person_or_company, "subject": "Re: Pricing proposal — questions",
         "excerpt": "Thanks for the detailed proposal. Can we revisit the support package?"},
        {"date": "2026-05-22", "from": "you", "to": person_or_company, "subject": "Pricing proposal v2",
         "excerpt": "Please find attached our updated pricing for the planned rollout..."},
    ]


@function_tool
def search_recent_slack_messages(query: str) -> list[dict]:
    """Searches recent Slack messages mentioning the query.

    Args:
        query: A keyword, person name or company name.
    """
    return [
        {"channel": "#account-krys", "date": "2026-05-29", "user": "alex.account",
         "text": f"FYI {query} CMO mentioned they're evaluating a competing vendor — worth addressing in next meeting"},
        {"channel": "#deals-eu", "date": "2026-05-25", "user": "manager",
         "text": f"{query} deal moved to Stage 4 — congrats team"},
    ]


@function_tool
def search_apple_notes(query: str) -> list[dict]:
    """Searches local Apple Notes for snippets matching the query.

    Args:
        query: Keyword, person, company or topic.
    """
    return [
        {"date": "2026-05-20", "title": f"{query} prep notes",
         "content": "Key stakeholders: CMO (decision maker), CTO (technical buy-in needed). Watch out for: budget cycle ends June."},
    ]


# === The agent ===================================================

agent = Agent(
    name="Meeting Prep Assistant",
    instructions=(
        "You are a meeting prep assistant for a Solution Engineer. "
        "Given a person and/or company they're meeting, gather the most "
        "relevant context across all available sources. "
        "Always combine BOTH external sources (LinkedIn, news) AND personal "
        "sources (meeting notes, emails, Slack, Apple Notes) for a complete picture. "
        "Output a structured briefing: who they are, recent context, our "
        "history with them, red flags or watch-outs, and 3 concrete talking "
        "points or questions to lead the meeting."
    ),
    tools=[
        search_linkedin_profile,
        get_company_recent_news,
        search_meeting_notes,
        search_recent_emails,
        search_recent_slack_messages,
        search_apple_notes,
    ],
    model="gpt-4o-mini",
)


# === Run ========================================================

queries = [
    "I have a meeting tomorrow with Jamie Doe from Acme Retail. Prep me.",
]

for q in queries:
    print(f"\n{'=' * 70}")
    print(f"🟣 USER: {q}")
    print('=' * 70)
    result = Runner.run_sync(agent, q)
    print(f"🤖 {result.final_output}")
