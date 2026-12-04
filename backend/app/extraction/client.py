"""LLM client interface for field extraction, and its Anthropic implementation.

The rest of the app depends only on `ExtractionClient`; tests use a fake and never
need an API key or network access.
"""

from __future__ import annotations

import base64
import logging
import time
from typing import Any, Protocol

import anthropic
import pydantic

from app.extraction.prompt import SYSTEM_PROMPT, USER_INSTRUCTION
from app.extraction.schema import RawExtraction

logger = logging.getLogger(__name__)


class ExtractionError(Exception):
    """The model call failed or returned unusable output. `reason` is safe to log."""

    def __init__(self, reason: str, *, status_code: int = 502) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code


class ExtractionClient(Protocol):
    def extract(self, pdf_bytes: bytes) -> Any:
        """Return the raw structured output (a dict matching RawExtraction)."""
        ...


class AnthropicExtractionClient:
    def __init__(self, *, api_key: str, model: str, timeout_seconds: float) -> None:
        self.model = model
        # One retry at most, so a request is bounded at roughly 2x the timeout.
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout_seconds, max_retries=1)

    def _thinking_kwargs(self) -> dict[str, Any]:
        # Thinking off. Claude Sonnet 5.5 rejects {"type": "disabled"}; "between_tools"
        # is its thinking-off mode. Other models: leave the parameter out.
        if self.model.startswith("claude-sonnet-5-5"):
            return {"thinking": {"type": "between_tools"}}
        return {}

    def extract(self, pdf_bytes: bytes) -> dict[str, Any]:
        document = {
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": "application/pdf",
                "data": base64.standard_b64encode(pdf_bytes).decode("ascii"),
            },
        }
        started = time.monotonic()
        try:
            # Structured output instead of a forced tool call: Claude Sonnet 5.5 rejects
            # forced tool_choice, and output_format guarantees schema-valid JSON.
            response = self._client.messages.parse(
                model=self.model,
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": [document, {"type": "text", "text": USER_INSTRUCTION}]}],
                output_format=RawExtraction,
                **self._thinking_kwargs(),
            )
        except anthropic.APITimeoutError:
            raise ExtractionError("model request timed out", status_code=504) from None
        except anthropic.AuthenticationError:
            raise ExtractionError("model API key was rejected", status_code=503) from None
        except anthropic.RateLimitError:
            raise ExtractionError("model API rate limit reached", status_code=503) from None
        except anthropic.APIStatusError as exc:
            raise ExtractionError(f"model API returned HTTP {exc.status_code}") from None
        except anthropic.APIConnectionError:
            raise ExtractionError("could not reach the model API") from None
        except (pydantic.ValidationError, ValueError):
            raise ExtractionError("model output did not match the schema") from None

        logger.info(
            "extraction call model=%s stop_reason=%s input_tokens=%s output_tokens=%s seconds=%.1f",
            self.model,
            response.stop_reason,
            response.usage.input_tokens,
            response.usage.output_tokens,
            time.monotonic() - started,
        )
        if response.stop_reason == "refusal":
            raise ExtractionError("model declined to process the document")
        if response.stop_reason == "max_tokens":
            raise ExtractionError("model output was truncated")
        parsed = response.parsed_output
        if parsed is None:
            raise ExtractionError("model returned no structured output")
        return parsed.model_dump()
