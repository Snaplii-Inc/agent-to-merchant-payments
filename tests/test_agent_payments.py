"""`snaplii agent billpay ...` and `snaplii agent transfer ...`: a phone connection pays bills and sends money.

The gateway runs its remote MCP tools for these calls and answers each tool's JSON; the sentences
below are the ones it writes for the agent API (snaplii-agent-gateway, ToolSurface and the tools)."""
import json

import httpx
import pytest

from conftest import AGENT_GATEWAY, TOKEN_REFUSED, connect_by_phone
from snaplii.commands.agent_connection import CLI_COMMANDS, MCP_TOOLS
from snaplii.commands.agent_payments import with_endpoints_named_in
from snaplii.config_store import AGENT_TOKEN as AGENT_TOKEN_NAME
from snaplii.exceptions import ConnectError, GatewayApiError, GatewayConnectionError

API = f"{AGENT_GATEWAY}/api/agent/v1"

AGENT_TOKEN = "snp_ag_longterm0000000000000000000000000000000000"
ORDER_NO = "ZZ20261204000001"
KEY = "0123456789abcdef0123456789abcdef"
PAYMENT_NO = "PSP20261204000077"

# What the gateway's sentences call its endpoints (ToolSurface), and the command that calls each.
BILL_PAY_RESULT = "POST /api/agent/v1/billpay/pay-result"
TRANSFER_CREATE = "POST /api/agent/v1/transfers"
TRANSFER_LIST = "GET /api/agent/v1/transfers"
TRANSFER_STATUS = "GET /api/agent/v1/transfers/{order_no}"

SESSION_EXPIRED = ("This call charged nothing. This Snaplii connection has ended because its Snaplii session "
                   "expired. Ask the user to connect this agent to Snaplii again by phone. After reconnecting, "
                   "check the result of any earlier payment before paying again.")
UNSENT_TRANSFERS = ("Transfers created earlier that have not been sent yet may still be sent, or may not be; "
                    f"after reconnecting, check them with {TRANSFER_LIST}.")


@pytest.fixture
def run(run_agent_cli, agent_config):
    """The CLI, with this configuration connected by phone as Muse."""
    connect_by_phone(agent_config, AGENT_TOKEN)
    return run_agent_cli


def transfer(status, **more):
    return {"order_no": ORDER_NO, "status": status, "amount": "12.50", "currency": "CAD",
            "to_phone_masked": "+1 ••• ••• 0199", "auto_finish_at": "2026-12-04T18:05:00Z", **more}


def sent(httpx_mock):
    request = httpx_mock.get_request()
    return request, json.loads(request.content) if request.content else None


# --- each command is one request, and prints the gateway's answer ---------------------------------


@pytest.mark.parametrize("command, method, path, body", [
    (["billpay", "payees"], "GET", "/billpay/payees", None),
    (["billpay", "detail", "--payee-code", "PE01015"], "GET", "/billpay/payees/PE01015", None),
    (["billpay", "history", "--payee-code", "PE01015"], "GET", "/billpay/payees/PE01015/history", None),
    (["billpay", "save", "--payee-code", "PE01015", "--first-name", "Alex", "--last-name", "Chen",
      "--amount", "75.25", "--account", "1234567890"], "POST", "/billpay/save",
     {"payee_code": "PE01015", "first_name": "Alex", "last_name": "Chen", "amount": "75.25",
      "account": "1234567890"}),
    (["billpay", "save", "--payee-code", "PE01015", "--first-name", "Alex", "--last-name", "Chen",
      "--amount", "75.25", "--account", "1234567890", "--phone", "4165550100", "--email", "a@example.com",
      "--remark", "March"], "POST", "/billpay/save",
     {"payee_code": "PE01015", "first_name": "Alex", "last_name": "Chen", "amount": "75.25",
      "account": "1234567890", "phone": "4165550100", "email": "a@example.com", "remark": "March"}),
    (["billpay", "vouchers", "--pay-code", "PC1", "--price", "75.25"], "POST", "/billpay/vouchers",
     {"pay_code": "PC1", "price": "75.25"}),
    (["billpay", "quote", "--pay-code", "PC1", "--price", "75.25"], "POST", "/billpay/quote",
     {"pay_code": "PC1", "price": "75.25"}),
    (["billpay", "quote", "--pay-code", "PC1", "--price", "75.25", "--voucher-id", "V9"], "POST",
     "/billpay/quote", {"pay_code": "PC1", "price": "75.25", "voucher_id": "V9"}),
    (["billpay", "pay", "--pay-code", "PC1", "--price", "75.25", "--voucher-id", "V9"], "POST", "/billpay/pay",
     {"pay_code": "PC1", "price": "75.25", "voucher_id": "V9"}),
    (["billpay", "result", "--payment-no", PAYMENT_NO], "POST", "/billpay/pay-result",
     {"payment_no": PAYMENT_NO}),
    (["transfer", "status", "--order-no", ORDER_NO], "GET", f"/transfers/{ORDER_NO}", None),
    (["transfer", "cancel", "--order-no", ORDER_NO], "POST", f"/transfers/{ORDER_NO}/cancel", None),
    (["transfer", "finish", "--order-no", ORDER_NO], "POST", f"/transfers/{ORDER_NO}/finish", None),
], ids=lambda value: " ".join(value[:2]) if isinstance(value, list) else None)
def test_a_command_is_one_request_with_the_agents_token_and_prints_the_answer(run, httpx_mock, command, method,
                                                                               path, body):
    answer = {"status": "saved", "payCode": "PC1", "fee": "0.00"}
    httpx_mock.add_response(url=API + path, method=method, json=answer)

    result = run("agent", *command)

    assert result.exit_code == 0
    assert json.loads(result.stdout) == answer
    request, sent_body = sent(httpx_mock)
    assert request.headers["Authorization"] == f"Bearer {AGENT_TOKEN}"
    assert sent_body == body
    assert "snp_" not in result.stdout + result.stderr  # no token is ever printed


