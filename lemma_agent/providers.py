"""Where the text comes from: a model, a person or program, or a recording.

A provider holds one append-only conversation. ``send`` adds a user turn and
returns the text of the answer.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol

ANTHROPIC_MODEL = "claude-opus-5-6"
MAX_TOKENS = 64000
# An overloaded server or a rate limit. A lost connection is treated in the same way.
BUSY = {429, 500, 502, 503, 504}
# The waits, in seconds, before a request is repeated.
WAITS = (5, 15, 30, 60, 120, 300, 300, 300)


class ProviderError(RuntimeError):
    """There is no usable answer. This is never a verdict on the design."""


class Provider(Protocol):
    name: str
    model: str

    def send(self, prompt: str) -> str: ...


class Anthropic:
    """The Messages API through the official SDK (``pip install 'lemma-gate[agent]'``)."""

    name = "anthropic"

    def __init__(self, system: str, model: str = ANTHROPIC_MODEL, client: Any = None):
        if client is None:
            try:
                import anthropic
            except ImportError as error:
                raise ProviderError("pip install 'lemma-gate[agent]' for this provider") from error
            client = anthropic.Anthropic()
        self.model, self._system, self._client = model, system, client
        self._messages: list[dict] = []

    def send(self, prompt: str) -> str:
        self._messages.append({"role": "user", "content": prompt})
        with self._client.beta.messages.stream(
            model=self.model,
            max_tokens=MAX_TOKENS,
            system=self._system,
            messages=self._messages,
            output_config={"effort": "high"},
            cache_control={"type": "ephemeral"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            answer = stream.get_final_message()
        if answer.stop_reason != "end_turn":
            raise ProviderError(f"{self.model} stopped with '{answer.stop_reason}'")
        # The whole content goes back, so that thinking blocks stay in place.
        self._messages.append({"role": "assistant", "content": answer.content})
        return "".join(block.text for block in answer.content if block.type == "text")


class OpenAICompatible:
    """POST <base>/chat/completions: OpenAI, or a local server with the same interface."""

    name = "openai"

    def __init__(self, system: str, model: str, base_url: str, key: str = ""):
        if not model:
            raise ProviderError("set --model or LEMMA_AGENT_MODEL for this provider")
        if not base_url.startswith(("http://", "https://")):
            raise ProviderError("the base URL must start with http:// or https://")
        self.model, self._url, self._key = model, base_url.rstrip("/") + "/chat/completions", key
        self._messages = [{"role": "system", "content": system}]

    def send(self, prompt: str) -> str:
        self._messages.append({"role": "user", "content": prompt})
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        body = json.dumps({"model": self.model, "messages": self._messages}).encode()
        request = urllib.request.Request(self._url, body, headers)
        for wait in (*WAITS, None):
            try:
                with urllib.request.urlopen(request, timeout=1800) as reply:
                    choice = json.load(reply)["choices"][0]
                text, reason = choice["message"]["content"], choice.get("finish_reason")
                break
            except urllib.error.HTTPError as error:
                if error.code not in BUSY or wait is None:
                    raise ProviderError(f"HTTP {error.code} from {self._url}") from error
                time.sleep(wait)
            except (ConnectionError, TimeoutError) as error:
                if wait is None:
                    raise ProviderError(f"no answer from {self._url}: {error}") from error
                time.sleep(wait)
            except (OSError, ValueError, LookupError, TypeError) as error:
                raise ProviderError(f"no usable answer from {self._url}: {error}") from error
        if reason not in ("stop", None) or not text:
            raise ProviderError(f"{self.model} stopped with '{reason}'")
        self._messages.append({"role": "assistant", "content": text})
        return text


class Replay:
    """Answers from a recorded transcript. No network, no cost, same result every time."""

    name = "replay"

    def __init__(self, directory: Path):
        self._directory, self._turn = directory, 0
        self.model = "recorded"
        self.prompts_match: list[bool] = []

    def send(self, prompt: str) -> str:
        base = self._directory / f"{self._turn:02d}"
        self._turn += 1
        answer = base.with_suffix(".response.md")
        if not answer.is_file():
            raise ProviderError(f"the transcript has no {answer.name}")
        recorded = base.with_suffix(".prompt.md")
        if recorded.is_file():
            self.prompts_match.append(recorded.read_text(encoding="utf-8") == prompt)
        return answer.read_text(encoding="utf-8")


class Mailbox:
    """Files as the interface, for an agent or a person outside this process.

    Each prompt is written to NN.prompt.md. The answer is expected in
    NN.response.md, which must be moved into place when it is complete.
    """

    name = "mailbox"

    def __init__(self, directory: Path, timeout: float = 7200, poll: float = 1):
        self._directory, self._timeout, self._poll, self._turn = directory, timeout, poll, 0
        self.model = os.environ.get("LEMMA_AGENT_MODEL", "external")
        directory.mkdir(parents=True, exist_ok=True)

    def send(self, prompt: str) -> str:
        base = self._directory / f"{self._turn:02d}"
        self._turn += 1
        base.with_suffix(".prompt.md").write_text(prompt, encoding="utf-8")
        answer = base.with_suffix(".response.md")
        deadline = time.monotonic() + self._timeout
        while not answer.is_file():
            if time.monotonic() > deadline:
                raise ProviderError(f"no {answer.name} within {self._timeout:.0f} s")
            time.sleep(self._poll)
        return answer.read_text(encoding="utf-8")


def create(name: str, system: str, model: str, directory: Path | None) -> Provider:
    """Build a provider from the command line and the environment."""
    model = model or os.environ.get("LEMMA_AGENT_MODEL", "")
    if name == "anthropic":
        return Anthropic(system, model or ANTHROPIC_MODEL)
    if name == "openai":
        base = os.environ.get("LEMMA_AGENT_BASE_URL", "https://api.openai.com/v1")
        key = os.environ.get("LEMMA_AGENT_API_KEY") or os.environ.get("OPENAI_API_KEY", "")
        return OpenAICompatible(system, model, base, key)
    if directory is None:
        raise ProviderError(f"--transcript is required for the provider '{name}'")
    return Replay(directory) if name == "replay" else Mailbox(directory)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
