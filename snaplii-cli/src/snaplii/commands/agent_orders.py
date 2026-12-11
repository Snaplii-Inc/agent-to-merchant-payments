from __future__ import annotations

import time
import uuid

import click

from snaplii.client import GatewayClient
from snaplii.commands.agent_connection import (
    CLI_COMMANDS,
    connect_hint,
    format_money,
    raise_if_not_signed_in,
)
from snaplii.config_store import AGENT_TOKEN, ConfigStore
from snaplii.exceptions import ConnectError, GatewayApiError
from snaplii.output import print_json

# How a top-up can be paid, as the gateway names it (payment_method). The MCP tool lists the same.
PAYMENT_METHODS = ("stripe", "alipay", "stablecoin")

# How an agent connected by phone buys a gift card for its user, under its own daily limit:
#
#   1. `snaplii agent balance`: the user's Snaplii Cash and what is left of this agent's daily limit.
#      `snaplii agent catalog`: the brands Snaplii sells; `snaplii agent catalog BRAND_ID`: a brand's
#      cards, each with the item_id and price to buy it with.
#   2. `snaplii agent buy --item-id ID --price 25`: starts an order. Its status says what happened:
#        PAID          the card is in the user's Snaplii wallet
#        NEEDS_TOP_UP  Snaplii Cash is short by gap_cents: `snaplii agent top-up AMOUNT` (the user
#                      pays on the link texted to them), then `snaplii agent order ORDER_ID --continue`
#        OVER_LIMIT    over this agent's daily limit: the user buys it in the Snaplii app. Final
#        REFUSED       Snaplii refused it; nothing was charged. Final
#        UNKNOWN       Snaplii didn't confirm the payment: never order again
#        EXPIRED       waited for a top-up too long and was closed; nothing was charged. Final
#   3. `snaplii agent card ORDER_ID`: the code and PIN of a PAID order's card, for the merchant's
#      checkout. `snaplii agent orders` lists this connection's last 20 orders, newest first, to find
#      an order again. Cards bought in the Snaplii app or with an API key are not there.
#
# `snaplii agent top-up 50` asks the user to add 50 dollars to their Snaplii Cash. The gateway texts
# the pay link to the phone that approved the agent (texted_to); where it may also show it (local
# runs, staging) it answers it as pay_url, and this prints it for the agent to give to the user too.
# The user pays there with Apple Pay or Google Pay; `--payment-method alipay` makes it Alipay's page
# instead, and `--payment-method stablecoin` a page that shows where to send USDC or USDT from the
# user's own wallet, which takes minutes to arrive. It returns once the top-up is made, with its id. An agent that asked too often in the
# last hour can't ask again yet.
# `snaplii agent top-up-status ID` then shows where the top-up is:
#        CREATED    waiting for the user to pay
#        PAID       the user paid; Snaplii is adding the money to Snaplii Cash
#        CREDITED   the money is in Snaplii Cash. Final
#        EXPIRED    not paid before its expires_at (the gateway sets how long that is). Final
#        FAILED     it couldn't be started, its link couldn't be texted, or the payment failed;
#                   nobody was charged. Final
#        REVIEW     Snaplii is checking the payment by hand
#        CANCELLED  taken back before anybody paid. Final
# `snaplii agent top-up-cancel ID` takes back a top-up nobody paid yet: one unpaid top-up is open at
# a time, so this is how the agent asks for another amount or payment method without waiting.
#
# What the agent does next is the gateway's to say: each order and top-up comes with a next_step
# sentence. For the statuses whose sentence names the gateway's own API calls, this words it with
# this CLI's commands instead, as an agent uses the CLI and never the API; any other is printed as
# it is.
#
# The MCP server's snaplii_agent_* tools do the same through ConnectedAgent below, which words
# every sentence for whoever asks: this CLI's commands, or the server's tools (`actions`).

