"""
Step 1 — Hello World agent.

The simplest possible OpenAI Agent: a system prompt, a model, and a single
synchronous run. No tools, no handoffs. Just to verify the SDK is wired up
and the API key works.

Run: python 01_hello.py
"""

from agents import Agent, Runner

agent = Agent(
    name="Assistant",
    instructions="You are a helpful assistant. Be concise and direct.",
    model="gpt-4o-mini",  # cheap model — perfect for tests
)

result = Runner.run_sync(agent, "Explain MCP (Model Context Protocol) in one sentence.")
print(result.final_output)
