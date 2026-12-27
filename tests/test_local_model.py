"""The provider openai_compat against a mock server on this machine: nothing else is reached."""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import GOOD, RTL, checker
from test_agent_loop import BASE, PLAN, SECRET, SPEC, block

from lemma_agent import cli, providers
from lemma_gate.config import ConfigError, load
from lemma_gate.salt import SALT_VARIABLE

MODEL = "qwen2.5-coder:32b"


class Server:
    """An OpenAI-compatible server, as vLLM and Ollama are, with prepared answers."""

    def __init__(self, *answers: str):
        self.answers, self.requests, self.headers = list(answers), [], []
        self.model, self.status, self.location = MODEL, [], ""
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, body))
                outer.headers.append(dict(self.headers))
                status = outer.status.pop(0) if outer.status else 200
                reply = {
                    "id": "chatcmpl-1", "object": "chat.completion", "model": outer.model,
                    "choices": [{"index": 0, "finish_reason": "stop", "message": {
                        "role": "assistant", "content": outer.answers.pop(0)}}],
                } if status == 200 else {"error": {"message": "no"}}  # fmt: skip
                data = json.dumps(reply).encode()
                self.send_response(status)
                if outer.location:
                    self.send_header("Location", outer.location)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}/v1"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def serve():
    servers = []

    def start(*answers: str) -> Server:
        servers.append(Server(*answers))
        return servers[-1]

    yield start
    for server in servers:
        server.close()


