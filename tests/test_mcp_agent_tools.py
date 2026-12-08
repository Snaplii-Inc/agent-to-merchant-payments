"""The MCP server's snaplii_agent_* tools: the phone connection of `snaplii agent`, one tool for each command."""
import asyncio
import json

import click
import httpx
import pytest

import server
from conftest import AGENT_GATEWAY, TOKEN_REFUSED, connect_by_phone
from snaplii.commands.agent import agent_group
from snaplii.config_store import AGENT_TOKEN as AGENT_TOKEN_NAME, CONNECT_TOKEN as CONNECT_TOKEN_NAME

API = f"{AGENT_GATEWAY}/api/agent/v1"
CONNECT = f"{API}/connect"
COLLECT = f"{API}/connect/token"
CONNECTION = f"{API}/connection"

CONNECT_TOKEN = "snp_ct_temporary000000000000000000000000000000000"
AGENT_TOKEN = "snp_ag_longterm0000000000000000000000000000000000"
OLD_AGENT_TOKEN = "snp_ag_earlier00000000000000000000000000000000000"
MUSE = {"agent": "muse", "daily_limit_cents": 20000, "currency": "CAD"}
PHONE = "416 555 0100"
TEXTED_TO = "+1 ••• ••• 0100"
ORDER_ID = "0b7e2c1a-5d0f-4f5e-9a55-2f6f3f0c9d11"
TOP_UP_ID = "7c1d9a44-0f5e-4d1b-8a3e-5b0f2a6c9e10"
ITEM = "CB0000000000201-CT0002010000025"

def commands_under(group, path=()):
    """Every command of `group`, by its words: ("billpay", "pay") is `snaplii agent billpay pay`."""
    for name, command in group.commands.items():
        if isinstance(command, click.Group):
            yield from commands_under(command, path + (name,))
        else:
            yield path + (name,)


# The tool of each `snaplii agent` command. `order --continue` has a tool of its own, so a host
# can ask the user before a call that may pay and not before one that only reads.
TOOL_OF_COMMAND = {" ".join(words): "snaplii_agent_" + "_".join(words).replace("-", "_")
                   for words in commands_under(agent_group)}
EXTRA_TOOLS = {"snaplii_agent_order_continue"}


@pytest.fixture
def phone_config(agent_config, monkeypatch):
    """The configuration the server reads, at a gateway on this machine, without real waits or update checks."""
    async def no_wait(seconds):
        return None

    monkeypatch.setenv("SNAPLII_BASE_URL", AGENT_GATEWAY)
    monkeypatch.setattr(server.asyncio, "sleep", no_wait)
    monkeypatch.setattr(server, "_update_notice", lambda: None)
    return agent_config


@pytest.fixture
def connected_config(phone_config):
    """As phone_config, connected by phone as Muse."""
    connect_by_phone(phone_config, AGENT_TOKEN)
    return phone_config


def call(tool, **arguments):
    """The tool's answer, and the text it was sent as: no token may ever be in it."""
    text = asyncio.run(server.call_tool(tool, arguments))[0].text
    assert "snp_" not in text
    return json.loads(text)


def tools():
    return {tool.name: tool for tool in asyncio.run(server.list_tools())}


def order(status, **more):
    return {"id": ORDER_ID, "status": status, "item_id": ITEM, "price": "25", "amount_cents": 2500,
            "currency": "CAD", "next_step": f"Check GET /api/agent/v1/orders/{ORDER_ID}.", **more}


def top_up(status, **more):
    return {"id": TOP_UP_ID, "status": status, "amount_cents": 5000, "currency": "CAD",
            "payment_method": "stripe", "expires_at": "2026-11-18T12:30:00Z",
            "next_step": f"Check GET /api/agent/v1/top-ups/{TOP_UP_ID}.", **more}


def started(httpx_mock):
    httpx_mock.add_response(
        url=CONNECT, method="POST", status_code=202,
        json={"connect_token": CONNECT_TOKEN, "match_code": "4821", "texted_to": TEXTED_TO,
              "expires_in": 600, "interval": 3},
    )


def pending(httpx_mock):
    httpx_mock.add_response(url=COLLECT, method="POST", json={"status": "pending"})


def approved(httpx_mock):
    httpx_mock.add_response(url=COLLECT, method="POST",
                            json={"status": "connected", "agent_token": AGENT_TOKEN, **MUSE})


def wait_for_sign_in(store):
    store.update_agent_connection(
        tokens={CONNECT_TOKEN_NAME: CONNECT_TOKEN},
        fields={"connect_agent_name": "muse", "connect_match_code": "4821", "connect_texted_to": TEXTED_TO,
                "agent_origin": AGENT_GATEWAY})


# --- the CLI and the MCP server stay on par ------------------------------------------------------


def test_every_agent_command_has_its_tool_and_every_agent_tool_its_command():
    agent_tools = {name for name in tools() if name.startswith("snaplii_agent_")}

    assert agent_tools == set(TOOL_OF_COMMAND.values()) | EXTRA_TOOLS


