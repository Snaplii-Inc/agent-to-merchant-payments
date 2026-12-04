import click

from snaplii.client import GatewayClient
from snaplii.output import print_json


@click.group("giftcard")
@click.pass_context
def giftcard_group(ctx):
    """The gift cards the user owns: the list, and one card's redemption code.

    'list' shows no codes. 'detail' returns a card's code and PIN, which are
    confidential. Needs an API key: the phone connection lists only the cards this agent
    bought ('snaplii agent orders', 'snaplii agent card').
    API-key sign-in is deprecated: use it only for bill pay, transfers or cards bought
    outside the phone connection, or when the user asks for a key.
    More: snaplii help cards
    """
    pass


@giftcard_group.command("list")
@click.option("--status", default="ACTIVE", help="Card status: ACTIVE or INACTIVE")
@click.option("--page", default=1, type=int, help="Page number")
@click.option("--page-size", default=20, type=int, help="Page size")
@click.pass_context
def giftcard_list(ctx, status, page, page_size):
    """List your gift cards, one page at a time.

    To check whether an earlier purchase went through, read every page: a
    card missing from one page does not show that the purchase failed.
    """
    client: GatewayClient = ctx.obj["client"]
    resp = client.list_user_cards(status=status, page=page, page_size=page_size)
    print_json(resp)


@giftcard_group.command("detail")
@click.option("--card-no", required=True, help="Card number")
@click.pass_context
def giftcard_detail(ctx, card_no):
    """Get details of a specific gift card (including redemption code).

    The code is `cardCode` if present, otherwise `pin`; the fields sit under
    `data`. The code, the PIN and the barcode URL are confidential.
    """
    client: GatewayClient = ctx.obj["client"]
    resp = client.get_card_detail(card_no)
    print_json(resp)
