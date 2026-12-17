"""Google Gemini API client wrapper with structured Pydantic outputs, retries, and model fallback."""

from __future__ import annotations

import json
import time
from typing import TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.config import settings

T = TypeVar("T", bound=BaseModel)

FALLBACK_MODELS = (
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-4-hydrogen",
    "gemini-3.5-flash-lite",
)


class GeminiClientError(RuntimeError):
    """Raised when a Gemini API call fails after retries or due to invalid configuration."""


class GeminiStructuredClient:
    """Thread-safe wrapper around the Google GenAI SDK for structured agent outputs."""

    def __init__(self, api_key: str | None = None) -> None:
        key = (api_key or settings.gemini_api_key).strip()
        if not key or key == "your_gemini_api_key_here":
            raise GeminiClientError(
                "GEMINI_API_KEY is missing or unset. Add your key to backend/.env."
            )
        self._client = genai.Client(api_key=key)

    def generate_structured(
        self,
        *,
        prompt: str,
        system_instruction: str,
        response_schema: type[T],
        model: str | None = None,
        max_retries: int = 2,
    ) -> T:
        """Call Gemini and validate the response against a Pydantic model, with fallback."""
        primary_model = model or settings.gemini_model
        candidate_models = [primary_model] + [
            m for m in FALLBACK_MODELS if m != primary_model
        ]

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=response_schema,
        )

        last_error: Exception | None = None

        for candidate in candidate_models:
            for attempt in range(1, max_retries + 1):
                try:
                    response = self._client.models.generate_content(
                        model=candidate,
                        contents=prompt,
                        config=config,
                    )

                    if getattr(response, "parsed", None) is not None:
                        parsed = response.parsed
                        if isinstance(parsed, response_schema):
                            return parsed
                        return response_schema.model_validate(parsed)

                    raw_text = (response.text or "").strip()
                    if not raw_text:
                        raise GeminiClientError("Gemini returned an empty response.")

                    return response_schema.model_validate_json(raw_text)

                except genai_errors.APIError as exc:
                    last_error = exc
                    status_code = getattr(exc, "code", None)
                    if status_code in (400, 401, 403):
                        raise GeminiClientError(
                            f"Gemini API error ({status_code}): {exc.message or exc}"
                        ) from exc
                    if status_code == 404:
                        break
                except (ValidationError, json.JSONDecodeError, GeminiClientError) as exc:
                    last_error = exc
                except Exception as exc:  # noqa: BLE001
                    last_error = exc

                if attempt < max_retries:
                    time.sleep(1.5 * attempt)

        raise GeminiClientError(
            f"Gemini call failed across fallback models: {last_error}"
        ) from last_error