def test_only_the_local_instructions_tell_of_the_phone_connection(monkeypatch):
    assert "PHONE CONNECTION:" in server._server_instructions()
    # The remote server's instructions are made from _SERVER_INSTRUCTIONS, and it has no such tools.
    assert "snaplii_agent_" not in server._SERVER_INSTRUCTIONS
    monkeypatch.setenv("INSTINCT_AGENT_ID", "synthetic-value")
    assert "snaplii_agent_" not in server._server_instructions()


def test_instinct_neither_lists_nor_runs_the_phone_connection(connected_config, httpx_mock, monkeypatch):
    monkeypatch.setenv("INSTINCT_AGENT_ID", "synthetic-value")

    assert not [name for name in tools() if name.startswith("snaplii_agent_")]
    assert call("snaplii_agent_balance")["error"] == "not_available_in_instinct"
    assert httpx_mock.get_requests() == []


# --- connecting: one call texts the user, the next waits for them --------------------------------


def test_connect_with_a_phone_texts_the_user_and_answers_the_code_at_once(phone_config, httpx_mock):
    started(httpx_mock)
    pending(httpx_mock)

    answer = call("snaplii_agent_connect", agent="muse", phone=PHONE)

    assert answer["status"] == "pending"
    assert answer["match_code"] == "4821" and answer["texted_to"] == TEXTED_TO
    assert 'snaplii_agent_connect with agent "muse" and no phone' in answer["message"]
    [start] = [r for r in httpx_mock.get_requests() if str(r.url) == CONNECT]
    assert json.loads(start.content) == {"agent": "muse", "phone": PHONE}
    assert phone_config.get_agent_secret(CONNECT_TOKEN_NAME) == CONNECT_TOKEN


def test_connect_without_a_phone_waits_for_the_user_and_keeps_the_token(phone_config, httpx_mock):
    wait_for_sign_in(phone_config)
    pending(httpx_mock)
    pending(httpx_mock)
    approved(httpx_mock)

    answer = call("snaplii_agent_connect", agent="muse")

    assert answer == {"status": "connected", **MUSE, "daily_limit": "CA$200.00"}
    assert phone_config.get_agent_secret(AGENT_TOKEN_NAME) == AGENT_TOKEN
    assert phone_config.get_agent_secret(CONNECT_TOKEN_NAME) is None
    assert not [r for r in httpx_mock.get_requests() if str(r.url) == CONNECT]  # nobody is texted again


def test_connect_stops_waiting_after_its_time_and_says_how_to_go_on(phone_config, httpx_mock, monkeypatch):
    monkeypatch.setattr(server, "_AGENT_CONNECT_WAIT_S", 6)  # two waits of 3 seconds
    wait_for_sign_in(phone_config)
    for _ in range(3):
        pending(httpx_mock)

    answer = call("snaplii_agent_connect", agent="muse")

    assert answer["status"] == "pending" and answer["match_code"] == "4821"
    assert "no phone to keep waiting" in answer["message"]
    assert phone_config.get_agent_secret(CONNECT_TOKEN_NAME) == CONNECT_TOKEN


def test_connect_without_a_phone_and_nothing_waiting_asks_for_the_phone(phone_config, httpx_mock):
    answer = call("snaplii_agent_connect", agent="muse")

    assert answer["error"] == "phone_required"
    assert httpx_mock.get_requests() == []


def test_connect_with_a_phone_collects_a_sign_in_the_user_already_approved(phone_config, httpx_mock):
    wait_for_sign_in(phone_config)
    approved(httpx_mock)

    answer = call("snaplii_agent_connect", agent="muse", phone=PHONE)

    assert answer["status"] == "connected"
    assert not [r for r in httpx_mock.get_requests() if str(r.url) == CONNECT]


def test_a_gateway_that_signs_in_by_itself_connects_in_the_first_call(phone_config, httpx_mock):
    httpx_mock.add_response(url=CONNECT, method="POST", status_code=202,
                            json={"connect_token": CONNECT_TOKEN, "expires_in": 600, "interval": 3})
    approved(httpx_mock)

    assert call("snaplii_agent_connect", agent="muse", phone=PHONE)["status"] == "connected"


def test_without_a_keychain_or_file_storage_connect_is_refused_before_the_user_is_texted(
    phone_config, httpx_mock, monkeypatch
):
    import keyring
    from keyring.backends.fail import Keyring
    monkeypatch.setattr(keyring, "get_keyring", lambda: Keyring())

    answer = call("snaplii_agent_connect", agent="muse", phone=PHONE)

    assert answer["reason_code"] == "no_persistent_storage"
    assert httpx_mock.get_requests() == []


def test_a_refused_sign_in_shows_the_gateways_code_and_words(phone_config, httpx_mock):
    httpx_mock.add_response(url=CONNECT, method="POST", status_code=403,
                            json={"status": "error", "code": "phone-not-allowlisted",
                                  "message": "This phone number isn't enabled for agents yet."})

    answer = call("snaplii_agent_connect", agent="muse", phone=PHONE)

    assert answer["code"] == "phone-not-allowlisted"
    assert "isn't enabled for agents yet" in answer["error"]


def test_connection_shows_the_agent_and_its_daily_limit(connected_config, httpx_mock):
    httpx_mock.add_response(url=CONNECTION, method="GET", json={**MUSE, "can_buy": True})

    answer = call("snaplii_agent_connection")

    assert answer == {"status": "connected", **MUSE, "daily_limit": "CA$200.00", "can_buy": True}
    assert httpx_mock.get_request().headers["Authorization"] == f"Bearer {AGENT_TOKEN}"