# The statuses a command keeps asking the gateway about, because they change within seconds or
# minutes. Not every status that can still change: an order in NEEDS_TOP_UP waits for a top-up, and
# a top-up in REVIEW for a person at Snaplii.
ORDER_STATUSES_TO_POLL = ("PAYING",)
ORDER_POLL_INTERVAL_SECONDS = 2
_TOP_UP_STATUSES_TO_POLL = ("CREATED", "PAID")
_TOP_UP_POLL_INTERVAL_SECONDS = 5


class ConnectedAgent:
    """The gateway calls of an agent connected by phone, each one request, with every sentence the
    agent reads worded in `actions` (CLI_COMMANDS or MCP_TOOLS). Refuses to be made when this
    configuration holds no long-term token."""

    def __init__(self, client: GatewayClient, store: ConfigStore, actions):
        self._client, self._store, self._actions = client, store, actions
        self._agent_token = store.get_agent_secret(AGENT_TOKEN)
        if not self._agent_token:
            raise ConnectError("This agent isn't connected by phone yet. " + connect_hint(actions))

    def balance(self) -> dict:
        """The user's Snaplii Cash and what is left of this agent's daily limit, also as money."""
        balance = self._ask(self._client.get_agent_balance)
        for name in ("cash", "daily_limit", "spent_today", "available_today"):
            cents = balance.get(name + "_cents")
            if isinstance(cents, int):
                balance[name] = format_money(cents, balance.get("currency"))
        return balance

    def catalog(self, brand_id: str | None = None) -> dict:
        """The brands Snaplii sells, or one brand's cards."""
        if brand_id:
            return self._ask(self._client.get_agent_brand, brand_id)
        return self._ask(self._client.get_agent_catalog)

    def start_order(self, item_id: str, price: str, idempotency_key: str) -> dict:
        return self._ask(self._client.create_agent_order, item_id, price, idempotency_key)

    def order(self, order_id: str) -> dict:
        return self._ask(self._client.get_agent_order, order_id)

    def continue_order(self, order_id: str) -> dict:
        return self._ask(self._client.continue_agent_order, order_id)

    def orders(self) -> dict:
        """This connection's last orders (the gateway answers at most 20), newest first, each as
        order_to_show words it, with what the list leaves out."""
        listed = self._ask(self._client.list_agent_orders).get("orders") or []
        orders = [self.order_to_show(order) for order in listed]
        return {"orders": orders, "next_step": _orders_next_step(orders, self._actions)}

    def card(self, order_id: str) -> dict:
        """A PAID order's card: its code (card_code) and PIN, which are confidential."""
        card = self._ask(self._client.get_agent_card, order_id)
        card["next_step"] = CARD_NEXT_STEP
        return card

    def order_to_show(self, order: dict) -> dict:
        """The order with its amounts as money and its next_step."""
        for name in ("amount", "gap"):
            cents = order.get(name + "_cents")
            if isinstance(cents, int):
                order[name] = format_money(cents, order.get("currency"))
        return _order_with_next_step(order, self._actions)

    def start_top_up(self, amount: str, payment_method: str | None = None) -> dict:
        top_up = self._ask(self._client.start_top_up, amount, payment_method)
        if top_up.get("status") == "CREATED" and top_up.get("payment_method") is None:
            # Older gateways omit the method. Only this first response has request context:
            # later status queries must not guess that a missing method means the default.
            top_up["payment_method"] = payment_method.lower() if payment_method else "stripe"
        return _top_up_with_next_step(top_up, self._actions)

    def top_up(self, top_up_id: str) -> dict:
        return self._ask(self._client.get_top_up, top_up_id)

    def cancel_top_up(self, top_up_id: str) -> dict:
        return self._ask(self._client.cancel_top_up, top_up_id)

    def top_up_to_show(self, top_up: dict) -> dict:
        """The top-up with its next_step, its amount as money ("CA$50.00") and, once CREDITED, the
        user's Snaplii Cash, which is one more call to the gateway (GET balance)."""
        _top_up_with_next_step(top_up, self._actions)
        if isinstance(top_up.get("amount_cents"), int):
            top_up["amount"] = format_money(top_up["amount_cents"], top_up.get("currency"))
        if top_up.get("status") == "CREDITED":
            balance = self._ask(self._client.get_agent_balance)
            if isinstance(balance.get("cash_cents"), int):
                top_up["cash"] = format_money(balance["cash_cents"], balance.get("currency"))
        return top_up

    def add_referral_code(self, code: str) -> dict:
        """Adds a referral code or invite link to the user's account. Its answer says whether it was
        added (`added`) and, when not, why (`reason`, `error`)."""
        return self._ask(self._client.agent_referral_add, code)

    def _ask(self, gateway_call, *arguments) -> dict:
        try:
            return gateway_call(self._agent_token, *arguments)
        except GatewayApiError as e:
            raise_if_not_signed_in(e, self._client, self._store, self._actions)
            if e.body.get("code") == "reconnect-needed":
                # The agent's token still signs the agent in, but its access to Snaplii is gone.
                raise ConnectError(self._access_to_snaplii_ended(e)) from e
            raise

    def _access_to_snaplii_ended(self, refusal: GatewayApiError) -> str:
        """What the agent is told when the gateway answers `reconnect-needed`."""
        return "This agent's access to Snaplii has ended or was never set up. " + connect_hint(self._actions)