def test_transfer_list_sends_its_filter_and_page_as_the_query(run, httpx_mock):
    page = {"data": [transfer("PENDING")], "page": 2, "page_size": 5, "total": 6}
    httpx_mock.add_response(url=f"{API}/transfers?page=2&page_size=5&status=PENDING%2CFINISHED", method="GET",
                            json=page)

    result = run("agent", "transfer", "list", "--status", "PENDING,FINISHED", "--page", "2", "--page-size", "5")

    assert json.loads(result.stdout) == page


def test_transfer_list_without_a_filter_asks_for_the_first_page(run, httpx_mock):
    httpx_mock.add_response(url=f"{API}/transfers?page=1&page_size=20", method="GET",
                            json={"data": [], "page": 1, "page_size": 20, "total": 0})

    assert run("agent", "transfer", "list").exit_code == 0


def test_a_code_with_a_slash_stays_one_part_of_the_path(run, httpx_mock):
    # Otherwise "PE01015/history" given as a payee code would ask another endpoint.
    httpx_mock.add_response(method="GET", json={})

    run("agent", "billpay", "detail", "--payee-code", "PE/../x?y")

    assert httpx_mock.get_request().url.raw_path == b"/api/agent/v1/billpay/payees/PE%2F..%2Fx%3Fy"


# --- a transfer is created under a key the agent has before the answer -----------------------------


def test_transfer_create_sends_the_key_it_printed_first(run, httpx_mock):
    def answer(request):
        return httpx.Response(200, json=transfer(
            "PENDING", idempotency_key=json.loads(request.content)["idempotency_key"]))

    httpx_mock.add_callback(answer, url=f"{API}/transfers", method="POST")

    result = run("agent", "transfer", "create", "--to-phone", "416 555 0199", "--amount", "12.50",
                 "--remark", "lunch")

    _, body = sent(httpx_mock)
    key = body.pop("idempotency_key")
    assert body == {"to_phone": "416 555 0199", "amount": "12.50", "remark": "lunch"}
    assert len(key) == 32 and key in result.stderr  # known before the answer, for a run that dies
    assert json.loads(result.stdout)["idempotency_key"] == key


def test_transfer_create_with_an_earlier_key_sends_that_key(run, httpx_mock):
    httpx_mock.add_response(url=f"{API}/transfers", method="POST", json=transfer("PENDING", idempotency_key=KEY))

    run("agent", "transfer", "create", "--to-phone", "416 555 0199", "--amount", "12.50", "--idempotency-key", KEY)

    assert sent(httpx_mock)[1] == {"to_phone": "416 555 0199", "amount": "12.50", "idempotency_key": KEY}


def test_a_transfer_whose_answer_is_lost_says_which_key_to_retry_with(run, httpx_mock):
    httpx_mock.add_exception(httpx.ReadTimeout("no answer"), url=f"{API}/transfers", method="POST")

    with pytest.raises(GatewayConnectionError) as lost:
        run("agent", "transfer", "create", "--to-phone", "416 555 0199", "--amount", "12.50",
            "--idempotency-key", KEY)

    told = lost.value.to_dict()
    assert told["outcome"] == "indeterminate" and told["idempotency_key"] == KEY
    assert f"'snaplii agent transfer create' again with --idempotency-key {KEY}" in told["retry_hint"]
    assert "never a fresh key" in told["retry_hint"]
    assert "'snaplii agent transfer list'" in told["next_step"]
    assert len(httpx_mock.get_requests()) == 1  # never sent a second time


