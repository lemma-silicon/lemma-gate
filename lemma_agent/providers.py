"""Where the text comes from: a model, a person or program, or a recording.

A provider holds one append-only conversation with one model. ``send`` adds a user turn
and returns the text of the answer. There is no fallback to another model: an answer that
another model gave is an error (ModelFallbackError). If the model cannot answer now, the
same model is asked again a few times. After that the run stops with ProviderUnavailable,
and it can go on later from its checkpoint, see engine.py.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Protocol

from lemma_gate.config import Agent
from lemma_gate.salt import SALT_VARIABLE

ANTHROPIC_MODEL = "claude-opus-5-6"
MAX_TOKENS = 64000
CLI_MAX_TOKENS = 128000  # the most that current models can write in one answer
# An overloaded server or a rate limit. A lost connection is treated in the same way.
BUSY = {429, 500, 502, 503, 504, 529}
# How a program on the command line says the same.
BUSY_WORDS = re.compile(
    r"overloaded|rate.?limit|usage limit|hit your|too many requests|\b(429|502|503|529)\b|"
    r"connection (refused|reset)|temporarily unavailable",
    re.IGNORECASE,
)
# The waits, in seconds, before the same request goes to the same model again.
WAITS = (5, 15, 30, 60)
ANSWER_TIMEOUT = 3600  # seconds for one answer of the command line provider


class ProviderError(RuntimeError):
    """There is no usable answer. This is never a verdict on the design."""


class ProviderUnavailable(ProviderError):
    """The model cannot answer now. The run can be resumed later, with the same model."""


class ModelFallbackError(ProviderError):
    """The answer is not from the model that the run is pinned to."""


class Provider(Protocol):
    name: str
    model: str
    receipt: dict  # about the last answer: which model gave it, and how it was asked

    def send(self, prompt: str) -> str: ...

    def restore(self, turns: list[tuple[str, str]]) -> None:
        """Put (prompt, answer) pairs of an interrupted run into the conversation."""


def require_model(pinned: str, reported: str | None) -> str:
    """Return the reported name if it is the pinned model. A dated release of it is."""
    if reported == pinned or re.fullmatch(
        re.escape(pinned) + r"-(\d{8}|\d{4}-\d{2}-\d{2})", reported or ""
    ):
        return str(reported)
    raise ModelFallbackError(f"the answer is from {reported or 'an unnamed model'}, not {pinned}")


class Anthropic:
    """The Messages API through the official SDK (``pip install 'lemma-gate[agent]'``)."""

    name = "anthropic"

    def __init__(
        self, system: str, model: str = ANTHROPIC_MODEL, client: Any = None, effort: str = "high"
    ):
        if client is None:
            try:
                import anthropic
            except ImportError as error:
                raise ProviderError("pip install 'lemma-gate[agent]' for this provider") from error
            client = anthropic.Anthropic()
        self.model, self._system, self._client, self._effort = model, system, client, effort
        self._messages: list[dict] = []
        self.receipt: dict = {}

    def restore(self, turns: list[tuple[str, str]]) -> None:
        for prompt, answer in turns:
            self._messages.append({"role": "user", "content": prompt})
            self._messages.append({"role": "assistant", "content": answer})

    def send(self, prompt: str) -> str:
        messages = [*self._messages, {"role": "user", "content": prompt}]
        # No "fallbacks" here: with them, a request that this model declines goes to another.
        try:
            with self._client.messages.stream(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=self._system,
                messages=messages,
                output_config={"effort": self._effort},
                cache_control={"type": "ephemeral"},
            ) as stream:
                answer = stream.get_final_message()
        except Exception as error:
            # The SDK is optional, so its errors are told apart by what they carry. It has
            # already asked the same model again.
            code = getattr(error, "status_code", None)
            if code in BUSY or type(error).__name__ in ("APIConnectionError", "APITimeoutError"):
                raise ProviderUnavailable(f"{self.model}: {code or 'no connection'}") from error
            if code is not None:
                raise ProviderError(f"{self.model}: HTTP {code}") from error
            raise
        reported = require_model(self.model, getattr(answer, "model", None))
        if answer.stop_reason != "end_turn":
            raise ProviderError(f"{self.model} stopped with '{answer.stop_reason}'")
        # The whole content goes back, so that thinking blocks stay in place.
        self._messages = [*messages, {"role": "assistant", "content": answer.content}]
        self.receipt = {"model": reported, "effort": self._effort}
        return "".join(block.text for block in answer.content if block.type == "text")


class OpenAICompatible:
    """POST <base>/chat/completions: OpenAI, or a local server with the same interface."""

    name = "openai"

    def __init__(self, system: str, model: str, base_url: str, key: str = "", effort: str = ""):
        if not model:
            raise ProviderError("set --model or LEMMA_AGENT_MODEL for this provider")
        if not base_url.startswith(("http://", "https://")):
            raise ProviderError("the base URL must start with http:// or https://")
        self.model, self._url, self._key = model, base_url.rstrip("/") + "/chat/completions", key
        self._options = {"reasoning_effort": effort} if effort else {}
        self._messages = [{"role": "system", "content": system}]
        self.receipt: dict = {}

    def restore(self, turns: list[tuple[str, str]]) -> None:
        for prompt, answer in turns:
            self._messages.append({"role": "user", "content": prompt})
            self._messages.append({"role": "assistant", "content": answer})

    def send(self, prompt: str) -> str:
        messages = [*self._messages, {"role": "user", "content": prompt}]
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        body = json.dumps({"model": self.model, "messages": messages, **self._options}).encode()
        request = urllib.request.Request(self._url, body, headers)
        for wait in (*WAITS, None):
            try:
                with self._open(request) as reply:
                    data = json.load(reply)
                choice = data["choices"][0]
                text, reason = choice["message"]["content"], choice.get("finish_reason")
                break
            except urllib.error.HTTPError as error:
                if error.code not in BUSY:
                    raise ProviderError(f"HTTP {error.code} from {self._url}") from error
                if wait is None:
                    raise ProviderUnavailable(f"HTTP {error.code} from {self._url}") from error
                time.sleep(wait)
            except (ConnectionError, TimeoutError) as error:
                if wait is None:
                    raise ProviderUnavailable(f"no answer from {self._url}: {error}") from error
                time.sleep(wait)
            except (OSError, ValueError, LookupError, TypeError) as error:
                raise ProviderError(f"no usable answer from {self._url}: {error}") from error
        reported = require_model(self.model, data.get("model"))
        if reason not in ("stop", None) or not text:
            raise ProviderError(f"{self.model} stopped with '{reason}'")
        self._messages = [*messages, {"role": "assistant", "content": text}]
        self.receipt = {"model": reported} | self._options
        return text

    def _open(self, request: urllib.request.Request) -> Any:
        return urllib.request.urlopen(request, timeout=1800)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an error. It could lead out of the network with the prompt in it."""

    def redirect_request(self, *args: Any) -> None:
        return None


