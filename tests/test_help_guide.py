"""`snaplii help` is where an agent learns how to do each task: the skills only say when Snaplii
fits and send the agent here.

So the guide names every command the CLI has, and it stays short: one screen for `snaplii help`,
and for `snaplii help TASK` the commands in order with the few rules a mistake would make costly.
What a command's result already says (`retry_hint`, `next_step`) is not repeated in it."""
import json

import click
import pytest
from click.testing import CliRunner

from snaplii import cli, guide
from snaplii.commands import billpay, browse, giftcard, quote, transfer

import test_server_confirm as wording

# The most lines `snaplii help` and one task may print. A rule that does not fit belongs in the
# command's own result or its --help, not in a longer guide.
OVERVIEW_LINES = 30
TASK_LINES = 20
LINE_WIDTH = 110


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


OVERVIEW = guide.render_guide()
ALL_TASKS = flat("\n".join(guide.render_task(task) for task in guide.TASKS))
# `snaplii help` is this guide, and `--version` is an option: neither is a step of a task.
COMMANDS = sorted(command_paths(cli.main) - {"help"})


def gives(text, path):
    """Whether a task's text gives the command: in full, or, for a bill pay or transfer command of
    the API key, by giving the phone connection's command and saying the API key's is the same
    without `agent`."""
    return f"snaplii {path}" in text or (f"snaplii agent {path}" in text and guide.SAME_WITHOUT_AGENT in text)


@pytest.mark.parametrize("path", COMMANDS)
def test_a_task_gives_every_command_the_cli_has(path):
    # A command that exists but is in no task is one an agent cannot find.
    assert any(gives(flat(task.text), path) for task in guide.TASKS), path


@pytest.mark.parametrize("path", COMMANDS)
def test_the_overview_leads_to_every_command(path):
    # The one screen lists each command under a task, and that task's page gives it in full.
    listed = [task for task in guide.TASKS if path in task.commands or f"agent {path}" in task.commands]
    assert listed, path
    assert all(gives(flat(task.text), path) for task in listed), path


@pytest.mark.parametrize("name, group", [("bill", "billpay"), ("send", "transfer")])
def test_bill_pay_and_transfers_give_the_phone_connection_in_full_and_the_api_key_in_one_line(name, group):
    task = guide.task_named(name)
    assert all(command.startswith(f"agent {group} ") for command in task.commands)
    text = flat(task.text)
    assert f"With an API key: {guide.SAME_WITHOUT_AGENT}" in text
    # Neither is a deprecated task: the API key's commands stay, and nothing calls them deprecated.
    assert "deprecated" not in text.lower() and "deprecated" not in task.title.lower()
    assert "counts toward the agent's daily limit" in text


def test_no_task_lists_a_command_the_cli_does_not_have():
    assert {command for task in guide.TASKS for command in task.commands} <= set(COMMANDS)


@pytest.mark.parametrize("commands, shown", [
    (("billpay payees", "billpay detail", "billpay pay"), "billpay: payees, detail, pay"),
    (("quote", "purchase", "agent buy", "agent order"), "quote; purchase; agent: buy, order"),
    (("init", "config show", "config clear"), "init; config: show, clear"),
    (("browse tags", "browse brand", "smart cashback", "agent catalog"),
     "browse: tags, brand; smart cashback; agent catalog"),
    (("update",), "update"),
    (("agent billpay payees", "agent billpay pay", "agent balance"), "agent billpay: payees, pay; agent balance"),
])
def test_commands_of_one_group_are_named_once_by_the_group(commands, shown):
    assert guide.commands_in_short(commands) == shown


