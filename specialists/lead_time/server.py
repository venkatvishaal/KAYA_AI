"""MCP server (stdio): python -m specialists.lead_time.server"""
from specialists.common import make_server
from specialists.lead_time import core

server = make_server("lead_time", "estimate_lead_time", "Estimate P50/P80 delivery dates per bidder for one package, with drivers. Never a single number.", core.Input, core.run)

if __name__ == "__main__":
    server.run("stdio")
