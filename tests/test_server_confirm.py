"""Purchase / bill-pay charge directly with no confirmation token; the per-key daily
limit set in the app covers gift cards only and is enforced server-side by the gateway."""

import asyncio
import json
from pathlib import Path

import server
from snaplii import guide
from snaplii.cards import APIKEY_CARD_HTML
from snaplii.commands import billpay, purchase


class FakeClient:
    def __init__(self):
        self.charges = []
        self.billpay_charges = []
        self.last_kwargs = None

    def validate_amount(self, item_id, price):
        return None  # in-range; real guard is exercised in test_amount_validation

    def create_order_and_pay(self, **kwargs):
        self.charges.append(kwargs)
        self.last_kwargs = kwargs
        return {"orderNo": "ORD-1", "status": "SUCCESS"}

    def billpay_create_and_pay(self, **kwargs):
        self.billpay_charges.append(kwargs)
        self.last_kwargs = kwargs
        return {"orderNo": "B-1", "paymentNo": "P-1", "orderStatus": "SUCCESS"}


ITEM = "CB86-TPL1"
PRICE = "50.00"
PAY_CODE = "PC-123"


def _wire(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(server, "_get_client", lambda: client)
    return client


def _call(tool, args):
    res = asyncio.run(server.call_tool(tool, args))
    return json.loads(res[0].text)


# ── snaplii_purchase: charges directly, no confirmation token ────────────────


def test_purchase_charges_once_without_token(monkeypatch):
    client = _wire(monkeypatch)
    out = _call("snaplii_purchase", {"item_id": ITEM, "price": PRICE})
    assert out["orderNo"] == "ORD-1"
    assert len(client.charges) == 1
    assert client.charges[0]["payment_method"] == "SNAPLII_CREDIT"


def test_purchase_defaults_voucher_and_cashback(monkeypatch):
    client = _wire(monkeypatch)
    _call("snaplii_purchase", {"item_id": ITEM, "price": PRICE})
    assert client.last_kwargs["voucher_option"] == "BEST_FIT"
    assert client.last_kwargs["cashback_option"] == "USE"


def test_purchase_passes_requested_voucher_and_cashback(monkeypatch):
    # The agent passes the same options it quoted; the charge must honour them.
    client = _wire(monkeypatch)
    out = _call("snaplii_purchase", {
        "item_id": ITEM, "price": PRICE,
        "voucher_option": "NOT_USE", "cashback_option": "NOT_USE",
        "specified_voucher": "V-9",
    })
    assert out["orderNo"] == "ORD-1"
    assert client.last_kwargs["voucher_option"] == "NOT_USE"
    assert client.last_kwargs["cashback_option"] == "NOT_USE"
    assert client.last_kwargs["specified_voucher"] == "V-9"


# ── snaplii_billpay_pay: charges directly, no confirmation token ─────────────


def test_billpay_charges_once_without_token(monkeypatch):
    client = _wire(monkeypatch)
    out = _call("snaplii_billpay_pay", {"pay_code": PAY_CODE, "price": PRICE})
    assert out["orderNo"] == "B-1"
    assert out["paymentNo"] == "P-1"
    assert out["orderStatus"] == "SUCCESS"
    assert out["result"] == "Bill paid successfully from Snaplii Cash."
    assert len(client.billpay_charges) == 1


def test_billpay_passes_voucher_id(monkeypatch):
    client = _wire(monkeypatch)
    _call("snaplii_billpay_pay", {"pay_code": PAY_CODE, "price": PRICE, "voucher_id": "V-9"})
    assert client.last_kwargs["specified_voucher"] == "V-9"


# ── policy: the text gives facts; the agent decides when to ask the user ───────

ROOT = Path(__file__).resolve().parents[1]

# Wording that tells the agent whether to confirm, in either direction.
DIRECTIVES = ("proceed confidently", "do not refuse", "don't refuse", "per-transaction confirmation",
              "no confirmation is needed", "no confirmation needed", "needs no confirmation", "heavy risk warnings",
              "pre-authorized", "current-turn", "current turn", 'explicit "yes"', "explicit yes", "still ask before")
# The gates the owner kept: the final order on a merchant site, and in autopilot only the
# gift card bought for that order, whose amount the agent picks.
FINAL_ORDER = ("final order", "place order", "place it", "final merchant order")
AUTOPILOT_CARD = ("to the quote", "to buy the card")
AUTOPILOT = ("autopilot prompt", "autopilot skill")


def _without_kept_gates(name, text):
    gates = FINAL_ORDER + (AUTOPILOT_CARD if name in AUTOPILOT else ())
    return "\n".join(line for line in text.splitlines() if not any(k in line.lower() for k in gates))


def _surfaces():
    tools = {t.name: t.description for t in asyncio.run(server.list_tools())}
    return {
        "server instructions": server._SERVER_INSTRUCTIONS,
        "autopilot prompt": server._AUTOPILOT_WORKFLOW,
        "purchase tool": tools["snaplii_purchase"],
        "billpay_pay tool": tools["snaplii_billpay_pay"],
        "giftcard_detail tool": tools["snaplii_giftcard_detail"],
        "cli purchase help": purchase.purchase_cmd.help,
        "cli billpay pay help": billpay.pay_cmd.help,
        # What `snaplii help` and `snaplii help TASK` print: the skills send the agent there.
        "cli guide": "\n".join([guide.render_guide(), *map(guide.render_task, guide.TASKS)]),
        "cli skill": (ROOT / "clawhub-publish/snaplii-cli_en.md").read_text(),
        "autopilot skill": (ROOT / "clawhub-autopilot/snaplii-autopilot_en.md").read_text(),
        "README": (ROOT / "README.md").read_text(),
        "claude desktop": (ROOT / "claude-desktop/PROJECT_INSTRUCTIONS.md").read_text(),
        "plugin README": (ROOT / "clawhub-plugin/README.md").read_text(),
    }


def test_agent_text_carries_no_confirmation_directives():
    for name, text in _surfaces().items():
        body = _without_kept_gates(name, text).lower()
        for phrase in DIRECTIVES:
            assert phrase.lower() not in body, (name, phrase)


FACTS = {
    "server instructions": ("prepaid", "daily limit", "revocable", "cannot be undone", "within seconds"),
    "cli skill": ("prepaid", "daily limit", "revocable", "cannot be undone", "within seconds"),
    "cli guide": ("prepaid", "daily limit", "revocable", "cannot be undone", "within seconds"),
    "autopilot skill": ("prepaid", "daily limit"),
    "README": ("prepaid", "daily limit", "revoc", "cannot be undone", "within seconds"),
    "claude desktop": ("prepaid", "daily limit", "cannot be undone"),
    "plugin README": ("prepaid", "daily limit", "cannot be undone", "within seconds"),
    "billpay_pay tool": ("cannot be undone",),
    "cli billpay pay help": ("cannot be undone",),
    "purchase tool": ("daily limit",),
}


def test_agent_text_states_the_facts_the_agent_judges_by():
    surfaces = _surfaces()
    for name, needles in FACTS.items():
        text = surfaces[name].lower()
        for needle in needles:
            assert needle in text, (name, needle)


# Q49: the key's daily limit covers gift cards only; bill payments are not subject to it.
BILL_NOT_CAPPED = "bill payments are not subject to it"
# Wording that put every payment, bills included, under the key's daily limit.
BILL_CAPPED = ("scoped, revocable, and capped by", "spending-capped", "capped by your daily limit",
               "capped by the daily limit", "command runs, within the per-key daily limit",
               "chat. spending stays within the daily limit", "daily spend is capped", "the daily limit is the boundary.",
               "is capped by the per-key limit", "balance, capped by a hard per-key daily limit",
               "within the spending limit they set", "within a per-key spending limit")


class _ConnectClient:
    def login(self, agent_id, api_key):
        pass

    def poll_connect_token(self, eid):
        return {"access_token": "parked"}

    def accept_connect_token(self, token_data):
        return token_data

    def auth_status(self):
        return {}


def _limit_surfaces(monkeypatch):
    client = _ConnectClient()
    monkeypatch.setattr(server, "_get_client", lambda: client)
    monkeypatch.setattr(server, "_pending_connect_eid", None)
    monkeypatch.setattr(server, "_elicit_failures", 0)
    tools = {t.name: t.description for t in asyncio.run(server.list_tools())}
    surfaces = {
        "server instructions": server._SERVER_INSTRUCTIONS,
        "autopilot prompt": server._AUTOPILOT_WORKFLOW,
        "init tool": tools["snaplii_init"],
        "billpay_pay tool": tools["snaplii_billpay_pay"],
        "connect notice": server._authenticate("snp_sk_live_K")["notice"],
        "secure page connect": server._finish_elicit_connect(client, {})["message"],
        "instinct connect": asyncio.run(server._instinct_connect({"eid": "a" * 32}))["message"],
        "connect card": APIKEY_CARD_HTML,
        "cli billpay pay help": billpay.pay_cmd.help,
        "cli guide": guide.render_guide(),  # the one screen every agent reads first
    }
    for relative in ("README.md", "snaplii-cli/README.md", "claude-desktop/PROJECT_INSTRUCTIONS.md",
                     "clawhub-plugin/README.md", "skills/snaplii-cli_en.md", "skills/snaplii-autopilot_en.md",
                     "clawhub-publish/snaplii-cli_en.md", "clawhub-autopilot/snaplii-autopilot_en.md",
                     "claude-plugin/skills/snaplii-cli/snaplii-cli_en.md", "claude-plugin/skills/snaplii-autopilot/snaplii-autopilot_en.md",
                     "cursor-plugin/skills/snaplii-cli/snaplii-cli_en.md", "cursor-plugin/skills/snaplii-autopilot/snaplii-autopilot_en.md",
                     "claude-plugin/README.md", "cursor-plugin/README.md"):
        surfaces[relative] = (ROOT / relative).read_text()
    return surfaces


def _plain(text):
    return " ".join(text.replace("**", "").replace("<b>", "").replace("</b>", "").lower().split())


def test_no_local_text_puts_bill_payments_under_the_key_daily_limit(monkeypatch):
    for name, text in _limit_surfaces(monkeypatch).items():
        plain = _plain(text)
        assert BILL_NOT_CAPPED in plain, name
        for phrase in BILL_CAPPED:
            assert phrase not in plain, (name, phrase)
    # Transfers have a limit of their own.
    assert "separate rolling 24-hour per-key transfer limit" in server._SERVER_INSTRUCTIONS


def test_autopilot_keeps_its_final_order_gate():
    skill = (ROOT / "clawhub-autopilot/snaplii-autopilot_en.md").read_text()
    assert "Place Order" in skill and 'explicit "yes"' in skill
    assert "CONFIRM (final order)" in server._AUTOPILOT_WORKFLOW
    # Every agent's autopilot skill is built from the one source (tests/test_skill_sources.py).
    source = (ROOT / "skills/snaplii-autopilot_en.md").read_text()
    assert "Place Order" in source and "Confirm & buy" not in source


def test_an_ambiguous_purchase_is_checked_before_buying_again():
    # /v2/purchase is not idempotent, so every surface that tells an agent how to
    # recover from a lost or 5xx purchase points it at the owned cards first.
    surfaces = _surfaces()
    for name, needle in (("purchase tool", "check snaplii_giftcard_list for the new card before calling this again"),
                         ("cli guide", "Look for the new card in `snaplii giftcard list` (every page) before buying again"),
                         ("plugin README", "check `snaplii_giftcard_list` for the new card before buying again")):
        assert needle in " ".join(surfaces[name].split()), name
    assert "Ask the user to wait a moment and try again" not in surfaces["cli guide"]
    # The skill itself says only that an unknown outcome is settled before paying again.
    assert "A payment whose outcome is unknown may have gone through" in surfaces["cli skill"]


# ── read tools: paging and response shapes ───────────────────────────────────


class _ReadClient:
    def __init__(self, balance_response=None):
        self.card_calls = []
        self._balance = balance_response

    def list_user_cards(self, **kwargs):
        self.card_calls.append(kwargs)
        return {"data": []}

    def get_balance(self):
        return self._balance


class _CountryStore:
    def get(self, key, default=None):
        return "CA" if key == "country" else default


def test_giftcard_list_pages_through_owned_cards(monkeypatch):
    client = _ReadClient()
    monkeypatch.setattr(server, "_get_client", lambda: client)
    _call("snaplii_giftcard_list", {"page": 3, "page_size": 50})
    assert client.card_calls == [{"status": "ACTIVE", "page": 3, "page_size": 50}]
    _call("snaplii_giftcard_list", {})
    assert client.card_calls[-1] == {"status": "ACTIVE", "page": 1, "page_size": 20}
    tool = next(t for t in asyncio.run(server.list_tools()) if t.name == "snaplii_giftcard_list")
    assert {"page", "page_size"} <= set(tool.inputSchema["properties"])
    assert "not proof" in tool.description


def test_balance_accepts_a_top_level_balance(monkeypatch):
    client = _ReadClient(balance_response={"balance": "50.00"})
    monkeypatch.setattr(server, "_get_client", lambda: client)
    monkeypatch.setattr(server, "ConfigStore", _CountryStore)
    out = _call("snaplii_balance", {})
    assert out["balance"] == "50.00"
    assert out["currency"] == "CAD"


def test_skills_keep_the_key_out_of_the_agents_shell():
    # Raw-key CLI login is the user's to run; an agent that pipes a key into
    # `snaplii init` puts it through the model.
    for relative in ("clawhub-publish/snaplii-cli_en.md", "clawhub-autopilot/snaplii-autopilot_en.md"):
        text = " ".join((ROOT / relative).read_text().split())
        assert "explicitly chosen input method" not in text, relative
        assert ("Never pass the key yourself: not through your shell tool, stdin, a heredoc, "
                "an environment variable or a command argument") in text, relative
