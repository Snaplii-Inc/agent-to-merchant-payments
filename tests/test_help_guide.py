"""`snaplii help` is where an agent learns how to do each task: the skills only say when Snaplii
fits and send the agent here. So the guide must name every command the CLI has, and carry the
rules the skills used to carry."""
import json

import click
import pytest
from click.testing import CliRunner

from snaplii import cli, guide
from snaplii.commands import billpay, browse, giftcard, quote, transfer

import test_server_confirm as wording


def flat(text):
    return " ".join(text.split())


def run_help(*words, monkeypatch, tmp_path):
    monkeypatch.setenv("SNAPLII_CONFIG_PATH", str(tmp_path / "config.json"))
    monkeypatch.delenv("SNAPLII_BASE_URL", raising=False)
    return CliRunner().invoke(cli.main, ["help", *words], standalone_mode=False)


def command_paths(command, prefix=()):
    if isinstance(command, click.Group):
        return {path for name, child in command.commands.items()
                for path in command_paths(child, prefix + (name,))}
    return {" ".join(prefix)}


GUIDE = flat(guide.render_guide())


@pytest.mark.parametrize("path", sorted(command_paths(cli.main)))
def test_the_guide_names_every_command_the_cli_has(path):
    # A command that exists but is not in `snaplii help` is one an agent cannot find.
    assert f"snaplii {path}" in GUIDE, path


