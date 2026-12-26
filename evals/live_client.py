"""Live evaluation HTTP client, SSE parser and provider connectivity checks.

The evaluation runner drives the same HTTP API that the web UI uses. It never
logs or stores bearer tokens, API keys or raw credentials.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx

DEFAULT_BASE_URL = os.getenv("EVAL_BASE_URL", "http://127.0.0.1:8080")
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}
BLOCKED_CODES = {"LLM_NOT_CONFIGURED"}
PROVIDER_ERROR_CODES = {
    "LLM_RATE_LIMITED",
    "LLM_TIMEOUT",
    "LLM_PROVIDER_ERROR",
    "LLM_INVALID_RESPONSE",
}


class AgentApiError(Exception):
    """Structured error returned by the evaluation HTTP API."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int | None = None,
        retryable: bool = False,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retryable = retryable
        self.retry_after = retry_after

    @property
    def blocked(self) -> bool:
        return self.code in BLOCKED_CODES

    @property
    def provider_error(self) -> bool:
        return self.code in PROVIDER_ERROR_CODES


def resolve_api_key() -> str | None:
    """Read the Gemini key from the process environment only.

    The CLI entry point loads the project ``.env`` file into the environment.
    This function never reads or prints the key from anywhere else.
    """
    raw = os.getenv("GEMINI_API_KEY")
    if raw is None:
        return None
    stripped = raw.strip()
    return stripped or None


def check_gemini_connectivity(
    api_key: str | None,
    model: str,
    *,
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    """Validate Gemini connectivity with one tiny request.

    Returns a dict with status CONNECTED, BLOCKED or ERROR. The exact key is
    never returned or logged.
    """
    if not api_key:
        return {
            "status": "BLOCKED",
            "code": "GEMINI_API_KEY_NOT_CONFIGURED",
            "message": "GEMINI_API_KEY is not configured",
            "model": model,
            "latency_ms": None,
            "usage": None,
        }
    started = time.perf_counter()
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
        )
        response = client.models.generate_content(
            model=model,
            contents="Reply with exactly: OK",
            config=types.GenerateContentConfig(max_output_tokens=5, temperature=0),
        )
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        text = str(getattr(response, "text", "") or "").strip()
        usage_meta = getattr(response, "usage_metadata", None)
        usage = None
        if usage_meta is not None:
            prompt = getattr(usage_meta, "prompt_token_count", None)
            completion = getattr(usage_meta, "candidates_token_count", None)
            if isinstance(prompt, int) and isinstance(completion, int):
                usage = {
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                    "total_tokens": prompt + completion,
                }
        if not text:
            return {
                "status": "ERROR",
                "code": "EMPTY_PROVIDER_RESPONSE",
                "message": "Provider returned an empty probe response",
                "model": model,
                "latency_ms": latency_ms,
                "usage": usage,
            }
        return {
            "status": "CONNECTED",
            "code": None,
            "message": "Provider connectivity validated",
            "model": model,
            "latency_ms": latency_ms,
            "usage": usage,
        }
    except Exception as exc:
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
        name = type(exc).__name__.lower()
        if status_code in {400, 401, 403} or "permission" in name or "auth" in name:
            return {
                "status": "BLOCKED",
                "code": "PROVIDER_AUTH_ERROR",
                "message": "Provider authentication failed; check GEMINI_API_KEY",
                "model": model,
                "latency_ms": latency_ms,
                "usage": None,
            }
        if status_code == 429 or "resourceexhausted" in name or "ratelimit" in name:
            code = "PROVIDER_QUOTA_OR_RATE_LIMIT"
        elif "timeout" in name:
            code = "PROVIDER_TIMEOUT"
        else:
            code = "PROVIDER_NETWORK_OR_ERROR"
        return {
            "status": "ERROR",
            "code": code,
            "message": "Provider connectivity check failed",
            "model": model,
            "latency_ms": latency_ms,
            "usage": None,
        }


def parse_sse_data_lines(lines: list[str]) -> dict[str, Any] | None:
    """Parse one SSE frame (data lines) into an event payload."""
    data_lines: list[str] = []
    for line in lines:
        if not line or line.startswith(":"):
            continue
        field, separator, value = line.partition(":")
        if separator and value.startswith(" "):
            value = value[1:]
        if field == "data":
            data_lines.append(value)
    if not data_lines:
        return None
    try:
        payload = json.loads("\n".join(data_lines))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("event"), str):
        return None
    return payload


def parse_sse_text(text: str) -> list[dict[str, Any]]:
    """Parse a complete SSE response body into a list of event payloads."""
    events: list[dict[str, Any]] = []
    frame_lines: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line == "":
            payload = parse_sse_data_lines(frame_lines)
            if payload is not None:
                events.append(payload)
            frame_lines = []
        else:
            frame_lines.append(line)
    payload = parse_sse_data_lines(frame_lines)
    if payload is not None:
        events.append(payload)
    return events