def test_a_transfer_that_could_not_be_sent_is_not_reported_as_unknown(run, httpx_mock):
    httpx_mock.add_exception(httpx.ConnectError("refused"), url=f"{API}/transfers", method="POST")

    with pytest.raises(GatewayConnectionError) as failed:
        run("agent", "transfer", "create", "--to-phone", "416 555 0199", "--amount", "12.50")

    assert failed.value.to_dict()["outcome"] == "not_sent"


# --- the gateway's sentences name its endpoints; the agent reads commands --------------------------


def test_a_creating_transfer_says_which_commands_go_on(run, httpx_mock):
    httpx_mock.add_response(url=f"{API}/transfers", method="POST", json={
        "status": "CREATING", "idempotency_key": KEY, "retry_after_seconds": 3,
        "next_step": f"The create has not resolved yet. After retry_after_seconds, call {TRANSFER_CREATE} again "
                     "with the SAME idempotency_key above (NEVER a fresh key — that can double the transfer), "
                     f"or find the resolved row with {TRANSFER_LIST}."})

    result = run("agent", "transfer", "create", "--to-phone", "416 555 0199", "--amount", "12.50")

    next_step = json.loads(result.stdout)["next_step"]
    assert "run 'snaplii agent transfer create' again with the SAME idempotency_key" in next_step
    assert "find the resolved row with 'snaplii agent transfer list'." in next_step
    assert "/api/" not in result.stdout


def test_cancel_and_finish_name_the_status_command_with_this_transfers_number(run, httpx_mock):
    httpx_mock.add_response(url=f"{API}/transfers/{ORDER_NO}/cancel", method="POST", json=transfer(
        "CANCELLING",
        next_step=f"Cancel accepted but not yet confirmed upstream — poll {TRANSFER_STATUS} for the final state."))
    httpx_mock.add_response(url=f"{API}/transfers/{ORDER_NO}/finish", method="POST", json={
        "error": "unexpected_error", "message": "The request could not be completed.",
        "next_step": f"Call {TRANSFER_STATUS} to see this transfer's current state."})
    status = f"'snaplii agent transfer status --order-no {ORDER_NO}'"

    cancelled = json.loads(run("agent", "transfer", "cancel", "--order-no", ORDER_NO).stdout)
    unknown = json.loads(run("agent", "transfer", "finish", "--order-no", ORDER_NO).stdout)

    assert cancelled["next_step"] == f"Cancel accepted but not yet confirmed upstream — poll {status} for the final state."
    assert unknown["next_step"] == f"Run {status} to see this transfer's current state."


def test_a_bill_whose_result_is_unknown_is_printed_once_with_the_command_that_checks_it(run, httpx_mock):
    # HTTP 200 is not "paid": the answer says the payment may have completed.
    httpx_mock.add_response(url=f"{API}/billpay/pay", method="POST", json={
        "error": "Snaplii did not confirm this payment, so it may have completed.", "error_code": "",
        "outcome": "indeterminate", "paymentNo": PAYMENT_NO,
        "retry_hint": "Do not pay again until you know whether this payment went through: check it with "
                      f"{BILL_PAY_RESULT}, passing this paymentNo as payment_no. If it stays unclear, stop "
                      "and report it."})

    result = run("agent", "billpay", "pay", "--pay-code", "PC1", "--price", "75.25")

    assert result.exit_code == 0
    printed = json.loads(result.stdout)
    assert printed["outcome"] == "indeterminate" and printed["paymentNo"] == PAYMENT_NO
    assert "check it with 'snaplii agent billpay result', passing this paymentNo" in printed["retry_hint"]
    assert len(httpx_mock.get_requests()) == 1


