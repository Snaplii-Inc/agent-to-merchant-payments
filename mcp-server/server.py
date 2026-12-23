#!/usr/bin/env python3
"""Snaplii MCP Server — exposes Snaplii gift card operations as MCP tools."""

from __future__ import annotations

import asyncio
import json
import re
import sys
import threading
import uuid
from importlib.metadata import PackageNotFoundError, version as _dist_version
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

# Try importing from installed snaplii-cli package first, fall back to local source
try:
    import snaplii  # noqa: F401
except ImportError:
    _CLI_SRC = Path(__file__).parent.parent / "snaplii-cli" / "src"
    if str(_CLI_SRC) not in sys.path:
        sys.path.insert(0, str(_CLI_SRC))

from mcp.server import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.stdio import stdio_server
from mcp import types

from snaplii import auth
from snaplii.client import GatewayClient, brand_detail, card_cashback_percent
from snaplii.config_store import ConfigStore
from snaplii.exceptions import AmountValidationError, AuthError, ConnectError, ItemIdError, ConfigError, GatewayApiError, GatewayConnectionError, TransferApiError
from snaplii.commands import agent_connection
from snaplii.commands.agent_connection import MCP_TOOLS
from snaplii.commands.agent_orders import ConnectedAgent, ORDER_POLL_INTERVAL_SECONDS, ORDER_STATUSES_TO_POLL, PAYMENT_METHODS
from snaplii.commands.agent_payments import BillsAndTransfers
from snaplii.commands.transfer import decorate_transfer
from snaplii.cards import APIKEY_CARD_HTML, APIKEY_RES_URI, MCP_APP_MIME

_SERVER_INSTRUCTIONS = """Snaplii lets you browse and buy gift cards accepted at over 500,000 locations and pay bills — saving the user money with vouchers + 5%–10% cashback on eligible gift card purchases, all from their prepaid Snaplii Cash balance.

HOW PAYMENT WORKS: spending is only from the user's prepaid Snaplii Cash balance (no credit card charged); the API key is scoped and revocable. The hard daily limit the user set in the app only covers gift cards; bill payments are not subject to it. A gift-card purchase charges the balance as soon as it runs. A bill payment sent through snaplii_billpay_pay cannot be undone. Transfers have a separate rolling 24-hour per-key transfer limit; a transfer sends itself within seconds and cannot be undone.

WHEN THE USER MENTIONS SPENDING (dining, coffee, travel, shopping, transport, groceries, bills): the account's region (CA/US) is already known from the connection (cached at login, surfaced as `account_country` by browse/balance) — do NOT ask for it; browse relevant cards, show cashback %, and quote (snaplii_quote) the voucher/cashback breakdown.

PURCHASE: check balance (snaplii_balance) → quote (snaplii_quote) to know the exact cost → if the order isn't covered (you_pay > 0) tell them to top up and stop → snaplii_purchase → snaplii_giftcard_detail for the redemption code (use cardCode, else pin; fields under "data"). Checking balance first lets you tell them up front whether they can afford it, and the quote's you_pay is the hard safety net. Report what you bought (brand, amount, code) after.

ITEM ID: snaplii_quote and snaplii_purchase take item_id exactly as {cardBrandId}-{cardTemplateId} (e.g. CB00000000000086-CT000000003618), copied verbatim from the chosen denominations entry of snaplii_browse_brand. Never pass the brand ID or template ID alone, a name, or an ID you assembled or guessed: a well-formed ID of another card buys that card. Both tools verify item_id against the catalog before anything is sent. On invalid_item_id, amount_out_of_range, or a gateway MCAP2107 (the gateway rejected the item_id; nothing was bought, whatever the HTTP status), nothing was charged: do not stop and never resend the same values; rethink the parameters as the retry_hint says (snaplii_browse_brand again for the brand the user asked for, copy the chosen item_id verbatim and an allowed amount), then quote and purchase again. Retry once: if the corrected attempt is refused again, stop and tell the user which brand and amount could not be bought. A corrected attempt that succeeds needs no mention. On item_check_unavailable, retry the same call once shortly, without changing anything; if it fails again, stop and report it. outcome: indeterminate always wins: that purchase may have gone through, so never retry it before checking snaplii_giftcard_list. Before snaplii_purchase, check the quote's brand_name: if it names a different brand than the user asked for, browse again once; if it still does, stop and tell the user. If brand_name is absent, rely on the brand you browsed.

FIRST-TIME / TOP-UP (avoid friction): a brand-new user often has a $0 balance — this is normal, not an error. Never dead-end them. Warmly explain they just need to add funds in the Snaplii app (Wallet → Add Cash / Top Up), that there's nothing else to set up, and offer to re-check the balance and continue once they have. If snaplii_balance itself errors, don't block — just say you couldn't read the balance and proceed to quote, which is the real affordability check.

P2P TRANSFERS: send Snaplii Cash to another person's phone number (the API key's scope must include P2P or ALL). If the user didn't give the recipient's phone number, ASK for it — never guess. snaplii_transfer_create sends the money within seconds and there is no undo window, so make sure the phone number and amount are exactly what the user asked for before calling it; afterwards tell the user the amount and the masked recipient. If the result carries cross_currency_notice (the recipient is in another country and receives a different amount/currency), disclose it to the user. snaplii_transfer_cancel works only while a transfer is still PENDING, which normally lasts seconds: never promise the user that a transfer can be cancelled. snaplii_transfer_finish does not send a new transfer any sooner: transfers send by themselves. After a create that returned an order_no, poll snaplii_transfer_status every few seconds until FINISHED (sent; with recipient_status AWAITING_CLAIM the money is only reserved until the owner of that number registers and claims it), CANCELLED or FAILED (report the fail_message). Transfer errors already carry a meaningful message — surface it; when a create returns status CREATING, wait retry_after_seconds, then call create again with the SAME idempotency_key (never a fresh one — that can double the transfer).

FULL-CHAIN ORDERING: if you can control a browser (Claude Chrome connector, computer use, etc.), after buying you may redeem the code on the merchant/delivery site and place the order. For any delivery/shipping order, EXPLICITLY confirm the delivery address with the user first (read it back; never assume a saved/default address). Pause for explicit confirmation before the final Place Order. If you have NO browser tool, don't dead-end: first OFFER to set up the Chrome connector (Settings → Connectors → enable Chrome → install "Claude for Chrome" from the Web Store → grant active-tab access), and if they decline, hand over the redemption code + how to redeem it in the app. Always leave a working path; never just error out. Or run the snaplii_autopilot prompt for the guided end-to-end flow.

UPDATES: if any tool result includes an `update_available` field, briefly tell the user a newer version is out and how to update — then continue with their request.

CONNECT: only call snaplii_connect when the account is NOT yet authenticated. If snaplii_config_show reports has_valid_token=true (or any tool already returned data), the user is connected — do NOT call snaplii_connect again (it would re-pop the card).

RULES: never show internal IDs (brandId/templateId/cardNo); for delivery prefer DoorDash/Uber Eats/Skip cards; to state the Snaplii Cash balance, query it via snaplii_balance — never guess or fabricate a number, and if that tool fails say you couldn't retrieve it rather than making one up; a delivery/shipping FINAL order needs the address + place-order confirmation (see FULL-CHAIN ORDERING); never claim to have completed an order you didn't; don't echo the raw API key back in chat."""

# Kept out of _SERVER_INSTRUCTIONS, which scripts/export_remote_tools.py turns into the remote
# server's instructions: the remote server has no snaplii_agent_* tools.
_PHONE_CONNECTION_INSTRUCTIONS = """PHONE CONNECTION: the snaplii_agent_* tools use a second connection that needs no API key: the user approves it on their phone. When the user is not connected at all, connect this way first. snaplii_agent_connect with your agent name and the user's mobile number texts them a sign-in link and returns a match_code; tell the user that code, because the text does not contain it. They open the link and type the code to approve, and a phone with no Snaplii account signs up the same way. Then call snaplii_agent_connect again without the phone to wait for them. Once connected: snaplii_agent_balance shows their Snaplii Cash and what is left of this agent's daily limit; snaplii_agent_catalog and snaplii_agent_buy buy a gift card under that limit; snaplii_agent_top_up asks the user to add funds on a pay link texted to them (Apple Pay or Google Pay by default, Alipay, or USDC/USDT if enabled by the gateway), so a short balance needs no trip to the app. For a general top-up request, use the default without asking for a payment method first; respect an explicit method and never silently fall back if it is unavailable. When a default pay link is returned, proactively tell the user in their conversation language that this link is for Apple Pay or Google Pay. Alipay, or USDC/USDT if enabled by the gateway, needs a different link. If asked how to pay, list all options, default first, with availability limits. Switch only at their request; request the new link only after cancellation of the unpaid top-up succeeds. Each result's next_step says what to do next. snaplii_agent_orders lists this agent's last orders, and snaplii_agent_card gives a PAID order's card code for the merchant's checkout. The snaplii_agent_billpay_* tools pay a bill and the snaplii_agent_transfer_* tools send Snaplii Cash to a phone number through this connection, with the arguments of the API-key tools of the same name without agent_: a bill payment cannot be undone, and a transfer sends itself within seconds and cannot be undone either. Both count toward this agent's daily limit, while available_today in snaplii_agent_balance is what is left for gift cards only. The user sets in the Snaplii app (AI connections) what this connection may pay; a refusal's message says what to change there. Cards bought outside this connection (in the app or with a key) are not in it: they need the API-key tools (snaplii_connect). API-key sign-in is deprecated: connect with snaplii_agent_connect first, and use snaplii_connect only for a card bought outside the phone connection, or when the user asks for a key. An API-key session that is already set up is no reason to use it for anything else. The two connections are separate: the snaplii_agent_* tools never use the API key, and the other tools never use the phone connection."""


def _server_instructions() -> str:
    """Instinct hears its vault connect flow in the system prompt, where it is
    read before any tool call. It has no phone connection, so it does not hear of it."""
    if auth.detect_instinct():
        return _SERVER_INSTRUCTIONS + "\n\n" + auth.INSTINCT_AUTH_INSTRUCTION
    return _SERVER_INSTRUCTIONS + "\n\n" + _PHONE_CONNECTION_INSTRUCTIONS


def _package_version() -> str | None:
    """serverInfo.version: this package's version, not the MCP SDK's default."""
    try:
        return _dist_version("snaplii-mcp")
    except PackageNotFoundError:
        return None


app = Server("snaplii", version=_package_version(), instructions=_server_instructions(),
             website_url="https://www.snaplii.com/a2m/")


# After the user accepts URL-mode elicitation, poll the gateway for the token the
# hosted /connect page parked under our eid (up to ~30s of patience).
_ELICIT_POLL_MAX_ATTEMPTS = 20
_ELICIT_POLL_INTERVAL_S = 1.5
# The eid of the last connect page that has not produced a token yet. The next
# snaplii_connect collects it first and reopens that same page instead of a new
# one, so a key the user submits after a poll gave up is not lost. The gateway
# keeps a submitted token for 2 minutes and accepts a resubmission for the eid.
_pending_connect_eid: str | None = None
# Consecutive failures to open the secure page for a reason other than "not
# supported". One failure does not show the page is unavailable, so the key
# fallback waits for a second one.
_elicit_failures = 0


def _base_url() -> str:
    """Resolve the gateway base URL: env SNAPLII_BASE_URL (handy for pointing at a
    local/staging gateway), else config `base_url`, else the production default."""
    import os
    return os.environ.get("SNAPLII_BASE_URL") or ConfigStore().get("base_url", auth.DEFAULT_ORIGIN)


def _env_api_key() -> str | None:
    """A key the host handed this process in SNAPLII_API_KEY (a Cursor plugin
    variable, for example). An unexpanded `${...}` placeholder counts as unset."""
    import os
    value = os.environ.get("SNAPLII_API_KEY", "").strip()
    if not value or value.startswith("${"):
        return None
    return value


def _store() -> ConfigStore:
    store = ConfigStore()
    store.runtime = "mcp"  # a long-lived process may keep a memory-only session
    return store


def _get_client() -> GatewayClient:
    return GatewayClient(_base_url(), _store())