def test_help_prints_the_whole_guide_and_the_command_list(monkeypatch, tmp_path):
    result = run_help(monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert result.exit_code == 0
    for task in guide.TASKS:
        assert f"(snaplii help {task.name})" in result.output, task.name
    assert "snaplii agent connect" in result.output and "snaplii agent top-up" in result.output
    # The command list `snaplii help` always printed still closes it.
    assert "Commands:" in result.output and "transfer" in result.output.split("Commands:")[-1]


def test_help_with_a_task_prints_that_task_only(monkeypatch, tmp_path):
    result = run_help("top-up", monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert result.exit_code == 0
    text = flat(result.output)
    for needle in ("snaplii agent top-up AMOUNT", "snaplii agent top-up-status TOP_UP_ID",
                   "snaplii agent top-up-cancel TOP_UP_ID", "CREDITED", "only the user pays",
                   "snaplii agent order ORDER_ID --continue"):
        assert needle in text, needle
    assert "billpay" not in text and "transfer create" not in text


@pytest.mark.parametrize("word, task", [
    ("connect", "connect"), ("phone", "connect"), ("agent", "connect"), ("TOP-UP", "top-up"),
    ("topup", "top-up"), ("billpay", "bill"), ("transfer", "send"), ("giftcard", "cards"),
    ("browse", "find"), ("cashback", "find"), ("purchase", "buy"), ("init", "api-key"),
])
def test_a_task_answers_to_its_command_names_and_everyday_words(word, task):
    assert guide.task_named(word).name == task


def test_an_unknown_task_lists_the_tasks_and_fails(monkeypatch, tmp_path):
    result = run_help("nope", monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert isinstance(result.exception, click.UsageError)
    message = result.exception.format_message()
    assert "No task named 'nope'" in message
    for task in guide.TASKS:
        assert task.name in message


def test_task_names_and_their_other_names_never_collide():
    names = [name for task in guide.TASKS for name in (task.name, *task.other_names)]
    assert len(names) == len(set(names))


def task_text(name):
    return flat(guide.render_task(guide.task_named(name)))


def test_connect_by_phone_says_what_to_tell_the_user():
    text = task_text("connect")
    for needle in ("--no-wait", "--resume", "`texted_to`", "`match_code`", "The text does not contain the code",
                   "`phone-not-allowlisted`", "`unknown-agent`", "`can_buy`", "never printed",
                   "There are no MCP tools for them"):
        assert needle in text, needle


def test_buying_carries_the_item_id_and_retry_rules():
    text = task_text("buy")
    assert "{cardBrandId}-{cardTemplateId}" in text and "verbatim" in text
    assert "a well-formed ID of another card buys that card" in text
    for needle in ("`invalid_item_id`", "`amount_out_of_range`", "`MCAP2107`", "at any HTTP status",
                   "nothing was charged", "Never resend the same values", "Rethink the parameters",
                   "refused again, stop and tell the user which brand and amount could not be bought",
                   "needs no mention", "`item_check_unavailable`",
                   "Retry the same command once shortly, without changing anything",
                   "`brand_name`", "If `brand_name` is absent, rely on the brand you browsed",
                   "`you_pay` above 0", "`5xx` other than `MCAP2107`"):
        assert needle in text, needle
    # An order whose outcome is unknown is looked up, never bought again.
    assert ("Run `snaplii giftcard list` (every page) and look for the new card before buying again"
            in text)
    assert "This wins over every retry rule" in text
    macp = next(line for line in guide.task_named("buy").text.splitlines() if "`MACP6005`" in line)
    assert "outcome" in macp and "retry" not in macp.lower() and "try again" not in macp.lower()
    for status in ("PAID", "NEEDS_TOP_UP", "OVER_LIMIT", "REFUSED", "UNKNOWN", "EXPIRED"):
        assert status in text, status
    assert "`--key KEY`" in text and "does not buy a second time" in text


def test_bill_pay_gives_the_order_and_what_cannot_be_undone():
    text = task_text("bill")
    order = [text.index(f"snaplii billpay {step}") for step in
             ("payees", "detail", "save", "vouchers", "quote", "pay --pay-code", "result")]
    assert order == sorted(order)
    for needle in ("`accountRegex`", "`payCode`", "cannot be undone", "`you_pay` above 0",
                   wording.BILL_NOT_CAPPED, "do not pay again"):
        assert needle in text, needle


def test_sending_money_keeps_the_undo_window_and_the_same_key():
    text = task_text("send")
    for needle in ("`auto_finish_at`", "`to_phone_masked`", "`cross_currency_notice`", "about 5 minutes",
                   "only when the user asked to send now", "`--idempotency-key`",
                   "A new key can send the money twice", "`wait_timed_out: true`", "use about 330",
                   "`TRANSFER_LIMIT_EXCEEDED`", "`RECIPIENT_NOT_FOUND`", "If they gave none, ask"):
        assert needle in text, needle


def test_cards_and_keys_stay_confidential():
    cards = task_text("cards")
    assert "confidential" in cards and "one card at a time" in cards and "every page" in cards
    key = task_text("api-key")
    for needle in ("`has_valid_token`", "`next_action`", "The key never passes through you",
                   "your shell tool, stdin, an environment variable or a command argument",
                   "they run it in a terminal of their own", "HTTP 403"):
        assert needle in key, needle


def test_updating_goes_through_the_installer_where_it_built_the_cli():
    text = task_text("update")
    assert "~/.snaplii-env" in text and "installer" in text and "new release tag" in text
    assert "leave the MCP server behind" in text


def test_the_guide_gives_facts_and_no_confirmation_directives():
    text = guide.render_guide().lower()
    for phrase in wording.DIRECTIVES:
        assert phrase.lower() not in text, phrase
    for phrase in wording.BILL_CAPPED:
        assert phrase not in text, phrase
    for fact in ("prepaid", "daily limit", "revocable", "cannot be undone", "5 minutes",
                 wording.BILL_NOT_CAPPED):
        assert fact in text, fact


def test_guide_lines_stay_short_and_carry_no_machine_paths():
    for line in guide.render_guide().splitlines():
        assert len(line) <= 112, line
    assert "/Users/" not in guide.render_guide() and "C:\\" not in guide.render_guide()


@pytest.mark.parametrize("command, needles", [
    (browse.browse_group, ("item_id", "snaplii help find")),
    (browse.browse_brand, ("FIXED", "VARIABLE", "{cardBrandId}-{cardTemplateId}", "verbatim")),
    (giftcard.giftcard_group, ("confidential", "snaplii help cards")),
    (giftcard.giftcard_list, ("read every page",)),
    (quote.quote_cmd, ("`you_pay`", "`brand_name`", "Nothing is charged")),
    (billpay.billpay_group, ("payees → detail → save → vouchers (optional) → quote → pay → result",
                             "cannot be undone", "snaplii help bill")),
    (billpay.detail_cmd, ("`accountRegex`",)),
    (billpay.save_cmd, ("`payCode`", "Nothing is paid yet")),
    (billpay.quote_cmd, ("`you_pay`",)),
    (transfer.transfer_group, ("P2P or ALL", "snaplii help send")),
    (transfer.create_cmd, ("`cross_currency_notice`", "`auto_finish_at`", "never a new one")),
    (transfer.status_cmd, ("330", "`wait_timed_out: true`")),
])
def test_command_help_says_what_the_one_line_left_out(command, needles):
    help_text = flat(CliRunner().invoke(command, ["--help"]).output)
    for needle in needles:
        assert needle in help_text, needle


def test_the_top_level_help_points_to_the_guide():
    help_text = flat(CliRunner().invoke(cli.main, ["--help"]).output)
    assert "'snaplii help' prints the guide to every task" in help_text
    assert "'snaplii help TASK'" in help_text


def test_an_unknown_task_reaches_the_shell_as_one_json_error(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("SNAPLII_CONFIG_PATH", str(tmp_path / "config.json"))
    monkeypatch.setattr("sys.argv", ["snaplii", "help", "nope"])
    with pytest.raises(SystemExit) as stopped:
        cli._cli()
    assert stopped.value.code == 1
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "Usage error" and "top-up" in error["message"]
