from __future__ import annotations

import time
import uuid

import click

from snaplii.commands.agent_connection import CLI_COMMANDS, connect_hint
from snaplii.commands.agent_orders import ConnectedAgent
from snaplii.exceptions import GatewayApiError, GatewayConnectionError
from snaplii.output import print_json

# How an agent connected by phone pays a bill or sends money for its user, from their Snaplii Cash
# (`snaplii agent billpay ...`, `snaplii agent transfer ...`). No API key is needed. The commands and
# their options are those of `snaplii billpay` and `snaplii transfer`, which use an API-key session.
#
# The gateway runs its remote MCP server's bill pay and transfer tools for these calls, so each answer
# is that tool's JSON, already summarised: a command prints it as it is. HTTP 200 is not "paid" or
# "sent". The answer says what happened:
#
#   result, next_step         paid, created, cancelled ...
#   warning                   a bill Snaplii Cash did not cover: not paid
#   error, error_code / code  Snaplii refused it; nothing was charged
#   outcome: indeterminate    result unknown: it may have gone through. Find out before paying again
#
# The gateway refuses with 400 (arguments), 403 (the connection's settings in the Snaplii app do
# not allow it) and 409 (the connection's access to Snaplii ended: connect again); nothing was
# sent to Snaplii then. Nothing here sends a bill payment or a transfer a second time.
#
# The gateway's sentences name its own endpoints, as its orders and top-ups do. An agent uses this
# CLI or the MCP server's tools and never the API, so each endpoint is said as the command or the
# tool that calls it (`actions`: CLI_COMMANDS or MCP_TOOLS).
#
# The MCP server's snaplii_agent_billpay_* and snaplii_agent_transfer_* tools do the same through
# BillsAndTransfers below.

_AGENT_API = "/api/agent/v1"
# A transfer in one of these has stopped changing.
TRANSFER_STATUSES_THAT_ARE_FINAL = ("FINISHED", "CANCELLED", "FAILED")
_TRANSFER_POLL_INTERVAL_SECONDS = 3


def endpoint_names(actions, order_no: str | None = None) -> tuple:
    """The endpoints the gateway's sentences name, and what calls each one for this agent. The
    longest comes first: the transfer list's name is the start of one transfer's."""
    return (
        (f"GET {_AGENT_API}/transfers/{{order_no}}", actions.transfer(order_no)),
        (f"POST {_AGENT_API}/billpay/pay-result", actions.bill_payment),
        (f"POST {_AGENT_API}/transfers", actions.transfer_create),
        (f"GET {_AGENT_API}/transfers", actions.transfer_list),
    )


def with_endpoints_named_in(actions, answer, order_no: str | None = None):
    """A gateway answer (or one sentence of it) with every endpoint it names said in `actions`'
    terms. `order_no` is the transfer a sentence about "this transfer" means."""
    names = endpoint_names(actions, order_no)

    def reworded(value):
        if isinstance(value, str):
            for endpoint, name in names:
                value = (value.replace(f"call {endpoint}", f"{actions.run} {name}")
                         .replace(f"Call {endpoint}", f"{actions.run.capitalize()} {name}")
                         .replace(endpoint, name))
            return value
        if isinstance(value, dict):
            return {key: reworded(item) for key, item in value.items()}
        if isinstance(value, list):
            return [reworded(item) for item in value]
        return value

    return reworded(answer)


class AnswerLost(GatewayConnectionError):
    """A bill payment or a transfer was sent and no answer came back, so it may have gone through.
    Says what this agent does about it, in place of the general hint."""

    def __init__(self, lost: GatewayConnectionError, what_to_do: dict):
        super().__init__(lost.url, lost.cause, indeterminate=True)
        self._what_to_do = what_to_do

    def to_dict(self) -> dict:
        return {**super().to_dict(), **self._what_to_do}