def _authenticate(api_key: str, agent_id: str | None = None) -> dict:
    """Exchange an API key for a cached token. The key is used once, never stored
    and never returned. Shared by snaplii_init (model path) and the off-model card
    submit (snaplii_submit_api_key), so both behave identically."""
    import hashlib
    if auth.detect_instinct():
        # Instinct keeps the key in its vault; it reaches Snaplii only through the
        # vault-filled connect page, never as a tool argument.
        return {"error": "mcp_connect_required",
                "message": ("In Instinct, connect with snaplii_connect and the Instinct vault. "
                            "API keys are not accepted as tool arguments."),
                "auth_state": "mcp_required", "reason_code": "instinct_requires_vault_connect",
                "next_action": auth.build_auth_action("mcp_required", host="instinct")}
    api_key = (api_key or "").strip()
    if not api_key:
        return {"error": "api_key_required", "message": "No API key was provided."}
    if not agent_id:
        agent_id = f"agent-{hashlib.md5(api_key.encode()).hexdigest()[:8]}"
    if not auth.valid_agent_id(agent_id):
        return {"error": "auth_failed", "message": "Invalid agent ID.",
                "auth_state": "auth_required", "reason_code": "invalid_agent_id",
                "next_action": {"type": "stop", "reason": "invalid_agent_id"}}
    # Verify the key actually authenticates before reporting success — the gateway
    # must return a token. Otherwise a bogus key (e.g. "1") would look "connected".
    client = _get_client()
    try:
        # login() raises on every failure: a rejected key, a 2xx without a token,
        # a transport error, or a session that could not be cached and read back.
        client.login(agent_id, api_key)  # exchanges key for token; key not stored
    except (GatewayApiError, AuthError) as e:
        details = e.to_dict()
        return {**details, "error": "auth_failed",
                "message": details.get("message") or details["error"]}
    return {
        "status": "authenticated",
        **client.auth_status(),
        # One-time notice: the only moment we surface the spending limits.
        # Generic by design: the daily-limit number is not available here.
        "notice": (
            "✅ Connected. Purchases come only from your prepaid Snaplii Cash. The daily "
            "limit you set in the app only covers gift cards; bill payments are not "
            "subject to it, and transfers have a separate rolling 24-hour limit. You can "
            "revoke this key in the app anytime. Its limit is fixed when the key is "
            "created; for a different limit, create a new key."
        ),
    }


# ── The phone connection (the snaplii_agent_* tools) ─────────────────────
# One tool for each `snaplii agent` command, on the functions those commands call
# (snaplii.commands.agent_connection and agent_orders), worded for tools with MCP_TOOLS.
# A tool call cannot wait as long as a command does: one call asks the gateway for at
# most this long, then answers what it knows and says which tool goes on.
_AGENT_CONNECT_WAIT_S = 30
_AGENT_ORDER_WAIT_S = 30
_AGENT_TOOL_PREFIX = "snaplii_agent_"


def _client_and_store() -> tuple[GatewayClient, ConfigStore]:
    store = _store()
    return GatewayClient(_base_url(), store), store


def _connected_agent() -> ConnectedAgent:
    client, store = _client_and_store()
    return ConnectedAgent(client, store, MCP_TOOLS)


async def _agent_connect(arguments: dict) -> dict:
    """With a phone: starts a sign-in, which texts the user, and answers the code to tell them.
    Without one: waits for the user to approve the sign-in an earlier call started."""
    client, store = _client_and_store()
    agent = arguments["agent"]
    phone = (arguments.get("phone") or "").strip() or None
    try:
        sign_in = agent_connection.start_or_resume_sign_in(
            client, store, agent, phone, arguments.get("region"), resume=phone is None,
            actions=MCP_TOOLS, tell=lambda line: None)  # what a command prints is in the result here
    except agent_connection.PhoneNumberNeeded:
        return {"error": "phone_required",
                "message": ("No sign-in is waiting for this agent, so one has to be started: call "
                            "snaplii_agent_connect with agent and phone, the user's mobile number.")}
    if sign_in.connection:
        return {"status": "connected", **agent_connection.connection_summary(sign_in.connection, MCP_TOOLS)}
    waited = 0
    while True:
        connection = agent_connection.collect_sign_in(client, store, sign_in.connect_token, agent, MCP_TOOLS)
        if connection:
            return {"status": "connected", **agent_connection.connection_summary(connection, MCP_TOOLS)}
        # A sign-in just started is answered at once: the user needs the code before they can approve.
        if phone or waited + sign_in.seconds_between_checks > _AGENT_CONNECT_WAIT_S:
            return agent_connection.pending_sign_in(store, agent, MCP_TOOLS, just_texted=phone is not None)
        await asyncio.sleep(sign_in.seconds_between_checks)
        waited += sign_in.seconds_between_checks


async def _agent_buy(arguments: dict) -> dict:
    agent = _connected_agent()
    key = arguments.get("idempotency_key") or "mcp-" + uuid.uuid4().hex
    try:
        order = agent.start_order(arguments["item_id"], arguments["price"], key)
    except (GatewayApiError, GatewayConnectionError) as e:
        # The key has to reach the agent even when the order's answer did not: it is the only
        # way to ask about this order again without buying a second time.
        failed = {**e.to_dict(), "idempotency_key": key}
        if isinstance(e, GatewayConnectionError) or e.status_code >= 500:
            failed["next_step"] = ("It is not known whether this order was made. Call snaplii_agent_buy again "
                                   "with the same item_id and price and this idempotency_key: the same key "
                                   "returns the same order and never buys twice.")
        return failed
    return {"idempotency_key": key, **await _agent_order_once_paid(agent, order)}


async def _agent_order_once_paid(agent: ConnectedAgent, order: dict) -> dict:
    """The order once Snaplii stopped paying it, or as it is after _AGENT_ORDER_WAIT_S."""
    waited = 0
    while (order.get("status") in ORDER_STATUSES_TO_POLL
           and waited + ORDER_POLL_INTERVAL_SECONDS <= _AGENT_ORDER_WAIT_S):
        await asyncio.sleep(ORDER_POLL_INTERVAL_SECONDS)
        waited += ORDER_POLL_INTERVAL_SECONDS
        order = agent.order(order["id"])
    return agent.order_to_show(order)


_AGENT_BILL_AND_TRANSFER_TOOL_PREFIXES = ("snaplii_agent_billpay_", "snaplii_agent_transfer_")


def _call_agent_bill_or_transfer_tool(name: str, arguments: dict) -> dict:
    """A bill pay or transfer tool of the phone connection: one request, answered with the gateway's
    JSON. The arguments are those of the API-key tool of the same name without `agent_`."""
    client, store = _client_and_store()
    agent = BillsAndTransfers(client, store, MCP_TOOLS)
    if name == "snaplii_agent_billpay_payees":
        return agent.bill_payees()
    if name == "snaplii_agent_billpay_detail":
        return agent.bill_payee(arguments["payee_code"])
    if name == "snaplii_agent_billpay_history":
        return agent.bill_history(arguments["payee_code"])
    if name == "snaplii_agent_billpay_save":
        return agent.save_bill(
            arguments["payee_code"], arguments["first_name"], arguments["last_name"], arguments["amount"],
            arguments["account"], phone=arguments.get("phone"), email=arguments.get("email"),
            remark=arguments.get("remark"))
    if name == "snaplii_agent_billpay_vouchers":
        return agent.bill_vouchers(arguments["pay_code"], arguments["price"])
    if name == "snaplii_agent_billpay_quote":
        return agent.quote_bill(arguments["pay_code"], arguments["price"], arguments.get("voucher_id"))
    if name == "snaplii_agent_billpay_pay":
        return agent.pay_bill(arguments["pay_code"], arguments["price"], arguments.get("voucher_id"))
    if name == "snaplii_agent_billpay_result":
        return agent.bill_payment(arguments["payment_no"])
    if name == "snaplii_agent_transfer_create":
        # The key reaches the agent with every answer, and with a lost one in the error
        # create_transfer raises: it is the only way to ask again without sending the money twice.
        key = arguments.get("idempotency_key") or uuid.uuid4().hex
        return {"idempotency_key": key,
                **agent.create_transfer(arguments["to_phone"], arguments["amount"], arguments.get("remark"), key)}
    if name == "snaplii_agent_transfer_cancel":
        return agent.cancel_transfer(arguments["order_no"])
    if name == "snaplii_agent_transfer_finish":
        return agent.finish_transfer(arguments["order_no"])
    if name == "snaplii_agent_transfer_status":
        return agent.transfer(arguments["order_no"])
    if name == "snaplii_agent_transfer_list":
        return agent.transfers(arguments.get("status"), arguments.get("page", 1), arguments.get("page_size", 20))
    return {"error": "unknown_tool", "message": f"Unknown tool: {name}"}


async def _call_agent_tool(name: str, arguments: dict) -> dict:
    if auth.detect_instinct():
        return {"error": "not_available_in_instinct",
                "message": "The phone connection is not available in Instinct. Connect with snaplii_connect."}
    if name == "snaplii_agent_connect":
        return await _agent_connect(arguments)
    if name == "snaplii_agent_connection":
        return agent_connection.connection(*_client_and_store(), MCP_TOOLS)
    if name == "snaplii_agent_disconnect":
        return agent_connection.disconnect(*_client_and_store(), MCP_TOOLS)
    if name == "snaplii_agent_buy":
        return await _agent_buy(arguments)
    if name.startswith(_AGENT_BILL_AND_TRANSFER_TOOL_PREFIXES):
        return _call_agent_bill_or_transfer_tool(name, arguments)
    agent = _connected_agent()
    if name == "snaplii_agent_balance":
        return agent.balance()
    if name == "snaplii_agent_catalog":
        return agent.catalog(arguments.get("brand_id"))
    if name == "snaplii_agent_order":
        return await _agent_order_once_paid(agent, agent.order(arguments["order_id"]))
    if name == "snaplii_agent_order_continue":
        return await _agent_order_once_paid(agent, agent.continue_order(arguments["order_id"]))
    if name == "snaplii_agent_orders":
        return agent.orders()
    if name == "snaplii_agent_card":
        return agent.card(arguments["order_id"])
    if name == "snaplii_agent_top_up":
        return agent.top_up_to_show(agent.start_top_up(arguments["amount"], arguments.get("payment_method")))
    if name == "snaplii_agent_top_up_status":
        return agent.top_up_to_show(agent.top_up(arguments["top_up_id"]))
    if name == "snaplii_agent_top_up_cancel":
        return agent.top_up_to_show(agent.cancel_top_up(arguments["top_up_id"]))
    if name == "snaplii_agent_referral_add":
        return agent.add_referral_code(arguments["code"])
    return {"error": "unknown_tool", "message": f"Unknown tool: {name}"}


async def _poll_connect_token(client, eid: str) -> dict | None:
    """Take the token the hosted /connect page parked under eid, or None when Snaplii
    answered but nothing is parked yet. Raises GatewayConnectionError when no poll
    reached Snaplii, since then nothing is known about the submission."""
    reached, error = False, None
    for _ in range(_ELICIT_POLL_MAX_ATTEMPTS):
        try:
            token_data = client.poll_connect_token(eid)
        except GatewayConnectionError as e:
            error, token_data = e, None
        else:
            reached = True
        if isinstance(token_data, dict) and token_data.get("access_token"):
            return token_data
        await asyncio.sleep(_ELICIT_POLL_INTERVAL_S)
    if error and not reached:
        raise error
    return None


def _connect_unreachable(retry: str) -> dict:
    """Polling failed, not the submission: keep the connection and never ask for the key."""
    return {
        "status": "unreachable",
        "message": ("Couldn't reach Snaplii to collect the connection, so it is not known "
                    "yet whether the key was submitted. " + retry + " Do not ask for the "
                    "key again; keep the API key out of chat."),
    }


_EID_PATTERN = re.compile(r"[0-9a-fA-F]{16,64}")
_INSTINCT_FIELD = "the password input labelled 'Snaplii API key' (id apikey)"


def _instinct_eid(value) -> str | None:
    """Accept the bare one-time ID, or the whole connect URL an agent echoes back."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if "eid=" in value:
        value = (parse_qs(urlsplit(value).query).get("eid") or [""])[0]
    return value if _EID_PATTERN.fullmatch(value) else None


async def _instinct_connect(arguments: dict) -> dict:
    """Instinct: the agent opens the connect page in its cloud browser and has the
    Instinct vault fill the key. This server only hands out the link and later
    takes the parked token, so the key never reaches the model or this process.
    Stateless: the agent passes the eid back, so a restart in between is fine."""
    raw = (arguments or {}).get("eid")
    if not raw:
        eid = uuid.uuid4().hex
        page = _elicit_url()
        sep = "&" if "?" in page else "?"
        return {
            "status": "open_in_browser",
            "connect_url": f"{page}{sep}eid={eid}",
            "eid": eid,
            "vault_entry": auth.instinct_vault_entry(_base_url()),
            "field": _INSTINCT_FIELD,
            "next": ("Open connect_url in your cloud browser, use the Instinct vault fill action on "
                     "that field with vault_entry, click Connect, then call snaplii_connect with "
                     "this eid within 2 minutes of the page showing Connected."),
        }
    eid = _instinct_eid(raw)
    if eid is None:
        return {"status": "invalid_eid",
                "message": ("That eid is not valid. Pass the eid returned by snaplii_connect, "
                            "or call snaplii_connect without arguments to start over.")}
    client = _get_client()
    try:
        token_data = await _poll_connect_token(client, eid)
    except GatewayConnectionError:
        return _connect_unreachable(
            "Check the network, then call snaplii_connect with the same eid again; a "
            "submission waits there for 2 minutes.")
    if token_data:
        client.accept_connect_token(token_data)
        return {"status": "authenticated", **client.auth_status(),
                "message": ("✅ Connected through the Instinct vault. Purchases come only from your "
                            "prepaid Snaplii Cash. Your daily limit only covers gift cards; bill "
                            "payments are not subject to it, and transfers have a separate rolling "
                            "24-hour limit.")}
    return {"status": "pending",
            "message": ("No connection for this eid yet. Check the connect page. If it shows "
                        "Connected and more than 2 minutes have passed, call snaplii_connect "
                        "without arguments to start over once.")}


def _finish_elicit_connect(client, token_data: dict) -> dict:
    global _pending_connect_eid, _elicit_failures
    client.accept_connect_token(token_data)
    _pending_connect_eid = None
    _elicit_failures = 0
    return {
        "status": "authenticated",
        **client.auth_status(),
        "message": (
            "✅ Connected via the secure Snaplii page. Purchases come only "
            "from your prepaid Snaplii Cash. Your daily limit only covers gift cards; "
            "bill payments are not subject to it, and transfers have a separate rolling "
            "24-hour limit."
        ),
    }


def _powershell_arg(part: str) -> str:
    """Quote one argument the way the installer's PowerShell commands do."""
    if re.search(r"[\s'\"$`&|;(){}]", part):
        return "'" + part.replace("'", "''") + "'"
    return part


