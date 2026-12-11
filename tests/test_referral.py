"""Adding a referral code: `snaplii agent referral add` and `snaplii referral add`, and the two local
MCP tools snaplii_agent_referral_add and snaplii_referral_add. The gateway endpoints are stubbed from
their contract: HTTP 200 carries `added` (true or false), the /v2 endpoint refuses with 422 and says
an unconfirmed attempt with 503, and a service without the endpoint answers 404."""
import asyncio
import json

import click
import pytest
from click.testing import CliRunner

import server
from conftest import AGENT_GATEWAY, connect_by_phone
from snaplii.client import GatewayClient
from snaplii.commands.referral import referral_add_cmd
from snaplii.exceptions import GatewayApiError

API = f"{AGENT_GATEWAY}/api/agent/v1/referral-code"
V2 = "https://gw.test/v2/referral-code"
AGENT_TOKEN = "snp_ag_longterm0000000000000000000000000000000000"
UNSUPPORTED = "this Snaplii service doesn't support referral codes yet"
ADDED = {"added": True, "referral_code": "ABC123"}
ALREADY_ADDED = {"added": False, "reason": "already_added", "error_code": "MACP6003",
                 "error": "This account already has a referral code, and it cannot be changed."}
REFUSED = {"added": False, "reason": "not_new_user", "error_code": "MACP6003",
           "error": "Only new users who have not bought a gift card yet can add a referral code."}
INVALID = {"added": False, "reason": "invalid_code", "error_code": "",
           "error": "This referral code isn't valid, or its referral program has ended."}
OWN_CODE = {"added": False, "reason": "own_code", "error_code": "MCAP0128",
            "error": "A user can't add their own referral code."}
BAD_CODE = {"added": False, "reason": "invalid_code", "error_code": "MCAP0127",
            "error": "This referral code isn't valid, or its referral program has ended."}
UNCONFIRMED = {"added": False, "reason": "unconfirmed", "error_code": "",
               "error": ("Snaplii couldn't confirm whether the referral code was added. Trying again is safe: if Snaplii "
                     "then says a referral code was already added, the account has a referral code, but that "
                     "answer doesn't say which one.")}
DESCRIPTION = ("Add a referral code to the user's Snaplii account. Accepts a referral code or a Snaplii invite link. "
               "A referral code can be added only once and cannot be changed or removed afterwards. Only new users "
               "who have not bought a gift card yet can add one. Any rewards follow the referral program's rules.")
SCHEMA = {"type": "object", "properties": {"code": {"type": "string",
          "description": "Referral code or Snaplii invite link"}}, "required": ["code"]}


class _Store:
    def get(self, key, default=None):
        return default

    def get_cached_token(self, *, origin=None):
        return "tok-123"


@pytest.fixture
def key_client():
    client = GatewayClient("https://gw.test", _Store())
    yield client
    client._http.close()


def run_key_cli(client, *args):
    return CliRunner().invoke(referral_add_cmd, list(args), obj={"client": client}, catch_exceptions=False)


@pytest.fixture
def run(run_agent_cli, agent_config):
    connect_by_phone(agent_config, AGENT_TOKEN)
    return run_agent_cli


def run_cli(monkeypatch, capsys, *words):
    """`snaplii ...` as a user runs it, through _cli(): (exit status, stdout, stderr)."""
    from snaplii import cli
    monkeypatch.setattr(cli, "check_for_update", lambda *args: None)
    monkeypatch.setattr("sys.argv", ["snaplii", "--base-url", AGENT_GATEWAY, *words])
    status = 0
    try:
        cli._cli()
    except SystemExit as exit_:
        status = exit_.code or 0
    seen = capsys.readouterr()
    return status, seen.out, seen.err


def body_of(httpx_mock):
    return json.loads(httpx_mock.get_request().content)


# --- the CLI with the phone connection (5-1) --------------------------------------------------------


