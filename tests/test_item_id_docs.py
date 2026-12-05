"""The gift-card item_id format must be stated prominently wherever an agent quotes or buys a card.

A well-formed ID of another card buys that card,
so every agent-facing surface says: exactly {cardBrandId}-{cardTemplateId}, copied verbatim."""
import asyncio
from pathlib import Path

import pytest
from click.testing import CliRunner

import server
from snaplii import exceptions, guide
from snaplii.commands.purchase import purchase_cmd
from snaplii.commands.quote import quote_cmd

ROOT = Path(__file__).resolve().parents[1]
FORMAT = "{cardBrandId}-{cardTemplateId}"


def flat(text):
    return " ".join(text.split())


# The skills carry no procedure: they send the agent to `snaplii help`, so the guide is where the
# rule is stated for an agent that buys through the CLI.
BUY_GUIDE = flat(guide.task_named("buy").text)


def test_the_guide_states_the_item_id_format_where_cards_are_bought():
    assert FORMAT in BUY_GUIDE and "verbatim" in BUY_GUIDE
    assert "A well-formed ID of another card buys that card" in BUY_GUIDE
    assert "check the quote's `brand_name` before you purchase" in BUY_GUIDE
    # The phone connection buys with an item_id too, taken from its own catalog.
    assert "copied verbatim from `browse brand` or `agent catalog`" in BUY_GUIDE
    assert "item_id" in flat(guide.task_named("find").text)


@pytest.mark.parametrize("relative", [
    "clawhub-publish/snaplii-cli_en.md", "claude-plugin/skills/snaplii-cli/snaplii-cli_en.md", "cursor-plugin/skills/snaplii-cli/snaplii-cli_en.md",
    "clawhub-autopilot/snaplii-autopilot_en.md", "claude-plugin/skills/snaplii-autopilot/snaplii-autopilot_en.md",
    "cursor-plugin/skills/snaplii-autopilot/snaplii-autopilot_en.md",
])
def test_every_skill_sends_the_agent_to_the_buying_guide(relative):
    assert "`snaplii help buy`" in (ROOT / relative).read_text()


def test_mcp_tools_and_instructions_state_the_item_id_format():
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    for name in ("snaplii_quote", "snaplii_purchase"):
        description = tools[name].inputSchema["properties"]["item_id"]["description"]
        assert FORMAT in description and "verbatim" in description, name
    assert "verbatim" in tools["snaplii_browse_brand"].description
    instructions = flat(server._SERVER_INSTRUCTIONS)
    assert FORMAT in instructions and "verbatim" in instructions


@pytest.mark.parametrize("command", [quote_cmd, purchase_cmd])
def test_cli_help_states_the_item_id_format(command):
    help_text = flat(CliRunner().invoke(command, ["--help"]).output)
    assert FORMAT in help_text and "verbatim" in help_text


def test_readmes_state_the_item_id_format():
    readme = (ROOT / "README.md").read_text()
    cli_note = flat(readme.split("snaplii purchase --item-id CB...-CT... --price 50", 1)[1].split("\n## ", 1)[0])
    assert FORMAT in cli_note and "verbatim" in cli_note
    package = flat((ROOT / "snaplii-cli" / "README.md").read_text())
    assert FORMAT in package and "verbatim" in package


def test_a_refused_card_is_rethought_and_retried_once():
    # The guide gives the rule in two lines; the error the CLI returns carries the steps.
    for code in ("invalid_item_id", "amount_out_of_range", "MCAP2107"):
        assert code in BUY_GUIDE, code
    assert "nothing was charged" in BUY_GUIDE and "retry once" in BUY_GUIDE
    assert "If it is refused again, stop and tell the user" in BUY_GUIDE
    # An unknown outcome is looked up, never bought again.
    assert "Outcome indeterminate, or order status UNKNOWN: it may have gone through" in BUY_GUIDE
    for hint in (exceptions._ITEM_RETRY_HINT, exceptions._AMOUNT_RETRY_HINT):
        assert "Nothing was sent and nothing was charged" in hint and "Rethink the parameters" in hint
        assert "refused again, stop and tell the user which brand and amount could not be bought" in hint
    assert "copy the item_id of the chosen denomination verbatim" in exceptions._ITEM_RETRY_HINT
    assert "do not resend the same item_id" in exceptions._ITEM_RETRY_HINT
    # An unreadable catalog is retried unchanged, not rethought.
    unavailable = exceptions.ItemCheckUnavailableError("the catalog could not be read", item_id="CB1-CT1").to_dict()
    assert unavailable["outcome"] == "not_sent"
    assert "Run the same command once more in a moment" in unavailable["retry_hint"]
    assert "Do not change the item_id" in unavailable["retry_hint"]


def test_mcp_text_tells_the_agent_to_rethink_and_retry_and_check_the_brand():
    instructions = flat(server._SERVER_INSTRUCTIONS)
    assert "rethink the parameters" in instructions and "never resend the same values" in instructions
    assert "item_check_unavailable" in instructions and "brand_name" in instructions
    assert "Retry once" in instructions and "refused again, stop and tell the user" in instructions
    assert "MCAP2107 (the gateway rejected the item_id; nothing was bought, whatever the HTTP status)" in instructions
    assert "even with MCAP2107" not in instructions
    assert "outcome: indeterminate always wins" in instructions and "needs no mention" in instructions
    assert "without changing anything" in instructions and "If brand_name is absent" in instructions
    workflow = flat(server._AUTOPILOT_WORKFLOW)
    assert "go back to step 2 once; if it still does, stop" in workflow and "If brand_name is absent" in workflow
    assert "If purchase returns outcome: indeterminate, it may have gone through: never retry it" in workflow
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
    for name in ("snaplii_quote", "snaplii_purchase"):
        assert "retry_hint" in tools[name].description, name
        assert "retry once" in tools[name].description and "stop and tell the user" in tools[name].description, name
    assert "MCAP2107 (at any HTTP status) means nothing was charged" in tools["snaplii_purchase"].description
    assert "returns a 5xx other than MCAP2107, the purchase may have gone through" in tools["snaplii_purchase"].description
    assert "overrides every retry rule" in tools["snaplii_purchase"].description
    assert "brand_name" in tools["snaplii_quote"].description