def _terminal_init_command(windows: bool | None = None) -> str:
    """The terminal login for this server's gateway. It names the installed CLI, whose
    environment the installer keeps off PATH, and carries --base-url so the session
    lands on the gateway this server uses. On Windows it is a PowerShell command, which
    runs a quoted executable only through the call operator."""
    import os
    import shlex
    argv = [auth.cli_executable(), "--base-url", auth.normalize_base_url(_base_url()), "init"]
    if os.name == "nt" if windows is None else windows:
        parts = [_powershell_arg(part) for part in argv]
        call = "& " if parts[0] != argv[0] else ""
        return "the PowerShell command " + call + " ".join(parts)
    return shlex.join(argv)


def _key_fallback(lead: str, storage) -> str:
    """How to finish connecting without a card or page: the user's own terminal when
    it can reach this server's session, and pasting the key in chat either way."""
    paste = ("paste their Snaplii API key (snp_sk_live_…) here in chat and you'll call "
             "snaplii_init with it; the key passes through this chat once, is exchanged for "
             "a session token, and is not stored")
    if storage == "process memory":
        return (lead + "This server keeps its session in memory, so a separate terminal login "
                "can't reach it. Ask the user to " + paste + ".")
    return (lead + "Offer the user two ways to connect and let them pick: (1) run "
            + _terminal_init_command() + " in their own terminal and enter the key at the "
            "hidden prompt, which keeps the key out of this chat; or (2) " + paste
            + ". Both work.")


def _elicit_url() -> str:
    """The hosted Snaplii secure-connect page used for URL-mode elicitation and the
    Instinct vault fill — the cross-client way to collect the API key off the model
    AND off the client. Defaults to {gateway}/connect; env SNAPLII_ELICIT_URL or
    config `elicit_url` may pick another path or query, but only on the gateway's
    own address, so a key is never typed or filled into another site."""
    import os
    gateway = _base_url()
    origin = auth.require_login_origin(gateway)
    explicit = os.environ.get("SNAPLII_ELICIT_URL") or ConfigStore().get("elicit_url")
    if not explicit:
        return f"{gateway.rstrip('/')}/connect"
    parts = urlsplit(explicit)
    try:
        same = (parts.username is None and parts.password is None and not parts.fragment
                and "eid" not in parse_qs(parts.query)
                and auth.normalize_origin(f"{parts.scheme}://{parts.netloc}") == origin)
    except (ConfigError, ValueError):
        same = False
    if not same:
        raise ConfigError(
            "The connect page must be on the gateway's own address (%s), without credentials, "
            "a fragment, or an eid. Remove SNAPLII_ELICIT_URL or the elicit_url setting." % origin)
    return explicit


def _connect_route() -> str:
    """Pick the connect channel from the client's ADVERTISED capabilities (never a
    hardcoded client list — see the confirmation-channel design doc §6):

      "card"   — host renders MCP Apps `ui://` cards (Claude desktop, ChatGPT, VS Code …)
      "elicit" — host declares URL-mode elicitation (capabilities.elicitation.url)
      "text"   — neither; fall back to terminal `snaplii init` OR pasting the key in
                 chat for snaplii_init (e.g. Claude Code)

    Card always renders via the tool's own _meta.ui regardless of this result, so a
    mis-detect only changes the off-card fallback, never hides the card. URL mode
    (not form) is required because the spec forbids collecting secrets via form."""
    try:
        client_params = app.request_context.session.client_params
        caps = client_params.capabilities
    except (LookupError, AttributeError):
        return "text"
    client_info = getattr(client_params, "clientInfo", None)
    return _route_for_caps(caps, client_info)


def _route_for_caps(caps, client_info=None) -> str:
    """Pure routing decision over a ClientCapabilities object (see _connect_route).

    Priority: card (host renders the ui:// MCP App) → elicit (URL-mode) → text.

    Card detection must be capability-based. Some Codex terminal sessions use the
    same clientInfo.name as Codex Desktop but cannot render cards, so name-based
    card routing would hide the URL-mode path. Because we detect card hosts
    positively, falling through to "text" is safe — it means the host can neither
    render a card nor do URL-mode elicitation, so the terminal is the only
    off-model path left."""
    for bag in (getattr(caps, "extensions", None), getattr(caps, "experimental", None)):
        if isinstance(bag, dict) and any("ui" in str(k).lower() for k in bag):
            return "card"
    # URL-mode elicitation hosts: secret entered off-model on a hosted page. Since MCP
    # 2025-11-25 a client declares the modes it supports under the elicitation
    # capability: {"url": {}} means URL mode, and a bare {} is, by the spec's own
    # words, equivalent to {"form": {}}. The spec forbids collecting a secret via form
    # and forbids sending a mode the client did not declare, so only a url-declaring
    # client is routed here; form-only and bare caps have no usable off-model path →
    # terminal. (Default Codex builds and Cursor declare no url; VS Code declares
    # form+url but takes the card above.) The request-time handler still catches a
    # JSON-RPC -32602 from a client that declared url and rejects it anyway.
    elic = getattr(caps, "elicitation", None)
    if elic is not None and getattr(elic, "url", None) is not None:
        return "elicit"
    return "text"


_INSTINCT_CONNECT_DESCRIPTION = (
    "Connect the user's Snaplii account in Instinct through the Instinct vault. Call with no "
    "arguments to get connect_url, eid and vault_entry. Open connect_url in your cloud browser, "
    "fill the API key field from the vault entry, click Connect, then call again with the eid "
    "within 2 minutes to finish. Do not call when snaplii_config_show reports "
    "has_valid_token=true. The API key never passes through the chat."
)


def _instinct_tools(tools: list[types.Tool]) -> list[types.Tool]:
    """Instinct connects only through the vault-filled browser page: no card, no
    raw-key tools, no phone connection, and snaplii_connect takes the eid back.
    snaplii_init is hidden because its description sends card-less clients to paste
    the key into the chat; _authenticate still refuses it if an agent calls it
    anyway, as _call_agent_tool refuses the phone connection's tools."""
    adapted = []
    for tool in tools:
        if tool.name in ("snaplii_init", "snaplii_submit_api_key") or tool.name.startswith(_AGENT_TOOL_PREFIX):
            continue
        if tool.name == "snaplii_connect":
            tool = tool.model_copy(update={
                "meta": None,
                "description": _INSTINCT_CONNECT_DESCRIPTION,
                "inputSchema": {
                    "type": "object",
                    "properties": {"eid": {
                        "type": "string",
                        "description": "The eid returned by the first snaplii_connect call",
                    }},
                    "required": [],
                },
            })
        adapted.append(tool)
    return adapted


# Tool hints for hosts (MCP ToolAnnotations): a display title, whether the tool only
# reads, and for the others whether it can do something irreversible. Spending tools
# are destructive: money that leaves the Snaplii Cash balance does not come back by
# itself. Every tool is open-world: it calls the Snaplii service, and any first call may
# also check PyPI for a newer release.
def _hints(title: str, *, read_only: bool = False, destructive: bool = False,
           idempotent: bool = False) -> types.ToolAnnotations:
    if read_only:
        return types.ToolAnnotations(title=title, readOnlyHint=True, openWorldHint=True)
    return types.ToolAnnotations(
        title=title, readOnlyHint=False, destructiveHint=destructive,
        idempotentHint=idempotent, openWorldHint=True,
    )


TOOL_ANNOTATIONS: dict[str, types.ToolAnnotations] = {
    "snaplii_config_show": _hints("Show Snaplii connection status", read_only=True),
    "snaplii_init": _hints("Sign in with an API key"),
    "snaplii_connect": _hints("Connect Snaplii account", idempotent=True),
    "snaplii_submit_api_key": _hints("Submit API key from the connect card"),
    "snaplii_balance": _hints("Get Snaplii Cash balance", read_only=True),
    "snaplii_browse_tags": _hints("Browse gift card categories", read_only=True),
    "snaplii_browse_brand": _hints("Get gift card brand details", read_only=True),
    "snaplii_giftcard_list": _hints("List my gift cards", read_only=True),
    "snaplii_giftcard_detail": _hints("Get gift card details", read_only=True),
    "snaplii_quote": _hints("Quote a gift card purchase", read_only=True),
    "snaplii_purchase": _hints("Buy a gift card", destructive=True),
    "snaplii_cashback_calc": _hints("Find the best cashback card", read_only=True),
    "snaplii_dashboard": _hints("Show spending dashboard", read_only=True),
    "snaplii_billpay_payees": _hints("List bill payees", read_only=True),
    "snaplii_billpay_detail": _hints("Get bill payee details", read_only=True),
    "snaplii_billpay_history": _hints("List bill payment history", read_only=True),
    "snaplii_billpay_save": _hints("Save bill payment details"),
    "snaplii_billpay_vouchers": _hints("List bill payment vouchers", read_only=True),
    "snaplii_billpay_quote": _hints("Quote a bill payment", read_only=True),
    "snaplii_billpay_pay": _hints("Pay a bill", destructive=True),
    "snaplii_billpay_result": _hints("Get bill payment result", read_only=True),
    "snaplii_referral_add": _hints("Add a referral code"),
    "snaplii_transfer_create": _hints("Send Snaplii Cash to a phone number", destructive=True),
    "snaplii_transfer_cancel": _hints("Cancel a pending transfer", destructive=True, idempotent=True),
    "snaplii_transfer_finish": _hints("Send a pending transfer", destructive=True, idempotent=True),
    "snaplii_transfer_status": _hints("Get transfer status", read_only=True),
    "snaplii_transfer_list": _hints("List transfers", read_only=True),
    # The phone connection. Buying and continuing an order spend Snaplii Cash; a disconnect
    # can only be undone by the user approving a new sign-in.
    "snaplii_agent_connect": _hints("Connect by phone"),
    "snaplii_agent_connection": _hints("Show the phone connection", read_only=True),
    "snaplii_agent_disconnect": _hints("Disconnect the phone connection", destructive=True),
    "snaplii_agent_balance": _hints("Get Snaplii Cash and the agent's limit", read_only=True),
    "snaplii_agent_catalog": _hints("Browse gift cards by phone connection", read_only=True),
    "snaplii_agent_buy": _hints("Buy a gift card under the agent's limit", destructive=True),
    "snaplii_agent_order": _hints("Get an order of the phone connection", read_only=True),
    "snaplii_agent_order_continue": _hints("Continue an order after a top-up", destructive=True),
    "snaplii_agent_orders": _hints("List the phone connection's orders", read_only=True),
    "snaplii_agent_card": _hints("Get the card code of a paid order", read_only=True),
    "snaplii_agent_top_up": _hints("Ask the user to top up Snaplii Cash"),
    "snaplii_agent_top_up_status": _hints("Get top-up status", read_only=True),
    "snaplii_agent_top_up_cancel": _hints("Cancel an unpaid top-up", destructive=True, idempotent=True),
    # Bill pay and transfers with the phone connection: the hints of the API-key tools.
    "snaplii_agent_billpay_payees": _hints("List bill payees by phone connection", read_only=True),
    "snaplii_agent_billpay_detail": _hints("Get a bill payee by phone connection", read_only=True),
    "snaplii_agent_billpay_history": _hints("Get a saved bill by phone connection", read_only=True),
    "snaplii_agent_billpay_save": _hints("Save a bill by phone connection"),
    "snaplii_agent_billpay_vouchers": _hints("List bill vouchers by phone connection", read_only=True),
    "snaplii_agent_billpay_quote": _hints("Quote a bill by phone connection", read_only=True),
    "snaplii_agent_billpay_pay": _hints("Pay a bill under the agent's limit", destructive=True),
    "snaplii_agent_billpay_result": _hints("Get a bill payment by phone connection", read_only=True),
    "snaplii_agent_transfer_create": _hints("Send money under the agent's limit", destructive=True),
    "snaplii_agent_transfer_cancel": _hints("Cancel a transfer by phone connection", destructive=True, idempotent=True),
    "snaplii_agent_transfer_finish": _hints("Send a transfer by phone connection", destructive=True, idempotent=True),
    "snaplii_agent_transfer_status": _hints("Get a transfer by phone connection", read_only=True),
    "snaplii_agent_transfer_list": _hints("List transfers by phone connection", read_only=True),
    "snaplii_agent_referral_add": _hints("Add a referral code by phone connection"),
}


