"""MCP server (stdio): python -m specialists.spec_compliance.server"""
from specialists.common import make_server
from specialists.spec_compliance import core

server = make_server("spec_compliance", "check_submittals", "Check supplier product data submittals against a spec section, requirement by requirement: ok, deviation or missing, citing both documents.", core.Input, core.run)

if __name__ == "__main__":
    server.run("stdio")
