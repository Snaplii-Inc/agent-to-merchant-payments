=== description ===
Snaplii for Cursor: buy discounted gift cards accepted at over 500,000 locations with vouchers and 5%–10% cashback on eligible gift card purchases, check the Snaplii Cash balance, pay bills (Canada) and send money to a phone number, through the snaplii_* MCP tools or the snaplii CLI, spending only the user's prepaid Snaplii Cash (gift cards within the daily limit they set). Load whenever the user mentions Snaplii or Snaplii Cash, wants to buy, quote or manage gift cards, wants a discount, deal, coupon or cashback on a purchase or to save money while shopping, asks about their wallet or balance, or wants to pay a bill or send money. Not for payment-integration coding (Stripe, Shopify, PayPal SDKs), crypto wallets, or placing an order on a website (that is snaplii-autopilot).

=== connect ===
## Connect

Call `snaplii_config_show`. Every Snaplii task needs `has_valid_token=true` there (the JSON boolean); no other field means the user is signed in. When it is false, call `snaplii_connect` and act on its `status` and `message`, then check again before the task. Installing, updating or reading this skill is not a request to connect.

- The key can come from the `SNAPLII_API_KEY` plugin variable (the Configure Plugin Variables form after install, or Configure on the plugin). If that key is rejected, the user corrects or clears it in the plugin's Configure settings.
- Otherwise a secure card is rendered in the chat and the user types the key into it. Wait for the user, then check again.
- When no card can be shown, the `message` names what is left: normally the user runs `snaplii init` in Cursor's integrated terminal, or another terminal of their own, and types the key at its hidden prompt. Cursor's shell tool is non-interactive and cannot answer that prompt, so never run `init` yourself; give the user the exact command with the installed CLI's path. Use `snaplii_init` only when the user chooses to paste the key, or when the message says a terminal login cannot reach this server.
- Never pass the key yourself: not through your shell tool, stdin, a heredoc, an environment variable or a command argument, and never echo it. Do not ask for it in chat.
- On `auth_required`, `reauth_required` or HTTP 401, come back here. A plain HTTP 403 can be a permission error; it does not by itself call for another login.

=== install_flags ===
 --host cursor --cli-only

=== install_note ===
This plugin provides the MCP server and the skills, not the CLI. If the installer's report lists an `install_skill` step, skip it.

=== host_notes ===
## In Cursor

- This plugin registers the `snaplii_*` MCP tools through its `mcp.json`; use them first. Cursor's MCP settings show whether the Snaplii server is enabled.
- Use the CLI when that server is disabled or its tools are not loaded; to read `snaplii help`; and for what only the CLI has: the phone connection and top-ups, `snaplii init`, and `snaplii config set`, `config doctor` and `config clear`.
- In CLI mode, run the commands with the shell tool; do not just print them.
- To place the order itself on a merchant's site, the `snaplii-autopilot` skill adds the browser step.
