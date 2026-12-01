=== description ===
Agent-to-Merchant (A2M) payments. Use Snaplii to find and buy a merchant gift card, check current cashback on a planned purchase, check the Snaplii Cash balance, manage cards or Snaplii Cash, request a phone top-up, pay a Canadian bill, or send a P2P transfer.

=== connect ===
{{auth}}

=== install_flags ===

=== install_note ===
Add `--host <agent>` from the project README's table (for example `--host openclaw`), and `--cli-only` if you will not use MCP. This skill folder does not contain the installer; it puts the CLI at the path above and the MCP server beside it. When testing a candidate, keep the bundle's CLI and skill together and use the bundle's own installer.

=== host_notes ===
## Runtime

- Meta Muse runs Snaplii through the CLI. Instinct runs it through the MCP tools only. Other agents use the Snaplii MCP tools when they have them, and the CLI otherwise.
- The phone connection and top-ups exist in the CLI only.
- In CLI mode, run the commands with your shell tool; do not just print them.
