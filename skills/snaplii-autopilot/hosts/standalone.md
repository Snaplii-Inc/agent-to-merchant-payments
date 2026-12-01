=== description ===
End-to-end Agent-to-Merchant autopilot: buy a Snaplii gift card with cashback, then drive the browser to redeem it on the merchant/delivery site and place the order — all in one flow. Use when the user wants the agent to actually complete a purchase or food/delivery order (e.g. 'order me a coffee on Uber Eats and pay with Snaplii'), not just get a gift card. Requires a browser-automation tool in the session.

=== connect ===
{{auth}}

=== requirements ===
This skill needs both:

1. **Snaplii tools:** the `snaplii` CLI at `~/.snaplii-env/bin/snaplii` (Windows: `%USERPROFILE%\.snaplii-env\Scripts\snaplii.exe`; it is off PATH, so call it by that path), or the `snaplii_*` MCP tools. This skill folder does not contain the installer. If you have neither, install the CLI and the MCP server from the release this skill belongs to:

   ```bash
   git clone --depth 1 --branch v{{version}} https://github.com/Snaplii-Inc/agent-to-merchant-payments.git snaplii-src
   python3 snaplii-src/scripts/install.py --source ./snaplii-src
   ```

   Add `--host <agent>` from the project README's table (for example `--host openclaw`), and `--cli-only` if you will not use MCP.
2. **A browser-automation tool** in this session: Chrome DevTools MCP, Playwright MCP, OpenClaw browser, or built-in computer use. Check that it is really available (you can list or open pages) before promising to place an order.

If there is no browser tool, do not pretend to place the order, and do not leave the user without a way forward either. Offer to set one up: in Claude Desktop that is the Chrome connector (**Settings → Connectors**, enable **Chrome**, install the "Claude for Chrome" extension when prompted and grant access to the active tab), then retry. If they would rather not, give them the redemption code and the exact steps to add it in the merchant app, so they finish in under a minute; choosing this is their request to see the code.

=== site_sign_in ===
If it is a known authenticated site, use the user's logged-in browser session; if it is not signed in, ask the user to sign in themselves, and

=== order_approval ===
