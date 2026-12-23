"""SSE event formatting tests for the Genie Agent.

The real FastAPI SSE endpoint is exercised in ``tests/agent/test_agent_sse.py``.
"""

from __future__ import annotations

import json

from app.agent.orchestrator import AgentEvent
from app.api.agent import _error_status, _format_event


def test_format_event_includes_id_and_json_event_payload() -> None:
    event = AgentEvent("assistant_delta", {"text": "Hello"})
    raw = _format_event(event)
    lines = raw.split("\n\n")[0].splitlines()
    assert lines[0] == f"id: {event.event_id}"
    assert lines[1].startswith("data: ")
    payload = json.loads(lines[1][6:])
    assert payload == {
        "event": "assistant_delta",
        "event_id": event.event_id,
        "data": {"text": "Hello"},
    }
    assert raw.endswith("\n\n")


def test_format_event_serialises_timestamps_and_uuids() -> None:
    import uuid
    from datetime import UTC, datetime

    identifier = uuid.uuid4()
    event = AgentEvent(
        "approval_required",
        {"confirmation_id": identifier, "expires_at": datetime(2026, 1, 1, tzinfo=UTC)},
    )
    payload = json.loads(_format_event(event).splitlines()[1][6:])
    assert payload["data"]["confirmation_id"] == str(identifier)
    assert "2026-01-01" in payload["data"]["expires_at"]


def test_agent_error_status_mapping() -> None:
    assert _error_status("NOT_FOUND") == 404
    assert _error_status("MAX_AGENT_STEPS") == 409
    assert _error_status("REPEATED_TOOL_CALL") == 409
    assert _error_status("LLM_PROVIDER_ERROR") == 503
    assert _error_status("MCP_TIMEOUT") == 503
    assert _error_status("INVALID_INPUT") == 400
