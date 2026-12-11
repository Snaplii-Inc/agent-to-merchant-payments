from __future__ import annotations

import sys

import click

from snaplii.commands.agent_connection import CLI_COMMANDS
from snaplii.commands.agent_orders import ConnectedAgent

# `snaplii agent referral add CODE`: adds a referral code (or a Snaplii invite link) to the user's
# account through the phone connection. A code can be added only once and cannot be changed or removed
# afterwards. The gateway answers HTTP 200 with `added` true or false, so 200 is not "added": when it is
# false, `reason` says why and `error` is a sentence for the user. `snaplii referral add` does the same
# with an API key.


def report_referral_answer(answer: dict) -> None:
    """Prints "Referral code ABC123 added." for an added code. Otherwise prints the answer's `error`
    sentence on stderr and exits non-zero."""
    if answer.get("added") is True:
        click.echo(f"Referral code {answer.get('referral_code')} added.")
        return
    click.echo(answer.get("error") or "The referral code was not added.", err=True)
    sys.exit(1)


@click.group("referral")
def agent_referral_group():
    """Add a referral code to the user's account, with the phone connection."""


@agent_referral_group.command("add")
@click.argument("code")
@click.pass_context
def agent_referral_add_cmd(ctx, code):
    """Add a referral code (or a Snaplii invite link) to the user's account.

    A referral code can be added only once and cannot be changed or removed afterwards. Only new
    users who have not bought a gift card yet can add one. Any rewards follow the referral program's
    rules. Prints the code when it is added; otherwise prints why not and exits non-zero.
    """
    agent = ConnectedAgent(ctx.obj["client"], ctx.obj["config_store"], CLI_COMMANDS)
    report_referral_answer(agent.add_referral_code(code))