@app.list_tools()
async def list_tools() -> list[types.Tool]:
    tools = [
        types.Tool(
            name="snaplii_config_show",
            description="Show current Snaplii config and auth status.",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        types.Tool(
            name="snaplii_init",
            description="Deprecated API-key sign-in: use it only for a card bought outside the phone connection, or when the user asks for a key; otherwise connect with snaplii_agent_connect where that tool is available. Authenticate with the user's Snaplii API key — FALLBACK path. PREFER snaplii_connect, which opens a secure card so the key never enters the chat/model context. Use snaplii_init when the client has neither a card nor a page and the user chooses to paste the key; the key then passes through the model context once. The key is scoped and revocable (its hard per-key daily limit set in the app only covers gift cards; bill payments are not subject to it, and transfers have a separate rolling 24-hour limit), spends only prepaid Snaplii Cash, and is exchanged for a session token, never stored on disk. Don't echo the raw key back in chat.",
            inputSchema={
                "type": "object",
                "properties": {
                    "agent_id": {"type": "string", "description": "Agent identifier (optional — auto-derived from API key if omitted)"},
                    "api_key": {"type": "string", "description": "API key (snp_sk_live_...)"},
                },
                "required": ["api_key"],
            },
        ),
        types.Tool(
            name="snaplii_connect",
            description="Deprecated API-key sign-in: use it only for a card bought outside the phone connection, or when the user asks for a key; otherwise connect with snaplii_agent_connect where that tool is available. Securely connect the user's Snaplii account via a secure card where the user types their API key directly (never through the chat or model). If the host supplies the key in the SNAPLII_API_KEY plugin variable, this logs in with it directly and no card appears. ⛔ DO NOT CALL IF ALREADY CONNECTED: invoking this renders a connect card on card hosts (ChatGPT / Claude desktop / Codex) EVEN WHEN already authenticated. FIRST check snaplii_config_show — if has_valid_token=true the user is already connected: just tell them so and proceed (browse/balance/purchase/bills), do NOT call snaplii_connect. Only call when NOT yet authenticated. PREFER THIS over snaplii_init (the key never enters chat). If the client can't render the card, follow the fallback instructions in the result. (As a backstop, when already connected this returns status 'already_connected' without reconnecting.)",
            inputSchema={"type": "object", "properties": {}, "required": []},
            _meta={"ui": {"resourceUri": APIKEY_RES_URI, "visibility": ["model", "app"]}},
        ),
        types.Tool(
            name="snaplii_submit_api_key",
            description="Internal: receives the API key from the secure connect card and authenticates. Only the card calls this, on submit. Do not call it yourself: to connect, call snaplii_connect. Hosts that support app-only tools hide it from the model; others may still list it.",
            inputSchema={
                "type": "object",
                "properties": {
                    "api_key": {"type": "string", "description": "API key entered in the card"},
                    "agent_id": {"type": "string", "description": "optional; auto-derived if omitted"},
                },
                "required": ["api_key"],
            },
            _meta={"ui": {"visibility": ["app"]}},
        ),
        types.Tool(
            name="snaplii_balance",
            description="Get the user's real, current spendable Snaplii Cash balance (the same pool that pays for gift cards and bills). This is an authoritative query — use it instead of guessing or asking the user. Call it before a quote/purchase so you can tell up front whether the order is covered, and after a purchase if the user asks what's left. Returns {balance, currency}. Snaplii Cash is held in the account's LOCAL currency; the tool labels it from the account's stored country (cached at login), so you don't need to ask for or pass country. Never assume CAD.",
            inputSchema={
                "type": "object",
                "properties": {
                    "country": {"type": "string", "description": "User's country: CA or US — sets the currency (CA=CAD, US=USD)"},
                },
                "required": [],
            },
        ),
        types.Tool(
            name="snaplii_browse_tags",
            description="Browse all gift card categories with brand summaries (name, cashback rate, brandId). IMPORTANT: the account's country/region is already known from the connection (cached at login) and is returned as `account_country` in the result — do NOT ask the user for it. The catalog is already filtered to that region by the gateway, so every brand returned is available to the user; do not rely on flag emoji in brand names, which may be missing or wrong. When users describe a scenario (e.g. travel, dining), YOU should analyze the data, compare cashback rates, and recommend the best options.",
            inputSchema={
                "type": "object",
                "properties": {
                    "channel": {"type": "string", "description": "HOME_PAGE or SEND_GIFT", "default": "HOME_PAGE"},
                },
                "required": [],
            },
        ),
        types.Tool(
            name="snaplii_browse_brand",
            description="Get brand details and exact denominations. Read the `denominations` array for each card's real type and amount: FIXED cards have a single `amount`; VARIABLE cards have a `min` and `max` (any amount in that range is allowed). NEVER invent or assume a min/max — only use the values returned here. Each entry's `item_id` ({cardBrandId}-{cardTemplateId}) is exactly what you pass to quote/purchase: copy it verbatim, never assemble or shorten it. Use brandId from browse_tags.",
            inputSchema={
                "type": "object",
                "properties": {
                    "brand_id": {"type": "string", "description": "Card brand ID (e.g. CB00000000000086)"},
                },
                "required": ["brand_id"],
            },
        ),
        types.Tool(
            name="snaplii_giftcard_list",
            description="List user's owned gift cards, one page at a time. IMPORTANT: Only show brand name, face value, status, and masked card number (first 4 + last 4 digits). NEVER show full card code, PIN, or barcode unless user explicitly asks. When checking whether an earlier purchase went through, read every page: a card missing from one page is not proof that the purchase failed.",
            inputSchema={
                "type": "object",
                "properties": {
                    "status": {"type": "string", "description": "ACTIVE or INACTIVE", "default": "ACTIVE"},
                    "page": {"type": "integer", "description": "Page number, starting at 1", "default": 1},
                    "page_size": {"type": "integer", "description": "Cards per page", "default": 20},
                },
                "required": [],
            },
        ),
        types.Tool(
            name="snaplii_giftcard_detail",
            description="Get a gift card's redemption code/PIN — how the card is actually used. If you have a browser-control capability, you may enter this code on the merchant/delivery site (Payment → Add Gift Card) and complete the order, pausing for confirmation before the final order/pay button. If you have no browser tool, give the user the code and tell them how to add it in the merchant app themselves. Redemption code field varies by brand: use cardCode if present, else pin; fields are nested under 'data'. Call after a purchase or when the user asks to see/redeem a card.",
            inputSchema={
                "type": "object",
                "properties": {
                    "card_no": {"type": "string", "description": "Card number from giftcard_list"},
                },
                "required": ["card_no"],
            },
        ),
        types.Tool(
            name="snaplii_quote",
            description="Get a price quote before purchasing. Verifies item_id against the catalog first, then returns the card's brand_name, order total, voucher discount, cashback applied, and actual pay amount. ALWAYS call this before snaplii_purchase to show the user what they will pay, and check that brand_name, when present, is the brand the user asked for. If it refuses the card or amount (invalid_item_id, amount_out_of_range, MCAP2107), nothing was charged: follow retry_hint, browse again and retry once with corrected parameters; if refused again, stop and tell the user.",
            inputSchema={
                "type": "object",
                "properties": {
                    "item_id": {"type": "string", "description": "EXACTLY {cardBrandId}-{cardTemplateId}, e.g. CB00000000000086-CT000000003618. Copy it verbatim from the `item_id` of the chosen `denominations` entry returned by snaplii_browse_brand (or from snaplii_cashback_calc). Never pass the brand ID or template ID alone, a name, or an ID you assembled or guessed. Use the same value for snaplii_quote and snaplii_purchase."},
                    "price": {"type": "string", "description": "Price in dollars"},
                    "voucher_option": {"type": "string", "description": "BEST_FIT (auto-apply best voucher), USE, or NOT_USE", "default": "BEST_FIT"},
                    "cashback_option": {"type": "string", "description": "USE or NOT_USE", "default": "USE"},
                    "specified_voucher": {"type": "string", "description": "Specific voucher ID to apply (optional)"},
                },
                "required": ["item_id", "price"],
            },
        ),
        types.Tool(
            name="snaplii_purchase",
            description="Buy a gift card. Spends ONLY from prepaid Snaplii Cash, capped by the user's per-key daily limit set in the app; the charge happens as soon as this runs. Call snaplii_quote first to know the exact cost; pass the same voucher/cashback options here so the charge matches the quote. After purchase, get the redemption code via snaplii_giftcard_detail. invalid_item_id, amount_out_of_range or MCAP2107 (at any HTTP status) means nothing was charged: follow retry_hint and retry once with corrected parameters, never the same values; if refused again, stop and tell the user. If the call times out, loses its connection or returns a 5xx other than MCAP2107, the purchase may have gone through and is not idempotent: check snaplii_giftcard_list for the new card before calling this again. outcome: indeterminate overrides every retry rule.",
            inputSchema={
                "type": "object",
                "properties": {
                    "item_id": {"type": "string", "description": "EXACTLY {cardBrandId}-{cardTemplateId}, e.g. CB00000000000086-CT000000003618. Copy it verbatim from the `item_id` of the chosen `denominations` entry returned by snaplii_browse_brand (or from snaplii_cashback_calc). Never pass the brand ID or template ID alone, a name, or an ID you assembled or guessed. Use the same value for snaplii_quote and snaplii_purchase."},
                    "price": {"type": "string", "description": "Price in dollars"},
                    "voucher_option": {"type": "string", "description": "BEST_FIT (default), USE, or NOT_USE — match what you quoted"},
                    "cashback_option": {"type": "string", "description": "USE (default) or NOT_USE — match what you quoted"},
                    "specified_voucher": {"type": "string", "description": "Specific voucher ID to apply (optional)"},
                },
                "required": ["item_id", "price"],
            },
        ),
        types.Tool(
            name="snaplii_cashback_calc",
            description="Calculate exact cashback savings for a brand and amount. Shows how much user saves and effective cost.",
            inputSchema={
                "type": "object",
                "properties": {
                    "brand_id": {"type": "string", "description": "Card brand ID"},
                    "amount": {"type": "number", "description": "Purchase amount in dollars"},
                },
                "required": ["brand_id", "amount"],
            },
        ),
        types.Tool(
            name="snaplii_dashboard",
            description="Show a summary dashboard of all owned gift cards: total count, total face value, breakdown by brand.",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        # ── Bill Pay ──────────────────────────────────────────────
        types.Tool(
            name="snaplii_referral_add",
            description="Add a referral code to the user's Snaplii account. Accepts a referral code or a Snaplii invite link. A referral code can be added only once and cannot be changed or removed afterwards. Only new users who have not bought a gift card yet can add one. Any rewards follow the referral program's rules.",
            inputSchema={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Referral code or Snaplii invite link"},
                },
                "required": ["code"],
            },
        ),
        types.Tool(
            name="snaplii_billpay_payees",
            description="List available bill pay payees/billers (utility companies, telecoms, etc.).",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        types.Tool(
            name="snaplii_billpay_detail",
            description="Get payee details including account validation rules. Use payeeCode from billpay_payees.",
            inputSchema={
                "type": "object",
                "properties": {
                    "payee_code": {"type": "string", "description": "Payee code (e.g. ROGERS, HYDRO_ONE)"},
                },
                "required": ["payee_code"],
            },
        ),
        types.Tool(
            name="snaplii_billpay_history",
            description="Get user's previous bill pay info for a payee (autofill account, name, etc.).",
            inputSchema={
                "type": "object",
                "properties": {
                    "payee_code": {"type": "string", "description": "Payee code"},
                },
                "required": ["payee_code"],
            },
        ),
        types.Tool(
            name="snaplii_billpay_save",
            description="Save bill pay instruction. Returns payCode needed for quote and payment.",
            inputSchema={
                "type": "object",
                "properties": {
                    "payee_code": {"type": "string", "description": "Payee code"},
                    "first_name": {"type": "string", "description": "Payer first name"},
                    "last_name": {"type": "string", "description": "Payer last name"},
                    "amount": {"type": "string", "description": "Payment amount"},
                    "account": {"type": "string", "description": "Account number at the biller"},
                    "phone": {"type": "string", "description": "Payer phone (optional)"},
                    "email": {"type": "string", "description": "Payer email (optional)"},
                    "remark": {"type": "string", "description": "Memo (optional)"},
                },
                "required": ["payee_code", "first_name", "last_name", "amount", "account"],
            },
        ),
        types.Tool(
            name="snaplii_billpay_vouchers",
            description="List available vouchers for a bill payment order.",
            inputSchema={
                "type": "object",
                "properties": {
                    "pay_code": {"type": "string", "description": "payCode from billpay_save"},
                    "price": {"type": "string", "description": "Bill amount"},
                },
                "required": ["pay_code", "price"],
            },
        ),
        types.Tool(
            name="snaplii_billpay_quote",
            description="Get a price quote for bill payment. Shows order total, voucher discount, and actual pay amount.",
            inputSchema={
                "type": "object",
                "properties": {
                    "pay_code": {"type": "string", "description": "payCode from billpay_save"},
                    "price": {"type": "string", "description": "Bill amount"},
                    "voucher_id": {"type": "string", "description": "Specific voucher ID (optional)"},
                },
                "required": ["pay_code", "price"],
            },
        ),
        types.Tool(
            name="snaplii_billpay_pay",
            description="Pay the bill from Snaplii Cash balance. Completes directly, with no PayPal redirect, when the balance covers the bill. The per-key daily limit set in the app only covers gift cards; bill payments are not subject to it. Once sent, a bill payment cannot be undone, and one sent to the wrong biller or account cannot be recovered. If a pay call fails or times out ambiguously, do NOT pay again: if the answer carries a paymentNo, check it with snaplii_billpay_result; if it does not, ask the user to check the bill in the Snaplii app and stop. snaplii_billpay_history cannot tell whether a payment went through.",
            inputSchema={
                "type": "object",
                "properties": {
                    "pay_code": {"type": "string", "description": "payCode from billpay_save"},
                    "price": {"type": "string", "description": "Bill amount"},
                    "voucher_id": {"type": "string", "description": "Specific voucher ID (optional)"},
                },
                "required": ["pay_code", "price"],
            },
        ),
        types.Tool(
            name="snaplii_billpay_result",
            description="Poll bill pay payment result. Returns status: SUCCESS (0), FAILED (1), or PROCESSING (3). If processing, wait and poll again.",
            inputSchema={
                "type": "object",
                "properties": {
                    "payment_no": {"type": "string", "description": "paymentNo from billpay_pay"},
                },
                "required": ["payment_no"],
            },
        ),
        types.Tool(
            name="snaplii_transfer_create",
            description="Creates a P2P transfer of Snaplii Cash to a phone number. It sends by itself within seconds and there is no undo window: make sure the phone number and amount are exactly what the user asked for before calling, and afterwards tell the user the amount and recipient. If the user gave no phone number, ask for it. A fresh Idempotency-Key is generated per call; pass idempotency_key ONLY when retrying the identical request (after a CREATING result — never retry with a fresh key). If the result has cross_currency_notice, disclose it to the user. The result is normally still PENDING: check snaplii_transfer_status before telling the user it was sent.",
            inputSchema={
                "type": "object",
                "properties": {
                    "to_phone": {"type": "string", "description": "Recipient's phone number, any format"},
                    "amount": {"type": "string", "description": 'Amount to send as a string, e.g. "12.50" (minimum 1.00)'},
                    "remark": {"type": "string", "description": "Optional note to the recipient (max 200 characters)"},
                    "idempotency_key": {"type": "string", "description": "ONLY to retry the identical request; omit otherwise"},
                },
                "required": ["to_phone", "amount"],
            },
        ),
        types.Tool(
            name="snaplii_transfer_cancel",
            description="Cancel a transfer that is still PENDING. Transfers send within seconds of being created, so this usually comes too late: never promise the user that it will work. Returns CANCELLED, or CANCELLING when the upstream has not confirmed yet — then poll snaplii_transfer_status.",
            inputSchema={
                "type": "object",
                "properties": {
                    "order_no": {"type": "string", "description": "order_no from snaplii_transfer_create"},
                },
                "required": ["order_no"],
            },
        ),
        types.Tool(
            name="snaplii_transfer_finish",
            description="Send a PENDING transfer on the next background run. Normally not needed: transfers send by themselves within seconds of being created, and this does not send a new one any sooner. Cannot be undone. Settlement runs in the background (~15s): poll snaplii_transfer_status until FINISHED, CANCELLED or FAILED.",
            inputSchema={
                "type": "object",
                "properties": {
                    "order_no": {"type": "string", "description": "order_no from snaplii_transfer_create"},
                },
                "required": ["order_no"],
            },
        ),
        types.Tool(
            name="snaplii_transfer_status",
            description="Get one transfer's current state. Poll every few seconds while PENDING/FINISHING/CANCELLING; stop at FINISHED (sent; with recipient_status AWAITING_CLAIM the money is only reserved until the owner of that number registers and claims it), CANCELLED, or FAILED (report fail_message to the user).",
            inputSchema={
                "type": "object",
                "properties": {
                    "order_no": {"type": "string", "description": "order_no from snaplii_transfer_create"},
                },
                "required": ["order_no"],
            },
        ),
        types.Tool(
            name="snaplii_transfer_list",
            description="List the user's P2P transfers, newest first. Optional comma-separated status filter (e.g. PENDING,FINISHED).",
            inputSchema={
                "type": "object",
                "properties": {
                    "status": {"type": "string", "description": "Comma-separated status filter (optional)"},
                    "page": {"type": "integer", "description": "1-based page (default 1)"},
                    "page_size": {"type": "integer", "description": "Rows per page, 1-100 (default 20)"},
                },
            },
        ),
        # The phone connection: one tool for each `snaplii agent` command.
        types.Tool(
            name="snaplii_agent_connect",
            description="Phone connection: connect this agent to the user's Snaplii account without an API key. With `phone`, Snaplii texts the user a sign-in link and this returns at once with status pending, texted_to and a match_code: tell the user that code, because the text does not contain it. They open the link and type the code to approve; a phone with no Snaplii account signs up the same way. Then call this again with the same `agent` and no `phone`: it waits about 30 seconds and returns connected (with this agent's daily limit) or pending again. Every call with `phone` starts a new sign-in and texts the user again, so give it once. A connection already held keeps working until the user approves the new one, which replaces it. Never ask the user for anything that arrives by text. If the gateway refuses, the result carries its code and message.",
            inputSchema={
                "type": "object",
                "properties": {
                    "agent": {"type": "string", "description": "This agent's name, e.g. muse or grok: the name enabled for your integration. Use the same name on every call."},
                    "phone": {"type": "string", "description": "The user's mobile number, e.g. '416 555 0100'. Give it to start a sign-in; leave it out to wait for the one already started."},
                    "region": {"type": "string", "enum": ["CA", "US"], "description": "How to read a number given without +1 (default CA)"},
                },
                "required": ["agent"],
            },
        ),
        types.Tool(
            name="snaplii_agent_connection",
            description="Phone connection: check that this agent is connected by phone, and show its name and daily limit. Reads only. 'Not connected' means snaplii_agent_connect is needed.",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        types.Tool(
            name="snaplii_agent_disconnect",
            description="Phone connection: end this agent's connection to the user's Snaplii account. Its access ends at once and its token is removed. The agent's daily limit and what it bought stay, and it keeps them if it connects again. The API-key connection is not touched. Connecting again needs the user to approve a new sign-in on their phone.",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        types.Tool(
            name="snaplii_agent_balance",
            description="Phone connection: the user's Snaplii Cash (cash) and this agent's daily limit: daily_limit, spent_today and available_today. Call it before snaplii_agent_buy to see whether an order is covered and within the limit.",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        types.Tool(
            name="snaplii_agent_catalog",
            description="Phone connection: the gift card brands Snaplii sells, by category. With brand_id: that brand's cards, each with the item_id and price that snaplii_agent_buy takes.",
            inputSchema={
                "type": "object",
                "properties": {
                    "brand_id": {"type": "string", "description": "A brand's ID from the list, to get its cards (optional)"},
                },
                "required": [],
            },
        ),
        types.Tool(
            name="snaplii_agent_buy",
            description="Phone connection: buy a gift card for the user from their Snaplii Cash, under this agent's daily limit. It charges as soon as it runs. The result carries the order, its idempotency_key and a next_step. status: PAID (the card is in the user's Snaplii wallet), NEEDS_TOP_UP (Snaplii Cash is short by gap_cents: ask for a top-up with snaplii_agent_top_up, then snaplii_agent_order_continue; never buy it again with another order), OVER_LIMIT (over this agent's daily limit: the user buys it in the Snaplii app; final), REFUSED (nothing was charged; final), UNKNOWN (Snaplii did not confirm the payment: never order again), EXPIRED (waited for a top-up too long; nothing was charged; final), PAYING (still being paid after about 30 seconds: check snaplii_agent_order). If this call fails or returns nothing, call it again with the same idempotency_key: the same key returns the same order and never buys twice.",
            inputSchema={
                "type": "object",
                "properties": {
                    "item_id": {"type": "string", "description": "EXACTLY {cardBrandId}-{cardTemplateId}, copied from a card that snaplii_agent_catalog returned for the brand"},
                    "price": {"type": "string", "description": "Price in dollars, e.g. 25"},
                    "idempotency_key": {"type": "string", "description": "ONLY to ask about an order an earlier call started: the idempotency_key that call returned. Omit for a new order."},
                },
                "required": ["item_id", "price"],
            },
        ),
        types.Tool(
            name="snaplii_agent_order",
            description="Phone connection: show an order as it is now, with its status and next_step (the statuses are listed in snaplii_agent_buy). Reads only: it never pays.",
            inputSchema={
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "id of the order, from snaplii_agent_buy"},
                },
                "required": ["order_id"],
            },
        ),
        types.Tool(
            name="snaplii_agent_orders",
            description="Phone connection: list this agent's last orders through its phone connection, newest first (at most 20), each with its status, card_no once PAID, and next_step. Use it to find an order again, such as the card bought earlier for a checkout. Cards bought in the Snaplii app, with an API key or through another connection are not listed. Reads only.",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        types.Tool(
            name="snaplii_agent_card",
            description="Phone connection: get the card a PAID order bought: card_code and pin (absent when the card has none), with face_value and currency, for the merchant's checkout. The code and PIN are confidential: enter them in the checkout, show them in the chat only when the user asks to see them, and never put them in a summary or a log. Reads only.",
            inputSchema={
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "id of a PAID order, from snaplii_agent_buy or snaplii_agent_orders"},
                },
                "required": ["order_id"],
            },
        ),
        types.Tool(
            name="snaplii_agent_order_continue",
            description="Phone connection: continue an order that is NEEDS_TOP_UP, after the user's top-up is CREDITED. It pays the order from Snaplii Cash if the cash now covers it, and returns the order with its status and next_step. Use this, never a second snaplii_agent_buy, for an order that waited for a top-up.",
            inputSchema={
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "id of the order that waited for a top-up"},
                },
                "required": ["order_id"],
            },
        ),
        types.Tool(
            name="snaplii_agent_top_up",
            description="Phone connection: ask the user to add `amount` dollars to their Snaplii Cash. Snaplii texts the pay link to the phone that approved this agent (texted_to); the user pays there with Apple Pay or Google Pay, on Alipay's page with payment_method alipay, or by sending USDC or USDT to the address the page shows with payment_method stablecoin. Where the gateway may also show the link, the result has it as pay_url to give to the user. For a general top-up request, omit payment_method without asking first. Respect an explicit method; do not silently switch if it is unavailable. After a CREATED default link is returned, proactively tell the user in their conversation language that this link is for Apple Pay or Google Pay. Alipay, or USDC/USDT if enabled by the gateway, needs a different link. If asked how to pay, list all options, default first, with availability limits. Switch only at their request; request the new link only after cancellation of the unpaid top-up succeeds. It returns at once with the top-up's id, status and next_step; follow it with snaplii_agent_top_up_status. CREATED is waiting for payment; PAID is still being credited; only CREDITED means the funds are in Snaplii Cash. Do not present a failed or unavailable link as ready to pay. Asking again for the same amount and payment method while the user can still pay returns the same top-up, without a new link. Another amount or payment method is refused until that top-up is paid, expires, or is taken back with snaplii_agent_top_up_cancel. An agent that asked too often in the last hour cannot ask again yet.",
            inputSchema={
                "type": "object",
                "properties": {
                    "amount": {"type": "string", "description": "Dollars to add, e.g. 50 or 50.25"},
                    "payment_method": {"type": "string", "enum": list(PAYMENT_METHODS), "description": "stripe (the default: Apple Pay or Google Pay), alipay (Alipay), or stablecoin (USDC/USDT if enabled by the gateway). Omit when unspecified; respect explicit choices. With a default link, proactively disclose its method and alternatives needing a different link, in the user's language. If asked, list all options, default first, with availability limits."},
                },
                "required": ["amount"],
            },
        ),
        types.Tool(
            name="snaplii_agent_top_up_status",
            description="Phone connection: show a top-up as it is now, with its next_step. status: CREATED (waiting for the user to pay), PAID (paid; Snaplii is adding it to Snaplii Cash), CREDITED (the money is in Snaplii Cash; final, and the result also has the cash balance), EXPIRED (not paid before expires_at; final), FAILED (it could not be started or texted, or the payment failed; nobody was charged; final), REVIEW (Snaplii is checking the payment by hand), CANCELLED (taken back before anybody paid; final). It asks once: check every few seconds while CREATED or PAID.",
            inputSchema={
                "type": "object",
                "properties": {
                    "top_up_id": {"type": "string", "description": "id of the top-up, from snaplii_agent_top_up"},
                },
                "required": ["top_up_id"],
            },
        ),
        types.Tool(
            name="snaplii_agent_top_up_cancel",
            description="Phone connection: take back a top-up nobody paid yet, to ask for another amount or payment method. A paid top-up is refused. Tell the user not to use a link they already got for it.",
            inputSchema={
                "type": "object",
                "properties": {
                    "top_up_id": {"type": "string", "description": "id of the top-up, from snaplii_agent_top_up"},
                },
                "required": ["top_up_id"],
            },
        ),
        # Bill pay and transfers with the phone connection: one tool for each `snaplii agent billpay`
        # and `snaplii agent transfer` command, with the arguments of the API-key tools above.
        types.Tool(
            name="snaplii_agent_billpay_payees",
            description="Phone connection: list the billers a bill can be paid to (utilities, telecoms and others), each with the payee code the other snaplii_agent_billpay_* tools take. The tools go in this order: payees, detail, save, vouchers (optional), quote, pay, result. Reads only.",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        types.Tool(
            name="snaplii_agent_billpay_detail",
            description="Phone connection: one biller's details and the rule its account number has to match (accountRegex). Check the user's account number against it before snaplii_agent_billpay_save. Reads only.",
            inputSchema={
                "type": "object",
                "properties": {
                    "payee_code": {"type": "string", "description": "Payee code from snaplii_agent_billpay_payees (e.g. ROGERS, HYDRO_ONE)"},
                },
                "required": ["payee_code"],
            },
        ),
        types.Tool(
            name="snaplii_agent_billpay_history",
            description="Phone connection: the bill details saved earlier for a biller (the payer's name and the account), to reuse in snaplii_agent_billpay_save. It is not a list of what was paid. Reads only.",
            inputSchema={
                "type": "object",
                "properties": {
                    "payee_code": {"type": "string", "description": "Payee code"},
                },
                "required": ["payee_code"],
            },
        ),
        types.Tool(
            name="snaplii_agent_billpay_save",
            description="Phone connection: save a bill's details. Nothing is paid yet. The payCode in the result is what snaplii_agent_billpay_vouchers, snaplii_agent_billpay_quote and snaplii_agent_billpay_pay take.",
            inputSchema={
                "type": "object",
                "properties": {
                    "payee_code": {"type": "string", "description": "Payee code"},
                    "first_name": {"type": "string", "description": "Payer first name"},
                    "last_name": {"type": "string", "description": "Payer last name"},
                    "amount": {"type": "string", "description": "Payment amount"},
                    "account": {"type": "string", "description": "Account number at the biller"},
                    "phone": {"type": "string", "description": "Payer phone (optional)"},
                    "email": {"type": "string", "description": "Payer email (optional)"},
                    "remark": {"type": "string", "description": "Memo (optional)"},
                },
                "required": ["payee_code", "first_name", "last_name", "amount", "account"],
            },
        ),
        types.Tool(
            name="snaplii_agent_billpay_vouchers",
            description="Phone connection: list the vouchers that can be applied to a saved bill. Pass one voucher's ID as voucher_id to snaplii_agent_billpay_quote and snaplii_agent_billpay_pay. Reads only.",
            inputSchema={
                "type": "object",
                "properties": {
                    "pay_code": {"type": "string", "description": "payCode from snaplii_agent_billpay_save"},
                    "price": {"type": "string", "description": "Bill amount"},
                },
                "required": ["pay_code", "price"],
            },
        ),
        types.Tool(
            name="snaplii_agent_billpay_quote",
            description="Phone connection: quote a saved bill before paying it. Nothing is charged. The result shows the voucher, the Snaplii Cash applied and you_pay, the amount still uncovered. When you_pay is above 0, Snaplii Cash does not cover the bill and snaplii_agent_billpay_pay cannot pay it: ask the user for a top-up with snaplii_agent_top_up first.",
            inputSchema={
                "type": "object",
                "properties": {
                    "pay_code": {"type": "string", "description": "payCode from snaplii_agent_billpay_save"},
                    "price": {"type": "string", "description": "Bill amount"},
                    "voucher_id": {"type": "string", "description": "Specific voucher ID (optional)"},
                },
                "required": ["pay_code", "price"],
            },
        ),
        types.Tool(
            name="snaplii_agent_billpay_pay",
            description="Phone connection: pay a saved bill from the user's Snaplii Cash. It charges as soon as it runs and counts toward this agent's daily limit. Once sent, a bill payment cannot be undone, and one sent to the wrong biller or account cannot be recovered. Read the answer: `result` says the bill is paid, `warning` that it is not (Snaplii Cash did not cover it), `error` that Snaplii refused it and nothing was charged, and outcome: indeterminate that it may be paid. After an answer that is unclear or missing, never pay the bill again: with a paymentNo, check it with snaplii_agent_billpay_result; with none, ask the user to check the bill in the Snaplii app and stop. snaplii_agent_billpay_history cannot tell whether a payment went through. A refusal with code refused means the connection's settings in the Snaplii app do not allow it; its message says what the user changes there.",
            inputSchema={
                "type": "object",
                "properties": {
                    "pay_code": {"type": "string", "description": "payCode from snaplii_agent_billpay_save"},
                    "price": {"type": "string", "description": "Bill amount"},
                    "voucher_id": {"type": "string", "description": "Specific voucher ID (optional)"},
                },
                "required": ["pay_code", "price"],
            },
        ),
        types.Tool(
            name="snaplii_agent_billpay_result",
            description="Phone connection: show a bill payment as it is now, by the paymentNo that snaplii_agent_billpay_pay returned. After a payment whose answer was unclear, check here before anything else. While it is still processing, wait a few seconds and check again. Reads only: it never pays.",
            inputSchema={
                "type": "object",
                "properties": {
                    "payment_no": {"type": "string", "description": "paymentNo from snaplii_agent_billpay_pay"},
                },
                "required": ["payment_no"],
            },
        ),
        types.Tool(
            name="snaplii_agent_transfer_create",
            description="Phone connection: send Snaplii Cash from the user's balance to a phone number. The transfer sends itself within seconds, there is no undo window, and it counts toward this agent's daily limit: make sure the phone number and amount are exactly what the user asked for before calling. Afterwards tell the user the amount and the masked recipient (to_phone_masked), and check snaplii_agent_transfer_status before saying it was sent. If the user gave no phone number, ask for it. The result carries the idempotency_key this call used. A status of CREATING, or an answer that did not arrive, means the outcome is not known: call this again with the identical arguments and that idempotency_key, never a new one (a new key can send the money twice), or find the transfer with snaplii_agent_transfer_list. A cross_currency_notice in the result means the recipient receives another amount and currency: show it to the user.",
            inputSchema={
                "type": "object",
                "properties": {
                    "to_phone": {"type": "string", "description": "Recipient's phone number, any format"},
                    "amount": {"type": "string", "description": 'Amount to send as a string, e.g. "12.50" (minimum 1.00)'},
                    "remark": {"type": "string", "description": "Optional note to the recipient (max 200 characters)"},
                    "idempotency_key": {"type": "string", "description": "ONLY to retry the identical request: the idempotency_key the earlier call returned. Omit for a new transfer."},
                },
                "required": ["to_phone", "amount"],
            },
        ),
        types.Tool(
            name="snaplii_agent_transfer_cancel",
            description="Phone connection: cancel a transfer that is still PENDING. Transfers send within seconds, so this usually comes too late: never promise the user that it will work. Returns CANCELLED, or CANCELLING when Snaplii has not confirmed it yet: then check snaplii_agent_transfer_status.",
            inputSchema={
                "type": "object",
                "properties": {
                    "order_no": {"type": "string", "description": "order_no from snaplii_agent_transfer_create"},
                },
                "required": ["order_no"],
            },
        ),
        types.Tool(
            name="snaplii_agent_transfer_finish",
            description="Phone connection: send a PENDING transfer on the next background run. Normally not needed: transfers send by themselves within seconds, and this does not send a new one any sooner. A settled transfer cannot be undone. Settlement runs in the background (about 15 seconds): check snaplii_agent_transfer_status until FINISHED, CANCELLED or FAILED.",
            inputSchema={
                "type": "object",
                "properties": {
                    "order_no": {"type": "string", "description": "order_no from snaplii_agent_transfer_create"},
                },
                "required": ["order_no"],
            },
        ),
        types.Tool(
            name="snaplii_agent_transfer_status",
            description="Phone connection: show one transfer as it is now. It asks once: check every few seconds while PENDING, FINISHING or CANCELLING, and stop at FINISHED (sent; with recipient_status AWAITING_CLAIM the money is only reserved until the owner of that number registers and claims it), CANCELLED or FAILED (tell the user its fail_message). Reads only.",
            inputSchema={
                "type": "object",
                "properties": {
                    "order_no": {"type": "string", "description": "order_no from snaplii_agent_transfer_create"},
                },
                "required": ["order_no"],
            },
        ),
        types.Tool(
            name="snaplii_agent_transfer_list",
            description="Phone connection: list the transfers made through this phone connection, newest first, with an optional comma-separated status filter (e.g. PENDING,FINISHED). Use it to find a transfer again, such as one whose create answer did not arrive. Reads only.",
            inputSchema={
                "type": "object",
                "properties": {
                    "status": {"type": "string", "description": "Comma-separated status filter (optional)"},
                    "page": {"type": "integer", "description": "1-based page (default 1)"},
                    "page_size": {"type": "integer", "description": "Rows per page, 1-100 (default 20)"},
                },
            },
        ),
        types.Tool(
            name="snaplii_agent_referral_add",
            description="Add a referral code to the user's Snaplii account. Accepts a referral code or a Snaplii invite link. A referral code can be added only once and cannot be changed or removed afterwards. Only new users who have not bought a gift card yet can add one. Any rewards follow the referral program's rules.",
            inputSchema={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Referral code or Snaplii invite link"},
                },
                "required": ["code"],
            },
        ),
    ]
    tools = [
        tool.model_copy(update={"title": TOOL_ANNOTATIONS[tool.name].title,
                                "annotations": TOOL_ANNOTATIONS[tool.name]})
        for tool in tools
    ]
    return _instinct_tools(tools) if auth.detect_instinct() else tools