@pytest.fixture
def reached(monkeypatch):
    """Every address that this process connects to."""
    found, original = [], socket.socket.connect

    def connect(self, address):
        found.append(address[0] if isinstance(address, tuple) else address)
        return original(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    return found


def make(url: str, **more) -> providers.LocalOpenAI:
    return providers.create("openai_compat", "THE RULES", MODEL, None, base_url=url, **more)


def test_the_whole_conversation_goes_to_the_named_server_only(serve, reached, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "a-key-for-the-cloud")
    monkeypatch.setenv("http_proxy", "http://192.0.2.1:3128")  # would be used by urllib
    server = serve("one", "two")
    provider = make(server.url)
    assert (provider.send("first"), provider.send("second")) == ("one", "two")
    path, body = server.requests[1]
    assert path == "/v1/chat/completions" and body["model"] == MODEL
    assert [m["content"] for m in body["messages"]] == ["THE RULES", "first", "one", "second"]
    assert "reasoning_effort" not in body  # many open-weight models refuse it
    assert provider.receipt == {"model": MODEL, "endpoint": "loopback"}
    assert set(reached) == {"127.0.0.1"}
    assert not any("Authorization" in h or "a-key" in str(h) for h in server.headers)


def test_the_key_of_the_local_server_is_sent(serve, monkeypatch):
    monkeypatch.setenv("LEMMA_AGENT_API_KEY", "local-key")
    server = serve("one")
    make(server.url).send("first")
    assert server.headers[0]["Authorization"] == "Bearer local-key"


def test_another_model_or_a_redirect_is_an_error(serve):
    server = serve("one", "two")
    server.model = "llama3"
    with pytest.raises(providers.ModelFallbackError, match="llama3"):
        make(server.url).send("first")
    other = serve("elsewhere")
    server.status, server.location = [307], other.url + "/chat/completions"
    with pytest.raises(providers.ProviderError, match="HTTP 307"):
        make(server.url).send("first")
    assert not other.requests


def test_a_busy_server_is_asked_again(serve, monkeypatch):
    waits = []
    monkeypatch.setattr(providers.time, "sleep", waits.append)
    server = serve("one")
    server.status = [503, 429]
    assert make(server.url).send("first") == "one"
    assert waits == list(providers.WAITS[:2])


@pytest.mark.parametrize(
    ("addresses", "place"),
    [
        (["127.0.0.1", "::1"], "loopback"), (["10.1.2.3"], "private network"),
        (["192.168.0.7", "fd00::1"], "private network"), (["93.184.215.14"], None),
        (["10.1.2.3", "93.184.215.14"], None), (["2606:2800:21f::1"], None),
    ],
)  # fmt: skip
def test_only_an_address_of_your_own_network_is_accepted(monkeypatch, addresses, place):
    found = [(0, 0, 0, "", (a, 8000)) for a in addresses]
    monkeypatch.setattr(providers.socket, "getaddrinfo", lambda *_, **__: found)
    if place:
        assert make("http://models.example:8000/v1").endpoint == place
        return
    with pytest.raises(providers.ProviderError, match="would leave your network"):
        make("http://models.example:8000/v1")
    assert make("http://models.example:8000/v1", allow_public=True).endpoint == "public"


def test_a_name_that_moves_to_a_public_address_is_noticed(serve, monkeypatch):
    server = serve("one")
    provider = make(server.url)
    moved = [(0, 0, 0, "", ("93.184.215.14", 80))]
    monkeypatch.setattr(providers.socket, "getaddrinfo", lambda *_, **__: moved)
    with pytest.raises(providers.ProviderError, match="would leave your network"):
        provider.send("first")
    assert not server.requests


def test_missing_or_unsafe_settings_are_refused(monkeypatch):
    monkeypatch.delenv("LEMMA_AGENT_BASE_URL", raising=False)
    with pytest.raises(providers.ProviderError, match="--base-url"):
        make("")
    with pytest.raises(providers.ProviderError, match="LEMMA_AGENT_API_KEY"):
        make("http://user:pass@localhost:8000/v1")
    with pytest.raises(providers.ProviderError, match="LEMMA_AGENT_MODEL"):
        providers.create("openai_compat", "r", "", None, base_url="http://localhost:1/v1")


def test_the_config_can_name_the_server_and_no_file_repeats_it(project):
    agent = {"provider": "openai_compat", "model": MODEL, "base_url": "http://127.0.0.1:9/v1"}
    config = load(project(BASE, agent=agent))
    made = providers.create("openai_compat", "r", MODEL, None, agent=config.agent)
    assert made.endpoint == "loopback"
    record = config.agent.record()
    assert "base_url" not in record and record["allow_public_endpoint"] is False
    with pytest.raises(ConfigError, match="for the provider openai_compat only"):
        load(project(BASE, agent={**agent, "provider": "openai"}))
    # What was published for the older providers stays as it is.
    agent = load(project(BASE, agent={"provider": "openai", "model": "m"})).agent
    old = agent.record(certified=False)
    assert set(agent.record()) - set(old) == {"candidates"}
    assert set(old) == {"provider", "model", "effort", "max_rounds", "allow_model_fallback"}


def test_the_base_url_is_for_this_provider_only(project, tmp_path, capsys):
    spec = tmp_path / "spec.md"
    spec.write_text(SPEC)
    config = project(BASE, port_only_sva=True)
    assert cli.main(["run", "--config", str(config), "--spec", str(spec), "--out",
                     str(tmp_path / "o"), "--provider", "openai", "--model", "m", "--base-url",
                     "http://localhost:1/v1"]) == 2  # fmt: skip
    assert "openai_compat only" in capsys.readouterr().err


@pytest.mark.eda
def test_a_whole_run_reaches_this_machine_only(project, tmp_path, monkeypatch, serve, reached):
    """Plan, write, refine, seal and replay. No line of the RTL body is in any request."""
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    weak = "a_ready: assert property (@(posedge clk) disable iff (!rst_n) in_ready == !out_valid);"
    server = serve(
        block(json.dumps(PLAN), "json"),
        block(checker(weak, "proposal")),
        block(checker(GOOD.replace("c_full", "c_again"), "proposal")),
    )
    spec, out = tmp_path / "spec.md", tmp_path / "out"
    spec.write_text(SPEC)
    config = project(BASE, port_only_sva=True)
    assert cli.main(["run", "--config", str(config), "--spec", str(spec), "--provider",
                     "openai_compat", "--base-url", server.url, "--model", MODEL, "--out",
                     str(out), "--jobs", "2", "--rounds", "2",
                     "--candidates", "0"]) == 0  # fmt: skip
    evidence = json.loads((out / "evidence.json").read_text())
    assert evidence["grade"]["verdict"] == "PASS" and evidence["replay"]["identical"]
    assert evidence["provider"]["name"] == "openai_compat"
    assert {t["endpoint"] for t in evidence["turns"]} == {"loopback"}
    assert len(server.requests) == 3 and set(reached) == {"127.0.0.1"}
    sent = json.dumps([body for _, body in server.requests])
    body_lines = [s.strip() for s in RTL.splitlines() if "<=" in s or "assign" in s]
    assert body_lines and not any(line in sent for line in body_lines)
    assert SECRET not in sent
    assert server.url not in "".join(p.read_text() for p in out.rglob("*.json"))
