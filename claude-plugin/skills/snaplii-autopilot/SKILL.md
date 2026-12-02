---
name: snaplii-autopilot
description: "Place an order on a merchant or delivery website (Uber Eats, DoorDash, Skip and similar) and pay with a Snaplii gift card: buy the discounted card with cashback from the user's prepaid Snaplii Cash, then use the session's browser tool to redeem the code on the site and check out, with the user confirming the final order summary. Load when the user asks you to order, check out, or complete a purchase on a website with Snaplii (e.g. 'order me a coffee on Uber Eats and pay with Snaplii', 'order dinner and save with Snaplii'). Not for merely buying, quoting or looking up a gift card, balance, bill or transfer (that is snaplii-cli). Works without a browser tool by handing the user the code and the steps."
---

# Snaplii Autopilot

**Before you do anything with this skill, read [snaplii-autopilot.md](snaplii-autopilot.md), the file beside this one.** It is the skill itself: what it needs, what the user agrees to and when, and the order of work from buying the card to placing the order. Every agent gets the same file. This file only leads to it, and adds what is particular to one agent.

## In Claude Code

- The Snaplii tools are the `snaplii_*` MCP tools this plugin registers; the `snaplii-cli` skill beside this one says what to do without them.
- The browser tool is Claude in Chrome: the Claude browser extension in the user's own Chrome or Edge, connected with `claude --chrome` or `/chrome`. It opens tabs in the user's browser and shares its login state.
- With no browser tool, offer that setup: the user runs `/chrome`, or restarts with `claude --chrome`, and installs the extension when asked.
- Claude Code may ask the user to allow browser actions ("Claude in Chrome wants to ..."). Allowing an action is not agreeing to the order.
