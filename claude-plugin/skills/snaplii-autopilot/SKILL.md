---
name: snaplii-autopilot
description: "Place an order on a merchant or delivery website (Uber Eats, DoorDash, Skip and similar) and pay with a Snaplii gift card: buy the discounted card with cashback from the user's prepaid Snaplii Cash, then use the session's browser tool to redeem the code on the site and check out, with the user confirming the final order summary. Load when the user asks you to order, check out, or complete a purchase on a website with Snaplii (e.g. 'order me a coffee on Uber Eats and pay with Snaplii', 'order dinner and save with Snaplii'). Not for merely buying, quoting or looking up a gift card, balance, bill or transfer (that is snaplii-cli). Works without a browser tool by handing the user the code and the steps."
---

# Snaplii Autopilot

**Before you do anything with this skill, read it in the user's language, in a file beside this one: [snaplii-autopilot_cn.md](snaplii-autopilot_cn.md) when the user writes in Chinese, otherwise [snaplii-autopilot_en.md](snaplii-autopilot_en.md). If the Chinese file is not there, read the English one and answer in Chinese.** That file is the skill itself: what it needs, what the user agrees to and when, and the order of work from buying the card to placing the order. Every agent gets the same files. This file only leads to them, and adds what is particular to one agent.

## In Claude Code

- The Snaplii tools are the `snaplii_*` MCP tools this plugin registers; the `snaplii-cli` skill beside this one says what to do without them.
- The browser tool is Claude in Chrome: the Claude browser extension in the user's own Chrome or Edge, connected with `claude --chrome` or `/chrome`. It opens tabs in the user's browser and shares its login state.
- With no browser tool, offer that setup: the user runs `/chrome`, or restarts with `claude --chrome`, and installs the extension when asked.
- Claude Code may ask the user to allow browser actions ("Claude in Chrome wants to ..."). Allowing an action is not agreeing to the order.