class GatewayFailedAfterSending(GatewayApiError):
    """The gateway answered a bill payment or a transfer with a server error (5xx), so it may have
    gone through. Says what this agent does about it."""

    def __init__(self, failure: GatewayApiError, what_to_do: dict):
        super().__init__(failure.status_code, failure.body, failure.endpoint)
        self._what_to_do = what_to_do

    def to_dict(self) -> dict:
        return {**super().to_dict(), "outcome": "indeterminate", **self._what_to_do}


def outcome_not_known(failure: Exception, what_to_do: dict) -> Exception | None:
    """`failure` of a call that moves money, as the error that says it may have gone through and
    what this agent does about it. None when nothing reached Snaplii: the gateway refused the call
    (4xx), or the request was never sent."""
    if isinstance(failure, GatewayConnectionError) and failure.indeterminate:
        return AnswerLost(failure, what_to_do)
    if isinstance(failure, GatewayApiError) and failure.status_code >= 500:
        return GatewayFailedAfterSending(failure, what_to_do)
    return None


class BillsAndTransfers(ConnectedAgent):
    """The bill pay and transfer calls of an agent connected by phone, each one request, with every
    endpoint the gateway's sentences name said in `actions`' terms. Refuses to be made when this
    configuration holds no long-term token."""

    def bill_payees(self) -> dict:
        return self._ask(self._client.list_agent_bill_payees)

    def bill_payee(self, payee_code: str) -> dict:
        return self._ask(self._client.get_agent_bill_payee, payee_code)

    def bill_history(self, payee_code: str) -> dict:
        return self._ask(self._client.get_agent_bill_history, payee_code)

    def save_bill(self, payee_code: str, first_name: str, last_name: str, amount: str, account: str,
                  phone: str | None = None, email: str | None = None, remark: str | None = None) -> dict:
        return self._ask(self._client.save_agent_bill, payee_code, first_name, last_name, amount, account,
                         phone, email, remark)

    def bill_vouchers(self, pay_code: str, price: str) -> dict:
        return self._ask(self._client.list_agent_bill_vouchers, pay_code, price)

    def quote_bill(self, pay_code: str, price: str, voucher_id: str | None = None) -> dict:
        return self._ask(self._client.quote_agent_bill, pay_code, price, voucher_id)

    def pay_bill(self, pay_code: str, price: str, voucher_id: str | None = None) -> dict:
        """Pays the bill at once. A lost answer or a gateway failure raises an error that says the
        bill may be paid: a bill payment has no idempotency key, and with no paymentNo there is
        nothing to check it with."""
        try:
            return self._ask(self._client.pay_agent_bill, pay_code, price, voucher_id)
        except (GatewayConnectionError, GatewayApiError) as failure:
            bill_may_be_paid = outcome_not_known(failure, {
                "retry_hint": "It is not known whether this bill was paid, and no paymentNo came back to check "
                              "it with. Do not pay it again; ask the user to check this bill in the Snaplii app, "
                              "then stop."})
            if bill_may_be_paid is None:
                raise
            raise bill_may_be_paid from failure

    def bill_payment(self, payment_no: str) -> dict:
        return self._ask(self._client.get_agent_bill_payment, payment_no)

    def create_transfer(self, to_phone: str, amount: str, remark: str | None, idempotency_key: str) -> dict:
        """Creates a transfer under `idempotency_key`. A lost answer or a gateway failure raises an
        error that carries that key: only the same key with the identical request is safe to send again."""
        try:
            return self._ask(self._client.create_agent_transfer, to_phone, amount, remark, idempotency_key)
        except (GatewayConnectionError, GatewayApiError) as failure:
            actions = self._actions
            transfer_may_exist = outcome_not_known(failure, {
                "idempotency_key": idempotency_key,
                "next_step": f"Before creating it again, {actions.run} {actions.transfer_list} without status "
                             "(newest first) to see whether it was created.",
                "retry_hint": f"If you retry, {actions.run} {actions.transfer_create_again(idempotency_key)} "
                              "— never a fresh key."})
            if transfer_may_exist is None:
                raise
            raise transfer_may_exist from failure

    def transfers(self, status: str | None = None, page: int = 1, page_size: int = 20) -> dict:
        return self._ask(self._client.list_agent_transfers, status, page, page_size)

    def transfer(self, order_no: str) -> dict:
        return self._ask(self._client.get_agent_transfer, order_no, order_no=order_no)

    def cancel_transfer(self, order_no: str) -> dict:
        return self._ask(self._client.cancel_agent_transfer, order_no, order_no=order_no)

    def finish_transfer(self, order_no: str) -> dict:
        return self._ask(self._client.finish_agent_transfer, order_no, order_no=order_no)

    def _ask(self, gateway_call, *arguments, order_no: str | None = None) -> dict:
        try:
            answer = super()._ask(gateway_call, *arguments)
        except GatewayApiError as refusal:
            # 400 or 403: nothing was sent to Snaplii. The gateway's own words go to the agent.
            for field in ("message", "friendly_message"):
                if isinstance(refusal.body.get(field), str):
                    refusal.body[field] = with_endpoints_named_in(self._actions, refusal.body[field], order_no)
            raise
        return with_endpoints_named_in(self._actions, answer, order_no or answer.get("order_no"))

    def _access_to_snaplii_ended(self, refusal: GatewayApiError) -> str:
        """The gateway's own sentence: it says that nothing was charged, and what to check about
        earlier payments and unsent transfers after connecting again."""
        gateways_words = refusal.body.get("message")
        if not isinstance(gateways_words, str) or not gateways_words.strip():
            return super()._access_to_snaplii_ended(refusal)
        return f"{with_endpoints_named_in(self._actions, gateways_words.strip())} {connect_hint(self._actions)}"