@click.command("balance")
@click.pass_context
def agent_balance_cmd(ctx):
    """Show the user's Snaplii Cash and what is left of this agent's daily limit."""
    print_json(_connected_agent(ctx).balance())


@click.command("catalog")
@click.argument("brand_id", required=False)
@click.pass_context
def agent_catalog_cmd(ctx, brand_id):
    """List the gift card brands Snaplii sells, or one brand's cards (BRAND_ID).

    A card's item_id and price are what 'snaplii agent buy' takes.
    """
    print_json(_connected_agent(ctx).catalog(brand_id))


@click.command("buy")
@click.option("--item-id", required=True, help="Item ID: {cardBrandId}-{cardTemplateId}")
@click.option("--price", required=True, help="Price in dollars, e.g. 25")
@click.option(
    "--key",
    default=None,
    help="Idempotency key of this purchase. Pass the key an earlier run printed to ask about "
    "that order again instead of buying a second time.",
)
@click.option("--timeout", type=int, default=60, show_default=True, help="Seconds to wait while Snaplii is paying")
@click.pass_context
def agent_buy_cmd(ctx, item_id, price, key, timeout):
    """Buy a gift card for the user from their Snaplii Cash, under this agent's daily limit.

    Prints the order and what to do next. Never buys twice for the same --key.
    """
    agent = _connected_agent(ctx)
    key = key or "cli-" + uuid.uuid4().hex
    # Printed first, so a run that dies before the answer can still be asked about with --key.
    click.echo(f"Ordering with idempotency key {key}", err=True)
    order = agent.start_order(item_id, price, key)
    print_json({"idempotency_key": key, **_settled(agent, order, timeout)})


@click.command("order")
@click.argument("order_id")
@click.option(
    "--continue",
    "resume",
    is_flag=True,
    help="Check the order again after the user topped up their Snaplii Cash",
)
@click.option("--timeout", type=int, default=60, show_default=True, help="Seconds to wait while Snaplii is paying")
@click.pass_context
def agent_order_cmd(ctx, order_id, resume, timeout):
    """Show an order, or continue one that waited for a top-up (--continue)."""
    agent = _connected_agent(ctx)
    order = agent.continue_order(order_id) if resume else agent.order(order_id)
    print_json(_settled(agent, order, timeout))


