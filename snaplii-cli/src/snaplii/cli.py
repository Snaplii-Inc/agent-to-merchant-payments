import subprocess
import sys
from importlib.metadata import version as pkg_version

import click
from packaging.version import Version

from snaplii import auth, guide
from snaplii.client import GatewayClient
from snaplii.commands.agent import agent_group
from snaplii.commands.balance import balance_cmd
from snaplii.commands.billpay import billpay_group
from snaplii.commands.browse import browse_group
from snaplii.commands.config import config_group
from snaplii.commands.giftcard import giftcard_group
from snaplii.commands.init import init_cmd
from snaplii.commands.purchase import purchase_cmd
from snaplii.commands.quote import quote_cmd
from snaplii.commands.referral import referral_group
from snaplii.commands.smart import smart_group
from snaplii.commands.transfer import transfer_group
from snaplii.config_store import ConfigStore
from snaplii.exceptions import AuthError, ConfigError, SnapliiCliError
from snaplii.output import print_error, print_json
from snaplii.version_check import check_for_update, check_now, installed_in_this_environment

_VERSION = pkg_version("snaplii-cli")
# Local setup and repair commands: they run without a gateway client, and they
# stay available in Instinct, where everything else goes through MCP.
_LOCAL_COMMANDS = ("config", "help", "update")


@click.group(invoke_without_command=True)
@click.version_option(_VERSION, prog_name="snaplii")
@click.option(
    "--base-url",
    envvar="SNAPLII_BASE_URL",
    default=None,
    help="Gateway base URL (overrides config)",
)
@click.pass_context
def main(ctx, base_url):
    """Snaplii Agent Gateway CLI.

    Buy gift cards with cashback, pay bills and send money, all from the
    user's prepaid Snaplii Cash. 'snaplii agent' connects by phone instead of
    an API key, to top up Snaplii Cash and buy under the agent's daily limit.

    'snaplii help' lists the tasks and the commands of each: connecting,
    topping up, finding and buying a card, card codes, bills and transfers.
    'snaplii' with no command prints the same. 'snaplii help TASK' gives one
    task's steps.
    """
    # With no command, `snaplii` is `snaplii help`.
    command = ctx.invoked_subcommand or "help"
    ctx.ensure_object(dict)
    store = ConfigStore()
    store.runtime = "cli"  # a one-shot process cannot keep a memory-only session
    ctx.obj["config_store"] = store
    ctx.obj["base_url"] = base_url
    if command not in _LOCAL_COMMANDS:
        instinct = auth.instinct_environment_status()
        if instinct["detected"]:
            # Checked before reading configuration, so a broken config file
            # still yields this pointer instead of a configuration error.
            raise AuthError(
                "Instinct detected from " + ", ".join(instinct["env_names"])
                + ": Snaplii runs through its MCP tools here. Use snaplii_connect.",
                auth_state="mcp_required", reason_code="instinct_requires_mcp",
                next_action=auth.build_auth_action("mcp_required", host="instinct"))
        # Repair commands must run even when the stored configuration is
        # unreadable or holds an invalid gateway URL.
        ctx.obj["client"] = GatewayClient(base_url or store.get("base_url", auth.DEFAULT_ORIGIN), store)

    # Human-terminal notices only: machine consumers need one JSON document on
    # stderr when authentication fails, with no notice or background cache write.
    if command != "update" and sys.stderr.isatty():
        try:
            update = check_for_update(store)
        except ConfigError:
            update = None  # an unreadable config must not block `config clear`
        if update:
            from snaplii.version_check import is_editable_install
            how = ("git pull in your checkout" if is_editable_install("snaplii-cli")
                   else "snaplii update")
            click.echo(
                f"[snaplii] Update available: {update['current']} -> {update['latest']}. Run '{how}'.",
                err=True,
            )
    if ctx.invoked_subcommand is None:
        click.echo(guide.render_guide(), nl=False)


main.add_command(init_cmd)
main.add_command(balance_cmd)
main.add_command(browse_group)
main.add_command(giftcard_group)
main.add_command(purchase_cmd)
main.add_command(quote_cmd)
main.add_command(smart_group)
main.add_command(billpay_group)
main.add_command(transfer_group)
main.add_command(referral_group)
main.add_command(agent_group)
main.add_command(config_group)


