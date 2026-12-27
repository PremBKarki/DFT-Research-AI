"""Connection to AI language models.

Pages and agents only use `Provider`, so another service can be supported by writing
one class with the same methods and adding it to `_PROVIDERS`.
"""

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property
from importlib import import_module
from threading import Thread
from typing import Protocol

from pydantic import BaseModel, ValidationError

from core.config import Settings

log = logging.getLogger("dft.llm")

MAX_OUTPUT_TOKENS = 64_000


class LLMError(Exception):
    """A problem described in words that can be shown to the user."""


@dataclass(frozen=True)
class Completion:
    """Details of a finished answer. Always the last item of a stream."""

    model: str
    input_tokens: int
    output_tokens: int
    truncated: bool


class Provider(Protocol):
    def stream(self, system: str, messages: list[dict]) -> Iterator[str | Completion]:
        """Yield the answer in pieces, then one Completion. Raises LLMError."""

    def extract[T: BaseModel](
        self, system: str, text: str, form: type[T]
    ) -> tuple[T, Completion]:
        """Fill in a form from a text. Raises LLMError."""

    def check(self) -> str:
        """Test the connection without using tokens; return the model's name."""


class ClaudeProvider:
    def __init__(self, settings: Settings) -> None:
        if not settings.has_api_key:
            raise LLMError("No Claude API key is set.")
        self._model = settings.claude_model
        self._key = settings.anthropic_api_key

    @cached_property
    def _client(self):
        # Loading this package takes seconds, so pages must not wait for it.
        import anthropic

        return anthropic.Anthropic(api_key=self._key)

    def _request(self, system: str, messages: list[dict], **extra):
        options = {}
        if "haiku" not in self._model:
            # If a safety filter wrongly declines a question, the API retries it on
            # the fallback model Anthropic recommends. Haiku does not support this.
            options = {
                "betas": ["server-side-fallback-2026-07-01"],
                "fallbacks": "default",
            }
        return self._client.beta.messages.stream(
            model=self._model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=system,
            messages=messages,
            output_config={"effort": "medium"},
            **options,
            **extra,
        )

    def stream(self, system: str, messages: list[dict]) -> Iterator[str | Completion]:
        # The cache makes follow-up questions cheaper.
        try:
            with self._request(
                system, messages, cache_control={"type": "ephemeral"}
            ) as stream:
                yield from stream.text_stream
                message = stream.get_final_message()
        except _errors() as error:
            raise _explain(error) from error

        yield _completion(message)

    def extract[T: BaseModel](
        self, system: str, text: str, form: type[T]
    ) -> tuple[T, Completion]:
        failed = LLMError("Claude did not return usable data. Please try again.")
        try:
            with self._request(
                system, [{"role": "user", "content": text}], output_format=form
            ) as stream:
                message = stream.get_final_message()
        except _errors() as error:
            raise _explain(error) from error
        except (ValidationError, ValueError) as error:  # cut short or malformed
            log.error("Extraction failed: %s", type(error).__name__)
            raise failed from error
        info = _completion(message)
        if message.stop_reason != "end_turn" or message.parsed_output is None:
            log.error("Extraction stopped: %s", message.stop_reason)
            raise failed
        return message.parsed_output, info

    def check(self) -> str:
        try:
            return self._client.models.retrieve(self._model).display_name
        except _errors() as error:
            raise _explain(error) from error


def _completion(message) -> Completion:
    """Summarize a finished message, or raise LLMError if Claude declined."""
    if message.stop_reason == "refusal":
        log.warning("Claude declined a request (id %s)", message.id)
        raise LLMError("Claude declined this request. Try rephrasing it.")
    usage = message.usage
    return Completion(
        model=message.model,
        input_tokens=usage.input_tokens
        + (usage.cache_creation_input_tokens or 0)
        + (usage.cache_read_input_tokens or 0),
        output_tokens=usage.output_tokens,
        truncated=message.stop_reason != "end_turn",
    )


def _errors() -> tuple[type[Exception], ...]:
    import anthropic
    import httpx2

    return anthropic.APIError, httpx2.HTTPError


def _explain(error: Exception) -> LLMError:
    """Log technical details and return a message the user can act on."""
    import anthropic
    import httpx2

    log.error(
        "Claude API error: %s, status %s, request %s",
        type(error).__name__,
        getattr(error, "status_code", None),
        getattr(error, "request_id", None),
    )
    match error:
        case anthropic.AuthenticationError():
            text = "The API key was not accepted. Check ANTHROPIC_API_KEY in .env."
        case anthropic.PermissionDeniedError():
            text = "This API key is not allowed to use the selected model."
        case anthropic.NotFoundError():
            text = "The model was not found. Check CLAUDE_MODEL in .env."
        case anthropic.RateLimitError():
            text = "Too many requests, or a usage limit was reached. Try again later."
        case anthropic.APIStatusError() if error.status_code < 500:
            # For example, an account without credit.
            text = f"Claude could not process the request: {error.message}"
        case anthropic.APIConnectionError() | httpx2.HTTPError():
            text = "Could not reach Claude. Check your internet connection."
        case _:
            text = "Claude is temporarily unavailable. Try again in a few minutes."
    return LLMError(text)


def _ollama(settings: Settings) -> Provider:
    from core.ollama import OllamaProvider  # it needs this module

    return OllamaProvider(settings)


_PROVIDERS = {"claude": ClaudeProvider, "ollama": _ollama}


def warm_up() -> None:
    """Load the Claude package in the background, so that the first answer starts sooner."""
    Thread(target=import_module, args=("anthropic",), daemon=True).start()


def get_provider(settings: Settings) -> Provider:
    """Return the provider chosen by LLM_PROVIDER in .env."""
    if settings.demo:
        raise LLMError("AI answers are switched off in this demo.")
    if settings.llm_provider not in _PROVIDERS:
        raise LLMError(
            f'"{settings.llm_provider}" is not supported. '
            f"Set LLM_PROVIDER to one of: {', '.join(_PROVIDERS)}."
        )
    return _PROVIDERS[settings.llm_provider](settings)
