"""The language model, as a replaceable service.

Purpose
-------
Everything that knows how a language model is called lives here, behind one
small interface: an LLMProvider takes a prompt and a Pydantic schema and
returns an answer that fits the schema, with the model's name, the prompt's
version and how long it took. Domain code (summaries now, roadmaps and
questions later) depends only on that interface, so the model behind it can
be swapped: Ollama on this machine today, a stand-in in the tests, a hosted
service one day, without touching domain logic.

The implementation talks to Ollama (https://ollama.com), which serves open
models locally. Decision record 08 explains the choice of model and every
setting below.
"""

import base64
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Generic, Protocol, TypeVar

import httpx2
from pydantic import BaseModel, ValidationError

from app.config import settings

# The longest answer a request may produce, in tokens. Every schema bounds
# its lists too: a model asked for structured output without limits can
# keep writing until the context is full.
REPLY_TOKENS = 2048

# A fixed seed with temperature 0 makes the same request give the same answer.
SEED = 7

# A retry after an invalid answer samples with a little randomness: at
# temperature 0 the model would simply repeat the same mistake.
RETRY_TEMPERATURE = 0.3

T = TypeVar("T", bound=BaseModel)
V = TypeVar("V")

# The longest transcription of one page, in tokens. The densest textbook page
# tried took about 1,000; a page that needs more is cut off, and then fails
# its check against the PDF's text, as a shortened page should.
TRANSCRIPTION_TOKENS = 4096

# One piece of writing at a time in this process: a document's summary or an
# environment's. The model serves one request at a time well on one machine,
# and work arriving together then queues instead of competing for memory.
ONE_AT_A_TIME = threading.Lock()


# How Ollama says it stopped a model that kept repeating itself.
REPEATING = "repeat limit"


class LLMError(Exception):
    """The language model could not produce an answer. The message says why,
    in words a user can act on."""


class UnusableAnswer(LLMError):
    """The model answered every time it was asked, but nothing usable came
    back: it kept repeating itself, or its answers did not have the expected
    form. That is about what it was asked, not about the model being
    unavailable, so the caller may set that one thing aside and go on."""


class TooLong(UnusableAnswer):
    """What the model was given filled its context, leaving too little room
    for the answer, which was cut off. Asking again cannot help, so it is
    not asked again; the caller may give it less at a time."""


# Letters and spaces, read about four to a token; anything else, a digit or a
# symbol, the tokenizer splits off one by one.
_WORDS = re.compile(r"[^\W\d_]|\s")


def estimated_tokens(text: str) -> int:
    """About how many tokens the model reads the text as: one for every four
    letters or spaces, and one for every digit and every other character.
    Four characters a token, the usual rule, holds for prose but undercounts
    maths by a third, which filled the context of a combinatorics book's
    sections and cut every answer off (decision record 38); this came within
    3% of the model's own count on them."""
    words = len(_WORDS.findall(text))
    return words // 4 + (len(text) - words) + 1


@dataclass(frozen=True)
class Prompt:
    """A rendered prompt and the template version it came from."""

    name: str  # e.g. "document_summary"
    version: str  # e.g. "v1"
    system: str
    user: str

    @property
    def id(self) -> str:
        return f"{self.name}/{self.version}"


@dataclass(frozen=True)
class Generated(Generic[V]):
    """An answer and what produced it, so anything generated can be traced."""

    value: V
    model: str
    prompt_version: str
    seconds: float


class LLMProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    def generate_structured(self, prompt: Prompt, schema: type[T]) -> Generated[T]:
        """An answer to the prompt that validates against the schema, or an
        LLMError."""
        ...

    def transcribe(
        self, prompt: Prompt, image: bytes, again: bool = False
    ) -> Generated[str]:
        """The model's plain-text answer to the prompt about the image, a PNG,
        or an LLMError. Never constrained to JSON: LaTeX inside JSON strings
        came back damaged (decision record 24). again asks a second time for
        an answer that may differ, as a retry after a bad answer does."""
        ...

    def reader(self) -> "LLMProvider":
        """The provider that reads a page's text and maths from its image
        (decision record 36): a model of its own, or this one."""
        ...

    def check(self) -> str | None:
        """None if the model is ready to use, otherwise the reason it is not."""
        ...


