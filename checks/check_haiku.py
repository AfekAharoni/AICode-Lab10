"""Tool check 1: one answer from Haiku through the Claude Agent SDK, with its cost."""

import anyio
from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, TextBlock, query


async def main():
    opts = ClaudeAgentOptions(model="claude-haiku-5-5", max_turns=1, allowed_tools=[])
    async for msg in query(prompt="In one sentence: what does a station master do?", options=opts):
        if isinstance(msg, AssistantMessage):
            for block in msg.content:
                if isinstance(block, TextBlock):
                    print("Haiku:", block.text)
        elif isinstance(msg, ResultMessage):
            print(f"duration {msg.duration_ms} ms, cost ${msg.total_cost_usd}, usage {msg.usage}")


anyio.run(main)
