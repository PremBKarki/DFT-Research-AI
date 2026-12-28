"""Free AI on this computer, through the program Ollama. No key, and no data leaves the computer.

The models are much smaller than Claude: slower on a laptop, and wrong more often.
"""

import json
import logging
from collections.abc import Iterator
from contextlib import closing, contextmanager

import httpx2
from pydantic import BaseModel, ValidationError

from core.config import Settings
from core.llm import Completion, LLMError

log = logging.getLogger("dft.llm")

MAX_ANSWER = 2048  # tokens
MAX_THINKING = 2048  # tokens; some models think in words before they answer
CONTEXTS = (8192, 16384)  # tokens of question and answer; more needs too much memory
_CHARACTERS = 2.5  # per token, a careful guess for text with many numbers
# A laptop can need minutes before the first word, also because it answers one request at a time.
_TIMEOUT = httpx2.Timeout(1800, connect=5)


class _Direct(BaseModel):
    """A form with one field. Filling in a form makes a thinking model answer at once."""

    answer: str


class OllamaProvider:
    def __init__(self, settings: Settings) -> None:
        self._model = settings.ollama_model
        self._url = settings.ollama_url

    def stream(self, system: str, messages: list[dict]) -> Iterator[str | Completion]:
        yield from self._chat(system, messages)

    def extract[T: BaseModel](
        self, system: str, text: str, form: type[T]
    ) -> tuple[T, Completion]:
        *parts, info = self._chat(
            system, [{"role": "user", "content": text}], format=form.model_json_schema()
        )
        try:
            return form.model_validate_json("".join(parts)), info
        except ValidationError as error:
            log.error("Extraction failed: ValidationError")
            raise LLMError("The free AI did not return usable data. Please try again.") from error

    def check(self) -> str:
        with self._request("GET", "/api/tags") as response:
            models = json.loads(response.read())["models"]
        wanted = self._model if ":" in self._model else f"{self._model}:latest"
        if wanted not in [model["name"] for model in models]:
            raise self._missing()
        return self._model

    def download(self) -> Iterator[float]:
        """Download the model; yield the finished share from 0 to 1. Can be continued later."""
        for part in self._lines("/api/pull", {"model": self._model}):
            if part.get("total"):
                yield min(part.get("completed", 0) / part["total"], 1.0)

    def _chat(self, system: str, messages: list[dict], **extra) -> Iterator[str | Completion]:
        # Ollama would silently cut a text that is too long, and the answer would be wrong.
        letters = len(system) + sum(len(message["content"]) for message in messages)
        # A form (format) makes the model answer directly, without thinking.
        thinks = "format" not in extra and self._thinks()
        limit = MAX_ANSWER + (MAX_THINKING if thinks else 0)
        needed = letters / _CHARACTERS + limit
        context = next((size for size in CONTEXTS if needed <= size), None)
        if context is None:
            raise LLMError("This text is too long for the free AI on this computer. Use less data "
                           "or a shorter text, or start a new conversation.")
        body = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, *messages],
            "think": False,  # shorter, but qwen3:4b still thinks and ends that part with </think>
            "options": {"num_ctx": context, "num_predict": limit, "temperature": 0.2},
            **extra,
        }
        last: dict = {}
        hidden = "" if thinks else None  # text that may be thinking; None once the answer began
        with closing(self._lines("/api/chat", body)) as lines:
            for count, part in enumerate(lines, start=1):  # about one token each
                text = (part.get("message") or {}).get("content") or ""
                if hidden is not None:
                    hidden += text
                    _, end, text = hidden.partition("</think>")
                    text = text.lstrip()
                    if end and text:
                        hidden = None
                    elif not end and count >= MAX_THINKING and not part.get("done"):
                        break  # open questions can make a small model think without end
                if text:
                    yield text
                last = part
            else:
                count = 0
        if count:
            log.warning("Ollama: stopped thinking after %s tokens, asked for a direct answer", count)
            yield from self._answer_directly(system, messages)
            return
        if not last.get("done"):
            raise LLMError("The free AI stopped before the end of its answer. Please try again.")
        if hidden is not None:  # no answer after the thinking, or no thinking at all
            if last.get("done_reason") == "length" or "</think>" in hidden:
                raise LLMError("The free AI did not reach an answer. Ask a shorter or simpler "
                               "question, or try again.")
            yield hidden
        yield Completion(self._model, last.get("prompt_eval_count", 0), last.get("eval_count", 0),
                         truncated=last.get("done_reason") == "length")

    def _answer_directly(self, system: str, messages: list[dict]) -> Iterator[str | Completion]:
        *parts, info = self._chat(system, messages, format=_Direct.model_json_schema())
        try:
            text = _Direct.model_validate_json("".join(parts)).answer.strip()
        except ValidationError:
            text = ""
        if not text:
            raise LLMError("The free AI did not reach an answer. Ask a shorter or simpler "
                           "question, or try again.")
        # In JSON, LaTeX such as \frac needs two backslashes. With one, \f becomes a control sign.
        for sign, letter in (("\t", "t"), ("\f", "f"), ("\b", "b"), ("\r", "r")):
            text = text.replace(sign, "\\" + letter)
        yield text
        yield info

    def _thinks(self) -> bool:
        with self._request("POST", "/api/show", {"model": self._model}) as response:
            return "thinking" in json.loads(response.read()).get("capabilities", [])

    def _lines(self, path: str, body: dict) -> Iterator[dict]:
        with self._request("POST", path, body) as response:
            for line in filter(None, response.iter_lines()):
                part = json.loads(line)
                if part.get("error"):
                    log.error("Ollama: %s", part["error"])
                    raise LLMError(f"The free AI reported a problem: {part['error']}")
                yield part

    @contextmanager
    def _request(self, method: str, path: str, body: dict | None = None):
        try:
            with httpx2.stream(method, self._url + path, json=body, timeout=_TIMEOUT,
                               trust_env=False) as response:
                if response.status_code == 404:
                    raise self._missing()
                if not response.is_success:
                    response.read()
                    log.error("Ollama: status %s, %s", response.status_code, response.text[:300])
                    raise LLMError("The free AI could not answer. Close other programs to free "
                                   "memory, then try again.")
                yield response
        except httpx2.ConnectError as error:
            raise LLMError("The free AI is not running. Install or start Ollama; Settings shows "
                           "the steps.") from error
        except (httpx2.HTTPError, ValueError, KeyError) as error:
            log.error("Ollama: %s", type(error).__name__)
            raise LLMError("The connection to the free AI was interrupted. Try again.") from error

    def _missing(self) -> LLMError:
        return LLMError(f"The model {self._model} is not downloaded yet. Download it in Settings.")
