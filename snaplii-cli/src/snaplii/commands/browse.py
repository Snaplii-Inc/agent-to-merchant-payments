import click

from snaplii.client import GatewayClient, summarize_denominations
from snaplii.output import print_json


@click.group("browse")
@click.pass_context
def browse_group(ctx):
    """API-key catalog (deprecated); use `snaplii agent catalog`.

    API-key sign-in is deprecated: use it only for bill pay, transfers or cards bought
    outside the phone connection, or when the user asks for a key.

    The catalog is already filtered to the account's country (CA or US), which
    `snaplii config show` gives as `country`. 'tags' lists categories with
    their brands; 'brand' gives one brand's denominations, each with the
    item_id that `snaplii quote` and `snaplii purchase` take.
    More: snaplii help find
    """
    pass


@browse_group.command("tags")
@click.option("--channel", default="HOME_PAGE", help="Channel: HOME_PAGE or SEND_GIFT")
@click.pass_context
def browse_tags(ctx, channel):
    """Deprecated: use `snaplii agent catalog`. List all card categories (tags) with brand summaries.

    Each brand comes with its name, cashback rate and brand ID. Pass the brand
    ID to `snaplii browse brand --id`.
    """
    client: GatewayClient = ctx.obj["client"]
    resp = client.get_all_card_tags(channel=channel)
    print_json(resp)


@browse_group.command("brand")
@click.option("--id", "brand_id", required=True, help="Card brand ID (e.g. CB0000000000135)")
@click.pass_context
def browse_brand(ctx, brand_id):
    """Deprecated: use `snaplii agent catalog BRAND_ID`. Get card brand details including available denominations.

    A FIXED denomination has one `amount`; a VARIABLE one has a `min` and a
    `max`, and any amount between them can be bought. Each entry's `item_id`
    is {cardBrandId}-{cardTemplateId}: copy it verbatim to `snaplii quote` and
    `snaplii purchase`.
    """
    client: GatewayClient = ctx.obj["client"]
    resp = client.get_card_brand_by_id(brand_id)
    denoms = summarize_denominations(resp)
    if denoms and isinstance(resp, dict):
        resp = {**resp, "denominations": denoms}
    print_json(resp)
