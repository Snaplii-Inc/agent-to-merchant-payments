import click

from snaplii.client import GatewayClient
from snaplii.output import print_json


@click.command("quote")
@click.option("--item-id", required=True,
              help="Exactly {cardBrandId}-{cardTemplateId}, copied verbatim from the item_id in `snaplii browse brand` denominations (e.g. CB00000000000086-CT000000003618)")
@click.option("--price", required=True, help="Price in dollars")
@click.option("--voucher", default="BEST_FIT", type=click.Choice(["BEST_FIT", "USE", "NOT_USE"]),
              help="Voucher option: BEST_FIT (auto-apply best), USE, NOT_USE")
@click.option("--cashback", default="USE", type=click.Choice(["USE", "NOT_USE"]),
              help="Cashback option: USE or NOT_USE")
@click.option("--voucher-id", default=None, help="Specify a voucher ID to apply")
@click.pass_context
def quote_cmd(ctx, item_id, price, voucher, cashback, voucher_id):
    """API-key quote (deprecated); use `snaplii agent buy`.

    Nothing is charged.

    API-key sign-in is deprecated: use it only for bill pay, transfers or cards bought
    outside the phone connection, or when the user asks for a key.

    Shows `brand_name` (the brand the item_id belongs to), `order_amount`,
    the `voucher` discount, `snaplii_cash_applied`, and `you_pay`: the amount
    still uncovered after the voucher and the available Snaplii Cash. When
    `you_pay` is above 0, Snaplii Cash does not cover the order and
    `snaplii purchase` cannot pay for it. If `brand_name` is not the brand
    the user asked for, the item_id is another card's: browse the brand again.
    Pass the same --voucher, --cashback and --voucher-id to `snaplii purchase`.
    More: snaplii help buy
    """
    client: GatewayClient = ctx.obj["client"]
    # Verify the card and reject amounts outside its denomination range before
    # quoting, as the app does.
    checked = client.validate_amount(item_id, price)
    resp = client.quote_order(
        item_id=item_id,
        price=price,
        voucher_option=voucher,
        cashback_option=cashback,
        specified_voucher=voucher_id,
    )

    # Format a clean summary. The verified card leads it, so the agent can check it is
    # the brand the user asked for before purchasing.
    summary = dict(checked or {})
    summary.update({
        "order_amount": resp.get("orderAmount"),
        "you_pay": resp.get("primaryPayAmount"),
    })

    voucher_amount = resp.get("voucherAmount")
    if voucher_amount:
        summary["voucher"] = {
            "name": resp.get("voucherName"),
            "discount": f"-${voucher_amount}",
        }

    cashback_amount = resp.get("cashbackUseAmount")
    if cashback_amount:
        summary["snaplii_cash_applied"] = f"-${cashback_amount}"

    subsidy_amount = resp.get("subsidyAmount")
    if subsidy_amount:
        summary["subsidy"] = f"-${subsidy_amount}"

    commission = resp.get("commissionAmount")
    if commission:
        summary["commission"] = f"${commission}"

    # Warn if Snaplii Cash doesn't fully cover the order
    try:
        you_pay = float(resp.get("primaryPayAmount", "0"))
        if you_pay > 0:
            summary["warning"] = (
                f"Snaplii Cash does not fully cover this order. "
                f"${you_pay:.2f} remaining requires another payment method, "
                f"which is not supported via CLI. Please top up your Snaplii Cash "
                f"in the app before purchasing."
            )
    except (ValueError, TypeError):
        pass

    print_json(summary)
