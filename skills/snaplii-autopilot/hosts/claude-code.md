=== description ===
Place an order on a merchant or delivery website (Uber Eats, DoorDash, Skip and similar) and pay with a Snaplii gift card: buy the discounted card with cashback from the user's prepaid Snaplii Cash, then use the browser (Claude in Chrome) to redeem the code on the site and check out, with the user confirming the final order summary. Load when the user asks you to order, check out, or complete a purchase on a website with Snaplii (e.g. 'order me a coffee on Uber Eats and pay with Snaplii', 'order dinner and save with Snaplii'). Not for merely buying, quoting or looking up a gift card, balance, bill or transfer (that is snaplii-cli). Works without a browser tool by handing the user the code and the steps.

=== connect ===
## Connect

Every Snaplii operation, including browsing and quotes, needs `has_valid_token=true` from `snaplii_config_show`. Check it before step 1 and again after any login. When it is false, call `snaplii_connect` and act on its `status` and `message`. The `snaplii-cli` skill in this plugin (file `../snaplii-cli/SKILL.md`) says how the key reaches Snaplii in Claude Code. Never run `snaplii init` through the Bash tool or pass the key yourself. On `auth_required`, `reauth_required` or HTTP 401, come back here; a plain 403 is a permission error, not a reason to log in again.

=== requirements ===
1. **Snaplii tools:** the `snaplii_*` MCP tools this plugin registers. If the Snaplii MCP server is disabled or its tools are not loaded, use the `snaplii` CLI at `~/.snaplii-env/bin/snaplii` (Windows: `%USERPROFILE%\.snaplii-env\Scripts\snaplii.exe`); `snaplii help` gives the commands, and the `snaplii-cli` skill covers installing it.
2. **A browser:** in Claude Code, Claude in Chrome: the Claude browser extension in the user's own Chrome or Edge, connected with `claude --chrome` or `/chrome`. It opens tabs in the user's browser and shares its login state. A browser MCP server such as Chrome DevTools MCP or Playwright MCP also works.

If no browser tool is available, do not pretend to place the order, and do not leave the user without a way forward either. Offer the setup: the user runs `/chrome` (or restarts with `claude --chrome`) and installs the extension when asked, then you retry. If they would rather not, give them the redemption code and the exact steps to add it in the merchant app, so they finish in under a minute; choosing this is their request to see the code.

=== site_sign_in ===
If the site is not signed in, or a login page or CAPTCHA appears, ask the user to handle it in their browser themselves, and

=== order_approval ===
 Claude Code may ask the user to allow browser actions ("Claude in Chrome wants to ...", optionally for the whole site); have them approve those as they appear, but that approval is not the order confirmation: it covers an action or a site and shows no items or total, so you still need the explicit "yes" to the summary.
