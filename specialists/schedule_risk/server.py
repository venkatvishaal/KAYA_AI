"""MCP server (stdio): python -m specialists.schedule_risk.server"""
from specialists.common import make_server
from specialists.schedule_risk import core

server = make_server("schedule_risk", "rank_schedule_risk", "Rank project items by schedule risk (late submittals, PO promised dates vs critical-path float) with a suggested action each.", core.Input, core.run)

if __name__ == "__main__":
    server.run("stdio")