class LocalOpenAI(OpenAICompatible):
    """The same interface on a machine of your own: vLLM, Ollama or another on-premises server.

    The prompt holds the specification, the port list and port traces, so this provider makes sure
    that it goes to the named server and nowhere else:

    - Every address of the host must be a loopback or a private one. This is checked before each
      request. ``allow_public_endpoint`` switches it off, for a server that has a public address.
    - Proxy settings of the environment are not used, and a redirect is an error.
    - The only key that is ever sent is LEMMA_AGENT_API_KEY. A key for OpenAI stays here.

    It cannot see what the server does with a prompt. ``reasoning_effort`` is not sent, because
    many open-weight models refuse it.
    """

    name = "openai_compat"

    def __init__(
        self, system: str, model: str, base_url: str, key: str = "", allow_public: bool = False
    ):
        if not base_url:
            raise ProviderError(
                "the provider 'openai_compat' needs --base-url or 'agent.base_url', for example "
                "http://localhost:11434/v1"
            )
        super().__init__(system, model, base_url, key)
        self._place = urllib.parse.urlsplit(self._url)
        if self._place.username or self._place.password:
            raise ProviderError("put the key in LEMMA_AGENT_API_KEY, not in the base URL")
        self._allow_public = allow_public
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect()
        )  # fmt: skip
        self.endpoint = self.locate()

    def locate(self) -> str:
        """Where the server is: "loopback", "private network" or "public"."""
        host = self._place.hostname or ""
        try:
            port = self._place.port or (443 if self._place.scheme == "https" else 80)
            found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (OSError, ValueError) as error:
            raise ProviderError(f"the host of the base URL cannot be found: {host}") from error
        addresses = [ipaddress.ip_address(str(entry[4][0]).split("%")[0]) for entry in found]
        if all(a.is_loopback for a in addresses):
            return "loopback"
        if all(a.is_loopback or a.is_private or a.is_link_local for a in addresses):
            return "private network"
        if self._allow_public:
            return "public"
        raise ProviderError(
            f"{host} has a public address, so the prompt would leave your network. Set "
            "'agent.allow_public_endpoint: true' or use --allow-public-endpoint if that is meant"
        )

    def send(self, prompt: str) -> str:
        self.endpoint = self.locate()
        text = super().send(prompt)
        self.receipt = {**self.receipt, "endpoint": self.endpoint}
        return text

    def _open(self, request: urllib.request.Request) -> Any:
        return self._opener.open(request, timeout=1800)


