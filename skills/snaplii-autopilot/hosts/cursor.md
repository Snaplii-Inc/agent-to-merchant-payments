=== description ===
Place an order on a merchant or delivery website (Uber Eats, DoorDash, Skip and similar) and pay with a Snaplii gift card: buy the discounted card with cashback from the user's prepaid Snaplii Cash, then use Cursor's Browser to redeem the code on the site and check out, with the user confirming the final order summary. Load when the user asks you to order, check out, or complete a purchase on a website with Snaplii (e.g. 'order me a coffee on Uber Eats and pay with Snaplii', 'order dinner and save with Snaplii'). Not for merely buying, quoting or looking up a gift card, balance, bill or transfer (that is snaplii-cli). Works without a browser tool by handing the user the code and the steps.

=== connect ===
## Connect

Every Snaplii operation, including browsing and quotes, needs `has_valid_token=true` from `snaplii_config_show`. Check it before step 1 and again after any login. When it is false, call `snaplii_connect` and act on its `status` and `message`. The `snaplii-cli` skill in this plugin (file `../snaplii-cli/SKILL.md`) says how the key reaches Snaplii in Cursor. Never run `snaplii init` through your shell tool or pass the key yourself. On `auth_required`, `reauth_required` or HTTP 401, come back here; a plain 403 is a permission error, not a reason to log in again.

=== requirements ===
1. **Snaplii tools:** the `snaplii_*` MCP tools this plugin registers. If the Snaplii MCP server is disabled or its tools are not loaded, use the `snaplii` CLI at `~/.snaplii-env/bin/snaplii` (Windows: `%USERPROFILE%\.snaplii-env\Scripts\snaplii.exe`); `snaplii help` gives the commands, and the `snaplii-cli` skill covers installing it.
2. **A browser:** Cursor's built-in Browser tool (navigate, click, type, screenshot). A browser MCP server such as Chrome DevTools MCP or Playwright MCP also works.

If no browser tool is available, for example when an organization has turned browser features off, do not pretend to place the order, and do not leave the user without a way forward either. Offer to walk the user through adding a browser MCP server in Cursor's MCP settings, then retry. If they would rather not, give them the redemption code and the exact steps to add it in the merchant app, so they finish in under a minute; choosing this is their request to see the code.

=== site_sign_in ===
If the site is not signed in in Cursor's Browser pane, ask the user to sign in there themselves, and

=== order_approval ===
 Cursor's Ask questions tool works for this too. If Cursor asks the user to approve each browser action, have them approve those prompts as they appear, but that approval is not the order confirmation: it approves one click and shows no items or total, so you still need the explicit "yes" to the summary.