def test_help_is_one_screen(monkeypatch, tmp_path):
    result = run_help(monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert result.exit_code == 0 and result.output == OVERVIEW
    lines = OVERVIEW.splitlines()
    assert len(lines) <= OVERVIEW_LINES, len(lines)
    assert max(map(len, lines)) <= LINE_WIDTH
    for task in guide.TASKS:
        assert any(line.startswith(f"  {task.name} ") and task.title in line for line in lines), task.name
    assert "agent: connect, connection, disconnect" in OVERVIEW
    assert "agent: top-up, top-up-status, top-up-cancel" in OVERVIEW
    assert "snaplii help TASK shows a task's steps" in OVERVIEW


def run_bare(*options, monkeypatch, tmp_path):
    monkeypatch.setenv("SNAPLII_CONFIG_PATH", str(tmp_path / "config.json"))
    monkeypatch.delenv("SNAPLII_BASE_URL", raising=False)
    return CliRunner().invoke(cli.main, list(options), standalone_mode=False)


def test_snaplii_with_no_command_is_snaplii_help(monkeypatch, tmp_path):
    bare = run_bare(monkeypatch=monkeypatch, tmp_path=tmp_path)
    asked = run_help(monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert bare.exit_code == 0 and bare.exception is None
    assert bare.output == asked.output == OVERVIEW
    # A gateway option alone changes nothing about that.
    with_gateway = run_bare("--base-url", "https://aipayment.snaplii.com", monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert with_gateway.exit_code == 0 and with_gateway.output == OVERVIEW


def test_snaplii_with_no_command_needs_no_session_and_works_in_instinct(monkeypatch, tmp_path):
    # Like `snaplii help`, it is local: it asks no gateway, and Instinct does not refuse it.
    monkeypatch.setenv("INSTINCT_AGENT_ID", "synthetic-value")
    monkeypatch.setattr(cli, "GatewayClient", lambda *args, **kwargs: pytest.fail("no gateway client for help"))
    bare = run_bare(monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert bare.exit_code == 0 and bare.output == OVERVIEW


def test_an_unknown_command_is_still_an_error(monkeypatch, tmp_path):
    result = run_bare("nonsense", monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert isinstance(result.exception, click.UsageError) and "No such command" in result.exception.format_message()


@pytest.mark.parametrize("task", guide.TASKS, ids=lambda task: task.name)
def test_a_task_stays_short(task):
    lines = guide.render_task(task).splitlines()
    assert len(lines) <= TASK_LINES, (task.name, len(lines))
    assert max(map(len, lines)) <= LINE_WIDTH, task.name


def test_help_with_a_task_prints_that_task_only(monkeypatch, tmp_path):
    result = run_help("top-up", monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert result.exit_code == 0
    assert result.output == guide.render_task(guide.task_named("top-up"))
    text = flat(result.output)
    for needle in ("snaplii agent top-up AMOUNT", "snaplii agent top-up-status TOP_UP_ID",
                   "snaplii agent top-up-cancel TOP_UP_ID", "CREDITED", "Only the user pays",
                   "snaplii agent order ORDER_ID --continue", "snaplii help connect"):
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
    for needle in ("--no-wait", "--resume", "`texted_to`", "`match_code`", "No API key is needed",
                   "the gateway's `message`", "The local MCP server has the same as its snaplii_agent_* tools"):
        assert needle in text, needle
    # The phone connection is open to every phone number: no refusal is named as the expected one.
    assert "allowlisted" not in text


def test_top_up_explains_the_default_link_without_waiting_for_a_methods_question():
    text = " ".join(task_text("top-up").split())
    assert "After a general request sends the default link" in text
    assert "in the user's language: this link takes Apple Pay or Google Pay" in text
    assert "offer a separate Alipay or USDC/USDT link" in text
    assert "even if methods were not asked about" in text


def test_top_up_respects_the_selected_method_and_current_payment_state():
    text = " ".join(task_text("top-up").split())
    assert "If a method was specified, use it" in text
    assert "do not ask them to choose again" in text
    assert "Follow status and next_step; poll only while CREATED or PAID" in text
    assert "CREDITED means the money arrived" in text
    assert "Do not ask a paid user to pay again" in text
    assert "or promise that a failed or unavailable method will work" in text
    assert "One unpaid top-up at a time: cancel it to change the amount or the payment method" in text


def test_buying_keeps_the_rules_that_cost_money():
    text = task_text("buy")
    assert "{cardBrandId}-{cardTemplateId}" in text and "verbatim" in text
    for needle in ("A well-formed ID of another card buys that card", "`brand_name`", "`you_pay` above 0",
                   "invalid_item_id", "amount_out_of_range", "MCAP2107", "nothing was charged", "retry once",
                   "If it is refused again, stop and tell the user", "it may have gone through",
                   "`snaplii giftcard list` (every page) before buying again", "--key KEY",
                   "NEEDS_TOP_UP", "OVER_LIMIT", "UNKNOWN"):
        assert needle in text, needle


def test_bill_pay_gives_the_order_and_what_cannot_be_undone():
    text = task_text("bill")
    order = [text.index(f"snaplii agent billpay {step}") for step in
             ("payees", "detail", "save", "vouchers", "quote", "pay --pay-code", "result")]
    assert order == sorted(order)
    for needle in ("`accountRegex`", "PAY_CODE", "cannot be undone", "`you_pay` above 0",
                   "Do not pay again on a guess", "A `refused` answer"):
        assert needle in text, needle


def test_sending_money_says_there_is_no_undo_window_and_keeps_the_same_key():
    text = task_text("send")
    for needle in ("`to_phone_masked`", "`cross_currency_notice`", "within seconds", "no undo window",
                   "Never promise that it can be cancelled", "--idempotency-key",
                   "A new key can send the money twice", "status --wait", "never guess one",
                   "the key's scope must include P2P or ALL"):
        assert needle in text, needle


def test_cards_and_keys_stay_confidential():
    cards = task_text("cards")
    assert "confidential" in cards and "`cardCode`" in cards
    key = task_text("api-key")
    for needle in ("has_valid_token", "next_action", "The key never passes through you",
                   "to run in a terminal of their own", "403"):
        assert needle in key, needle


def test_updating_goes_through_the_installer_where_it_built_the_cli():
    text = task_text("update")
    assert "~/.snaplii-env" in text and "installer" in text and "new release tag" in text
    assert "leave the MCP server behind" in text


def test_the_guide_gives_facts_and_no_confirmation_directives():
    everything = (OVERVIEW + "\n" + "\n".join(guide.render_task(task) for task in guide.TASKS)).lower()
    for phrase in wording.DIRECTIVES:
        assert phrase.lower() not in everything, phrase
    for phrase in wording.BILL_CAPPED:
        assert phrase not in everything, phrase
    # The first screen carries the facts an agent judges by.
    for fact in ("prepaid", "daily limit", "revocable", "cannot be undone", "within seconds",
                 wording.BILL_NOT_CAPPED, "next_step, retry_hint or next_action"):
        assert fact in flat(OVERVIEW.lower()) or fact in flat(OVERVIEW), fact
    assert "/Users/" not in everything and "c:\\" not in everything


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
    (transfer.create_cmd, ("`cross_currency_notice`", "no undo window", "never a new one")),
    (transfer.status_cmd, ("`wait_timed_out: true`",)),
])
def test_command_help_says_what_the_one_line_left_out(command, needles):
    help_text = flat(CliRunner().invoke(command, ["--help"]).output)
    for needle in needles:
        assert needle in help_text, needle


def test_the_top_level_help_points_to_the_guide():
    help_text = flat(CliRunner().invoke(cli.main, ["--help"]).output)
    assert "'snaplii help' lists the tasks and the commands of each" in help_text
    assert "'snaplii' with no command prints the same" in help_text
    assert "'snaplii help TASK' gives one task's steps" in help_text


def test_an_unknown_task_reaches_the_shell_as_one_json_error(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("SNAPLII_CONFIG_PATH", str(tmp_path / "config.json"))
    monkeypatch.setattr("sys.argv", ["snaplii", "help", "nope"])
    with pytest.raises(SystemExit) as stopped:
        cli._cli()
    assert stopped.value.code == 1
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "Usage error" and "top-up" in error["message"]


# The API key is deprecated (2026-12-03): each command that has a phone-connection replacement says
# so in its help and names it; the commands only a key can run say they need one.
@pytest.mark.parametrize("words, replacement", [
    (["init"], "snaplii agent connect"),
    (["balance"], "snaplii agent balance"),
    (["quote"], "snaplii agent buy"),
    (["purchase"], "snaplii agent buy"),
    (["browse"], "snaplii agent catalog"),
    (["browse", "tags"], "snaplii agent catalog"),
    (["browse", "brand"], "snaplii agent catalog BRAND_ID"),
    (["smart", "cashback"], "snaplii agent catalog BRAND_ID"),
])
def test_a_deprecated_api_key_command_says_so_and_names_its_replacement(words, replacement):
    result = CliRunner().invoke(cli.main, [*words, "--help"])
    assert result.exit_code == 0, result.output
    text = " ".join(result.output.split())
    assert "deprecated" in text.lower() and f"`{replacement}`" in text, text


@pytest.mark.parametrize("words", [["giftcard"], ["smart", "dashboard"]])
def test_a_command_only_a_key_can_run_says_it_needs_one(words):
    result = CliRunner().invoke(cli.main, [*words, "--help"])
    assert result.exit_code == 0, result.output
    assert "Needs an API key" in result.output


# Bill pay and transfers are not deprecated (2026-12-04): the phone connection has the same
# commands under `snaplii agent`, and the API key's commands say so without calling themselves deprecated.
@pytest.mark.parametrize("group", ["billpay", "transfer"])
def test_bill_pay_and_transfers_with_a_key_name_the_phone_connections_commands(group):
    with_a_key = flat(CliRunner().invoke(cli.main, [group, "--help"]).output)
    by_phone = flat(CliRunner().invoke(cli.main, ["agent", group, "--help"]).output)

    assert "with an API key" in with_a_key and f"`snaplii agent {group} ...`" in with_a_key
    assert "with the phone connection" in by_phone and "daily limit" in by_phone
    for help_text in (with_a_key, by_phone):
        assert "deprecated" not in help_text.lower()
        assert "has no bill pay" not in help_text and "has no transfers" not in help_text


@pytest.mark.parametrize("words", [["init"], ["balance"], ["quote"], ["purchase"], ["browse"], ["giftcard"],
                                   ["smart"]])
def test_no_api_key_command_gives_bill_pay_or_transfers_as_a_reason_for_a_key(words):
    help_text = flat(CliRunner().invoke(cli.main, [*words, "--help"]).output)
    assert ("API-key sign-in is deprecated: use it only for cards bought outside the phone connection, or when "
            "the user asks for a key.") in help_text
    assert "bill pay, transfers" not in help_text


def test_the_cli_lists_the_deprecated_commands_as_deprecated():
    result = CliRunner().invoke(cli.main, ["--help"])
    listed = {line.split()[0]: line for line in result.output.splitlines() if line.startswith("  ") and line.split()}
    for name in ("init", "balance", "quote", "purchase", "browse"):
        assert "(deprecated)" in listed[name], listed[name]
    for name in ("agent", "billpay", "transfer", "giftcard"):
        assert "deprecated" not in listed[name], listed[name]