def _update_check(store) -> dict:
    """What `snaplii update --check` prints: whether a newer snaplii-cli is out, asked of PyPI
    now, and how this install is updated. Installs nothing."""
    if Version(_VERSION).is_prerelease:
        return {"status": "candidate-pinned", "version": _VERSION,
                "next_step": ("A prerelease is not updated from PyPI. Keep the CLI and the skill that came "
                              "in the same bundle, or install a newer bundle with its own installer.")}
    found = check_now(store, current=_VERSION)
    if "error" in found:
        return {"status": "check-failed", "version": _VERSION,
                "next_step": ("PyPI could not be read, so it is not known whether a newer version is out. "
                              "Go on with the task, and check again later.")}
    if not found["update_available"]:
        return {"status": "up-to-date", "version": _VERSION, "latest": found["latest"]}
    from snaplii.version_check import is_editable_install
    if is_editable_install("snaplii-cli"):
        how = "This is an editable install from a checkout: run 'git pull' there."
    elif installed_in_this_environment("snaplii-mcp"):
        # The installer builds the CLI and the MCP server together; pip would upgrade one of them.
        how = (f"Tell the user a newer version is out. This environment also holds the MCP server, so "
               f"update both with the installer: clone the release tag v{found['latest']} into a fresh "
               "directory and run its scripts/install.py with --source pointing at it and the flags "
               "used before. Do not run 'snaplii update' here: it would upgrade the CLI only.")
    else:
        how = "Tell the user a newer version is out, then run 'snaplii update' to install it."
    return {"status": "update-available", "version": _VERSION, "latest": found["latest"], "next_step": how}


@main.command("update")
@click.option("--check", "check_only", is_flag=True,
              help="Only check: say whether a newer version is out and how to update this install. "
                   "Installs nothing.")
@click.pass_context
def update_cmd(ctx, check_only):
    """Check for and install the latest snaplii-cli from PyPI.

    Each run asks PyPI now, whatever the daily check last saw. With --check
    it stops there: it prints `status` (up-to-date, update-available,
    check-failed or candidate-pinned) and, when there is something to do, a
    `next_step` that fits how this CLI was installed. Run it at the start of
    a session, or once a day.
    """
    if check_only:
        print_json(_update_check(ctx.obj["config_store"]))
        return
    if Version(_VERSION).is_prerelease:
        print_json({"status": "candidate-pinned", "version": _VERSION,
                    "action": ("A prerelease is not updated from PyPI. Repeat the README's install "
                               "commands with the new release tag, or install a matching candidate "
                               "bundle with its own installer.")})
        return
    store = ctx.obj["config_store"]
    # Force a fresh check by clearing the daily cache.
    store.set("_version_check_snaplii_cli", {})
    update = check_for_update(store)
    if not update:
        print_json({"status": "up-to-date", "version": _VERSION})
        return
    from snaplii.version_check import is_editable_install
    if is_editable_install("snaplii-cli"):
        # Editable / git-clone install: pip -U would clobber the checkout. Tell the
        # user to git pull instead.
        print_json({
            "status": "manual-update-required",
            "from": update["current"], "to": update["latest"],
            "action": "This is an editable/clone install — run 'git pull' in your snaplii repo, then 'pip install -e .' if dependencies changed.",
        })
        return
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "-U", "snaplii-cli"],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        print_json({"status": "updated", "from": update["current"], "to": update["latest"]})
    else:
        print_error({
            "error": "Update failed. Try manually: pip install -U snaplii-cli (or pipx upgrade snaplii-cli)",
            "detail": (result.stderr or "").strip()[-300:],
        })
        sys.exit(1)


@main.command("help")
@click.argument("task", required=False)
def help_cmd(task):
    """The tasks and their commands, or one task's steps: snaplii help [TASK].

    Without TASK: one screen with each task, its commands, and what holds for
    all of them. With TASK: that task's commands in order and its rules.
    TASK is one of: connect, top-up, api-key, find, buy, cards, balance, bill,
    send, referral, update. A command's name works too, such as transfer or billpay.
    """
    if task is None:
        click.echo(guide.render_guide(), nl=False)
        return
    found = guide.task_named(task)
    if found is None:
        raise click.UsageError(f"No task named '{task}'.\n{guide.task_list()}")
    click.echo(guide.render_task(found), nl=False)


def _cli():
    try:
        main(standalone_mode=False)
    except click.exceptions.Exit:
        pass
    except click.UsageError as e:
        print_error({"error": "Usage error", "message": str(e)})
        sys.exit(1)
    except SnapliiCliError as e:
        print_error(e.to_dict())
        sys.exit(1)