@click.command("orders")
@click.pass_context
def agent_orders_cmd(ctx):
    """List this agent's last orders through the phone connection, newest first (at most 20).

    A PAID order's card code comes from 'snaplii agent card ORDER_ID'. Cards bought in the Snaplii
    app, with an API key or through another connection are not listed.
    """
    print_json(_connected_agent(ctx).orders())


@click.command("card")
@click.argument("order_id")
@click.pass_context
def agent_card_cmd(ctx, order_id):
    """Get the code and PIN of the card a PAID order bought, for the merchant's checkout.

    They are confidential: they go into the checkout, and into the chat only when the user asks to
    see them.
    """
    print_json(_connected_agent(ctx).card(order_id))


@click.command("top-up")
@click.argument("amount")
@click.option(
    "--payment-method",
    "payment_method",
    type=click.Choice(PAYMENT_METHODS, case_sensitive=False),
    default=None,
    help="How the user pays on the texted link: stripe (the gateway's default: Apple Pay or Google Pay), "
    "alipay (Alipay's page) or stablecoin (a USDC or USDT transfer from their own wallet; takes minutes)",
)
@click.option(
    "--wait/--no-wait",
    default=False,
    help="Wait until the top-up settles, or return once it is made (default); "
    "follow it with 'snaplii agent top-up-status ID'",
)
@click.option(
    "--timeout", type=int, default=600, show_default=True, help="With --wait: seconds to wait for the user to pay"
)
@click.pass_context
def agent_top_up_cmd(ctx, amount, payment_method, wait, timeout):
    """Ask the user to add AMOUNT dollars (such as 50 or 50.25) to their Snaplii Cash.

    The gateway texts the user the pay link: by default a page to pay on with Apple Pay or Google
    Pay, with --payment-method alipay Alipay's page. Where the gateway may also show it, this prints
    it to give to the user too. The user can pay until the top-up's expires_at.

    For a general top-up request, omit --payment-method without asking first. Respect a requested
    method; do not silently switch if it is unavailable. When the default link is returned, tell
    the user in their conversation language that this link is for Apple Pay or Google Pay, and
    Alipay, or USDC/USDT if enabled by the gateway, needs a different link. Switch only at their request.

    With --payment-method stablecoin the page shows an address and an exact amount of USDC or USDT
    to send from the user's own wallet. The transfer takes minutes to arrive, and one already sent
    is still added after the top-up expired or was cancelled.

    Follow it with 'snaplii agent top-up-status ID'. Asking again for the same amount and payment
    method while the user can still pay gives the same top-up, without a new link. Another amount or
    payment method is refused until that top-up is paid, expires, or is taken back with
    'snaplii agent top-up-cancel ID'.
    """
    agent = _connected_agent(ctx)
    top_up = agent.start_top_up(amount, payment_method)
    what_to_do_now = _next_step_and_pay_link(top_up)
    if what_to_do_now:
        click.echo(what_to_do_now, err=True)
    deadline = time.monotonic() + timeout
    while (
        wait
        and top_up.get("status") in _TOP_UP_STATUSES_TO_POLL
        and time.monotonic() + _TOP_UP_POLL_INTERVAL_SECONDS <= deadline
    ):
        time.sleep(_TOP_UP_POLL_INTERVAL_SECONDS)
        top_up = agent.top_up(top_up["id"])
    print_json(agent.top_up_to_show(top_up))


@click.command("top-up-status")
@click.argument("top_up_id")
@click.pass_context
def agent_top_up_status_cmd(ctx, top_up_id):
    """Show a top-up as it is now: CREATED, PAID, CREDITED, EXPIRED, FAILED, REVIEW or CANCELLED.

    It asks once, so an agent can run it on a schedule. Once CREDITED, it also shows Snaplii Cash.
    """
    agent = _connected_agent(ctx)
    print_json(agent.top_up_to_show(agent.top_up(top_up_id)))