def transfer_still_changing(transfer: dict) -> bool:
    """Whether asking about this transfer again can show another status."""
    return "error" not in transfer and transfer.get("status") not in TRANSFER_STATUSES_THAT_ARE_FINAL


@click.group("billpay")
def agent_billpay_group():
    """Pay a Canadian bill from the user's Snaplii Cash, with the phone connection.

    In this order: payees → detail → save → vouchers (optional) → quote →
    pay → result. 'save' returns the payCode that 'vouchers', 'quote' and
    'pay' take. Once sent, a bill payment cannot be undone.
    Bill payments count toward this agent's daily limit.
    More: snaplii help bill
    """


@agent_billpay_group.command("payees")
@click.pass_context
def agent_billpay_payees_cmd(ctx):
    """List available billers/payees."""
    print_json(_bills_and_transfers(ctx).bill_payees())


@agent_billpay_group.command("detail")
@click.option("--payee-code", required=True, help="Payee code from 'agent billpay payees'")
@click.pass_context
def agent_billpay_detail_cmd(ctx, payee_code):
    """Get payee details and account validation rules.

    Check the account number against `accountRegex` before `agent billpay save`.
    """
    print_json(_bills_and_transfers(ctx).bill_payee(payee_code))


@agent_billpay_group.command("history")
@click.option("--payee-code", required=True, help="Payee code")
@click.pass_context
def agent_billpay_history_cmd(ctx, payee_code):
    """Get previous bill pay info for autofill.

    The instruction saved earlier for this payee: the payer's name and the
    account, to reuse in `agent billpay save`. It is not a list of what was paid.
    """
    print_json(_bills_and_transfers(ctx).bill_history(payee_code))


