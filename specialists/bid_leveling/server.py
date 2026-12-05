"""MCP server (stdio): python -m specialists.bid_leveling.server"""
from specialists.common import make_server
from specialists.bid_leveling import core

server = make_server("bid_leveling", "level_bids", "Level construction bids for one package: common scope, excluded scope priced from allowances, lead time vs need-by, budget, price validity, recommendation with cited reasons.", core.Input, core.run)

if __name__ == "__main__":
    server.run("stdio")
