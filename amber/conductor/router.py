"""Hand a step to a specialist: over MCP stdio (real hand-off, as Amber would) or directly (tests, speed).

Only the fixed list in specialists.common.SPECIALISTS can be launched (SECURITY.md §10.2).
"""
import asyncio
import importlib
import json
import sys

from specialists.common import SPECIALISTS

MCP_TOOLS = {"bid_leveling": "level_bids", "spec_compliance": "check_submittals",
             "lead_time": "estimate_lead_time", "schedule_risk": "rank_schedule_risk"}
MCP_TIMEOUT_S = 900  # fresh document extraction on the free tier can take minutes


class SpecialistError(RuntimeError):
    pass


def _direct(name: str, request: dict) -> dict:
    core = importlib.import_module(f"specialists.{name}.core")
    return core.run(core.Input.model_validate(request)).model_dump(mode="json")


async def _mcp(name: str, request: dict) -> dict:
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(command=sys.executable, args=["-m", f"specialists.{name}.server"])
    async with stdio_client(params) as streams:
        async with ClientSession(streams[0], streams[1], read_timeout_seconds=MCP_TIMEOUT_S) as s:
            await s.initialize()
            r = await s.call_tool(MCP_TOOLS[name], {"request": request})
            if getattr(r, "isError", False) or getattr(r, "is_error", False):
                text = r.content[0].text if getattr(r, "content", None) else "unknown error"
                raise SpecialistError(f"{name} failed: {text[:300]}")
            body = getattr(r, "structuredContent", None)
            return body if body else json.loads(r.content[0].text)


def call_specialist(name: str, request: dict, via: str = "mcp") -> dict:
    if name not in SPECIALISTS:
        raise SpecialistError(f"unknown specialist {name!r}")
    if via == "direct":
        return _direct(name, request)
    if via == "mcp":
        return asyncio.run(_mcp(name, request))
    raise ValueError(f"via must be 'mcp' or 'direct', not {via!r}")