@click.command("top-up-cancel")
@click.argument("top_up_id")
@click.pass_context
def agent_top_up_cancel_cmd(ctx, top_up_id):
    """Take back a top-up nobody paid yet, to ask for another amount or payment method.

    Only an unpaid top-up can be cancelled: a paid one is refused. Tell the user not to use a link
    they already got for it.
    """
    agent = _connected_agent(ctx)
    print_json(agent.top_up_to_show(agent.cancel_top_up(top_up_id)))


def _next_step_and_pay_link(top_up: dict) -> str:
    """What 'snaplii agent top-up' says about a top-up it just asked for: its next_step, then the pay
    link itself where the gateway shows it, one per line."""
    lines = []
    if top_up.get("next_step"):
        lines.append(top_up["next_step"])
    if top_up.get("status") == "CREATED" and top_up.get("pay_url"):
        lines.append(f"The pay link (pay_url) to give to the user: {top_up['pay_url']}")
    return "\n".join(lines)


def _order_with_next_step(order: dict, actions) -> dict:
    """The order with a next_step in `actions`' terms where the gateway's names its API calls:
    NEEDS_TOP_UP, PAYING, PAID and EXPIRED."""
    order_id, gap_cents = order.get("id"), order.get("gap_cents")
    if isinstance(gap_cents, int) and gap_cents > 0:
        gap = _dollars(gap_cents)
        short = f"Snaplii Cash is short by {gap} {order.get('currency') or ''}".rstrip() + "."
        top_up = actions.top_up(gap)
    else:
        short, top_up = "Snaplii Cash is short.", actions.top_up()
    next_step = {
        "NEEDS_TOP_UP": f"{short} Ask for a top-up of at least that much with {top_up} (the user pays on "
        "the link texted to them), or ask the user to add at least that much to their Snaplii Cash. Once "
        f"it is CREDITED, {actions.run} {actions.order_continue(order_id)}. Do not buy this again with "
        "another order.",
        "PAYING": f"Snaplii is paying this order. Check it again in a few seconds with "
        f"{actions.order(order_id)}. Do not order again.",
        "PAID": "Paid from Snaplii Cash; the card is in the user's Snaplii wallet. For the merchant's "
        f"checkout, get its code with {actions.card(order_id)}. Show a code or PIN in the chat only when the "
        "user asks to see it.",
        "EXPIRED": "This order waited for a top-up too long and was closed; nothing was charged. To buy it, "
        f"{actions.buy_as_new_order}, so it is a new order.",
    }.get(order.get("status"))
    if not next_step and _names_the_api(order.get("next_step")):
        next_step = (f"This order is {order.get('status')}. Check it with {actions.order(order_id)}; "
                     "do not order again.")
    if next_step:
        order["next_step"] = next_step
    return order