def test_disconnect_ends_the_phone_connection_and_leaves_the_api_key_session(connected_config, httpx_mock):
    connected_config.set("agent_id", "agent-api-key-session")
    httpx_mock.add_response(url=CONNECTION, method="DELETE", status_code=204)

    answer = call("snaplii_agent_disconnect")

    assert answer["status"] == "disconnected" and answer["agent"] == "muse"
    assert 'snaplii_agent_connect with agent "muse" and phone' in answer["message"]
    assert connected_config.get_agent_secret(AGENT_TOKEN_NAME) is None
    assert connected_config.get("agent_id") == "agent-api-key-session"


# --- not connected, or not any more --------------------------------------------------------------


@pytest.mark.parametrize("tool, arguments", [
    ("snaplii_agent_connection", {}),
    ("snaplii_agent_balance", {}),
    ("snaplii_agent_catalog", {}),
    ("snaplii_agent_buy", {"item_id": ITEM, "price": "25"}),
    ("snaplii_agent_order", {"order_id": ORDER_ID}),
    ("snaplii_agent_order_continue", {"order_id": ORDER_ID}),
    ("snaplii_agent_top_up", {"amount": "50"}),
    ("snaplii_agent_top_up_status", {"top_up_id": TOP_UP_ID}),
    ("snaplii_agent_top_up_cancel", {"top_up_id": TOP_UP_ID}),
])
def test_a_tool_called_before_connecting_says_which_tool_connects_and_sends_nothing(
    phone_config, httpx_mock, tool, arguments
):
    answer = call(tool, **arguments)

    assert answer["error"] == "Not connected"
    assert "Call snaplii_agent_connect with agent and phone" in answer["message"]
    assert "snaplii agent " not in answer["message"]
    assert httpx_mock.get_requests() == []


def test_a_token_replaced_by_a_sign_in_the_user_approved_is_swapped_and_the_tool_is_called_again(
    phone_config, httpx_mock
):
    # Read from the click context before the logic was shared: here there is none.
    connect_by_phone(phone_config, OLD_AGENT_TOKEN)
    wait_for_sign_in(phone_config)
    httpx_mock.add_response(url=f"{API}/balance", method="GET", status_code=401, json=TOKEN_REFUSED)
    approved(httpx_mock)

    answer = call("snaplii_agent_balance")

    assert answer["error"] == "Not connected"
    assert "The new token is kept now: call the tool again." in answer["message"]
    assert phone_config.get_agent_secret(AGENT_TOKEN_NAME) == AGENT_TOKEN