@dataclass
class StreamedTurn:
    """One streamed agent turn with its events and timing."""

    events: list[dict[str, Any]] = field(default_factory=list)
    duration_ms: float = 0.0
    status_code: int = 0
    error_code: str | None = None
    error_message: str | None = None


class EvalUserSession:
    """Fresh authenticated evaluation user with its own conversation state."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 120.0,
        max_retries: int = 2,
        retry_base_seconds: float = 1.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, max_retries)
        self.retry_base_seconds = retry_base_seconds
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout_seconds)
        self._bearer_token: str | None = None
        self.user_id: str | None = None
        self.created_via = "unknown"

    def close(self) -> None:
        self._client.close()

    def _headers(self) -> dict[str, str]:
        if self._bearer_token:
            return {"Authorization": f"Bearer {self._bearer_token}"}
        return {}

    def _sleep_for_retry(self, attempt: int, retry_after: float | None) -> None:
        delay = self.retry_base_seconds * (2**attempt)
        if retry_after is not None:
            delay = max(delay, min(retry_after, 65.0))
        time.sleep(delay)

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        retries: int | None = None,
    ) -> Any:
        attempts = (self.max_retries if retries is None else retries) + 1
        last_error: AgentApiError | None = None
        for attempt in range(attempts):
            try:
                response = self._client.request(
                    method,
                    path,
                    json=json_body,
                    headers=self._headers(),
                    timeout=self.timeout_seconds,
                )
            except httpx.TimeoutException:
                last_error = AgentApiError("HTTP_TIMEOUT", "Request timed out", retryable=True)
                if attempt < attempts - 1:
                    self._sleep_for_retry(attempt, None)
                    continue
                raise last_error from None
            except httpx.HTTPError:
                last_error = AgentApiError(
                    "NETWORK_ERROR", "Network request failed", retryable=True
                )
                if attempt < attempts - 1:
                    self._sleep_for_retry(attempt, None)
                    continue
                raise last_error from None

            if response.status_code >= 400:
                code, message, retryable, retry_after = _response_error(response)
                blocked = code in BLOCKED_CODES
                error = AgentApiError(
                    code,
                    message,
                    status=response.status_code,
                    retryable=retryable and not blocked,
                    retry_after=retry_after,
                )
                if error.retryable and attempt < attempts - 1:
                    last_error = error
                    self._sleep_for_retry(attempt, retry_after)
                    continue
                raise error
            if not response.content:
                return None
            return response.json()
        raise last_error or AgentApiError("NETWORK_ERROR", "Request failed")

    def create(self, profile: dict[str, Any], *, default_budget: int = 500) -> dict[str, Any]:
        """Create a fresh evaluation user and profile.

        Uses ``/api/eval/token`` when enabled and falls back to signup when
        the evaluation endpoint is disabled.
        """
        city = str(profile.get("city") or "Bengaluru")
        diet = str(profile.get("diet") or "veg")
        allergens = [str(a) for a in profile.get("allergens", [])]
        budget = int(profile.get("budget") or default_budget)
        payload = {
            "diet": diet,
            "allergens": allergens,
            "city": city,
            "budget": budget,
        }
        try:
            result = self._request("POST", "/api/eval/token", json_body=payload)
            token = str(result["token"])
            self._bearer_token = token
            self.created_via = "eval_token"
            profile_payload = self._request("GET", "/api/profile")
            if isinstance(profile_payload, dict):
                self.user_id = str(profile_payload.get("user_id", "")) or None
                return profile_payload
            return {
                "city": city,
                "diet": diet,
                "allergens": allergens,
                "default_budget_inr": budget,
            }
        except AgentApiError as exc:
            if exc.status != 404 and exc.code != "NOT_FOUND":
                raise

        email = f"eval-live-{uuid.uuid4().hex}@example.com"
        password = f"Eval-{uuid.uuid4().hex}-Pass1"
        signup = {
            "email": email,
            "password": password,
            "profile": {
                "address": city,
                "city": city,
                "diet": diet,
                "allergens": allergens,
                "default_budget_inr": budget,
            },
        }
        result = self._request("POST", "/api/auth/signup", json_body=signup)
        self.created_via = "signup_cookie"
        if isinstance(result, dict):
            self.user_id = str(result.get("user_id", "")) or None
            profile_payload = result.get("profile")
            if isinstance(profile_payload, dict):
                return profile_payload
        return {"city": city, "diet": diet, "allergens": allergens, "default_budget_inr": budget}

    def create_conversation(self) -> str:
        result = self._request("POST", "/api/agent/conversations")
        return str(result["conversation_id"])

    def stream_message(
        self,
        conversation_id: str,
        message: str,
        *,
        client_message_id: str | None = None,
    ) -> StreamedTurn:
        """Stream one user turn over the real SSE endpoint."""
        body: dict[str, Any] = {"message": message}
        if client_message_id is not None:
            body["client_message_id"] = client_message_id
        started = time.perf_counter()
        turn = StreamedTurn()
        try:
            with self._client.stream(
                "POST",
                f"/api/agent/conversations/{conversation_id}/stream",
                json=body,
                headers=self._headers(),
                timeout=self.timeout_seconds,
            ) as response:
                turn.status_code = response.status_code
                if response.status_code >= 400:
                    response.read()
                    code, msg, retryable, retry_after = _response_error(response)
                    turn.error_code = code
                    turn.error_message = msg
                    turn.duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
                    if retryable and code not in BLOCKED_CODES:
                        raise AgentApiError(
                            code,
                            msg,
                            status=response.status_code,
                            retryable=True,
                            retry_after=retry_after,
                        )
                    raise AgentApiError(
                        code,
                        msg,
                        status=response.status_code,
                        retryable=False,
                        retry_after=retry_after,
                    )
                frame_lines: list[str] = []
                for line in response.iter_lines():
                    line = str(line)
                    if line == "":
                        payload = parse_sse_data_lines(frame_lines)
                        if payload is not None:
                            payload["_t_ms"] = round((time.perf_counter() - started) * 1000.0, 2)
                            turn.events.append(payload)
                            if payload.get("event") == "error":
                                data = payload.get("data")
                                if isinstance(data, dict):
                                    turn.error_code = str(data.get("code", "INTERNAL"))
                                    turn.error_message = str(data.get("message", "Request failed"))
                        frame_lines = []
                    else:
                        frame_lines.append(line)
                payload = parse_sse_data_lines(frame_lines)
                if payload is not None:
                    payload["_t_ms"] = round((time.perf_counter() - started) * 1000.0, 2)
                    turn.events.append(payload)
                    if payload.get("event") == "error":
                        data = payload.get("data")
                        if isinstance(data, dict):
                            turn.error_code = str(data.get("code", "INTERNAL"))
                            turn.error_message = str(data.get("message", "Request failed"))
        except httpx.TimeoutException:
            turn.error_code = "HTTP_TIMEOUT"
            turn.error_message = "Stream request timed out"
        except httpx.HTTPError:
            turn.error_code = "NETWORK_ERROR"
            turn.error_message = "Stream request failed"
        finally:
            if not turn.duration_ms:
                turn.duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        if turn.error_code and not turn.error_message:
            turn.error_message = "Stream failed"
        return turn

    def get_orders(self) -> list[dict[str, Any]]:
        result = self._request("GET", "/api/orders")
        return result if isinstance(result, list) else []

    def get_cart(self) -> dict[str, Any]:
        result = self._request("GET", "/api/cart")
        return result if isinstance(result, dict) else {}

    def get_profile(self) -> dict[str, Any]:
        result = self._request("GET", "/api/profile")
        return result if isinstance(result, dict) else {}


def _response_error(response: httpx.Response) -> tuple[str, str, bool, float | None]:
    code = f"HTTP_{response.status_code}"
    message = f"HTTP {response.status_code}"
    details: dict[str, Any] = {}
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            code = str(error.get("code", code))
            message = str(error.get("message", message))
            raw_details = error.get("details")
            if isinstance(raw_details, dict):
                details = raw_details
    retry_after: float | None = None
    header_value = response.headers.get("retry-after")
    if header_value:
        try:
            retry_after = float(header_value)
        except ValueError:
            retry_after = None
    if retry_after is None and isinstance(details.get("retry_after_seconds"), (int, float)):
        retry_after = float(details["retry_after_seconds"])
    retryable = response.status_code in RETRYABLE_STATUS or code in {
        "RATE_LIMITED",
        "LLM_RATE_LIMITED",
    }
    return code, message, retryable, retry_after


def check_server_ready(client: EvalUserSession) -> dict[str, Any]:
    """Check backend liveness and database readiness."""
    try:
        health = client._client.get("/healthz", timeout=5.0)
        ready = client._client.get("/readyz", timeout=10.0)
    except httpx.HTTPError:
        return {
            "status": "ERROR",
            "code": "EVAL_SERVER_UNAVAILABLE",
            "message": "Backend is not reachable",
            "health_status": None,
            "ready_status": None,
        }
    return {
        "status": "CONNECTED"
        if health.status_code == 200 and ready.status_code == 200
        else "ERROR",
        "code": None
        if health.status_code == 200 and ready.status_code == 200
        else "EVAL_SERVER_NOT_READY",
        "message": "Backend ready" if ready.status_code == 200 else "Backend not ready",
        "health_status": health.status_code,
        "ready_status": ready.status_code,
    }