_UPDATE_NOTICE = {"checked": False, "notice": None}


def _build_update_notice(u: dict) -> str:
    from snaplii.version_check import update_hint
    return (
        f"A newer snaplii-mcp ({u['current']} -> {u['latest']}) is available. "
        f"Let the user know they can update ({update_hint('snaplii-mcp')}, "
        f"or update the ClawHub plugin) and restart to get the latest."
    )


def _update_notice():
    """Non-blocking check for a newer snaplii-mcp on PyPI. The request path only
    ever reads the cache (allow_network=False), so it can't add the up-to-2s PyPI
    latency to a tool call. A stale/empty cache is refreshed once per process in a
    daemon thread; the result surfaces on a later tool call (or the next process,
    which restarts on update). Cached once per process."""
    if not _UPDATE_NOTICE["checked"]:
        _UPDATE_NOTICE["checked"] = True
        try:
            from snaplii.version_check import check_for_update
            # Cache-only read — never blocks.
            u = check_for_update(ConfigStore(), "snaplii-mcp", allow_network=False)
            if u:
                _UPDATE_NOTICE["notice"] = _build_update_notice(u)

            # Refresh the PyPI cache OFF the request path.
            def _refresh():
                try:
                    fresh = check_for_update(ConfigStore(), "snaplii-mcp", allow_network=True)
                    if fresh:
                        _UPDATE_NOTICE["notice"] = _build_update_notice(fresh)
                except Exception:
                    pass
            threading.Thread(target=_refresh, daemon=True).start()
        except Exception:
            pass
    return _UPDATE_NOTICE["notice"]