class OllamaProvider:
    """The LLMProvider used in production, talking to Ollama's HTTP API.

    Each request sends the schema as Ollama's format, so the model's output is
    constrained to valid JSON of that shape as it is generated, and the answer
    is validated again on arrival. Connection failures, timeouts, server
    errors and invalid answers are retried, with a pause between attempts; a
    model that is not downloaded is reported at once, since retrying cannot
    fix it. page_model, if given, reads pages (reader()), on the same Ollama.
    """

    def __init__(
        self,
        base_url: str,
        model: str,
        context_tokens: int,
        timeout_seconds: float,
        max_retries: int,
        transport: httpx2.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        page_model: str | None = None,
    ):
        self._base_url = base_url
        self._model = model
        self._context_tokens = context_tokens
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._sleep = sleep
        self._client = httpx2.Client(
            base_url=base_url,
            timeout=httpx2.Timeout(timeout_seconds, connect=5.0),
            transport=transport,
        )
        self._reader: OllamaProvider = self
        if page_model and page_model != model:
            self._reader = OllamaProvider(
                base_url,
                page_model,
                context_tokens,
                timeout_seconds,
                max_retries,
                transport,
                sleep,
            )

    def reader(self) -> "OllamaProvider":
        return self._reader

    @property
    def model_name(self) -> str:
        return self._model

    def _body(self, prompt: Prompt, schema: type[BaseModel], bad_answers: int) -> dict:
        return {
            "model": self._model,
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ],
            "format": schema.model_json_schema(),
            "stream": False,
            # Reasoning models would otherwise think aloud first, at length;
            # models without the switch ignore it.
            "think": False,
            "options": {
                "temperature": RETRY_TEMPERATURE if bad_answers else 0,
                "seed": SEED + bad_answers,
                "num_ctx": self._context_tokens,
                "num_predict": REPLY_TOKENS,
            },
        }

    def generate_structured(self, prompt: Prompt, schema: type[T]) -> Generated[T]:
        def read(content: str) -> T:
            return schema.model_validate_json(content)

        return self._ask(
            prompt,
            lambda bad: self._body(prompt, schema, bad),
            read,
            "The language model's answer did not have the expected form.",
        )

    def transcribe(
        self, prompt: Prompt, image: bytes, again: bool = False
    ) -> Generated[str]:
        def body(bad_answers: int) -> dict:
            bad_answers += 1 if again else 0
            return {
                "model": self._model,
                "messages": [
                    {"role": "system", "content": prompt.system},
                    {
                        "role": "user",
                        "content": prompt.user,
                        "images": [base64.b64encode(image).decode("ascii")],
                    },
                ],
                "stream": False,
                "think": False,
                "options": {
                    "temperature": RETRY_TEMPERATURE if bad_answers else 0,
                    "seed": SEED + bad_answers,
                    "num_ctx": self._context_tokens,
                    "num_predict": TRANSCRIPTION_TOKENS,
                },
            }

        def read(content: str) -> str:
            if not content.strip():
                raise ValueError("empty")
            return content

        return self._ask(prompt, body, read, "The language model's answer was empty.")

    def _ask(
        self,
        prompt: Prompt,
        body: Callable[[int], dict],
        read: Callable[[str], V],
        invalid: str,
    ) -> Generated[V]:
        """Send the request body (given how many invalid answers came back so
        far) and read the answer's content, retrying as the class describes.
        invalid is the reason given when every answer could not be read."""
        started = time.perf_counter()
        bad_answers = 0
        problem = LLMError("The language model could not be used.")
        for attempt in range(self._max_retries + 1):
            if attempt:
                self._sleep(float(2 ** (attempt - 1)))  # 1 s, then 2 s, then 4 s
            try:
                response = self._client.post("/api/chat", json=body(bad_answers))
            except httpx2.ConnectError:
                problem = LLMError(
                    f"Could not reach Ollama at {self._base_url}. Is it running? "
                    "Start it with: brew services start ollama"
                )
                continue
            except httpx2.TimeoutException:
                problem = LLMError(
                    "The language model did not answer within "
                    f"{self._timeout_seconds:g} seconds."
                )
                continue
            if response.status_code == 404:
                raise LLMError(
                    f"The model {self._model} is not downloaded. "
                    f"Run: ollama pull {self._model}"
                )
            if response.status_code >= 500:
                # Ollama stops a model that repeats itself. At temperature 0
                # the same request repeats the same loop, so it is asked
                # again as after an invalid answer (decision record 29).
                if REPEATING in _error(response):
                    bad_answers += 1
                    problem = UnusableAnswer("The model kept repeating itself.")
                else:
                    problem = LLMError(
                        f"Ollama failed ({response.status_code}): {_error(response)}"
                    )
                continue
            if response.status_code >= 400:
                raise LLMError(f"Ollama refused the request: {_error(response)}")
            if self._context_full(response):
                raise TooLong(
                    "The text given filled the model's context, leaving too "
                    "little room for its answer."
                )
            try:
                value = read(response.json()["message"]["content"])
            except (KeyError, ValueError, ValidationError):
                bad_answers += 1
                problem = UnusableAnswer(invalid)
                continue
            return Generated(
                value=value,
                model=self._model,
                prompt_version=prompt.id,
                seconds=time.perf_counter() - started,
            )
        raise problem

    def _context_full(self, response: httpx2.Response) -> bool:
        """Whether the answer stopped because the context was full: Ollama
        says it stopped for length, and what it read and wrote fill it."""
        try:
            data = response.json()
            used = int(data.get("prompt_eval_count", 0)) + int(
                data.get("eval_count", 0)
            )
            return data.get("done_reason") == "length" and used >= self._context_tokens
        except (ValueError, TypeError, AttributeError):
            return False

    def check(self) -> str | None:
        try:
            response = self._client.get("/api/tags", timeout=5.0)
            names = {model["name"] for model in response.json()["models"]}
        except (httpx2.HTTPError, ValueError, KeyError):
            return f"Ollama is not reachable at {self._base_url}."
        for model in dict.fromkeys([self._model, self._reader.model_name]):
            if model not in names:
                return f"The model {model} is not downloaded."
        return None


def _error(response: httpx2.Response) -> str:
    """Ollama's own error message, or the raw text if it sent none."""
    try:
        return str(response.json()["error"])
    except (ValueError, KeyError, TypeError):
        return response.text[:200]


@lru_cache
def default_provider() -> OllamaProvider:
    """The one provider per process, built from the settings."""
    return OllamaProvider(
        settings.llm_base_url,
        settings.llm_model,
        settings.llm_context_tokens,
        settings.llm_timeout_seconds,
        settings.llm_max_retries,
        page_model=settings.page_model,
    )
