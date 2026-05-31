# mosaic

Multi-agent experiments with the OpenAI Agents SDK.

A small, self-contained playground for the patterns I want to internalize:
agent orchestration, tool-calling, handoffs vs agents-as-tools, and native
MCP integration with real local data sources.

The running use case is **meeting prep**: given a person and/or company you're
about to meet, the system gathers context across public sources (LinkedIn,
news), our shared internal sources (notes, emails, Slack), and your local
Apple Notes — then synthesizes a structured briefing with talking points.

---

## Architecture

```
                User
                  │
                  ▼
        ┌──────────────────────┐
        │  Triage Agent        │  ← entry point + final synthesizer
        └─────────┬────────────┘
                  │ agents-as-tools
        ┌─────────┼──────────────┬──────────────────┐
        ▼         ▼              ▼                  ▼
   Person      History         Comms          (extensible)
   Research    Agent           Agent
   Agent
   │           │               │
   ▼           ▼               ▼
 LinkedIn    Meeting         Gmail
 News        notes           Slack
             Apple Notes (real, via MCP)
```

The triage agent **does not hand off** — it calls the specialists as tools
(`agent.as_tool(...)`) so it keeps control and can run a synthesis step at
the end. This is the right pattern for fan-out/fan-in workflows like a brief.
For linear escalation (e.g. support ticket triage), `handoffs=[...]` would
be a better fit.

---

## Files

| Step | File | What it demonstrates |
|------|------|----------------------|
| 1 | `01_hello.py` | Smallest possible agent: instruction + model + sync run |
| 2 | `02_tools.py` | One agent with 6 `@function_tool` mocks (LinkedIn, news, notes, emails, Slack, Apple Notes) |
| 3 | `03_multi_agent.py` | 4 agents using the **agents-as-tools** pattern (vs `handoffs`) |
| 4 | `04_mcp.py` | Step 3 + a **real MCP server** (Apple Notes) replacing one of the mocks |

---

## Run it

### Prerequisites

```bash
# Python 3.10+ (we used 3.12)
python3 --version

# OpenAI API key in your environment
export OPENAI_API_KEY="sk-..."

# For step 4: Apple Notes MCP server (community)
npm install -g @noahshrader/mcp-apple-notes
```

### Setup

```bash
git clone https://github.com/n3lio/mosaic.git
cd mosaic
python3 -m venv .venv
source .venv/bin/activate
pip install openai-agents
```

### Run any step

```bash
python 01_hello.py
python 02_tools.py
python 03_multi_agent.py
python 04_mcp.py
```

Step 4 will prompt macOS for Apple Notes access the first time — grant it in
**System Settings → Privacy & Security**.

---

## Notes & gotchas I hit

- **Bin-shim stdio crash.** `npx -y @noahshrader/mcp-apple-notes` and the
  globally installed `mcp-apple-notes` shim both fail to maintain a stable
  stdio connection from `MCPServerStdio`. Workaround: invoke `node` with
  the full path to the package's entry point. See `04_mcp.py`.
- **Default MCP timeout is too short.** The SDK's default
  `client_session_timeout_seconds` is 5s, which times out on real Apple
  Notes scans of medium-to-large libraries. Bumped to 30s.
- **Handoffs vs agents-as-tools.** With `handoffs=[...]`, the receiving
  agent takes over the conversation and the original agent loses control.
  Great for support-ticket triage. Bad for synthesis. With `as_tool(...)`,
  the supervising agent keeps the loop and can call multiple specialists
  before producing a final answer. Picked the second pattern here.

---

## Roadmap (phase 2, post-POC)

Ideas I'm keeping warm for when this stops being a POC and becomes a real
daily-driver tool:

- **Human-in-the-loop MCP server** — agent must request validation via
  Slack / iMessage before any high-stakes action (booking, sending email,
  payment). The pattern that unblocks enterprise agent deployments.
- **Memory MCP server** — vector store + long-term retrieval beyond the
  LLM context window.
- **Cross-tool search MCP** — single MCP that searches Slack + Gmail +
  Drive + Notion with unified ranking.
- **Tenant-aware MCP** — multi-tenancy + per-customer isolation, the
  enterprise-grade primitive that none of the public MCP servers handle.

---

## License

MIT.
