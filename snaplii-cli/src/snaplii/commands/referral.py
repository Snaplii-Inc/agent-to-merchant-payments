import click

from snaplii.client import GatewayClient
from snaplii.commands.agent_referral import report_referral_answer


@click.group("referral")
def referral_group():
    """Referral code with an API key.

    With the phone connection, which needs no API key, the same command is
    `snaplii agent referral add`.
    """


@referral_group.command("add")
@click.argument("code")
@click.pass_context
def referral_add_cmd(ctx, code):
    """Add a referral code (or a Snaplii invite link) to the user's account.

    A referral code can be added only once and cannot be changed or removed afterwards. Only new
    users who have not bought a gift card yet can add one. Any rewards follow the referral program's
    rules. Prints the code when it is added; otherwise prints why not and exits non-zero.
    """
    client: GatewayClient = ctx.obj["client"]
    report_referral_answer(client.referral_add(code))
