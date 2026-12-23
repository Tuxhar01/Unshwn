"""Opt-in Groq vision transport for the private, fictional workflows."""

import asyncio
import json
import os
from base64 import b64encode
from collections.abc import Mapping
from copy import deepcopy

from app.contracts import Post

from .failures import ProviderError
from .ocr import OcrResult
from .proposals import Rejection
from .providers import (
    GROQ_MAX_IMAGES,
    OUTPUT_TOKENS,
    StructuredProvider,
    check_timeout,
    post_text,
)

GROQ_MODEL = "qwen/qwen3.8-27b"
MAX_IMAGES = GROQ_MAX_IMAGES
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"


def strict_schema(schema: dict) -> dict:
    # Both wire schemas have a nullable box. Strict mode needs an explicit null.
    # Keep constraints outside the supported subset in the local Pydantic models.
    result = deepcopy(schema)
    for obj in (result, *result.get("$defs", {}).values()):
        obj["required"] = list(obj["properties"])
        obj["additionalProperties"] = False
        for prop in obj["properties"].values():
            for key in (
                "default",
                "pattern",
                "minItems",
                "minimum",
                "maximum",
                "exclusiveMinimum",
                "exclusiveMaximum",
            ):
                prop.pop(key, None)
    return result


def groq_options(instruction: str, schema: dict) -> tuple[str, dict]:
    """Use the same wire settings for benchmark fingerprints and actual requests."""
    return instruction.replace("Omit box", "Set box to null"), {
        "max_completion_tokens": OUTPUT_TOKENS,
        "reasoning_effort": "none",
        "stream": False,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": schema["title"],
                "strict": True,
                "schema": strict_schema(schema),
            },
        },
    }


class GroqProvider(StructuredProvider):
    name = "groq"
    model = GROQ_MODEL

    def __init__(self, settings: Mapping[str, str | None] = os.environ) -> None:
        if settings.get("UNSHWN_ENABLE_LIVE_GROQ") != "1":
            raise ProviderError("live_disabled")
        self._key = (settings.get("GROQ_API_KEY") or "").strip()
        if not self._key or settings.get("GROQ_MODEL", GROQ_MODEL) != self.model:
            raise ProviderError("missing_configuration")

    async def _post(self, body: bytes, seconds: float) -> dict:
        import httpx2

        # One wall-clock deadline covers all network phases. No redirects or retries.
        async with (
            asyncio.timeout(seconds),
            httpx2.AsyncClient(
                timeout=seconds, trust_env=False, follow_redirects=False
            ) as client,
        ):
            response = await client.post(
                ENDPOINT,
                headers={
                    "Authorization": f"Bearer {self._key}",
                    "Content-Type": "application/json",
                },
                content=body,
            )
            response.raise_for_status()
            return response.json()

    def generate(
        self,
        inputs: list[tuple[Post, bytes, OcrResult]],
        *,
        instruction: str,
        schema: dict,
        timeout_ms: int,
    ) -> str:
        check_timeout(timeout_ms)
        if not 1 <= len(inputs) <= MAX_IMAGES:
            raise ProviderError("provider_failed", "image_limit")
        parts = []
        for post, png, ocr in inputs:
            uri = "data:image/png;base64," + b64encode(png).decode("ascii")
            parts.extend(
                [
                    {"type": "text", "text": post_text(post, ocr)},
                    {"type": "image_url", "image_url": {"url": uri}},
                ]
            )
        instruction, options = groq_options(instruction, schema)
        body = json.dumps(
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": instruction},
                    {"role": "user", "content": parts},
                ],
                **options,
            },
            ensure_ascii=False,
        ).encode()
        if len(body) > 20_000_000:
            raise ProviderError("provider_failed", "body_limit")

        import httpx2

        try:
            result = asyncio.run(self._post(body, timeout_ms / 1000))
        except (httpx2.HTTPError, OSError, ValueError, RuntimeError) as exc:
            raise ProviderError.from_sdk(exc) from None
        if not isinstance(result, dict) or result.get("model") != self.model:
            raise ProviderError("provider_failed", "unexpected_model")
        choices = result.get("choices")
        if (
            not isinstance(choices, list)
            or len(choices) != 1
            or not isinstance(choices[0], dict)
        ):
            raise ProviderError("provider_failed", "missing_candidates")
        finish = choices[0].get("finish_reason")
        if finish != "stop":
            reason = "max_tokens" if finish == "length" else "incomplete_response"
            raise ProviderError("provider_failed", reason)
        message = choices[0].get("message")
        if (
            not isinstance(message, dict)
            or message.get("refusal")
            or message.get("tool_calls")
            or not isinstance(message.get("content"), str)
            or not message["content"].strip()
        ):
            raise Rejection("malformed_response", "$", "missing_or_mixed_text")
        return message["content"]