class IsolatedCLI:
    """A program on this machine as a plain text model: one process for each answer.

    Its working directory is a new empty directory in /tmp. The whole conversation goes in on
    stdin. The environment holds only the names in ``KEPT``, so neither the salt nor any other
    setting of the run is in it. On macOS the process also runs in a sandbox that cannot read
    ``hidden``: the design, the lemma-gate sources and the output of the run. Where there is no
    sandbox, the receipt says so.
    """

    name = ""
    KEPT = ("HOME", "PATH", "USER", "LANG")

    def __init__(self, system: str, model: str, effort: str, hidden: tuple[Path, ...]):
        if not model:
            raise ProviderError("set --model or LEMMA_AGENT_MODEL for this provider")
        self.model, self._system, self._effort = model, system, effort
        self._hidden = tuple(sorted({p.resolve() for p in hidden}))
        self._turns: list[tuple[str, str]] = []
        self.receipt: dict = {}

    def words(self) -> list[str]:
        """The program and its arguments."""
        raise NotImplementedError

    def read(self, done: subprocess.CompletedProcess) -> tuple[str, dict]:
        """The answer of a finished process, and what the receipt says about the model."""
        raise NotImplementedError

    def restore(self, turns: list[tuple[str, str]]) -> None:
        self._turns = list(turns)

    def command(self) -> list[str]:
        words = self.words()
        return ["sandbox-exec", "-p", self.profile(), *words] if self.sandboxed else words

    @property
    def sandboxed(self) -> bool:
        return sys.platform == "darwin" and shutil.which("sandbox-exec") is not None

    def profile(self) -> str:
        """The sandbox: everything is allowed except the hidden directories."""
        places = " ".join(f"(subpath {json.dumps(str(p))})" for p in self._hidden)
        rule = f"(deny file-read* file-write* {places})" if places else ""
        return f"(version 1)(allow default){rule}"

    def environment(self) -> dict[str, str]:
        return {n: os.environ[n] for n in self.KEPT if n in os.environ and n != SALT_VARIABLE}

    def conversation(self, prompt: str) -> str:
        """All turns as one text. The program keeps no session, so it is sent whole."""
        if not self._turns:
            return prompt
        parts = ["This is our conversation so far. Answer its last message.\n"]
        for asked, answered in self._turns:
            parts += [f"<user>\n{asked}\n</user>\n", f"<assistant>\n{answered}\n</assistant>\n"]
        return "\n".join([*parts, f"<user>\n{prompt}\n</user>\n"])

    def send(self, prompt: str) -> str:
        text = self.conversation(prompt)
        for wait in (*WAITS, None):
            try:
                answer, model = self.read(self._run(text))
                break
            except ProviderUnavailable:
                if wait is None:
                    raise
                time.sleep(wait)
        self._turns.append((prompt, answer))
        self.receipt = {
            **model,
            "effort": self._effort,
            "stdin_sha256": sha(text),
            "sandbox": "sandbox-exec" if self.sandboxed else "none",
        }
        return answer

    def _run(self, text: str) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory(prefix="lemma-blind-", dir="/tmp") as empty:
            try:
                return subprocess.run(
                    self.command(), input=text, cwd=empty, env=self.environment(),
                    capture_output=True, encoding="utf-8", errors="replace",
                    timeout=ANSWER_TIMEOUT, check=False,
                )  # fmt: skip
            except FileNotFoundError as error:
                raise ProviderError(f"'{self.words()[0]}' is not on PATH") from error
            except subprocess.TimeoutExpired as error:
                raise ProviderUnavailable(f"no answer in {ANSWER_TIMEOUT} s") from error


