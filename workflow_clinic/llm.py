from __future__ import annotations

import json
import os
from urllib.parse import urlparse
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable


Transport = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass(slots=True)
class OpenAIChatClient:
    api_key: str
    model: str = "gpt-4o-mini"
    endpoint: str = "https://api.openai.com/v1/chat/completions"
    timeout_seconds: int = 60
    transport: Transport | None = None

    def generate_json(
        self,
        *,
        schema_name: str,
        schema: dict[str, Any],
        developer_prompt: str,
        user_prompt: str,
    ) -> dict[str, Any]:
        primary_payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": developer_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                },
            },
        }

        try:
            response = self._send(primary_payload)
            content = extract_message_content(response)
            return json.loads(content)
        except (RuntimeError, ValueError):
            fallback_payload = {
                "model": self.model,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            f"{developer_prompt}\n\n"
                            "Return only valid JSON. Do not wrap it in markdown fences."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"{user_prompt}\n\n"
                            "Required JSON schema:\n"
                            f"{json.dumps(schema, indent=2)}"
                        ),
                    },
                ],
            }
            response = self._send(fallback_payload)
            content = extract_message_content(response)
            return parse_json_object_from_text(content)

    def _send(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.transport is not None:
            return self.transport(payload)
        return self._http_transport(payload)

    def _http_transport(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:  # pragma: no cover - network boundary
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"OpenAI API request failed: {exc.code} {body}") from exc


def build_openai_client_from_env() -> OpenAIChatClient | None:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    endpoint = normalize_openai_endpoint(
        os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1/chat/completions")
    )
    timeout_seconds = int(os.getenv("OPENAI_TIMEOUT_SECONDS", "180"))
    return OpenAIChatClient(
        api_key=api_key,
        model=model,
        endpoint=endpoint,
        timeout_seconds=timeout_seconds,
    )


def normalize_openai_endpoint(value: str) -> str:
    trimmed = value.strip().rstrip("/")
    if not trimmed:
        return "https://api.openai.com/v1/chat/completions"

    parsed = urlparse(trimmed)
    path = parsed.path.rstrip("/")
    if path.endswith("/chat/completions"):
        return trimmed
    if path.endswith("/v1"):
        return f"{trimmed}/chat/completions"
    if path == "":
        return f"{trimmed}/v1/chat/completions"
    return trimmed


def extract_message_content(response: dict[str, Any]) -> str:
    content = response["choices"][0]["message"]["content"]
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        text_chunks: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                text_chunks.append(str(item.get("text", "")))
        if text_chunks:
            return "".join(text_chunks)
    raise ValueError("Model response content was not textual.")


def parse_json_object_from_text(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = strip_markdown_fence(stripped)

    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise
        parsed = json.loads(stripped[start : end + 1])

    if not isinstance(parsed, dict):
        raise ValueError("Model output was valid JSON but not an object.")
    return parsed


def strip_markdown_fence(text: str) -> str:
    lines = text.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()