def test_a_token_that_stopped_working_says_to_connect_again(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/balance", method="GET", status_code=401, json=TOKEN_REFUSED)

    answer = call("snaplii_agent_balance")

    assert "isn't connected any more" in answer["message"]
    assert "Call snaplii_agent_connect with agent and phone" in answer["message"]


# --- balance, catalog, buying ----------------------------------------------------------------------


def test_balance_shows_cash_and_the_daily_limit_as_money(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/balance", method="GET",
                            json={"cash_cents": 1250, "daily_limit_cents": 20000, "spent_today_cents": 2500,
                                  "available_today_cents": 17500, "currency": "CAD"})

    answer = call("snaplii_agent_balance")

    assert answer["cash"] == "CA$12.50" and answer["available_today"] == "CA$175.00"


def test_catalog_lists_the_brands_or_one_brands_cards(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/card-brands", method="GET", json={"categories": []})
    httpx_mock.add_response(url=f"{API}/card-brands/CB0000000000201", method="GET", json={"cards": [{"item_id": ITEM}]})

    assert call("snaplii_agent_catalog") == {"categories": []}
    assert call("snaplii_agent_catalog", brand_id="CB0000000000201") == {"cards": [{"item_id": ITEM}]}


def test_buy_sends_the_order_with_the_agents_token_and_returns_its_key(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/orders", method="POST", json=order("PAID", card_no="SIMCARD-1-1"))

    answer = call("snaplii_agent_buy", item_id=ITEM, price="25")

    assert answer["status"] == "PAID" and answer["amount"] == "CA$25.00"
    request = httpx_mock.get_request()
    assert request.headers["Authorization"] == f"Bearer {AGENT_TOKEN}"
    assert json.loads(request.content) == {"item_id": ITEM, "price": "25",
                                           "idempotency_key": answer["idempotency_key"]}
    assert answer["idempotency_key"].startswith("mcp-")


def test_buy_with_an_earlier_key_asks_about_that_order_instead_of_buying_again(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/orders", method="POST", json=order("PAID"))

    answer = call("snaplii_agent_buy", item_id=ITEM, price="25", idempotency_key="mcp-earlier-call-0001")

    assert json.loads(httpx_mock.get_request().content)["idempotency_key"] == "mcp-earlier-call-0001"
    assert answer["idempotency_key"] == "mcp-earlier-call-0001"


def test_buy_waits_while_snaplii_is_paying(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/orders", method="POST", json=order("PAYING"))
    httpx_mock.add_response(url=f"{API}/orders/{ORDER_ID}", method="GET", json=order("PAYING"))
    httpx_mock.add_response(url=f"{API}/orders/{ORDER_ID}", method="GET", json=order("PAID"))

    assert call("snaplii_agent_buy", item_id=ITEM, price="25")["status"] == "PAID"


def test_buy_still_paying_after_its_wait_says_which_tool_checks_it(connected_config, httpx_mock, monkeypatch):
    monkeypatch.setattr(server, "_AGENT_ORDER_WAIT_S", 4)  # two waits of 2 seconds
    httpx_mock.add_response(url=f"{API}/orders", method="POST", json=order("PAYING"))
    for _ in range(2):
        httpx_mock.add_response(url=f"{API}/orders/{ORDER_ID}", method="GET", json=order("PAYING"))

    answer = call("snaplii_agent_buy", item_id=ITEM, price="25")

    assert answer["status"] == "PAYING"
    assert f"snaplii_agent_order with order_id {ORDER_ID}" in answer["next_step"]


def test_a_buy_whose_answer_is_lost_still_returns_the_key_to_ask_again_with(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/orders", method="POST", status_code=502, json={"status": "error"})

    answer = call("snaplii_agent_buy", item_id=ITEM, price="25")

    assert answer["idempotency_key"].startswith("mcp-")
    assert "this idempotency_key" in answer["next_step"] and "never buys twice" in answer["next_step"]


def test_a_buy_the_gateway_refuses_returns_its_words_and_no_advice_to_repeat_it(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/orders", method="POST", status_code=422,
                            json={"status": "error", "code": "unknown-item", "message": "No such card."})

    answer = call("snaplii_agent_buy", item_id=ITEM, price="25")

    assert answer["code"] == "unknown-item" and "No such card." in answer["error"]
    assert "next_step" not in answer


@pytest.mark.parametrize("status, expected", [
    ("NEEDS_TOP_UP", ["snaplii_agent_top_up with amount 12.50",
                      f"call snaplii_agent_order_continue with order_id {ORDER_ID}"]),
    ("PAYING", [f"snaplii_agent_order with order_id {ORDER_ID}"]),
    ("PAID", ["the card is in the user's Snaplii wallet"]),
    ("EXPIRED", ["call snaplii_agent_buy again without idempotency_key"]),
    ("UNKNOWN", [f"Check it with snaplii_agent_order with order_id {ORDER_ID}"]),
])
def test_an_orders_next_step_names_tools_and_never_a_command_or_the_api(connected_config, httpx_mock, monkeypatch,
                                                                       status, expected):
    monkeypatch.setattr(server, "_AGENT_ORDER_WAIT_S", 0)
    httpx_mock.add_response(url=f"{API}/orders/{ORDER_ID}", method="GET", json=order(status, gap_cents=1250))

    next_step = call("snaplii_agent_order", order_id=ORDER_ID)["next_step"]

    for words in expected:
        assert words in next_step
    assert "snaplii agent " not in next_step and "/api/" not in next_step


def test_order_only_reads_and_order_continue_posts(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/orders/{ORDER_ID}", method="GET", json=order("NEEDS_TOP_UP", gap_cents=1250))
    httpx_mock.add_response(url=f"{API}/orders/{ORDER_ID}/continue", method="POST", json=order("PAID"))

    assert call("snaplii_agent_order", order_id=ORDER_ID)["gap"] == "CA$12.50"
    assert call("snaplii_agent_order_continue", order_id=ORDER_ID)["status"] == "PAID"

    assert [(r.method, r.url.path) for r in httpx_mock.get_requests()] == [
        ("GET", f"/api/agent/v1/orders/{ORDER_ID}"), ("POST", f"/api/agent/v1/orders/{ORDER_ID}/continue")]
    listed = tools()
    assert listed["snaplii_agent_order"].annotations.readOnlyHint is True
    assert listed["snaplii_agent_order_continue"].annotations.destructiveHint is True


# --- topping up ------------------------------------------------------------------------------------


def test_top_up_returns_at_once_with_the_pay_link_and_what_to_do_in_tools(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/top-ups", method="POST", status_code=201,
                            json=top_up("CREATED", texted_to=TEXTED_TO, pay_url="http://localhost:8080/pay/abc"))

    answer = call("snaplii_agent_top_up", amount="50")

    assert answer["status"] == "CREATED" and answer["amount"] == "CA$50.00"
    assert answer["pay_url"] == "http://localhost:8080/pay/abc"
    assert json.loads(httpx_mock.get_request().content) == {"amount": "50"}
    assert f"snaplii_agent_top_up_status with top_up_id {TOP_UP_ID}" in answer["next_step"]
    assert f"snaplii_agent_top_up_cancel with top_up_id {TOP_UP_ID}" in answer["next_step"]
    assert "snaplii agent " not in answer["next_step"] and "/api/" not in answer["next_step"]
    assert "first reply to a general top-up request" in answer["next_step"]
    assert "this link is for Apple Pay or Google Pay" in answer["next_step"]
    assert "Alipay, or USDC/USDT if enabled by the gateway, needs a different link" in answer["next_step"]
    assert "Switch only at their request" in answer["next_step"]
    assert "Only CREDITED means the funds are in Snaplii Cash" in answer["next_step"]


def test_top_up_by_alipay_names_the_payment_method(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/top-ups", method="POST", status_code=201,
                            json=top_up("CREATED", payment_method="alipay", texted_to=TEXTED_TO))

    answer = call("snaplii_agent_top_up", amount="50", payment_method="alipay")

    assert json.loads(httpx_mock.get_request().content) == {"amount": "50", "payment_method": "alipay"}
    assert "with Alipay" in answer["next_step"]
    assert "Apple Pay" not in answer["next_step"] and "USDC" not in answer["next_step"]


def test_top_up_by_stablecoin_names_the_payment_method_and_says_the_transfer_takes_minutes(
        connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/top-ups", method="POST", status_code=201,
                            json=top_up("CREATED", payment_method="stablecoin", texted_to=TEXTED_TO))

    answer = call("snaplii_agent_top_up", amount="50", payment_method="stablecoin")

    assert json.loads(httpx_mock.get_request().content) == {"amount": "50", "payment_method": "stablecoin"}
    assert "a transfer of USDC or USDT from their own crypto wallet" in answer["next_step"]
    assert "the transfer can take several minutes to arrive" in answer["next_step"]
    assert "Apple Pay" not in answer["next_step"] and "Alipay" not in answer["next_step"]


@pytest.mark.parametrize("payment_method", ["unrecognized"])
def test_top_up_does_not_invent_a_default_for_an_unidentified_method(connected_config, httpx_mock, payment_method):
    httpx_mock.add_response(url=f"{API}/top-ups", method="POST",
                            json=top_up("CREATED", payment_method=payment_method, pay_url="http://localhost:8080/pay/abc"))

    answer = call("snaplii_agent_top_up", amount="50", payment_method="alipay")

    assert "payment method is not identified" in answer["next_step"]
    assert "Apple Pay" not in answer["next_step"] and "USDC" not in answer["next_step"]
    [request] = httpx_mock.get_requests()
    assert json.loads(request.content)["payment_method"] == "alipay"


@pytest.mark.parametrize("requested, expected", [(None, "stripe"), ("alipay", "alipay"), ("stablecoin", "stablecoin")])
def test_first_top_up_retains_request_context_when_the_gateway_omits_the_method(connected_config, httpx_mock, requested, expected):
    response = top_up("CREATED", pay_url="http://localhost:8080/pay/abc")
    del response["payment_method"]
    httpx_mock.add_response(url=f"{API}/top-ups", method="POST", json=response)

    arguments = {"payment_method": requested} if requested else {}
    answer = call("snaplii_agent_top_up", amount="50", **arguments)

    assert answer["payment_method"] == expected
    if expected == "stripe":
        assert "Alipay, or USDC/USDT if enabled by the gateway, needs a different link" in answer["next_step"]
    else:
        assert "Apple Pay" not in answer["next_step"]
        assert ("with Alipay" if expected == "alipay" else "a transfer of USDC or USDT") in answer["next_step"]
    [request] = httpx_mock.get_requests()
    assert json.loads(request.content) == {"amount": "50", **arguments}


def test_top_up_status_cannot_guess_a_missing_payment_method(connected_config, httpx_mock):
    response = top_up("CREATED", pay_url="http://localhost:8080/pay/abc")
    del response["payment_method"]
    httpx_mock.add_response(url=f"{API}/top-ups/{TOP_UP_ID}", method="GET", json=response)

    answer = call("snaplii_agent_top_up_status", top_up_id=TOP_UP_ID)

    assert "payment_method" not in answer
    assert "payment method is not identified" in answer["next_step"]
    assert "Apple Pay" not in answer["next_step"]


@pytest.mark.parametrize("payment_method", ["alipay", "stablecoin"])
def test_top_up_does_not_switch_a_method_the_gateway_refused(connected_config, httpx_mock, payment_method):
    httpx_mock.add_response(url=f"{API}/top-ups", method="POST", status_code=503, json={
        "status": "error", "code": "top-up-unavailable", "message": "This payment method is unavailable.",
    })

    answer = call("snaplii_agent_top_up", amount="50", payment_method=payment_method)

    assert answer["code"] == "top-up-unavailable"
    assert answer["error"] == "This payment method is unavailable."
    assert "pay_url" not in answer and "next_step" not in answer
    [request] = httpx_mock.get_requests()
    assert json.loads(request.content) == {"amount": "50", "payment_method": payment_method}


@pytest.mark.parametrize("status", ["PAID", "CREDITED", "FAILED", "EXPIRED", "REVIEW", "CANCELLED"])
def test_top_up_status_does_not_offer_payment_or_switch_links_after_created(connected_config, httpx_mock, status):
    gateway_step = "Follow this status; do not pay again."
    httpx_mock.add_response(url=f"{API}/top-ups/{TOP_UP_ID}", method="GET",
                            json=top_up(status, pay_url="http://localhost:8080/pay/abc", next_step=gateway_step))
    if status == "CREDITED":
        httpx_mock.add_response(url=f"{API}/balance", method="GET", json={"cash_cents": 5000, "currency": "CAD"})

    answer = call("snaplii_agent_top_up_status", top_up_id=TOP_UP_ID)

    assert answer["status"] == status
    assert "Give the user the link" not in answer["next_step"]
    assert "different link" not in answer["next_step"]
    if status == "PAID":
        assert "Snaplii is adding it to Snaplii Cash" in answer["next_step"] and "cash" not in answer
    elif status == "CREDITED":
        assert answer["cash"] == "CA$50.00"
    else:
        assert answer["next_step"] == gateway_step


@pytest.mark.parametrize("status, expected", [
    ("PAID", f"snaplii_agent_top_up_status with top_up_id {TOP_UP_ID} again"),
    ("REVIEW", f"Check it with snaplii_agent_top_up_status with top_up_id {TOP_UP_ID}"),
])
def test_a_top_ups_next_step_names_tools_and_never_a_command_or_the_api(connected_config, httpx_mock,
                                                                       status, expected):
    httpx_mock.add_response(url=f"{API}/top-ups/{TOP_UP_ID}", method="GET", json=top_up(status))

    next_step = call("snaplii_agent_top_up_status", top_up_id=TOP_UP_ID)["next_step"]

    assert expected in next_step
    assert "snaplii agent " not in next_step and "/api/" not in next_step


def test_a_credited_top_up_shows_cash_and_how_to_buy_or_continue(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/top-ups/{TOP_UP_ID}", method="GET", json=top_up("CREDITED"))
    httpx_mock.add_response(url=f"{API}/balance", method="GET", json={"cash_cents": 6250, "currency": "CAD"})

    answer = call("snaplii_agent_top_up_status", top_up_id=TOP_UP_ID)

    assert answer["cash"] == "CA$62.50"
    assert "Buy with snaplii_agent_buy" in answer["next_step"]
    assert "snaplii_agent_order_continue" in answer["next_step"]


def test_top_up_cancel_takes_back_an_unpaid_top_up(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/top-ups/{TOP_UP_ID}", method="DELETE",
                            json=top_up("CANCELLED", next_step="This top-up was cancelled before anybody paid."))

    answer = call("snaplii_agent_top_up_cancel", top_up_id=TOP_UP_ID)

    assert answer["status"] == "CANCELLED"
    assert answer["next_step"] == "This top-up was cancelled before anybody paid."
    assert httpx_mock.get_request().method == "DELETE"


# The API key is deprecated (2026-12-03): the local server says so where only it is read. Since the
# phone connection pays bills and sends money (2026-12-04), neither is a reason for a key.
DEPRECATED_KEY = ("API-key sign-in is deprecated: connect with snaplii_agent_connect first, and use snaplii_connect "
                  "only for a card bought outside the phone connection, or when the user asks for a key.")


def test_the_server_instructions_call_the_api_key_deprecated():
    assert DEPRECATED_KEY in server._PHONE_CONNECTION_INSTRUCTIONS
    assert "bill pay, a transfer" not in server._PHONE_CONNECTION_INSTRUCTIONS
    # The general instructions are also the remote server's, which has no phone connection.
    assert "deprecated" not in server._SERVER_INSTRUCTIONS


@pytest.mark.parametrize("name", ["snaplii_connect", "snaplii_init"])
def test_the_api_key_sign_in_tools_say_they_are_deprecated(name):
    assert tools()[name].description.startswith(
        "Deprecated API-key sign-in: use it only for a card bought outside the phone connection, or when the user "
        "asks for a key; otherwise connect with snaplii_agent_connect where that tool is available.")


def test_a_top_up_names_every_payment_method_with_the_default_first():
    method = tools()["snaplii_agent_top_up"].inputSchema["properties"]["payment_method"]["description"]
    assert method.startswith("stripe (the default: Apple Pay or Google Pay), alipay (Alipay), or stablecoin")
    assert "Omit when unspecified; respect explicit choices" in method
    assert "With a default link, proactively disclose" in method and "different link" in method
    assert "user's language" in method and "If asked, list all options, default first" in method
    assert "if enabled by the gateway" in method and "availability limits" in method
    assert "(Apple Pay or Google Pay by default, Alipay, or USDC/USDT if enabled by the gateway)" in server._PHONE_CONNECTION_INSTRUCTIONS


def test_top_up_instructions_disclose_the_default_link_without_forcing_a_method_question():
    description = tools()["snaplii_agent_top_up"].description
    assert "omit payment_method without asking first" in description
    for text in (description, server._PHONE_CONNECTION_INSTRUCTIONS):
        assert "respect an explicit method" in text.lower()
        assert "conversation language" in text
        assert "this link is for Apple Pay or Google Pay" in text
        assert "Alipay, or USDC/USDT if enabled by the gateway, needs a different link" in text
        assert "proactively tell the user" in text
        assert "If asked how to pay, list all options, default first" in text
        assert "only after cancellation of the unpaid top-up succeeds" in text
        assert "Switch only at their request" in text
    assert "only CREDITED means the funds are in Snaplii Cash" in description
    assert "failed or unavailable link" in description



def test_orders_lists_this_connections_orders_in_tool_terms(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/orders", method="GET", json={"orders": [order("PAID", card_no="SIMCARD-1-1")]})

    answer = call("snaplii_agent_orders")

    assert answer["orders"][0]["card_no"] == "SIMCARD-1-1"
    assert f"snaplii_agent_card with order_id {ORDER_ID}" in answer["orders"][0]["next_step"]
    assert "snaplii_agent_card with order_id of that order" in answer["next_step"]
    assert "/api/" not in json.dumps(answer)


def test_card_gives_a_paid_orders_code_for_the_checkout(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/orders/{ORDER_ID}/card", method="GET", json={
        "order_id": ORDER_ID, "card_no": "SIMCARD-1-1", "brand_id": "CB0000000000201", "face_value": "25",
        "currency": "CAD", "card_code": "6006491234567890"})

    answer = call("snaplii_agent_card", order_id=ORDER_ID)

    assert answer["card_code"] == "6006491234567890" and "pin" not in answer
    assert "in the merchant's checkout" in answer["next_step"]
    description = tools()["snaplii_agent_card"].description
    assert "show them in the chat only when the user asks to see them" in description
    # Both are the local server's: the remote one has no phone connection.
    assert "snaplii_agent_orders lists this agent's last orders, and snaplii_agent_card gives a PAID order's card " \
        "code" in server._PHONE_CONNECTION_INSTRUCTIONS


# --- bill pay and transfers: the API-key tools' arguments, sent through the phone connection ------

PAYMENT_NO = "PSP20261204000077"
ORDER_NO = "ZZ20261204000001"
KEY = "0123456789abcdef0123456789abcdef"
BILL = {"payee_code": "PE01015", "first_name": "Alex", "last_name": "Chen", "amount": "75.25",
        "account": "1234567890"}


def test_the_instructions_say_the_phone_connection_pays_bills_and_sends_money():
    told = server._PHONE_CONNECTION_INSTRUCTIONS
    for fact in ("snaplii_agent_billpay_*", "snaplii_agent_transfer_*", "cannot be undone", "about 5 minutes",
                 "count toward this agent's daily limit", "for gift cards only"):
        assert fact in told, fact


@pytest.mark.parametrize("family", ["billpay", "transfer"])
def test_a_phone_connection_tool_takes_the_arguments_of_its_api_key_tool(family):
    listed = tools()
    twins = [name for name in listed if name.startswith(f"snaplii_{family}_")]

    assert twins
    for twin in twins:
        phone_connection_tool = listed[twin.replace("snaplii_", "snaplii_agent_", 1)]
        assert phone_connection_tool.description.startswith("Phone connection: "), twin
        assert set(phone_connection_tool.inputSchema["properties"]) == set(listed[twin].inputSchema["properties"])
        assert phone_connection_tool.inputSchema.get("required") == listed[twin].inputSchema.get("required")


@pytest.mark.parametrize("tool, arguments, method, path, body", [
    ("snaplii_agent_billpay_payees", {}, "GET", "/billpay/payees", None),
    ("snaplii_agent_billpay_detail", {"payee_code": "PE01015"}, "GET", "/billpay/payees/PE01015", None),
    ("snaplii_agent_billpay_history", {"payee_code": "PE01015"}, "GET", "/billpay/payees/PE01015/history", None),
    ("snaplii_agent_billpay_save", {**BILL, "remark": "March"}, "POST", "/billpay/save", {**BILL, "remark": "March"}),
    ("snaplii_agent_billpay_vouchers", {"pay_code": "PC1", "price": "75.25"}, "POST", "/billpay/vouchers",
     {"pay_code": "PC1", "price": "75.25"}),
    ("snaplii_agent_billpay_quote", {"pay_code": "PC1", "price": "75.25", "voucher_id": "V9"}, "POST",
     "/billpay/quote", {"pay_code": "PC1", "price": "75.25", "voucher_id": "V9"}),
    ("snaplii_agent_billpay_pay", {"pay_code": "PC1", "price": "75.25"}, "POST", "/billpay/pay",
     {"pay_code": "PC1", "price": "75.25"}),
    ("snaplii_agent_billpay_result", {"payment_no": PAYMENT_NO}, "POST", "/billpay/pay-result",
     {"payment_no": PAYMENT_NO}),
    ("snaplii_agent_transfer_create", {"to_phone": "416 555 0199", "amount": "12.50", "idempotency_key": KEY},
     "POST", "/transfers", {"to_phone": "416 555 0199", "amount": "12.50", "idempotency_key": KEY}),
    ("snaplii_agent_transfer_cancel", {"order_no": ORDER_NO}, "POST", f"/transfers/{ORDER_NO}/cancel", None),
    ("snaplii_agent_transfer_finish", {"order_no": ORDER_NO}, "POST", f"/transfers/{ORDER_NO}/finish", None),
    ("snaplii_agent_transfer_status", {"order_no": ORDER_NO}, "GET", f"/transfers/{ORDER_NO}", None),
    ("snaplii_agent_transfer_list", {"status": "PENDING", "page": 2}, "GET",
     "/transfers?status=PENDING&page=2&page_size=20", None),
])
def test_a_bill_or_transfer_tool_is_one_request_with_the_agents_token(connected_config, httpx_mock, tool, arguments,
                                                                      method, path, body):
    httpx_mock.add_response(url=API + path, method=method, json={"result": "what the gateway answered"})

    answer = call(tool, **arguments)

    assert answer["result"] == "what the gateway answered"
    [request] = httpx_mock.get_requests()
    assert request.headers["Authorization"] == f"Bearer {AGENT_TOKEN}"
    assert (json.loads(request.content) if request.content else None) == body


def test_transfer_create_makes_a_key_sends_it_and_returns_it(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/transfers", method="POST", json={"order_no": ORDER_NO, "status": "PENDING"})

    answer = call("snaplii_agent_transfer_create", to_phone="416 555 0199", amount="12.50", remark="lunch")

    sent = json.loads(httpx_mock.get_request().content)
    assert sent == {"to_phone": "416 555 0199", "amount": "12.50", "remark": "lunch",
                    "idempotency_key": answer["idempotency_key"]}
    assert len(answer["idempotency_key"]) == 32 and answer["status"] == "PENDING"


def test_a_transfer_whose_answer_is_lost_returns_its_key_and_names_tools(connected_config, httpx_mock):
    httpx_mock.add_exception(httpx.ReadTimeout("no answer"), url=f"{API}/transfers", method="POST")

    answer = call("snaplii_agent_transfer_create", to_phone="416 555 0199", amount="12.50")

    assert answer["outcome"] == "indeterminate" and len(answer["idempotency_key"]) == 32
    assert "call snaplii_agent_transfer_list" in answer["next_step"]
    assert (f"call snaplii_agent_transfer_create again with idempotency_key {answer['idempotency_key']}"
            in answer["retry_hint"])
    assert len(httpx_mock.get_requests()) == 1  # nothing sends a transfer a second time


def test_a_bill_payment_whose_answer_is_lost_is_not_sent_again(connected_config, httpx_mock):
    httpx_mock.add_exception(httpx.ReadTimeout("no answer"), url=f"{API}/billpay/pay", method="POST")

    answer = call("snaplii_agent_billpay_pay", pay_code="PC1", price="75.25")

    assert answer["outcome"] == "indeterminate"
    assert "Do not pay it again" in answer["retry_hint"] and "Snaplii app" in answer["retry_hint"]
    assert len(httpx_mock.get_requests()) == 1


def test_a_gateway_failure_while_paying_a_bill_says_the_bill_may_be_paid(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/billpay/pay", method="POST", status_code=500,
                            json={"status": "error", "message": "Internal error"})

    answer = call("snaplii_agent_billpay_pay", pay_code="PC1", price="75.25")

    assert answer["outcome"] == "indeterminate" and answer["status_code"] == 500
    assert "Do not pay it again" in answer["retry_hint"]


def test_a_bill_or_transfer_answer_names_tools_and_never_a_command_or_the_api(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/billpay/pay", method="POST", json={
        "outcome": "indeterminate", "paymentNo": PAYMENT_NO,
        "retry_hint": "Do not pay again. Call POST /api/agent/v1/billpay/pay-result with this payment_no."})
    httpx_mock.add_response(url=f"{API}/transfers/{ORDER_NO}/cancel", method="POST", json={
        "order_no": ORDER_NO, "status": "CANCELLING",
        "next_step": "Cancel accepted but not yet confirmed upstream — poll GET /api/agent/v1/transfers/{order_no} "
                     "for the final state, or find it with GET /api/agent/v1/transfers."})

    paid = call("snaplii_agent_billpay_pay", pay_code="PC1", price="75.25")
    cancelling = call("snaplii_agent_transfer_cancel", order_no=ORDER_NO)

    assert paid["retry_hint"] == "Do not pay again. Call snaplii_agent_billpay_result with this payment_no."
    assert cancelling["next_step"] == (
        f"Cancel accepted but not yet confirmed upstream — poll snaplii_agent_transfer_status with order_no "
        f"{ORDER_NO} for the final state, or find it with snaplii_agent_transfer_list.")
    for text in (json.dumps(paid), json.dumps(cancelling)):
        assert "/api/" not in text and "'snaplii agent" not in text


def test_a_payment_the_connections_settings_do_not_allow_returns_the_gateways_code_and_words(connected_config,
                                                                                            httpx_mock):
    httpx_mock.add_response(url=f"{API}/billpay/pay", method="POST", status_code=403, json={
        "status": "error", "code": "refused",
        "message": "MCA20110: Payment category disabled. Enable it in AI connections."})

    answer = call("snaplii_agent_billpay_pay", pay_code="PC1", price="75.25")

    assert answer["code"] == "refused" and answer["status_code"] == 403
    assert "Payment category disabled. Enable it in AI connections." in answer["error"]
    assert "outcome" not in answer  # nothing was sent to Snaplii


def test_a_connection_whose_access_to_snaplii_ended_says_to_connect_again_in_tool_terms(connected_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/transfers?page=1&page_size=20", method="GET", status_code=409, json={
        "status": "error", "code": "reconnect-needed",
        "message": "This call charged nothing. This Snaplii connection has ended. After reconnecting, check "
                   "unsent transfers with GET /api/agent/v1/transfers."})

    answer = call("snaplii_agent_transfer_list")

    assert answer["error"] == "Not connected"
    assert "check unsent transfers with snaplii_agent_transfer_list." in answer["message"]
    assert "snaplii_agent_connect" in answer["message"] and "/api/" not in answer["message"]