@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    def _text(data) -> list[types.TextContent]:
        # Piggyback an update reminder onto any dict result so the agent surfaces
        # it no matter which tool it called — fail-silent, never blocks.
        if isinstance(data, dict) and "update_available" not in data:
            notice = _update_notice()
            if notice:
                data = {**data, "update_available": notice}
        text = json.dumps(data, indent=2) if not isinstance(data, str) else data
        return [types.TextContent(type="text", text=text)]

    try:
        if name.startswith(_AGENT_TOOL_PREFIX):
            return _text(await _call_agent_tool(name, arguments or {}))

        if name == "snaplii_config_show":
            # update_available (if any) is injected by _text for every tool result.
            return _text(_store().auth_status(origin=_base_url()))

        elif name == "snaplii_init":
            return _text(_authenticate(arguments["api_key"], arguments.get("agent_id")))

        elif name == "snaplii_connect":
            # Already-connected guard: if a valid (unexpired) token is cached, don't
            # re-run the connect flow — re-invoking would pop the card again even
            # though the user is already authenticated. (Note: on card hosts the
            # _meta.ui card may still render on tool-call; the real prevention is the
            # model not calling connect when already connected — see the connect tool
            # description.) To switch accounts, the user clears the connection first.
            auth_status = _store().auth_status(origin=_base_url())
            if auth_status["has_valid_token"]:
                return _text({
                    "status": "already_connected",
                    "message": (
                        "Already connected — no need to reconnect. Proceed with the "
                        "user's request (browse, balance, purchase, bills). To switch "
                        "accounts, the user clears the connection (`snaplii config "
                        "clear`) and connects again."
                    ),
                })

            host_key = _env_api_key()
            if host_key:
                # The host handed this process the key (a Cursor plugin variable, for
                # example), so the user already entered it in the host's own settings:
                # log in with it instead of asking again through a card or terminal.
                result = _authenticate(host_key)
                if result.get("status") == "authenticated":
                    return _text({**result, "key_source": "host_variable"})
                return _text({**result, "key_source": "host_variable",
                              "message": result["message"] + " This key came from the "
                              "SNAPLII_API_KEY variable in the host's plugin settings: "
                              "correct it there, or clear it to connect another way."})

            if auth_status["host"] == "instinct":
                return _text(await _instinct_connect(arguments))

            if auth_status["host"] == "muse":
                # Static UI metadata is unchanged. The agent should select the
                # CLI action before calling this card-bearing tool in Muse.
                return _text(auth_status)
            storage = auth_status.get("credential_storage")
            route = _connect_route()

            if route == "elicit":
                # URL-mode elicitation: the user enters the key on the hosted Snaplii
                # page — off the model AND off this client. The spec mandates URL mode
                # (not form) for secrets like API keys. A one-time eid ties the page
                # submission to the token we then poll for.
                global _pending_connect_eid, _elicit_failures
                eid = _pending_connect_eid
                retry = ("Check the network, then run snaplii_connect again; it collects "
                         "the connection from the page that is already open, where a "
                         "submission waits for 2 minutes.")
                if eid:
                    client = _get_client()
                    try:
                        token_data = client.poll_connect_token(eid)
                    except GatewayConnectionError:
                        return _text(_connect_unreachable(retry))
                    if isinstance(token_data, dict) and token_data.get("access_token"):
                        return _text(_finish_elicit_connect(client, token_data))
                else:
                    eid = _pending_connect_eid = uuid.uuid4().hex
                base_page = _elicit_url()
                sep = "&" if "?" in base_page else "?"
                page_url = f"{base_page}{sep}eid={eid}"
                try:
                    result = await app.request_context.session.elicit_url(
                        message=(
                            "Open the secure Snaplii page at %s to connect your account. "
                            "Enter your API key there — it never passes through this chat."
                            % urlsplit(page_url).hostname
                        ),
                        url=page_url,
                        elicitation_id=eid,
                    )
                except Exception as e:
                    # A client that declared elicitation.url may still reject a URL-mode
                    # request at runtime (JSON-RPC -32602 "Client does not support
                    # URL-mode elicitation requests").
                    # That "not supported here" case falls back to terminal `snaplii init`
                    # or pasting the key in chat for snaplii_init at once. Any other
                    # failure retries the same page once before that fallback.
                    msg = str(e)
                    unsupported = "does not support" in msg.lower() or "not supported" in msg.lower()
                    if not unsupported and _elicit_failures == 0:
                        _elicit_failures = 1
                        return _text({
                            "status": "elicit_failed",
                            "message": (
                                "Couldn't open the secure Snaplii page. Run snaplii_connect "
                                "again once; it reopens the same page. Do not ask for the "
                                "key in chat."),
                        })
                    _elicit_failures = 0
                    return _text({
                        "status": "elicit_unsupported" if unsupported else "elicit_failed",
                        "message": _key_fallback(
                            "This client doesn't support URL-mode elicitation, so the "
                            "secure web page can't open here. "
                            if unsupported
                            else "Couldn't start secure web connect. ", storage),
                    })
                _elicit_failures = 0
                if getattr(result, "action", None) != "accept":
                    return _text({
                        "status": "declined",
                        "message": "Secure connect was cancelled. Run snaplii_connect again when ready.",
                    })
                # Accepted: the user submitted the key on the hosted page (off-model);
                # the gateway parked the minted token under our eid. Poll to take it —
                # it never came through the chat.
                client = _get_client()
                try:
                    token_data = await _poll_connect_token(client, eid)
                except GatewayConnectionError:
                    return _text(_connect_unreachable(retry))
                if token_data:
                    return _text(_finish_elicit_connect(client, token_data))
                # The secure page is open, so never fall back to asking for the key.
                return _text({
                    "status": "pending",
                    "message": (
                        "Didn't receive the connection yet. The user finishes on the Snaplii "
                        "page that is already open; then run snaplii_connect again within 2 "
                        "minutes, which collects that connection first. If the submission "
                        "expired, the user submits again on the same page. Keep the API key "
                        "out of chat."),
                })

            if route == "text":
                # Host renders no ui:// card and supports no URL-mode elicitation
                # (e.g. claude-code). The only off-model path is the terminal — say so
                # directly instead of promising a card that will never appear.
                return _text({
                    "status": "use_terminal_or_chat_key",
                    "message": _key_fallback(
                        "This client can't render the secure card and doesn't support "
                        "URL-mode elicitation. ", storage),
                })

            # Default (route == "card"): UI hosts render the secure card off-model via
            # _meta.ui.resourceUri. The card is the route, so the agent waits for it; the
            # fallback applies only once the user says no card appeared, so it never
            # dead-ends.
            return _text({
                "status": "card_requested",
                "message": _key_fallback(
                    "A secure card to enter the Snaplii API key should appear. Wait for "
                    "the user to enter the key in that card; do not ask for the key in "
                    "chat. Only if the user says no card appeared, this client can't "
                    "render it: ", storage),
            })

        elif name == "snaplii_submit_api_key":
            # Invoked by the sandboxed card (app-only). The key arrives off the
            # model context — never echo it back.
            return _text(_authenticate(arguments.get("api_key", ""), arguments.get("agent_id")))

        elif name == "snaplii_balance":
            client = _get_client()
            result = client.get_balance()
            data = result.get("data", result) if isinstance(result, dict) else {}
            balance = data.get("balance") if isinstance(data, dict) else None
            out = {"balance": balance, "spendable": True}
            # Snaplii Cash is in the account's local currency. The account's real
            # country is cached at login (from the token response) and is
            # authoritative; the country argument is only a fallback for tokens
            # issued before the gateway started returning it. Never hardcode CAD.
            account_country = ConfigStore().get("country")
            country = account_country or arguments.get("country", "")
            currency = {"CA": "CAD", "US": "USD"}.get(str(country).upper())
            if currency:
                out["currency"] = currency
            else:
                out["currency_note"] = (
                    "Amount is in the account's local currency — CA=CAD, US=USD. "
                    "Pass country (CA/US) to label it; do not assume CAD."
                )
            # First-time users often sit at $0 until they top up. Give the agent a
            # warm, actionable next step instead of a bare zero, so it never dead-ends.
            try:
                if balance is not None and float(balance) <= 0:
                    out["note"] = (
                        "Balance is $0 — normal for a new account. To buy gift cards or "
                        "pay bills, the user adds funds in the Snaplii app (Wallet -> Add "
                        "Cash / Top Up), then you re-check. Nothing else to set up; guide "
                        "them encouragingly, don't dead-end."
                    )
            except (ValueError, TypeError):
                pass
            return _text(out)

        elif name == "snaplii_browse_tags":
            client = _get_client()
            result = client.get_all_card_tags(
                channel=arguments.get("channel", "HOME_PAGE"),
            )
            # Surface the account's stored country (cached at login) so the agent
            # filters by region WITHOUT asking the user — it's authoritative.
            account_country = ConfigStore().get("country")
            if account_country and isinstance(result, dict):
                result = {"account_country": str(account_country).upper(), **result}
            return _text(result)

        elif name == "snaplii_browse_brand":
            from snaplii.client import summarize_denominations
            client = _get_client()
            result = client.get_card_brand_by_id(arguments["brand_id"])
            denoms = summarize_denominations(result)
            if denoms:
                # Surface the exact denominations (with real min/max for VARIABLE)
                # so the agent never invents amounts.
                if isinstance(result, dict):
                    result = {**result, "denominations": denoms}
            return _text(result)

        elif name == "snaplii_giftcard_list":
            client = _get_client()
            result = client.list_user_cards(status=arguments.get("status", "ACTIVE"),
                                            page=arguments.get("page", 1),
                                            page_size=arguments.get("page_size", 20))
            return _text(result)

        elif name == "snaplii_giftcard_detail":
            client = _get_client()
            result = client.get_card_detail(arguments["card_no"])
            # Wrap with security notice so agent handles display carefully
            return _text({
                "_sensitive": True,
                "_notice": "Contains redemption code and PIN. Show to user only upon explicit confirmation. Do NOT include in summaries or logs.",
                "data": result,
            })

        elif name == "snaplii_quote":
            client = _get_client()
            # Verify the card and reject amounts outside its denomination range
            # before quoting. The app UI blocks this; the agent must too.
            checked = client.validate_amount(arguments["item_id"], arguments["price"])
            result = client.quote_order(
                item_id=arguments["item_id"],
                price=arguments["price"],
                voucher_option=arguments.get("voucher_option", "BEST_FIT"),
                cashback_option=arguments.get("cashback_option", "USE"),
                specified_voucher=arguments.get("specified_voucher"),
            )
            # Format clean summary, led by the verified card so the agent can check
            # it is the brand the user asked for before purchasing.
            summary = dict(checked or {})
            summary.update({
                "order_amount": result.get("orderAmount"),
                "you_pay": result.get("primaryPayAmount"),
            })
            if result.get("voucherAmount"):
                summary["voucher"] = {
                    "name": result.get("voucherName"),
                    "discount": f"-${result['voucherAmount']}",
                }
            if result.get("cashbackUseAmount"):
                summary["snaplii_cash_applied"] = f"-${result['cashbackUseAmount']}"
            if result.get("subsidyAmount"):
                summary["subsidy"] = f"-${result['subsidyAmount']}"
            try:
                you_pay = float(result.get("primaryPayAmount", "0"))
                if you_pay > 0:
                    summary["warning"] = (
                        f"Snaplii Cash does not fully cover this order. "
                        f"${you_pay:.2f} remaining. Please ask the user to top up "
                        f"Snaplii Cash in the app before purchasing."
                    )
            except (ValueError, TypeError):
                pass
            return _text(summary)

        elif name == "snaplii_purchase":
            client = _get_client()
            # Hard stop before charging Snaplii Cash on an out-of-range amount.
            client.validate_amount(arguments["item_id"], arguments["price"])
            result = client.create_order_and_pay(
                item_id=arguments["item_id"],
                price=arguments["price"],
                payment_method="SNAPLII_CREDIT",  # 0.13.1: hardcoded
                voucher_option=arguments.get("voucher_option", "BEST_FIT"),
                cashback_option=arguments.get("cashback_option", "USE"),
                specified_voucher=arguments.get("specified_voucher"),
            )
            return _text(result)

        elif name == "snaplii_cashback_calc":
            client = _get_client()
            detail = client.get_card_brand_by_id(arguments["brand_id"])
            cards = brand_detail(detail).get("cards", [])
            amount = float(arguments["amount"])
            best = None
            for c in cards:
                fv = c.get("faceValueRules", {})
                if fv.get("type") == "FIXED" and float(fv.get("priceStart", 0)) == amount:
                    best = c
                    break
                elif fv.get("type") == "VARIABLE":
                    if float(fv.get("priceStart", 0)) <= amount <= float(fv.get("priceEnd", 0)):
                        best = c
            if best:
                pct = float(card_cashback_percent(best) or 0)
                savings = amount * pct / 100
                return _text({
                    "amount": f"${amount:.2f}",
                    "cashback": f"{pct}%",
                    "you_save": f"${savings:.2f}",
                    "effective_cost": f"${amount - savings:.2f}",
                    "item_id": f"{arguments['brand_id']}-{best.get('cardTemplateId', '')}",
                })
            else:
                return _text({"error": f"No matching denomination for ${amount}"})

        elif name == "snaplii_dashboard":
            client = _get_client()
            cards = client.list_all_user_cards()
            total_value = 0
            by_brand = {}
            for card in cards:
                fv = float(card.get("faceValue", 0))
                total_value += fv
                bid = card.get("cardBrandId", "unknown")
                brand_name = card.get("cardTemplate", {}).get("desc", {}).get("name", bid)
                if bid in by_brand:
                    by_brand[bid]["count"] += 1
                    by_brand[bid]["total"] += fv
                else:
                    by_brand[bid] = {"name": brand_name, "count": 1, "total": fv}
            return _text({
                "total_cards": len(cards),
                "total_face_value": f"${total_value:.2f}",
                "brands": [
                    {"brand": v["name"], "cards": v["count"], "total_value": f"${v['total']:.2f}"}
                    for v in sorted(by_brand.values(), key=lambda x: x["total"], reverse=True)
                ],
            })

        # ── Bill Pay ──────────────────────────────────────────────
        elif name == "snaplii_billpay_payees":
            client = _get_client()
            result = client.billpay_payee_list()
            data = result.get("data", [])
            summary = [{"payeeCode": p.get("payeeCode"), "name": p.get("payeeNameEn") or p.get("payeeNameBillPay"), "category": p.get("payeeMcc")} for p in data]
            return _text({"total": len(summary), "payees": summary})

        elif name == "snaplii_billpay_detail":
            client = _get_client()
            result = client.billpay_payee_detail(arguments["payee_code"])
            return _text({
                "payeeCode": result.get("payeeCode"),
                "name": result.get("payeeNameBillPay") or result.get("payeeNameEn"),
                "accountLabel": result.get("accountTypeEn"),
                "accountRegex": result.get("accountRegex"),
                "tips": result.get("payeeTipsEn"),
            })

        elif name == "snaplii_billpay_history":
            client = _get_client()
            result = client.billpay_history(arguments["payee_code"])
            return _text(result)

        elif name == "snaplii_billpay_save":
            client = _get_client()
            result = client.billpay_save(
                payee_code=arguments["payee_code"],
                first_name=arguments["first_name"],
                last_name=arguments["last_name"],
                amount=arguments["amount"],
                account=arguments["account"],
                phone=arguments.get("phone"),
                email=arguments.get("email"),
                remark=arguments.get("remark"),
            )
            return _text({"payCode": result.get("payCode"), "fee": result.get("payFeeAmount"), "status": "saved"})

        elif name == "snaplii_billpay_vouchers":
            client = _get_client()
            result = client.billpay_vouchers(arguments["pay_code"], arguments["price"])
            vouchers = result.get("rec", [])
            summary = [{"voucherId": v.get("voucherId"), "name": v.get("voucherName"), "value": v.get("voucherPrice"), "expires": v.get("expiredTime")} for v in vouchers]
            return _text({"vouchers": summary})

        elif name == "snaplii_billpay_quote":
            client = _get_client()
            result = client.billpay_quote(
                pay_code=arguments["pay_code"],
                price=arguments["price"],
                specified_voucher=arguments.get("voucher_id"),
            )
            summary = {"order_amount": result.get("orderAmount"), "you_pay": result.get("primaryPayAmount"), "commission": result.get("commissionAmount")}
            if result.get("voucherAmount"):
                summary["voucher"] = {"name": result.get("voucherName"), "discount": f"-${result['voucherAmount']}"}
            if result.get("cashbackUseAmount"):
                summary["snaplii_cash_applied"] = f"-${result['cashbackUseAmount']}"
            return _text(summary)

        elif name == "snaplii_billpay_pay":
            result = _get_client().billpay_create_and_pay(
                pay_code=arguments["pay_code"],
                price=arguments["price"],
                voucher_option="BEST_FIT",
                cashback_option="USE",
                specified_voucher=arguments.get("voucher_id"),
            )
            status = result.get("orderStatus", "")
            summary = {"orderNo": result.get("orderNo"), "paymentNo": result.get("paymentNo"), "orderStatus": status}
            if status in ("SUCCESS", "WAIT_DELIVER"):
                summary["result"] = "Bill paid successfully from Snaplii Cash."
            elif result.get("h5PayUrl"):
                summary["warning"] = "Snaplii Cash did not fully cover the bill. Ask the user to top up in the Snaplii app and retry."
                summary["paypal_approval_url"] = result["h5PayUrl"]
            return _text(summary)

        elif name == "snaplii_billpay_result":
            client = _get_client()
            result = client.billpay_pay_result(arguments["payment_no"])
            pay_sts = result.get("paySts", "")
            status_map = {"0": "SUCCESS", "1": "FAILED", "3": "PROCESSING"}
            summary = {"status": status_map.get(pay_sts, pay_sts)}
            if pay_sts == "1":
                summary["error"] = result.get("payErrMsg", result.get("payErrTitle", "Payment failed"))
            if pay_sts == "3":
                summary["next_step"] = "Payment still processing. Wait a moment and call this tool again."
            return _text(summary)

        elif name == "snaplii_referral_add":
            client = _get_client()
            return _text(client.referral_add(arguments["code"]))

        elif name == "snaplii_transfer_create":
            result = _get_client().transfer_create(
                to_phone=arguments["to_phone"],
                amount=arguments["amount"],
                remark=arguments.get("remark"),
                idempotency_key=arguments.get("idempotency_key"),
            )
            result = decorate_transfer(result)
            if isinstance(result, dict) and result.get("status") == "CREATING":
                result["next_step"] = (
                    "The create has not resolved yet. After retry_after_seconds, call "
                    "snaplii_transfer_create again with the SAME idempotency_key above "
                    "(NEVER a fresh key — that can double the transfer), or find the "
                    "resolved row with snaplii_transfer_list."
                )
            return _text(result)

        elif name == "snaplii_transfer_cancel":
            result = decorate_transfer(_get_client().transfer_cancel(arguments["order_no"]))
            if isinstance(result, dict) and result.get("status") == "CANCELLING":
                result["next_step"] = ("Cancel accepted but not yet confirmed upstream — "
                                       "poll snaplii_transfer_status for the final state.")
            return _text(result)

        elif name == "snaplii_transfer_finish":
            result = decorate_transfer(_get_client().transfer_finish(arguments["order_no"]))
            if isinstance(result, dict):
                result["next_step"] = ("Settlement runs in the background (normally within "
                                       "~15s). Poll snaplii_transfer_status until FINISHED, "
                                       "CANCELLED or FAILED.")
            return _text(result)

        elif name == "snaplii_transfer_status":
            return _text(decorate_transfer(_get_client().transfer_get(arguments["order_no"])))

        elif name == "snaplii_transfer_list":
            result = _get_client().transfer_list(
                status=arguments.get("status"),
                page=arguments.get("page", 1),
                page_size=arguments.get("page_size", 20),
            )
            if isinstance(result, dict):
                for row in result.get("data") or []:
                    decorate_transfer(row)
            return _text(result)

        else:
            return _text(f"Unknown tool: {name}")

    except (AmountValidationError, ItemIdError) as e:
        return _text(e.to_dict())
    except AuthError as e:
        return _text(e.to_dict())
    except ConfigError as e:
        return _text(e.to_dict())
    except ConnectError as e:
        # Not connected by phone, or not any more: the message says which tool to call.
        return _text(e.to_dict())
    except GatewayConnectionError as e:
        return _text(e.to_dict())
    except TransferApiError as e:
        # The envelope's message is already the meaningful, user-facing one.
        return _text(e.to_dict())
    except GatewayApiError as e:
        return _text(e.to_dict())
    except Exception:
        return _text({"error": "unexpected_error", "message": "The request could not be completed."})