class ClaudeCLI(IsolatedCLI):
    """``claude -p`` without tools, files, memory or session."""

    name = "claude-cli"
    FLAGS = (
        "--tools", "", "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "",
        "--disable-slash-commands", "--safe-mode", "--output-format", "json",
    )  # fmt: skip
    KEPT = (*IsolatedCLI.KEPT, "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")

    def __init__(
        self, system: str, model: str, effort: str = "high", hidden: tuple[Path, ...] = (),
        program: str = "claude",
    ):  # fmt: skip
        super().__init__(system, model, effort, hidden)
        self._program = program

    def words(self) -> list[str]:
        return [
            self._program, "-p", "--model", self.model, "--effort", self._effort,
            "--system-prompt", self._system, *self.FLAGS,
        ]  # fmt: skip

    def environment(self) -> dict[str, str]:
        return {**super().environment(), "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(CLI_MAX_TOKENS)}

    def read(self, done: subprocess.CompletedProcess) -> tuple[str, dict]:
        try:
            reply = json.loads(done.stdout)
        except ValueError:
            reply = {}
        if not isinstance(reply, dict) or not reply:
            words = " ".join((done.stderr or done.stdout).split())[-200:]
            raise ProviderUnavailable(
                f"'{self._program}' ended with {done.returncode}, no answer: {words}"
            )
        if reply.get("is_error") or done.returncode != 0:
            code, words = reply.get("api_error_status"), str(reply.get("result", ""))[:200]
            kind = (
                ProviderUnavailable if code in BUSY or BUSY_WORDS.search(words) else ProviderError
            )
            raise kind(f"{self.model}: {code or ''} {words}".strip())
        # One request, answered at once: no tool was called or asked for.
        if reply.get("num_turns") != 1 or reply.get("permission_denials"):
            raise ProviderError(f"{self.model} did not answer in one turn without tools")
        used = sorted(reply.get("modelUsage") or {})
        for name in used or [None]:
            require_model(self.model, name)
        if reply.get("stop_reason") != "end_turn":
            raise ProviderError(f"{self.model} stopped with '{reply.get('stop_reason')}'")
        answer = reply.get("result")
        if not isinstance(answer, str) or not answer:
            raise ProviderError(f"{self.model} gave an empty answer")
        return answer, {"model": used[0]}


class CliExec(IsolatedCLI):
    """Any program that reads a prompt on stdin and writes the answer to stdout.

    ``agent.command`` is its argument list. In each word, ``{model}`` and ``{effort}`` are
    replaced by the settings of the run, and ``{system}`` by the rules of the task. Without
    ``{system}`` the rules come first on stdin. No shell is involved.

    With ``agent.answer: json`` the answer is the field ``agent.answer_field`` of one JSON object,
    and ``agent.model_field`` names the model that gave it. A path such as
    ``choices.0.message.content`` goes into objects and lists. An answer without the pinned model
    in that field is an error. A program that writes plain text does not say which model it
    used. The receipt then has ``model_confirmed: false``.
    """

    name = "cli_exec"

    def __init__(self, system: str, agent: Agent, hidden: tuple[Path, ...] = ()):
        super().__init__(system, agent.model, agent.effort, hidden)
        self._agent = agent

    def words(self) -> list[str]:
        values = {"{model}": self.model, "{effort}": self._effort, "{system}": self._system}
        pattern = re.compile("|".join(map(re.escape, values)))
        return [pattern.sub(lambda m: values[m[0]], word) for word in self._agent.command]

    def environment(self) -> dict[str, str]:
        more = {n: os.environ[n] for n in self._agent.pass_env if n in os.environ}
        return super().environment() | {k: v for k, v in more.items() if k != SALT_VARIABLE}

    def conversation(self, prompt: str) -> str:
        text = super().conversation(prompt)
        if any("{system}" in word for word in self._agent.command):
            return text
        return f"{self._system}\n{text}"

    def read(self, done: subprocess.CompletedProcess) -> tuple[str, dict]:
        program = self._agent.command[0]
        if done.returncode != 0:
            words = " ".join((done.stderr or done.stdout).split())[-200:]
            kind = ProviderUnavailable if BUSY_WORDS.search(words) else ProviderError
            raise kind(f"'{program}' ended with {done.returncode}: {words}")
        answer, model = done.stdout, {"model": self.model, "model_confirmed": False}
        if self._agent.answer == "json":
            try:
                reply = json.loads(done.stdout)
            except ValueError as error:
                raise ProviderError(f"'{program}' did not write one JSON object") from error
            answer = _field(reply, self._agent.answer_field)
            if self._agent.model_field:
                found = _field(reply, self._agent.model_field)
                reported = require_model(self.model, found if isinstance(found, str) else None)
                model = {"model": reported, "model_confirmed": True}
        if not isinstance(answer, str) or not answer.strip():
            raise ProviderError(f"'{program}' gave an empty answer")
        return answer, model


def _field(node: Any, path: str) -> Any:
    """The value at ``choices.0.message.content``, or None."""
    for step in path.split("."):
        if isinstance(node, dict):
            node = node.get(step)
        elif isinstance(node, list) and step.isdigit() and int(step) < len(node):
            node = node[int(step)]
        else:
            return None
    return node


class Replay:
    """Answers from a recorded transcript. No network, no cost, same result every time."""

    name = "replay"

    def __init__(self, directory: Path):
        self._directory, self._turn = directory, 0
        self.model = "recorded"
        self.receipt: dict = {"model": self.model}
        self.prompts_match: list[bool] = []

    def restore(self, turns: list[tuple[str, str]]) -> None:
        self._turn = len(turns)

    def send(self, prompt: str) -> str:
        base = self._directory / f"{self._turn:02d}"
        answer = base.with_suffix(".response.md")
        if not answer.is_file():
            raise ProviderError(f"the transcript has no {answer.name}")
        self._turn += 1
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
        self.receipt: dict = {"model": self.model}
        directory.mkdir(parents=True, exist_ok=True)

    def restore(self, turns: list[tuple[str, str]]) -> None:
        self._turn = len(turns)

    def send(self, prompt: str) -> str:
        base = self._directory / f"{self._turn:02d}"
        base.with_suffix(".prompt.md").write_text(prompt, encoding="utf-8")
        answer = base.with_suffix(".response.md")
        deadline = time.monotonic() + self._timeout
        while not answer.is_file():
            if time.monotonic() > deadline:
                raise ProviderUnavailable(f"no {answer.name} within {self._timeout:.0f} s")
            time.sleep(self._poll)
        self._turn += 1
        return answer.read_text(encoding="utf-8")


def create(
    name: str,
    system: str,
    model: str,
    directory: Path | None,
    effort: str = "high",
    hidden: tuple[Path, ...] = (),
    agent: Agent | None = None,
    base_url: str = "",
    allow_public: bool = False,
) -> Provider:
    """Build a provider from the command line, the environment and the config."""
    model = model or os.environ.get("LEMMA_AGENT_MODEL", "")
    if name == "anthropic":
        return Anthropic(system, model or ANTHROPIC_MODEL, effort=effort)
    if name == "claude-cli":
        return ClaudeCLI(system, model or ANTHROPIC_MODEL, effort, hidden)
    if name == "cli_exec":
        if agent is None or not agent.command:
            raise ProviderError("the provider 'cli_exec' needs 'agent.command' in the config")
        return CliExec(system, agent, hidden)
    if name == "openai":
        base = os.environ.get("LEMMA_AGENT_BASE_URL", "https://api.openai.com/v1")
        key = os.environ.get("LEMMA_AGENT_API_KEY") or os.environ.get("OPENAI_API_KEY", "")
        return OpenAICompatible(system, model, base, key)
    if name == "openai_compat":
        fixed = agent if agent and agent.provider == name else Agent()
        base = base_url or fixed.base_url or os.environ.get("LEMMA_AGENT_BASE_URL", "")
        key = os.environ.get("LEMMA_AGENT_API_KEY", "")
        return LocalOpenAI(system, model, base, key, allow_public or fixed.allow_public_endpoint)
    if directory is None:
        raise ProviderError(f"--transcript is required for the provider '{name}'")
    return Replay(directory) if name == "replay" else Mailbox(directory)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