def _top_up_with_next_step(top_up: dict, actions) -> dict:
    """The top-up with a next_step in `actions`' terms where the gateway's names its API calls:
    CREATED, PAID and CREDITED."""
    top_up_id, amount = top_up.get("id"), _money_of(top_up)
    payment_method = top_up.get("payment_method")
    paid_by_transfer = payment_method == "stablecoin"
    wallet = {
        "stripe": "Apple Pay or Google Pay",
        "alipay": "Alipay",
        "stablecoin": "a transfer of USDC or USDT from their own crypto wallet",
    }.get(payment_method)
    how_to_pay = f"with {wallet}" if wallet else "using the payment method on that page"
    if top_up.get("texted_to"):
        link = (f"The user got a text at {top_up['texted_to']} with the link to pay {amount} {how_to_pay}, "
                "which adds it to their Snaplii Cash")
        link += f". It works until {top_up['expires_at']}." if top_up.get("expires_at") else "."
        if top_up.get("pay_url"):
            link += " You can also give them the link in pay_url."
    elif top_up.get("pay_url"):
        link = f"Give the user the link in pay_url: they pay {amount} there {how_to_pay}, which adds it to their Snaplii Cash."
    else:
        link = (f"This response has no pay_url or texted_to for the top-up of {amount}. Use the original "
                "link if it was previously delivered; do not claim that a new link was sent.")
    if payment_method == "stripe" and (top_up.get("texted_to") or top_up.get("pay_url")):
        link += (" In your first reply to a general top-up request, tell the user in their conversation language that this link is for Apple Pay or Google Pay. "
                 "Alipay, or USDC/USDT if enabled by the gateway, needs a different link. Switch only at their request.")
    elif not wallet:
        link += (" The payment method is not identified in this response. Do not assume the default "
                 "or silently choose a different method.")
    if paid_by_transfer:
        link += " After they send it, the transfer can take several minutes to arrive, sometimes longer from an exchange."
    status = actions.top_up_status(top_up_id)
    next_step = {
        "CREATED": f"{link} Wait for them to pay: check {status} every "
        "few seconds while CREATED or PAID, and follow the returned status. Only CREDITED means the "
        "funds are in Snaplii Cash. Do not start another top-up: change the amount or payment method "
        f"only if the user wants that, and take this unpaid one back first with "
        f"{actions.top_up_cancel(top_up_id)}. Request a new link only after cancellation succeeds; "
        "tell the user not to use the old link.",
        "PAID": "The user paid. Snaplii is adding it to Snaplii Cash: check "
        f"{status} again in a few seconds.",
        "CREDITED": f"{amount} is in the user's Snaplii Cash. Buy with {actions.buy}, or continue the "
        f"order that waited for this top-up with {actions.order_continue()}.",
    }.get(top_up.get("status"))
    if not next_step and _names_the_api(top_up.get("next_step")):
        next_step = (f"This top-up is {top_up.get('status')}. Check it with "
                     f"{status} before starting another.")
    if next_step:
        top_up["next_step"] = next_step
    return top_up


# What an agent does with a card's code and PIN, which the gateway reads for one answer and keeps nowhere.
CARD_NEXT_STEP = ("Enter card_code, and pin if there is one, in the merchant's checkout (Payment, then Add Gift "
                  "Card). Keep them out of the chat: show them only when the user asks to see them to check out "
                  "themselves, and never put them in a summary or a log.")


def _orders_next_step(orders: list, actions) -> str:
    """What the order list is, and where the cards it leaves out are."""
    elsewhere = ("Cards bought in the Snaplii app, with an API key or through another connection are not listed: "
                 "they are in the user's Snaplii wallet in the app.")
    if not orders:
        return "This agent has no orders through its phone connection yet. " + elsewhere
    return (f"This agent's last orders through its phone connection, newest first (at most 20). For a PAID "
            f"order's card code, {actions.run} {actions.card()}. " + elsewhere)


def _names_the_api(next_step) -> bool:
    """Whether a next_step of the gateway's tells the agent to call its API, which an agent never does."""
    return isinstance(next_step, str) and "/api/" in next_step


def _dollars(cents: int) -> str:
    """Cents as the dollars 'snaplii agent top-up' takes, e.g. 1250 -> 12.50."""
    return f"{cents / 100:.2f}"


def _money_of(top_up: dict) -> str:
    cents = top_up.get("amount_cents")
    return format_money(cents, top_up.get("currency")) if isinstance(cents, int) else "the amount asked for"


def _connected_agent(ctx) -> ConnectedAgent:
    return ConnectedAgent(ctx.obj["client"], ctx.obj["config_store"], CLI_COMMANDS)


def _settled(agent: ConnectedAgent, order: dict, timeout: int) -> dict:
    """The order once Snaplii stopped paying it, or as it is when the timeout passes."""
    deadline = time.monotonic() + timeout
    while (
        order.get("status") in ORDER_STATUSES_TO_POLL
        and time.monotonic() + ORDER_POLL_INTERVAL_SECONDS <= deadline
    ):
        time.sleep(ORDER_POLL_INTERVAL_SECONDS)
        order = agent.order(order["id"])
    return agent.order_to_show(order)
