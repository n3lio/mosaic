# mosaic

Multi-agent experiments with the OpenAI Agents SDK + MCP + Perplexity + Claude.

A small, self-contained playground for the patterns I want to internalize:
agent orchestration, tool-calling, handoffs vs agents-as-tools, multi-provider
routing (OpenAI + Perplexity + Anthropic via OpenRouter), and native MCP
integration with real local data sources.

Two flavors of "give the agent a job":

1. **Meeting prep** — given a person/company you're about to meet, gather
   context across public sources (LinkedIn, news), shared internal sources
   (notes, emails, Slack), and your local Apple Notes via MCP — then
   synthesize a structured briefing.
2. **Market intel** — fresh, web-grounded company snapshots, competitive
   benchmarks, sector trend hunting and exec-ready pitch context, powered
   by Perplexity for facts and Claude for strategic analysis.

---

## Architecture

```
                              User
                                │
                ┌───────────────┴────────────────┐
                ▼                                ▼
       ┌─────────────────┐             ┌─────────────────┐
       │  Meeting prep   │             │  Market intel   │
       │  (multi-agent)  │             │  (3-layer)      │
       └────────┬────────┘             └────────┬────────┘
                │                               │
                ▼                               ▼
   Triage Agent → calls 3 specialists    Layer 1: Perplexity sonar
        as tools (fan-out/fan-in)                  (real-time web search,
        ├─ Person Research                          structured JSON)
        ├─ History (+ Apple Notes MCP)     Layer 2: Claude Haiku
        └─ Comms                                    (cheap distill, preserves
                                                    every number / date / name)
                                          Layer 3: Claude Sonnet
                                                    (strategic synthesis on
                                                    distilled chunks only)
```

Two design choices worth calling out:

- **Agents-as-tools, not handoffs.** With `handoffs=[...]`, the receiving
  agent takes over the conversation and the original agent loses control.
  That's right for support-ticket triage; wrong for synthesis. With
  `agent.as_tool(...)`, the supervisor keeps the loop and can call multiple
  specialists before producing a final answer. Used in the meeting-prep flow.
- **Tiered model routing for market intel.** The expensive Sonnet only sees
  distilled chunks. Perplexity returns raw facts in JSON; Haiku trims them
  while preserving numbers verbatim; Sonnet synthesizes. ~3× cheaper than
  pumping raw Perplexity output straight into Sonnet, with no quality loss.

---

## Files

| File | What it demonstrates |
|------|----------------------|
| `01_hello.py`        | Smallest possible agent: instruction + model + sync run |
| `02_tools.py`        | One agent with 6 `@function_tool` mocks (meeting-prep sources) |
| `03_multi_agent.py`  | 4 agents using the **agents-as-tools** pattern (vs `handoffs`) |
| `04_mcp.py`          | Step 3 + a **real MCP server** (Apple Notes) replacing one of the mocks |
| `05_market_intel.py` | 4 market-intel modes: snapshot, benchmark, trends, pitch — multi-provider |
| `providers.py`       | Multi-provider helpers (OpenAI direct + Perplexity / Claude via OpenRouter), JSON schemas, budget tracker with soft / hard caps |
| `mosaic_cli.py`      | Interactive CLI launcher — pick a use case from a menu, fill prompts, see costs live |

---

## Run it

### Prerequisites

```bash
python3 --version          # 3.10+

# Single OpenAI key for the agents SDK orchestrator
export OPENAI_API_KEY="sk-..."

# OpenRouter key for Perplexity + Claude (one provider, multi-model billing)
export OPENROUTER_API_KEY="sk-or-v1-..."

# For Apple Notes MCP integration
npm install -g @noahshrader/mcp-apple-notes
```

### Setup

```bash
git clone https://github.com/n3lio/mosaic.git
cd mosaic
python3 -m venv .venv
source .venv/bin/activate
pip install openai-agents openai rich
```

### Use the interactive CLI (recommended)

```bash
python mosaic_cli.py
```

You'll get a menu:

```
#  Mode               Stack                                 What it does
─────────────────────────────────────────────────────────────────────────────────
1  Meeting prep       OpenAI Agents · Apple Notes MCP       Multi-agent prep for an upcoming meeting.
2  Company snapshot   Perplexity · Claude Sonnet            Single-company state of play with fresh market data.
3  Competitive bench  Perplexity · Claude Haiku · Sonnet    Target vs N direct competitors, side-by-side.
4  Trend hunt         Perplexity · Claude Sonnet            Sector signals and what's shifting right now.
5  Pitch context      Perplexity · Claude Sonnet (×2)       Exec briefing combining company snapshot + sector trends.
```

Country / industry are asked once per session and reused as **disambiguation
anchors** — combined with an optional domain you can paste in, the search
quality jumps from "guesses what an ambiguous acronym means" to "knows it's
`acme.com`, the French retailer." See *Gotchas* below for why this matters.

### Or run a single mode directly

```bash
python 05_market_intel.py snapshot  "Acme Retail"
python 05_market_intel.py benchmark "Acme Retail"
python 05_market_intel.py trends    "consumer electronics"
python 05_market_intel.py pitch     "Acme Retail" --sector "consumer electronics"
```

The Apple Notes step prompts macOS for Notes access the first time — grant
it in **System Settings → Privacy & Security**.

---

## Cost shape

A typical run, observed end-to-end:

| Mode               | Calls | Cost (USD) | Notes |
|--------------------|-------|------------|-------|
| Hello (`01`)       | 1     | ~$0.0001   | Just verifying the SDK |
| Meeting prep (`04`)| 7     | ~$0.005    | All gpt-4o-mini, MCP free |
| Snapshot (`05`)    | 3     | ~$0.012    | 1 entity check + 1 Perplexity + 1 Sonnet |
| Benchmark (`05`)   | 7+    | ~$0.020    | 1 entity check + 1 competitor list + N snapshots + Haiku + Sonnet |
| Pitch (`05`)       | 8+    | ~$0.040    | snapshot + trends + exec synthesis |

Hard cap defaults to **$0.20 per run** in `BudgetTracker` — runaway loops
abort instead of burning through your credit.

---

## Gotchas

- **Entity disambiguation.** Free-text company names trick web search hard.
  `mosaic` runs a cheap pre-flight Perplexity call (~$0.0005) that resolves
  the entity, returns canonical name + domain + country + industry, and
  *aborts* the run if it disagrees with what the user typed (e.g. user says
  "in lingerie", Perplexity matches a homonym in telecom). Save tokens,
  save the wrong analysis.
- **Bin-shim stdio crash.** `npx -y @noahshrader/mcp-apple-notes` and the
  globally installed `mcp-apple-notes` shim both fail to maintain a stable
  stdio connection from `MCPServerStdio`. Workaround: invoke `node` with
  the full path to the package's entry point. See `04_mcp.py`.
- **Default MCP timeout is too short.** The SDK's default
  `client_session_timeout_seconds` is 5s, which times out on real Apple
  Notes scans of medium-to-large libraries. Bumped to 30s.
- **Structured output > truncation.** Capping `max_tokens` is a blunt
  instrument that loses important fields. Forcing JSON schema with the
  exact fields you care about (revenue, headcount, news, signals) costs
  the same and can't drop critical data. Used everywhere in `05_market_intel.py`.
- **Tiered routing > one big model.** Pumping raw Perplexity output into
  Sonnet costs ~3× more for the same answer. Distill with Haiku first.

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