def test_a_bill_not_covered_and_a_payment_still_processing_name_the_result_command(run, httpx_mock):
    httpx_mock.add_response(url=f"{API}/billpay/pay", method="POST", json={
        "orderNo": "BP1", "paymentNo": PAYMENT_NO, "orderStatus": "WAIT_PAYMENT",
        "paypal_approval_url": "https://pay.example/x",
        "warning": "This bill is not paid yet. If you are not sure whether this bill got paid, check "
                   f"{BILL_PAY_RESULT} with its paymentNo first, then decide."})
    httpx_mock.add_response(url=f"{API}/billpay/pay-result", method="POST", json={
        "status": "PROCESSING",
        "next_step": f"Payment still processing. Wait a moment and call {BILL_PAY_RESULT} again."})

    not_covered = json.loads(run("agent", "billpay", "pay", "--pay-code", "PC1", "--price", "75.25").stdout)
    processing = json.loads(run("agent", "billpay", "result", "--payment-no", PAYMENT_NO).stdout)

    assert "check 'snaplii agent billpay result' with its paymentNo first" in not_covered["warning"]
    assert not_covered["paypal_approval_url"] == "https://pay.example/x"  # a link is left as it is
    assert processing["next_step"] == ("Payment still processing. Wait a moment and run "
                                       "'snaplii agent billpay result' again.")


@pytest.mark.parametrize("actions, bill, create, listed, status", [
    (CLI_COMMANDS, "'snaplii agent billpay result'", "'snaplii agent transfer create'",
     "'snaplii agent transfer list'", "'snaplii agent transfer status --order-no ORDER_NO'"),
    (MCP_TOOLS, "snaplii_agent_billpay_result", "snaplii_agent_transfer_create", "snaplii_agent_transfer_list",
     "snaplii_agent_transfer_status with order_no of that transfer"),
], ids=["cli", "mcp"])
def test_every_endpoint_the_gateway_names_has_a_command_and_a_tool(actions, bill, create, listed, status):
    sentence = f"{BILL_PAY_RESULT} | {TRANSFER_CREATE} | {TRANSFER_LIST} | {TRANSFER_STATUS}"

    assert with_endpoints_named_in(actions, {"rows": [{"next_step": sentence}], "total": 1}) == {
        "rows": [{"next_step": f"{bill} | {create} | {listed} | {status}"}], "total": 1}


def test_a_bill_payment_whose_answer_is_lost_is_never_sent_again(run, httpx_mock):
    httpx_mock.add_exception(httpx.ReadTimeout("no answer"), url=f"{API}/billpay/pay", method="POST")

    with pytest.raises(GatewayConnectionError) as lost:
        run("agent", "billpay", "pay", "--pay-code", "PC1", "--price", "75.25")

    told = lost.value.to_dict()
    assert told["outcome"] == "indeterminate"
    assert "Do not pay it again" in told["retry_hint"] and "Snaplii app" in told["retry_hint"]
    assert len(httpx_mock.get_requests()) == 1


@pytest.mark.parametrize("command, path, what_to_do", [
    (["billpay", "pay", "--pay-code", "PC1", "--price", "75.25"], "/billpay/pay", "Do not pay it again"),
    (["transfer", "create", "--to-phone", "416 555 0199", "--amount", "12.50", "--idempotency-key", KEY],
     "/transfers", f"again with --idempotency-key {KEY}"),
])
def test_a_gateway_error_on_a_call_that_moves_money_says_it_may_have_gone_through(run, httpx_mock, command, path,
                                                                                  what_to_do):
    httpx_mock.add_response(url=API + path, method="POST", status_code=502, json={"message": "Bad gateway"})

    with pytest.raises(GatewayApiError) as failed:
        run("agent", *command)

    told = failed.value.to_dict()
    assert told["outcome"] == "indeterminate" and told["status_code"] == 502
    assert what_to_do in told["retry_hint"]
    assert len(httpx_mock.get_requests()) == 1  # never sent a second time


def test_a_gateway_error_on_a_call_that_only_reads_is_a_plain_error(run, httpx_mock):
    httpx_mock.add_response(url=f"{API}/billpay/payees", method="GET", status_code=502, json={"message": "Bad gateway"})

    with pytest.raises(GatewayApiError) as failed:
        run("agent", "billpay", "payees")

    assert "outcome" not in failed.value.to_dict()


def test_a_quote_whose_answer_is_lost_is_not_a_payment_that_may_have_gone_through(run, httpx_mock):
    httpx_mock.add_exception(httpx.ReadTimeout("no answer"), url=f"{API}/billpay/quote", method="POST")

    with pytest.raises(GatewayConnectionError) as lost:
        run("agent", "billpay", "quote", "--pay-code", "PC1", "--price", "75.25")

    assert lost.value.to_dict()["outcome"] == "not_sent"


# --- what the gateway refuses ---------------------------------------------------------------------