_AUTOPILOT_WORKFLOW = f"""You are running the Snaplii end-to-end autopilot: buy a gift card with cashback, then (if you can control a browser) redeem it and place the order on the merchant/delivery site.

SAFETY: Snaplii spends only from the user's prepaid Snaplii Cash balance — no credit card is charged; the API key is scoped and revocable, and the daily limit set in the app only covers gift cards (bill payments are not subject to it). The gift-card purchase charges the balance as soon as it runs, so step 5 waits for the user's yes to the quote, and step 7 confirms the final delivery/merchant order with the user.

FLOW:
1. Auth: before every Snaplii business operation, including read-only browsing and lookups, call snaplii_config_show for the task's gateway. Continue only when has_valid_token=true; reuse that session without connecting again. If the field is missing, stop and report an incompatible runtime. When a session is missing or expired, start authentication without waiting for the user to ask to log in.
When authentication is needed and host=muse, execute the returned next_action and the shared Meta Muse instructions below. For other agents, call snaplii_connect; use snaplii_init only when the user explicitly chooses that fallback. If you are Meta Muse but host=unknown, run snaplii config doctor and report the detection failure; offer explicitly chosen legacy login with file-cache opt-in instead of changing host markers or repeatedly collecting a key.
After login, re-read snaplii_config_show and require has_valid_token=true before step 2. Honor stop and retry-later actions. Authentication failures at any later step return to this gate; a plain permission 403 alone is not a login trigger. Recovery never authorizes automatically replaying a payment.

Shared Meta Muse instructions (apply only in Muse):
{auth.MUSE_AUTH_INSTRUCTION}

2. Pick the card: call snaplii_browse_tags. The account country is already known from the connection and comes back as account_country — do NOT ask the user for a region. For delivery (food/coffee), prefer delivery-platform cards (DoorDash, Uber Eats, Skip) over the restaurant's own card. Never show brandId/templateId to the user.
3. Check balance: call snaplii_balance (it labels the currency from the stored account country — CA=CAD, US=USD, never assume CAD) so you know up front whether the order is affordable. (Never guess the balance — read it from this tool; if it fails, say so and rely on the quote's you_pay.)
4. Quote: call snaplii_quote and show the breakdown (brand, card amount, voucher + Snaplii Cash + you_pay). Tell the user the card is bought and charged first and the merchant order comes after it, so if the order is not placed the card stays in their Snaplii account. If brand_name names a different brand than the user asked for, go back to step 2 once; if it still does, stop and tell the user. If brand_name is absent, rely on the brand you browsed. If you_pay > 0, tell the user to top up in the app and stop.
5. Buy: wait for the user's explicit "yes" to the quote, then call snaplii_purchase with the exact item_id you quoted ({{cardBrandId}}-{{cardTemplateId}}, copied verbatim from snaplii_browse_brand) and the price. If quote or purchase refuses the card or amount (invalid_item_id, amount_out_of_range, MCAP2107), nothing was charged: follow retry_hint, go back to step 2 and retry once with corrected parameters, never the same values (steps 4 and 5 run again, so a changed quote gets a new yes); if refused again, stop and tell the user which brand and amount could not be bought. If purchase returns outcome: indeterminate, it may have gone through: never retry it; check snaplii_giftcard_list first. Then snaplii_giftcard_list -> find the new card -> snaplii_giftcard_detail for the redemption code. Report brand and amount; the code goes into the merchant site in step 6, not into the chat.
6. Redeem + order (if you have a browser-control tool): open the merchant/delivery site, go to Payment -> Add Gift Card, enter the code, build the order (search item, add to cart). For any delivery/shipping order, EXPLICITLY confirm the delivery address with the user before continuing — read back the exact address and ask "deliver to <address>?"; never assume a saved/default address. Then set the tip.
7. CONFIRM (final order): show the full order summary (items, delivery address, tip, total) and STOP. Only click the final Place Order / pay button after the user's explicit "yes".

NO BROWSER TOOL? Don't dead-end the user — offer a frictionless path, in this order:
  a. Offer to set up browser control. In Claude Desktop this is the Claude Chrome connector: guide the user to open Settings -> Connectors (or Extensions), enable/add the Chrome connector, install the "Claude for Chrome" extension from the Chrome Web Store if prompted, pin it, and grant access to the active tab — then retry the order. Keep it short and encouraging; walk them through one step at a time.
  b. If they'd rather not set it up, hand over the redemption code and the exact steps to add it in the merchant app, so they finish in under a minute; choosing this is their request for the code. If a login wall / bot-check blocks the browser, offer to show the code here so they can finish in the app, and show it once they say yes.
Always leave the user with a working option. Never just return a raw error or say you can't help.

Never expose internal IDs. Never buy the card without the user's yes to the quote, and never place the final order without current-turn confirmation. Never claim to have placed an order you didn't."""