def test_agent_cli_prints_the_added_code(run, httpx_mock):
    httpx_mock.add_response(url=API, method="POST", json=ADDED)
    result = run("agent", "referral", "add", "abc123")
    assert result.exit_code == 0
    assert result.stdout.strip() == "Referral code ABC123 added."
    request = httpx_mock.get_request()
    assert request.headers["Authorization"] == f"Bearer {AGENT_TOKEN}"
    assert json.loads(request.content) == {"code": "abc123"}


def test_agent_cli_sends_an_invite_link_as_it_is(run, httpx_mock):
    link = "https://snaplii.com/invite?code=ABC123&token=t0k3n"
    httpx_mock.add_response(url=API, method="POST", json=ADDED)
    assert run("agent", "referral", "add", link).exit_code == 0
    assert body_of(httpx_mock) == {"code": link}


def test_agent_cli_prints_the_error_sentence_and_exits_non_zero_when_already_added(run, httpx_mock):
    httpx_mock.add_response(url=API, method="POST", json=ALREADY_ADDED)
    result = run("agent", "referral", "add", "ABC123")
    assert result.exit_code != 0
    assert ALREADY_ADDED["error"] in result.stdout + result.stderr
    assert "added." not in result.stdout


def test_agent_cli_says_the_service_has_no_referral_codes_on_404(run, monkeypatch, capsys, httpx_mock):
    httpx_mock.add_response(url=API, method="POST", status_code=404, json={"status": "error", "message": "Not Found"})
    status, out, err = run_cli(monkeypatch, capsys, "agent", "referral", "add", "ABC123")
    assert status == 1 and out == ""
    assert json.loads(err)["error"] == UNSUPPORTED


def test_agent_cli_answers_a_blank_code_as_the_invalid_code_refusal(run, httpx_mock):
    httpx_mock.add_response(url=API, method="POST", json=INVALID)
    result = run("agent", "referral", "add", " ")
    assert result.exit_code != 0
    assert INVALID["error"] in result.stdout + result.stderr


def test_agent_cli_reports_an_invalid_argument_400(run, monkeypatch, capsys, httpx_mock):
    # AgentToolRunner's 400, as a body without `code` gets it.
    httpx_mock.add_response(url=API, method="POST", status_code=400,
                            json={"code": "invalid-arguments", "message": "code is required"})
    status, out, err = run_cli(monkeypatch, capsys, "agent", "referral", "add", "")
    assert status == 1 and out == ""
    assert json.loads(err)["error"] == "code is required"


def test_key_client_reports_the_v2_validation_400(key_client, httpx_mock):
    httpx_mock.add_response(url=V2, method="POST", status_code=400,
                            json={"errors": [{"field": "code", "message": "must be a string"}]})
    with pytest.raises(GatewayApiError) as raised:
        key_client.referral_add("")
    assert raised.value.status_code == 400
    assert raised.value.body["errors"] == [{"field": "code", "message": "must be a string"}]


def test_agent_cli_asks_to_connect_again_on_409(run, monkeypatch, capsys, httpx_mock):
    httpx_mock.add_response(url=API, method="POST", status_code=409, json={
        "code": "reconnect-needed", "message": "Snaplii access ended."})
    status, out, err = run_cli(monkeypatch, capsys, "agent", "referral", "add", "ABC123")
    assert status == 1 and out == ""
    assert "agent connect" in json.loads(err)["message"]


# --- the CLI with an API key ------------------------------------------------------------------------


def test_key_cli_prints_the_added_code(key_client, httpx_mock):
    httpx_mock.add_response(url=V2, method="POST", json=ADDED)
    result = run_key_cli(key_client, "ABC123")
    assert result.exit_code == 0
    assert result.output.strip() == "Referral code ABC123 added."
    assert body_of(httpx_mock) == {"code": "ABC123"}
    assert httpx_mock.get_request().headers["Authorization"] == "Bearer tok-123"