def test_a_payment_the_connections_settings_refuse_shows_the_gateways_code_and_words(run, httpx_mock):
    httpx_mock.add_response(url=f"{API}/billpay/pay", method="POST", status_code=403, json={
        "code": "refused", "message": "MCA20110: Payment category disabled. Enable it in AI connections."})

    with pytest.raises(GatewayApiError) as refused:
        run("agent", "billpay", "pay", "--pay-code", "PC1", "--price", "75.25")

    told = refused.value.to_dict()
    assert told["code"] == "refused" and told["status_code"] == 403
    assert told["error"] == "MCA20110: Payment category disabled. Enable it in AI connections."


def test_arguments_the_gateway_refuses_show_what_is_wrong(run, httpx_mock):
    httpx_mock.add_response(url=f"{API}/transfers", method="POST", status_code=400, json={
        "code": "invalid-arguments", "message": "amount: must be a string"})

    with pytest.raises(GatewayApiError) as refused:
        run("agent", "transfer", "create", "--to-phone", "416 555 0199", "--amount", "x")

    told = refused.value.to_dict()
    assert told["code"] == "invalid-arguments" and told["error"] == "amount: must be a string"


def test_a_connection_whose_access_ended_says_to_connect_again_in_the_gateways_words(run, agent_config, httpx_mock):
    httpx_mock.add_response(url=f"{API}/transfers", method="POST", status_code=409, json={
        "code": "reconnect-needed",
        "message": f"{SESSION_EXPIRED} {UNSENT_TRANSFERS} idempotency_key: {KEY}. After reconnecting, if a retry "
                   "is appropriate, reuse this key with the identical request; never retry automatically."})

    with pytest.raises(ConnectError) as ended:
        run("agent", "transfer", "create", "--to-phone", "416 555 0199", "--amount", "12.50",
            "--idempotency-key", KEY)

    message = ended.value.message
    assert message.startswith("This call charged nothing.")
    assert "check them with 'snaplii agent transfer list'." in message
    assert f"idempotency_key: {KEY}" in message
    assert message.endswith("Run 'snaplii agent connect --agent NAME --phone NUMBER' and ask the user to approve.")
    assert "/api/" not in message
    # The token still signs the agent in: it is kept, and the user's approval replaces the connection.
    assert agent_config.get_agent_secret(AGENT_TOKEN_NAME) == AGENT_TOKEN


def test_a_token_that_stopped_working_says_to_connect_again(run, httpx_mock):
    httpx_mock.add_response(url=f"{API}/billpay/payees", method="GET", status_code=401, json=TOKEN_REFUSED)

    with pytest.raises(ConnectError, match="isn't connected any more"):
        run("agent", "billpay", "payees")


@pytest.mark.parametrize("command", [["billpay", "payees"], ["transfer", "list"],
                                     ["transfer", "create", "--to-phone", "416 555 0199", "--amount", "12.50"]])
def test_before_connecting_nothing_is_sent(run_agent_cli, httpx_mock, command):
    with pytest.raises(ConnectError, match="isn't connected by phone yet"):
        run_agent_cli("agent", *command)

    assert httpx_mock.get_requests() == []


# --- waiting for a transfer -----------------------------------------------------------------------


def test_status_with_wait_asks_until_the_transfer_stops_changing(run, httpx_mock):
    for status in ("PENDING", "PENDING", "FINISHED"):
        httpx_mock.add_response(url=f"{API}/transfers/{ORDER_NO}", method="GET", json=transfer(status))

    result = run("agent", "transfer", "status", "--order-no", ORDER_NO, "--wait")

    printed = json.loads(result.stdout)
    assert printed["status"] == "FINISHED" and "wait_timed_out" not in printed
    assert len(httpx_mock.get_requests()) == 3


def test_status_with_wait_stops_at_its_timeout_and_says_how_to_go_on(run, httpx_mock):
    httpx_mock.add_response(url=f"{API}/transfers/{ORDER_NO}", method="GET", json=transfer("PENDING"))

    result = run("agent", "transfer", "status", "--order-no", ORDER_NO, "--wait", "--timeout", "0")

    printed = json.loads(result.stdout)
    assert printed["status"] == "PENDING" and printed["wait_timed_out"] is True
    assert "run this command again" in printed["next_step"]


def test_status_with_wait_stops_on_an_answer_that_is_an_error(run, httpx_mock):
    httpx_mock.add_response(url=f"{API}/transfers/{ORDER_NO}", method="GET", json={
        "error": "Transfer not found.", "code": "TRANSFER_NOT_FOUND", "retryable": False})

    result = run("agent", "transfer", "status", "--order-no", ORDER_NO, "--wait")

    assert json.loads(result.stdout)["code"] == "TRANSFER_NOT_FOUND"
    assert len(httpx_mock.get_requests()) == 1