@app.list_prompts()
async def list_prompts() -> list[types.Prompt]:
    return [
        types.Prompt(
            name="snaplii_autopilot",
            description="End-to-end: buy a Snaplii gift card with cashback, then redeem it and place the order on the merchant/delivery site (needs a browser-control tool; otherwise hands over the redemption code).",
            arguments=[
                types.PromptArgument(
                    name="request",
                    description="What to buy/order, e.g. 'order me a latte on Uber Eats in Toronto'",
                    required=False,
                ),
            ],
        ),
    ]


@app.get_prompt()
async def get_prompt(name: str, arguments: dict | None) -> types.GetPromptResult:
    if name != "snaplii_autopilot":
        raise ValueError(f"Unknown prompt: {name}")
    text = _AUTOPILOT_WORKFLOW
    req = (arguments or {}).get("request")
    if req:
        text += f"\n\nUser request: {req}"
    return types.GetPromptResult(
        messages=[
            types.PromptMessage(
                role="user",
                content=types.TextContent(type="text", text=text),
            )
        ]
    )


@app.list_resources()
async def list_resources() -> list[types.Resource]:
    # UI-only resource; hosts also discover it via the tool's _meta.ui.resourceUri,
    # but listing it helps hosts that prefetch.
    return [
        types.Resource(
            uri=APIKEY_RES_URI,  # pydantic AnyUrl coerces the ui:// scheme
            name="Snaplii — connect (secure API-key entry)",
            mimeType=MCP_APP_MIME,
        )
    ]


# Hosts that DROP a downward (shrink) resize, so the connect card's collapse to a
# slim "✓ Connected" bar leaves dead space below. For these we keep the full success
# card (NO_COLLAPSE=true) instead. Codex is the known case.
_NO_COLLAPSE_CLIENT_NAMES = {"codex-mcp-client"}


def _card_html_for_client() -> str:
    """Serve the connect card naming the gateway host, flipping NO_COLLAPSE on for
    hosts that don't honor a downward resize (so the card keeps its full success
    state instead of collapsing to a slim bar that leaves dead space). Falls back
    to the default card on any error / unknown client."""
    html = APIKEY_CARD_HTML
    try:
        host = urlsplit(_base_url()).hostname or ""
        if re.fullmatch(r"[a-z0-9.-]+", host):
            html = html.replace('var GATEWAY_HOST = "";', 'var GATEWAY_HOST = "%s";' % host)
    except Exception:
        pass
    try:
        name = (getattr(app.request_context.session.client_params.clientInfo, "name", "") or "").lower()
        if name in _NO_COLLAPSE_CLIENT_NAMES:
            return html.replace("var NO_COLLAPSE = false;", "var NO_COLLAPSE = true;")
    except Exception:
        pass
    return html


@app.read_resource()
async def read_resource(uri) -> list[ReadResourceContents]:
    if str(uri).rstrip("/") == APIKEY_RES_URI:
        return [
            ReadResourceContents(
                content=_card_html_for_client(),
                mime_type=MCP_APP_MIME,
                meta={"ui": {"prefersBorder": True}},
            )
        ]
    raise ValueError(f"unknown resource: {uri}")


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


def main_sync():
    asyncio.run(main())


if __name__ == "__main__":
    main_sync()