@agent_billpay_group.command("save")
@click.option("--payee-code", required=True, help="Payee code")
@click.option("--first-name", required=True, help="Payer first name")
@click.option("--last-name", required=True, help="Payer last name")
@click.option("--amount", required=True, help="Payment amount")
@click.option("--account", required=True, help="Account number at the biller")
@click.option("--phone", default=None, help="Payer phone (optional)")
@click.option("--email", default=None, help="Payer email (optional)")
@click.option("--remark", default=None, help="Memo (optional)")
@click.pass_context
def agent_billpay_save_cmd(ctx, payee_code, first_name, last_name, amount, account, phone, email, remark):
    """Save bill pay instruction and get a payCode for checkout.

    Nothing is paid yet. The `payCode` in the result is what
    `agent billpay vouchers`, `agent billpay quote` and `agent billpay pay` take.
    """
    print_json(_bills_and_transfers(ctx).save_bill(
        payee_code, first_name, last_name, amount, account, phone=phone, email=email, remark=remark))


@agent_billpay_group.command("vouchers")
@click.option("--pay-code", required=True, help="payCode from 'agent billpay save'")
@click.option("--price", required=True, help="Bill amount")
@click.pass_context
def agent_billpay_vouchers_cmd(ctx, pay_code, price):
    """List available vouchers for this bill payment.

    Pass one voucher's ID as --voucher-id to `agent billpay quote` and `agent billpay pay`.
    """
    print_json(_bills_and_transfers(ctx).bill_vouchers(pay_code, price))


@agent_billpay_group.command("quote")
@click.option("--pay-code", required=True, help="payCode from 'agent billpay save'")
@click.option("--price", required=True, help="Bill amount")
@click.option("--voucher-id", default=None, help="Specific voucher ID to apply")
@click.pass_context
def agent_billpay_quote_cmd(ctx, pay_code, price, voucher_id):
    """Get a price quote before paying the bill. Nothing is charged.

    Shows the voucher, the Snaplii Cash applied and `you_pay`: the amount
    still uncovered. When `you_pay` is above 0, Snaplii Cash does not cover
    the bill and `agent billpay pay` cannot pay it: top up first
    (snaplii help top-up).
    """
    print_json(_bills_and_transfers(ctx).quote_bill(pay_code, price, voucher_id))


@agent_billpay_group.command("pay")
@click.option("--pay-code", required=True, help="payCode from 'agent billpay save'")
@click.option("--price", required=True, help="Bill amount")
@click.option("--voucher-id", default=None, help="Specific voucher ID to apply")
@click.pass_context
def agent_billpay_pay_cmd(ctx, pay_code, price, voucher_id):
    """Pay the bill from Snaplii Cash balance.

    The charge happens as soon as the command runs, and counts toward this
    agent's daily limit. Once sent, a bill payment cannot be undone. Read the
    answer: `result` says it is paid, `warning` that it is not, and
    `outcome: indeterminate` that it may be. Then don't pay again: if a
    paymentNo came back, check it with
    `snaplii agent billpay result --payment-no <paymentNo>`; if none did, the
    user checks the bill in the Snaplii app.
    """
    print_json(_bills_and_transfers(ctx).pay_bill(pay_code, price, voucher_id))


@agent_billpay_group.command("result")
@click.option("--payment-no", required=True, help="paymentNo from 'agent billpay pay'")
@click.pass_context
def agent_billpay_result_cmd(ctx, payment_no):
    """Check bill pay payment result.

    Use the `paymentNo` that `agent billpay pay` returned. After a payment whose
    answer was unclear, check here before anything else.
    """
    print_json(_bills_and_transfers(ctx).bill_payment(payment_no))


@click.group("transfer")
def agent_transfer_group():
    """Send Snaplii Cash to a phone number, with the phone connection.

    A new transfer stays cancellable until auto_finish_at (~5 minutes), then
    the gateway sends it automatically. 'finish' sends it immediately.
    Transfers count toward this agent's daily limit.
    More: snaplii help send
    """


@agent_transfer_group.command("create")
@click.option("--to-phone", required=True, help="Recipient's phone number (any format)")
@click.option("--amount", required=True,
              help='Amount to send as a string, e.g. "12.50" (minimum 1.00)')
@click.option("--remark", default=None,
              help="Optional note to the recipient (max 200 characters)")
