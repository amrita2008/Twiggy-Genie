"""Remote MCP server for Twiggy Genie (Phase 3).

The MCP layer is a thin adapter over the Phase 2 commerce services. It owns
transport security, authentication context, rate limiting and structured error
mapping, but never re-implements commerce rules.
"""