@pytest.mark.parametrize("status, answer", [(200, ALREADY_ADDED), (422, REFUSED), (422, INVALID), (422, OWN_CODE), (422, BAD_CODE), (503, UNCONFIRMED)])
def test_key_cli_prints_the_bodys_error_sentence_and_exits_non_zero(key_client, httpx_mock, status, answer):
    httpx_mock.add_response(url=V2, method="POST", status_code=status, json=answer)
    result = run_key_cli(key_client, "ABC123")
    assert result.exit_code != 0
    assert result.output.strip() == answer["error"]


def test_key_cli_says_the_service_has_no_referral_codes_on_404(agent_config, monkeypatch, capsys, httpx_mock):
    agent_config.runtime = "cli"
    agent_config.commit_session("tok-123", 3600, agent_id="agent-1", auth_method="vault", token_origin=AGENT_GATEWAY)
    httpx_mock.add_response(url=f"{AGENT_GATEWAY}/v2/referral-code", method="POST", status_code=404,
                            json={"message": "Not Found"})
    status, out, err = run_cli(monkeypatch, capsys, "referral", "add", "ABC123")
    assert status == 1 and out == ""
    assert json.loads(err)["error"] == UNSUPPORTED


# --- the local tools (5-2) --------------------------------------------------------------------------


def call(tool, **arguments):
    text = asyncio.run(server.call_tool(tool, arguments))[0].text
    assert "snp_" not in text
    return json.loads(text)


@pytest.fixture
def phone_tools(agent_config, monkeypatch):
    monkeypatch.setenv("SNAPLII_BASE_URL", AGENT_GATEWAY)
    monkeypatch.setattr(server, "_update_notice", lambda: None)
    connect_by_phone(agent_config, AGENT_TOKEN)


@pytest.fixture
def key_tools(key_client, monkeypatch):
    monkeypatch.setattr(server, "_get_client", lambda: key_client)
    monkeypatch.setattr(server, "_update_notice", lambda: None)


@pytest.mark.parametrize("answer", [ADDED, ALREADY_ADDED, REFUSED], ids=["added", "already_added", "refused"])
def test_the_agent_tool_returns_the_gateways_json(phone_tools, httpx_mock, answer):
    httpx_mock.add_response(url=API, method="POST", json=answer)
    assert call("snaplii_agent_referral_add", code="ABC123") == answer
    assert body_of(httpx_mock) == {"code": "ABC123"}


def test_the_agent_tool_says_the_service_has_no_referral_codes_on_404(phone_tools, httpx_mock):
    httpx_mock.add_response(url=API, method="POST", status_code=404, json={"message": "Not Found"})
    assert call("snaplii_agent_referral_add", code="ABC123")["error"] == UNSUPPORTED


@pytest.mark.parametrize("status, answer", [(200, ADDED), (200, ALREADY_ADDED), (422, REFUSED), (422, INVALID), (503, UNCONFIRMED)])
def test_the_key_tool_returns_the_bodys_json(key_tools, httpx_mock, status, answer):
    httpx_mock.add_response(url=V2, method="POST", status_code=status, json=answer)
    assert call("snaplii_referral_add", code="ABC123") == answer
    assert body_of(httpx_mock) == {"code": "ABC123"}


def test_the_key_tool_says_the_service_has_no_referral_codes_on_404(key_tools, httpx_mock):
    httpx_mock.add_response(url=V2, method="POST", status_code=404, json={"message": "Not Found"})
    assert call("snaplii_referral_add", code="ABC123")["error"] == UNSUPPORTED


@pytest.mark.parametrize("name", ["snaplii_referral_add", "snaplii_agent_referral_add"])
def test_a_tool_has_the_remote_tools_text_schema_and_hints(name):
    tool = {t.name: t for t in asyncio.run(server.list_tools())}[name]
    assert tool.description == DESCRIPTION
    assert tool.inputSchema == SCHEMA
    hints = tool.annotations
    assert (hints.readOnlyHint, hints.destructiveHint, hints.idempotentHint) == (False, False, False)
    assert hints.openWorldHint is True


def test_the_commands_are_registered():
    from snaplii import cli
    assert isinstance(cli.main.commands["referral"], click.Group)
    assert "add" in cli.main.commands["agent"].commands["referral"].commands