@click.option("--idempotency-key", default=None,
              help="ONLY to retry the identical request (after a CREATING status or a result that is "
                   "not known). Omit otherwise: a fresh key is made for each request.")
@click.pass_context
def agent_transfer_create_cmd(ctx, to_phone, amount, remark, idempotency_key):
    """Create a transfer (cancellable ~5 min, then sends automatically).

    The result gives the amount, the masked recipient (`to_phone_masked`) and
    the time until which it can be cancelled (`auto_finish_at`): tell the user
    all three. A `cross_currency_notice` in the result means the recipient
    receives another amount and currency: show it to the user, who keeps or
    cancels the transfer. A `status` of CREATING means the outcome is not
    known yet: run this again with the same --idempotency-key, never a new
    one. A `retry_hint` in the answer says which key a retry takes.
    """
    agent = _bills_and_transfers(ctx)
    key = idempotency_key or uuid.uuid4().hex
    # Printed first, so a run that dies before the answer can still be repeated with the same key.
    click.echo(f"Creating with idempotency key {key}", err=True)
    print_json(agent.create_transfer(to_phone, amount, remark, key))


@agent_transfer_group.command("cancel")
@click.option("--order-no", required=True, help="Order number from 'agent transfer create'")
@click.pass_context
def agent_transfer_cancel_cmd(ctx, order_no):
    """Cancel a PENDING transfer (allowed until auto_finish_at)."""
    print_json(_bills_and_transfers(ctx).cancel_transfer(order_no))


@agent_transfer_group.command("finish")
@click.option("--order-no", required=True, help="Order number from 'agent transfer create'")
@click.pass_context
def agent_transfer_finish_cmd(ctx, order_no):
    """Send the transfer NOW (only when the user explicitly asks).

    This shortens the undo window and cannot be undone once settled.
    """
    print_json(_bills_and_transfers(ctx).finish_transfer(order_no))


@agent_transfer_group.command("status")
@click.option("--order-no", required=True, help="Order number from 'agent transfer create'")
@click.option("--wait", is_flag=True,
              help="Poll every 3s until FINISHED / CANCELLED / FAILED (or timeout)")
@click.option("--timeout", default=120, show_default=True,
              help="Max seconds to poll with --wait")
@click.pass_context
def agent_transfer_status_cmd(ctx, order_no, wait, timeout):
    """Get one transfer; --wait polls until it reaches a terminal state.

    --timeout is shorter than the undo window: right after `agent transfer create`,
    use about 330 to wait until the transfer has sent itself. An answer with
    `wait_timed_out: true` is not an error; run the same command again.
    FAILED carries the reason in `fail_message`.
    """
    agent = _bills_and_transfers(ctx)
    transfer = agent.transfer(order_no)
    if wait:
        deadline = time.monotonic() + timeout
        while transfer_still_changing(transfer) and time.monotonic() < deadline:
            time.sleep(_TRANSFER_POLL_INTERVAL_SECONDS)
            transfer = agent.transfer(order_no)
        if transfer_still_changing(transfer):
            transfer["wait_timed_out"] = True
            transfer["next_step"] = ("Still not FINISHED, CANCELLED or FAILED: run this command again to keep "
                                     "waiting.")
    print_json(transfer)


@agent_transfer_group.command("list")
@click.option("--status", default=None,
              help="Comma-separated status filter, e.g. PENDING,FINISHED")
@click.option("--page", default=1, show_default=True)
@click.option("--page-size", default=20, show_default=True)
@click.pass_context
def agent_transfer_list_cmd(ctx, status, page, page_size):
    """List this connection's transfers, newest first."""
    print_json(_bills_and_transfers(ctx).transfers(status, page, page_size))


def _bills_and_transfers(ctx) -> BillsAndTransfers:
    return BillsAndTransfers(ctx.obj["client"], ctx.obj["config_store"], CLI_COMMANDS)
