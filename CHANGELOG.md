# Changelog

All notable changes to **Agent-to-Merchant Payments by Snaplii** will be documented in this file.

Format follows [Keep a Changelog](https://keepachangelog.com/). Versions follow [Semantic Versioning](https://semver.org/).

---

## [Unreleased]

### Changed
- **One daily limit for gift cards, bill payments and transfers.** The READMEs, the skills, the CLI help, `snaplii help`, the connect card and messages, and the MCP server instructions and tool descriptions said that an API key's daily limit covers gift cards only and that transfers have a rolling 24-hour limit of their own. Snaplii counts all three toward one daily limit, which resets at midnight in Toronto; each type also has its own daily cap and can be turned off in the app. They now say so.
- They no longer say that a key's limit is fixed when it is created: the user changes it in the app.
- The README says that the hosted remote MCP's sign-in page takes a mobile number as well as an API key.

---

## [0.31.1] — 2026-12-23

### Changed
- **Transfers send within seconds, with no undo window.** The gateway no longer waits about 5 minutes before it sends a P2P transfer. The CLI help, `snaplii help send`, the MCP server instructions and tool descriptions, the skill, the READMEs and `openapi.yaml` now say so, tell the agent to check the phone number and amount before creating a transfer, and no longer promise that it can be cancelled. `transfer cancel` still works while a transfer is `PENDING`.
- The plugins pin `snaplii-mcp` 0.31.1, which needs `snaplii-cli` 0.31.1, and the install commands clone `v0.31.1`. The ClawHub plugin is 1.17.1.

---

## [0.31.0] — 2026-12-14

### Added
- **Add a referral code.** `snaplii agent referral add CODE` (phone connection) and `snaplii referral add CODE` (API key) add a referral code or a Snaplii invite link to the user's account, and the local MCP server has the tools `snaplii_agent_referral_add` and `snaplii_referral_add`. A referral code can be added only once and cannot be changed or removed afterwards; only new users who have not bought a gift card yet can add one. The command prints `Referral code ABC123 added.`, or the reason and exits non-zero. A Snaplii service without referral codes answers that it doesn't support them yet.
- `snaplii help referral`, the skill, the READMEs and `openapi.yaml` (`POST /v2/referral-code`) describe it. The remote tool export is updated.
- The plugins pin `snaplii-mcp` 0.31.0, which needs `snaplii-cli` 0.31.0, and the install commands clone `v0.31.0`. The ClawHub plugin is 1.17.0.

---

## [0.30.1] — 2026-12-08

### Changed
- **A top-up names its link's wallets without being asked.** After a general top-up request sends the default link, `snaplii help top-up`, the skills, the `snaplii_agent_top_up` tool and the MCP server's instructions have the agent say that this link takes Apple Pay or Google Pay, and offer a separate link for Alipay or USDC/USDT. A method the user named is used as is, and one the gateway refuses is reported, never replaced by another. The agent follows the status (`CREATED`, `PAID`, then `CREDITED`) and does not ask a user who paid to pay again.
- `snaplii agent top-up` and `snaplii_agent_top_up` give the pay link only while the top-up is `CREATED`. When the gateway's first answer leaves out the payment method, the one requested is shown; a top-up whose method is unknown is no longer described as the default, and an answer without a link no longer says the user already has one.
- The README gains **Top-up payment methods**, **Retrieve a paid gift card** and a troubleshooting entry for a paid card said to need an API key or PIN. `docs/top-up-agent-prompt.md` and `docs/top-up-agent-prompt.zh-CN.md` are top-up instructions to give an agent, in English and Chinese.
- A skill that finds no CLI installs it from its own release, with that release's README.
- The plugins pin `snaplii-mcp` 0.30.1, which needs `snaplii-cli` 0.30.1, and the install commands clone `v0.30.1`. The ClawHub plugin is 1.16.1.

## [0.30.0] — 2026-12-08

The first release on PyPI since 0.20.3. It also carries 0.21.1, which was never published, and 0.21.0, which was yanked.

### Added
- **The phone connection pays bills and sends money.** `snaplii agent billpay payees`, `detail`, `history`, `save`, `vouchers`, `quote`, `pay` and `result`, and `snaplii agent transfer create`, `cancel`, `finish`, `status` (with `--wait`) and `list`, take the options of `snaplii billpay` and `snaplii transfer` and need no API key. They call the gateway's `/api/agent/v1/billpay` and `/api/agent/v1/transfers` and print its answer, with each endpoint the answer names said as the command that calls it. Both count toward the agent's daily limit; `available_today` in `snaplii agent balance` still counts gift cards only. A bill payment or a transfer is never sent a second time: an answer that did not arrive, or a gateway error (5xx), is reported as `outcome: indeterminate` with what to check, and `transfer create` prints its idempotency key before it sends. A gateway that does not have these endpoints yet answers "Endpoint not found".
- **The local MCP server has the same thirteen tools**: `snaplii_agent_billpay_*` and `snaplii_agent_transfer_*`, with the arguments of `snaplii_billpay_*` and `snaplii_transfer_*`. `snaplii_agent_transfer_create` returns the `idempotency_key` it used, also when the answer is lost. Local only: the remote tool export is unchanged, and Instinct hides them.
- **The phone connection finds the cards it bought.** `snaplii agent orders` (`snaplii_agent_orders`) lists this connection's last 20 orders, newest first; `snaplii agent card ORDER_ID` (`snaplii_agent_card`) gives a PAID order's `card_code` and `pin` for the merchant's checkout, from the gateway's `GET /api/agent/v1/orders` and `/orders/{id}/card`. A PAID order's `next_step` now points to it instead of saying never to show the code. The API key is now needed only for cards bought outside the phone connection (in the app or with a key), and `snaplii help cards`, the skill, the Auth section and the local MCP server say so. Both tools are local only.
- **A top-up can be paid with USDC or USDT.** `snaplii agent top-up AMOUNT --payment-method stablecoin` and `snaplii_agent_top_up` with `payment_method` `stablecoin` text the user a page that shows an address and an exact coin amount to send from their own wallet. The transfer takes minutes to arrive, and the top-up's `next_step` says so. The skill and `snaplii help top-up` name it as a method to use only when the user asks for it. It needs a gateway that has stablecoin top-ups turned on; another gateway answers `payment-method-unavailable`.
- **The local MCP server has the phone connection.** Eleven `snaplii_agent_*` tools, one for each `snaplii agent` command: `snaplii_agent_connect`, `snaplii_agent_connection`, `snaplii_agent_disconnect`, `snaplii_agent_balance`, `snaplii_agent_catalog`, `snaplii_agent_buy`, `snaplii_agent_order`, `snaplii_agent_order_continue` (the command's `--continue`, as a tool of its own because it can pay and `snaplii_agent_order` only reads), `snaplii_agent_top_up`, `snaplii_agent_top_up_status` and `snaplii_agent_top_up_cancel`. They call the same gateway API and keep the same tokens as the CLI, so a user connected in one is connected in the other. Connecting takes two calls, since a tool call cannot wait for the user as long as a command does: with `phone` the tool texts the user and returns the `match_code` at once; without it, it waits about 30 seconds for the approval. `snaplii_agent_buy` returns its `idempotency_key` in the result, also when the order's answer is lost. Every `next_step` and error names tools, not CLI commands. A test fails when a `snaplii agent` command has no tool.
- The server's instructions gain a `PHONE CONNECTION` paragraph, in the local server only.

### Changed
- **The default gateway is `https://ai.snaplii.com`.** It is the same production gateway as `https://aipayment.snaplii.com`, which stays accepted: a session or a phone connection kept under either name works under the other, and no configuration is rewritten. The API-key exchange in Muse stays on `aipayment.snaplii.com`, the host Muse releases the stored key to. The remote MCP URL is not changed.
- **Bill pay and transfers are no reason for an API key.** `snaplii help`, `snaplii help bill`, `snaplii help send`, the skill, the Auth section, the MCP server's instructions and the README name the phone connection's commands first; `snaplii billpay` and `snaplii transfer` stay as they are for an API key and are not marked deprecated. API-key sign-in itself stays deprecated: an agent uses a key only for a card bought outside the phone connection, or when the user asks for one.
- **API-key sign-in is deprecated.** It stays, because a card bought outside the phone connection needs it, but an agent uses it only for that or when the user asks for a key; an API-key session that is already set up is no reason to use it for anything else. `snaplii init`, `balance`, `quote`, `purchase`, `browse` and `smart cashback` say "deprecated" in their help and name their `snaplii agent` replacement; `snaplii help`, the skills' Auth section and the local MCP server's phone-connection instructions and `snaplii_connect` / `snaplii_init` descriptions say the same. The remote tool export is unchanged.
- **Each skill has an English core and room for a Chinese one.** The cores are now `skills/snaplii-cli_en.md` and `skills/snaplii-autopilot_en.md`, built beside each `SKILL.md` as `<skill>_en.md`. Every `SKILL.md` sends a Chinese conversation to `<skill>_cn.md` and any other to `<skill>_en.md`; until a Chinese source `skills/<skill>_cn.md` is written, the agent reads the English core and answers in Chinese. `scripts/build_skills.py --check` also fails on a core in an agent's folder that no source builds.
- **A top-up names every payment method.** `snaplii help top-up`, the snaplii-cli skill and the `snaplii_agent_top_up` tool list Apple Pay or Google Pay (the default), Alipay and USDC/USDT, and tell an agent asked how to pay to look them up and name the default first. Alipay and stablecoin are no longer "only when the user asks".
- The CLI's phone-connection logic moved out of the click commands into functions that the MCP server calls too (`snaplii.commands.agent_connection`, `snaplii.commands.agent_orders`). What the CLI prints is the same.
- `snaplii help connect`, the snaplii-cli skill, the Auth section and the README no longer say the phone connection is CLI only.
- The plugins pin `snaplii-mcp` 0.30.0 and the install commands clone `v0.30.0`. The ClawHub plugin is 1.16.0.

### Not changed
- The remote MCP server has no phone connection: `scripts/export_remote_tools.py` lists the eleven tools as local-only and its output is the same. Instinct hides them, as it hides `snaplii_init`.

## [0.21.1] — Not published

The phone connection of 0.21.0, which was yanked from PyPI, with rewritten docs. The CLI and MCP code are the same as 0.21.0. It was never published; its changes ship in 0.30.0.

### Added
- **`snaplii help` is the guide to the CLI, on one screen.** It lists the tasks, the commands of each by their full names, and what holds for all of them: connecting by phone (`snaplii agent connect`), topping up (`snaplii agent top-up`), connecting with an API key, finding and buying a card, owned cards and codes, the balance, bill pay, transfers and updating. `snaplii help TASK`, such as `snaplii help top-up`, gives that task's commands in order and only the rules a mistake would make costly; a command's name works as the task too. `snaplii` with no command prints the same screen as `snaplii help`. What a command's own result says (`next_step`, `retry_hint`, `next_action`) is not repeated. Tests fail when a command the CLI has is in no task, when `snaplii help` passes 30 lines, or a task 20.
- **`snaplii update --check` checks for a newer version and installs nothing.** It asks PyPI now, whatever the daily check last saw, and prints `status` (`up-to-date`, `update-available`, `check-failed` or `candidate-pinned`) with a `next_step` that fits the install: the installer when the MCP server sits beside the CLI, `git pull` for an editable install, `snaplii update` otherwise. An agent never saw the update notice, which is printed on an interactive terminal only; the snaplii-cli skill and `snaplii help` now tell it to run the check at the start of a session.
- The help of `browse`, `giftcard`, `quote`, the `billpay` commands, `transfer create` and `transfer status` says what one line left out: where `item_id` comes from, what `you_pay` means, the bill-pay order, the cross-currency notice, the timeout that covers the undo window.
- **Each skill has one core, and every agent's `SKILL.md` refers to it.** `skills/snaplii-cli.md` and `skills/snaplii-autopilot.md` hold the skills. An agent's `SKILL.md` (in the ClawHub folders and the Claude Code and Cursor plugins) is a few lines: the description, an instruction to read the core beside it, and what is particular to that agent. `scripts/build_skills.py` puts the core beside each `SKILL.md` as `<skill>.md`, because an agent installs its folder alone; `--check` fails when a copy differs from its source, and the tests run it. Candidate bundles carry the core beside each `SKILL.md` too.

### Changed
- **The snaplii-cli skill loads for any shopping.** Its description and its "When to use Snaplii" section tell the agent to look up a merchant's gift card and what it would earn or save whenever the user shops or is about to pay, whether or not they mention Snaplii, and to say so in one line when no card fits.
- **The phone connection is the first way to sign in.** The skill, the first screen of `snaplii help` and the Auth section say to connect by phone first, and to use an API key when the task needs one (a card's redemption code, a bill payment, a transfer), when the session has no CLI, when the phone connection is refused, or when the user asks for a key. On a first installation in Muse the agent connects by phone first, and follows the API-key flow when that is refused. `snaplii help` names the phone connection's commands first in the tasks that both connections can do.
- **A top-up is offered with Apple Pay.** The skill and `snaplii help top-up` name Apple Pay or Google Pay, the default pay link, and Alipay only when the user asks for it.
- **The skills say when Snaplii fits, and send the agent to the tools for the how.** The step-by-step flows and the command table are replaced by `snaplii help`, and the rule paragraphs by the results of the commands themselves (`retry_hint`, `next_step`); the MCP tools' descriptions and the server's instructions already carried them. The core of each skill is about 70 lines plus the generated Auth section, under 300 lines in all (the standalone snaplii-cli skill was 577).
- **The Claude Code and Cursor plugins carry the same core as the standalone folders.** Their skills used to be separate rewrites, which had drifted: the phone-connection and top-up step had reached the standalone skill only. What is particular to one agent (where the plugin's API key option is set, which browser tool it has) is in that agent's own `SKILL.md`, a few lines long; the standalone `SKILL.md` adds nothing of its own.
- `skills/snaplii-cli.md` and `skills/snaplii-autopilot.md` are the sources now, with placeholders for the version and the Auth section; they were hand-kept twins of the `clawhub-*` files.
- **The README and skills are rewritten.** The README's "Why Snaplii", the phone quick start and the merchant checkout text are new, and the skills explain cashback on the gift card purchase with an example. The Claude and Cursor plugin skills follow the same wording.
- **Cashback is stated as 5%–10% on eligible gift card purchases.** The texts used to say up to 15%. The change covers the README, the skills, the MCP server instructions, the Claude and Cursor plugin manifests and READMEs, the Claude Desktop project instructions and the Copilot connector readme. The remote server's instructions still leave the figure out.
- The snaplii-cli skill description names Agent-to-Merchant (A2M) payments, the Snaplii Cash balance check and the phone top-up.
- The plugins pin `snaplii-mcp` 0.21.1 and the install commands clone `v0.21.1`. The ClawHub plugin is 1.15.2.

## [0.21.0] — 2026-11-28

### Added
- **`snaplii agent`: the phone connection, side by side with the API key.** `snaplii agent connect --agent NAME --phone NUMBER` signs the agent in by a link Snaplii texts to the user, who approves it on their phone with a code the agent tells them; a phone with no Snaplii account signs up the same way. `--no-wait` returns at once with `texted_to` and `match_code`, and `--resume` goes on waiting. The connection then:
  - asks the user to top up Snaplii Cash: `agent top-up AMOUNT` texts them a pay link (Apple Pay or Google Pay, or Alipay's page with `--payment-method alipay`), followed with `agent top-up-status` and taken back with `agent top-up-cancel`;
  - buys gift cards under the agent's own daily limit, set by Snaplii: `agent balance`, `agent catalog [BRAND_ID]`, `agent buy --item-id ID --price P [--key KEY]`, and `agent order ORDER_ID [--continue]` for an order that waited for a top-up;
  - is shown and ended with `agent connection` and `agent disconnect`.

  The commands are CLI only (no MCP tools, refused in Instinct like every other non-local command), and use none of the API-key session. A refusal from the gateway carries its `code`, such as `phone-not-allowlisted` or `unknown-agent`, with the gateway's own message; a field the gateway refused is named with its reason. Each order and top-up carries a `next_step` worded with these commands. Connecting again keeps the current connection working until the user approves, and the approval replaces it with its daily limit. `agent connection` shows `can_buy`.
- **The phone connection's token is kept like the session's.** It goes to the system keychain, or to the owner-only config file on Muse or with `SNAPLII_ALLOW_INSECURE`, with a digest in `config.json` so a keychain item left behind is never used. It is never printed and is sent only to the gateway its sign-in started at. A sign-in starts only at production, staging, or a gateway on `localhost` / `127.0.0.1`, and is refused before the user is texted when there is nowhere to keep the token. `config clear` removes it; `init` and a rejected API-key session leave it.
- **The snaplii-cli skill has Step 8, "Top up Snaplii Cash (phone connection)"**, in both copies: when to use the phone connection (a top-up from the chat, or the user asks to connect by phone), how to connect, top up and buy with it, and what each order status means. While the agent is connected by phone, it buys gift cards with `snaplii agent buy`. The READMEs list the commands.
- The ClawHub plugin is 1.15.0 and pins `snaplii-mcp` 0.21.0.

### Changed
- **Autopilot asks before it buys the gift card.** The card is bought and charged before the merchant order is placed, and the agent picks its amount for the order, so autopilot is the one exception to letting the agent judge confirmations: every autopilot text (the four skill copies and the `snaplii_autopilot` prompt) now waits for the user's explicit "yes" to the quote before `purchase`, and tells the user that the card stays in their Snaplii account if the order is not placed. The user sees the card's brand and amount, and that it stays in the account, before being asked; a corrected retry after a refused card or amount asks again when the quote changed. The standalone and ClawHub autopilot skill and the `snaplii_autopilot` prompt no longer hand over a redemption code unasked: the code goes into the merchant site, and in chat only when the user chose the no-browser fallback or, after a login wall or bot check, said yes to seeing it.

## [0.20.3] — 2026-11-04

### Added
- **The README covers the remote MCP server.** A new "Remote MCP server (no install)" section gives the URL `https://aipayment.snaplii.com/mcp` (the `/mcp` path is required) and how to add it in Claude on the web, Claude Code, ChatGPT and Relevance AI. The user pastes the API key on Snaplii's sign-in page, never in the client. A key that only allows transfers cannot connect. The section also covers limits, disconnecting and what to check when it does not work.
- **`scripts/export_remote_tools.py` writes the remote server's tool definitions.** It exports the tools agent-gateway serves at `/mcp` from `mcp-server/server.py`, each with the key scope it needs, and drops the text that only applies to the local server. `--check` fails when the committed copy is out of date. A test builds the `snaplii-mcp` wheel and checks that it serves the same tools, prompts and resources over stdio as the source.
- Two more gateway refusals carry a readable message: `MCA20107` (the order would go over the key's daily gift-card limit) and `MCA20108` (the key is not allowed to pay bills). Both say nothing was charged.

### Changed
- **The per-key daily limit covers gift cards only.** The MCP server instructions, the connect messages, the `snaplii_init` and `snaplii_billpay_pay` descriptions, the autopilot prompt, the secure card, the `billpay pay` help, the skills, the READMEs and the Claude plugin's marketplace description say that bill payments are not subject to it. The MCP server texts and the snaplii-cli skill add that transfers have a separate rolling 24-hour limit.
- **A bill payment with an unclear outcome is not paid again.** `snaplii_billpay_pay` and `snaplii billpay pay` say: if a `paymentNo` came back, check it with `snaplii_billpay_result` (`snaplii billpay result`); if none did, check the bill in the Snaplii app. The tool description adds that `snaplii_billpay_history` cannot tell whether a payment went through.
- The Copilot connector runs on Power Platform: the script names `Newtonsoft.Json.Formatting`, requests carry the `User-Agent` the gateway requires, and `listCardBrands` returns its categories under `categories` so every 200 response is an object.
- **No text says a key's limit can be changed in the app.** A key's limit is fixed when it is created. The connect notice, the README's authorization and Security sections, the Claude and Cursor plugin READMEs and the skills' `TRANSFER_LIMIT_EXCEEDED` advice now say so, and that a different limit needs a new key.
- **Gift cards are described as accepted at over 500,000 locations, with up to 15% cashback.** The texts used to say 500+ brands and up to 10%. The change covers the README (which also gives 5–15% additional discounts at supported merchants, up from 5–10%), the MCP server instructions, local and remote, the Claude, Cursor and ClawHub plugin descriptions and READMEs, the skill descriptions, the Claude Desktop instructions, the Copilot connector readme and the `snaplii-cli` README.
- The ClawHub plugin's `openclaw.plugin.json` has an id, an empty config schema and the same MCP server as `.mcp.json`. The plugin is 1.14.2 and pins `snaplii-mcp` 0.20.3.

## [0.20.2] — 2026-10-18

### Added
- **Every MCP tool carries a title and MCP tool annotations.** Hosts can show a readable name (for example "Buy a gift card") and tell reading tools from writing ones. The 17 lookup and quote tools are `readOnlyHint: true`. The tools that move money or undo a pending money movement (`snaplii_purchase`, `snaplii_billpay_pay`, `snaplii_transfer_create`, `snaplii_transfer_finish`, `snaplii_transfer_cancel`) are `destructiveHint: true`; sign-in and saving a bill draft are `destructiveHint: false`. Every tool is `openWorldHint: true`: it reaches the Snaplii service, and a first call may also check PyPI for an update. How a host uses these hints, such as asking for approval, is up to the host.

### Changed
- The MCP server's `serverInfo` reports the `snaplii-mcp` version and the product website. It used to report the version of the MCP SDK it is built on.
- The `snaplii_submit_api_key` description no longer says that every host hides it from the model and rejects model calls. Only hosts that support app-only tools hide it, so the description now tells the model not to call it and to use `snaplii_connect` instead.

## [0.20.1] — 2026-10-18

### Added
- **`snaplii_connect` accepts a host-supplied key.** When the host starts the MCP server with `SNAPLII_API_KEY` set (a Cursor plugin variable, for example), `snaplii_connect` logs in with it and returns `authenticated` with `key_source=host_variable`, so no card or terminal prompt appears. An empty value or an unexpanded `${...}` placeholder is ignored. A rejected key is reported with a hint to fix it in the host's plugin settings; the key itself is never echoed.

### Changed
- **`snaplii_connect` sends a URL-mode elicitation only to clients that declare it.** Under MCP 2025-11-25 a client lists the elicitation modes it supports, and a bare `elicitation` capability means form mode only. The MCP server now routes to the hosted connect page only when the client declares `elicitation.url`; clients that declare form mode only, or a bare capability, get the terminal `snaplii init` instruction instead of a request they would reject. Hosts that render the secure card are unaffected.
- The secure connect card identifies itself to the host with MCP Apps protocol version `2026-01-26`, the published extension version.
- The `snaplii_browse_tags` tool description no longer asks the agent to filter brands by flag emoji in their names. The gateway already filters the catalog to the account's country, and the skills say not to rely on those flags; the two texts now agree.

## [0.20.0] — 2026-10-17

### Added
- **`scripts/install.py`, an installer for agents.** One standard-library script (Python 3.8+) installs `snaplii-cli` and `snaplii-mcp` into `~/.snaplii-env`, fetches CPython 3.12 with uv when needed, verifies the CLI and the MCP handshake against an isolated configuration, and prints a JSON report whose `next_steps` carry the exact skill-install and MCP-registration commands per host. Re-running it is the update path. Release steps: after each PyPI release run `SNAPLII_INSTALLER_LIVE=1 pytest tests/test_installer_live.py` (both variants) before announcing.
- CI runs Test and Build on pull requests and provides CPython 3.8 for the installer's compatibility test; publishing stays tag-gated.

### Changed
- **A terminal login without a keychain asks first.** When no OS keychain is usable and file storage is not enabled, `snaplii init` in a terminal asks, before the key is typed, whether this and future sessions may be kept in the owner-only config file. Yes saves `allow_insecure_mode: true` and continues to the key prompt; no stops with `no_persistent_storage` before any key is entered. Piped input, Muse and the MCP server behave as before, and `snaplii config clear` removes the saved choice.
- **The gateway signed in to becomes the default.** A successful `init` with `--base-url` or `SNAPLII_BASE_URL` saves that gateway, including any path prefix, in the same write as the session, so later commands and an MCP server sharing the configuration reach the same session without the flag. `SNAPLII_BASE_URL` still overrides the saved value.
- Both skills: when CLI authentication is needed, the agent's first request to the user gives the exact `snaplii init` command for their own terminal and does not ask for the key in the chat or in a file; the skills mention the keychain question.
- **Agents judge confirmation from stated facts.** The README, both skills, the MCP server instructions and tool descriptions, the CLI help, the Claude Desktop instructions and the plugin README state facts the agent judges by (prepaid balance, daily limit, revocable key, a sent bill cannot be undone, a transfer can be cancelled for about 5 minutes) instead of telling it when to ask the user for confirmation. The autopilot flow still confirms the final merchant order. `openapi.yaml`'s `bill_pay_confirmation` rule became `bill_pay_irreversible`.
- **README rewritten for agents first.** Capabilities by country and key scope, how the skill, MCP and CLI fit together, a generic Agent Skills install (`npx skills add`) with per-agent directories, both skills, and the Muse and Instinct paths come first; the product background moved to the end.
- The `snaplii_autopilot` MCP prompt no longer asks the user for a region; the account country is fixed at login.
- **`quote` and `purchase` verify the `item_id` before any request.** The CLI and the MCP server read the brand from the catalog and send nothing unless the card is verified. They refuse an `item_id` that is not exactly `{cardBrandId}-{cardTemplateId}`, a brand the catalog does not have, and a template that is not a card of that brand with `invalid_item_id`; when the catalog cannot be read they refuse with `item_check_unavailable`. All of them carry `outcome: not_sent`. `invalid_item_id` and `amount_out_of_range` carry a `retry_hint` telling the agent to rethink the parameters from `browse brand` and retry once, never with the same values; if the corrected attempt is refused again, the agent stops and tells the user which brand and amount could not be bought. `item_check_unavailable` tells it to repeat the same command once, then stop and report. A gateway `MCAP2107` (the gateway rejected the `item_id`) gets the rethink hint at any HTTP status: it says nothing was bought, so even a 5xx carrying it is not an unknown outcome. `quote` output leads with the verified card's `brand_name`, and both skills, the MCP server instructions and the tool descriptions tell the agent to check it before purchasing: a different brand gets one corrected retry, and an absent name means relying on the brand it browsed.
- **Gateway requests name the official client.** The CLI and the MCP server send `X-Snaplii-Client: snaplii-cli/<version> (<cli|mcp>)` on every gateway request, so the gateway can tell the official clients' traffic from any other caller. It is telemetry only: anyone can send the header, so it must never gate access. The Muse vault login request is unchanged.
- **`openapi.yaml` brought to 0.19.0 as the contract for Snaplii's own CLI and MCP server.** It documents the hosted-connect token endpoint (`/v2/auth/elicit/{eid}/token`), tells AI agents not to call the API directly but to use the Agent Skill with the CLI or the MCP server, and lists the rules those clients apply machine-readably under `info.x-agent-rules`; implementation notes and fields agents must not use are gone from the public contract. The README no longer covers the REST API. Tests keep the spec's version equal to the packages', every gateway path the clients call documented, the rule list complete, and internal notes out; `pyyaml` joins the CLI's dev extras for them.
- **The gift-card `item_id` format is now a stated rule everywhere an agent buys a card.** Both skills, the MCP server instructions, the `snaplii_quote` and `snaplii_purchase` parameter descriptions, the autopilot prompt, the CLI `--item-id` help and both READMEs say: exactly `{cardBrandId}-{cardTemplateId}`, copied verbatim from `browse brand`'s `denominations`, the same value for quote and purchase, never one ID alone or an assembled one. A test keeps each surface carrying the rule.
- When no card or hosted page is available, the MCP server offers the user's own terminal first and keeps pasting the key in chat as a working option; when its session lives only in memory, it offers pasting alone. The `snaplii_init` description states the key's limits instead of calling it safe to accept.
- **Snaplii works from any directory after the installer.** The installer's Claude Code registration uses `--scope user`, and its skill step installs with `-g`, so neither is tied to the directory it ran in or writes into a project. The README's Claude Code and skill commands match.
- The `next_action` login command names the CLI by its absolute path when `snaplii` on PATH is not the same CLI, as with the installer's `~/.snaplii-env`.
- The `snaplii-cli` skill looks for the CLI in `~/.snaplii-env` first, installs it with the README's installer, and sends updates of that environment through the installer; the autopilot skill names the same path.
- README: an Uninstall section, every installer flag, session expiry and keeping the key, and which insecure-storage setting reaches an MCP server. The manual Python upgrade for Mac is gone because the installer fetches Python itself.
- **Install all three from one release tag.** The README's install now clones a release tag, installs the skills from that clone, and runs the clone's installer with `--source`, so the skill, the CLI and the MCP server come from the same commit; the README names the tag of the current version. The installer resolves `--source` to an absolute path, and its `install_skill` step names the clone, or, when it installed from PyPI, the tag of the installed CLI. The update path is the same with the new tag.
- **The installer knows Muse.** `--host muse` is accepted, and a detected or named Muse gets the CLI only, with an `install_skill` step that leaves skill installation to Muse and no MCP registration step.
- **README install section tightened for any Agent-Skills agent.** It explains `-a` (always pass it; copy the folders for an agent the `skills` installer does not know) and `--host` (leave it out for other agents; `--cli-only` without MCP), says which report steps to skip, gives a check an agent can run instead of asking "What can Snaplii do?", registers the MCP server before connecting, points every MCP host example at the installed `snaplii-mcp`, and folds the duplicated rule and session text into shorter sections.
- **One release is the only install route, with one ordered finish.** The README drops the other install routes (the no-clone skill command, ClawHub, pipx and pip, and running the clone's `server.py`) and the troubleshooting that only they needed. It says how to branch before the example, how to find a skills directory without guessing, and installs Muse's skill from the clone. It verifies after registration, and connects only when the user asks to connect or gives a Snaplii task, or on a first install in Muse. Updating runs the new release's installer first and closes the host only on `files_in_use`. The installer matches: OpenClaw's skill step uses the same clone or tag, Muse's names the clone, and the `connect`, `reload_host` and `update` steps say the same as the README.

### Security
- **Sign-in goes only to the Snaplii gateways.** `snaplii init`, `snaplii_init`, the secure card and the connect flows send an API key or a connect ID only to production `https://aipayment.snaplii.com` or staging `https://aipay.stage.snaplii.com`, and refuse any other gateway before a key is typed. A connect page set with `SNAPLII_ELICIT_URL` or `elicit_url` must be on the gateway's own address.
- The terminal prompt and the secure card name the gateway the key goes to, and the hosted-page request names its host.
- A session saved without its gateway, as releases before 0.17 did, is no longer reused; sign in once more.
- The secure card ignores messages from windows other than its host and clears the key field after a failed submit.

---

### Fixed
- **A login sends only a Snaplii key.** `snaplii init` and the MCP login refuse anything that is not `snp_sk_live_` plus 32 letters and digits (the gateway's own format) before any request, so a vault reference, surrogate or hash is never sent; the refusal never echoes the value.
- **Muse is sent back to the key it holds.** In Muse, a raw-key login whose value is not a Snaplii key, or that Snaplii rejects, answers `auth_required` with `next_action` `snaplii init --vault-auth` and tells the agent not to type, rebuild or copy a key; the Muse instruction in both skills, the README and a new `openapi.yaml` rule (`muse_stored_key_only`) say the same.
- **Only the gateway's own refusal means the key is invalid.** A 401/403 that did not come from the Snaplii gateway (a proxy, a host's credential layer, a wrong address) now reports `auth_response_invalid` / `auth_rejected_unverified` and stops, instead of telling the agent to replace a key that was never checked.
- **`snaplii purchase` takes the quote's options.** `--voucher`, `--cashback` and `--voucher-id` are forwarded, and a quote with a voucher ID now uses that voucher (`voucherOption=USE`) as the purchase does, so the charge matches the quote.
- **A transfer keeps its idempotency key on any lost connection.** A reset connection or broken response after sending is reported like a timeout (`CLIENT_TRANSPORT_ERROR`, same-key retry only) instead of an uncaught error. An unreadable reply to a transfer request, or a create reply with no transfer in it, is reported the same way (`CLIENT_UNREADABLE_RESPONSE`).
- **An unclear purchase is checked before buying again.** A purchase or bill payment that ends in a 5xx, with or without an error code (except `MCAP2107`, a rejected item ID), or in a reply that cannot be read, or carries no result (`null`, a list, an empty object, a non-string code, an error that gives neither a code nor a message), at any status, now returns `"outcome": "indeterminate"`, its `status_code` and a hint not to pay again until the outcome is known, instead of "try again" or a success. The skill, the `snaplii_purchase` description and the plugin README point such an outcome at the owned-card list first, since a purchase is not idempotent. Every gateway error now carries `status_code`. The skill's advice for `MACP6005` checks `outcome` first instead of suggesting a retry.
- **Both skills say how to install their CLI.** A skill installed on its own, for example from ClawHub, has no installer beside it; the snaplii-cli Prerequisites and the autopilot Requirements now give the release clone and installer commands at the matching tag.
- **Plugin README matches the plugin.** It no longer pins `snaplii-cli==0.13.2` or tells agents to pass the user's key to `snaplii_init`; it states that the plugin runs `uvx snaplii-mcp` and connects with `snaplii_connect`.
- **A connect page finished late is not lost.** After `snaplii_connect` reports `pending`, calling it again within 2 minutes collects the key the user submitted on that page, and otherwise reopens the same page instead of starting a new connection. While that page is open, the `pending` answer never offers pasting the key or a terminal login.
- **`snaplii_giftcard_list` pages.** It takes `page` and `page_size` like `snaplii giftcard list`, and says that a card missing from one page does not show that a purchase failed.
- `snaplii_balance` reads a balance returned at the top level as well as under `data`, as the CLI does.
- Reads and hosted-page polling report a structured connection error on any transport failure, such as a read timeout, instead of a traceback or `unexpected_error`.
- **A connect that cannot reach Snaplii says so.** When no poll of the hosted page reaches Snaplii, `snaplii_connect` answers `unreachable` instead of `pending`, keeps the open page or the Instinct `eid` to collect from on the next call, and does not ask for the key again.
- **The secure card comes first.** When `snaplii_connect` requests the secure card, it tells the agent to wait for the user to enter the key there and not to ask for it in chat; the terminal and chat options apply only if the user says no card appeared.
- **One failure to open the secure page is retried first.** When the hosted page fails to open for a reason other than the client not supporting it, `snaplii_connect` asks for one more try on the same page and not to ask for the key in chat; the terminal and chat options follow only after a second failure. A connection that completes clears that count, and only an explicit "not supported" answer counts as a client without the page.
- **The terminal option names the installed CLI and this gateway.** When the MCP server offers a terminal login, the command is the CLI's own path (the installer keeps its environment off PATH) with `--base-url` for the gateway the server uses, so the session lands where the server looks for it. On Windows it is a PowerShell command, quoted the way the installer's commands are.
- **The secure card waits for a slow login.** The card waits up to 45 seconds for the key submission, longer than a gateway request can take, so a login that succeeds slowly is no longer reported as a failure that invites a second entry.
- **Cashback figures agree.** `snaplii smart cashback` and `snaplii_cashback_calc` read a card's cashback the way browsing does (`discount`, else `regularDiscount`), and the MCP calculator accepts brand detail given directly or wrapped in `data`.
- `snaplii smart dashboard` and `snaplii_dashboard` count every owned card, page by page, instead of the first 100.
- `snaplii update` on a prerelease says to repeat the README's install commands with the new release tag.
- A plain 403 tells the CLI user to check the API key's permissions, as MCP already did, instead of to run `snaplii init`.
- **The key never goes through the agent's shell.** Both skills say that raw-key CLI login is the user's own terminal and that the agent never passes the key through its shell tool, stdin, a heredoc, an environment variable or a command argument.

## [0.19.0] — 2026-10-08

### Added
- **Instinct support.** When an environment variable whose name starts with `INSTINCT_` is present and Muse is not detected, Snaplii treats the host as Instinct and runs only through the MCP tools. `snaplii_connect` returns a connect link; the agent opens it in its cloud browser, has the Instinct vault fill the stored API key, clicks Connect, and calls `snaplii_connect` again with the one-time `eid` so the MCP server takes the session token. The key never passes through the chat, the model, or the MCP process. The production gateway uses the vault entry `Snaplii API Key`; other gateways append their host.
- **Connect right after installation in Instinct.** The README's Instinct section and the MCP server instructions tell the agent to connect as soon as the MCP server is registered, and to reconnect on the next Snaplii request once the session is gone.

### Changed
- **CLI and raw-key tools are disabled in Instinct.** The CLI only serves `help`, `update`, `--version`, and `config`; other commands point to `snaplii_connect`. `snaplii_init` and the card submit tool are hidden there and refuse API keys if called anyway, and `snaplii_connect` shows no card.
- **Diagnostics name the Instinct signal.** `snaplii config show`, `snaplii_config_show`, and `snaplii config doctor` list the matching `INSTINCT_` variable names, never their values.

---

## [0.18.0] — 2026-10-01

### Added
- **Muse app version notice.** In Muse, `snaplii config show` adds a `muse_app_update` field when the Muse app is older than 9.0.0.23.178, with an instruction the skills' authentication gate defers to: suggest updating the app once per conversation, without mentioning version numbers. The version comes only from `app_version` in Muse's `JARVIS_TRACE_CONTEXT`; the rest of that context, which includes conversation text, is never output.

---

## [0.17.0] — 2026-09-27

### Added
- **Muse secure credential store integration.** In Muse, Snaplii guides the agent to open Muse's secure API-key dialog, explains how to create a key in the Snaplii app, and initializes a session before any Snaplii business operation. Existing credentials and valid sessions are reused.
- **Connect during first skill installation in Muse.** When Muse installs the Snaplii skill at the user's request, it also connects the account unless the user asks to connect later. Installation finishes after connection, without querying balances or making payments. Updates, reinstalls, and non-Muse hosts do not trigger this installation-time flow.
- **Authentication diagnostics.** `snaplii config doctor` and structured next actions help agents identify missing, expired, or rejected sessions and guide users through recovery.

### Changed
- **Session caching in Muse works without a system keychain.** Recognized Muse environments automatically cache session tokens in an owner-only configuration file; API keys remain in Muse's secure credential store. Other environments retain their existing storage choices.
- **Consistent CLI, MCP, and skill authentication guidance.** Agents check `has_valid_token` before proceeding. Secure-input cancellation stops the current connection attempt; when secure input is unavailable, the original login method remains available through an explicitly chosen fallback.
- **Matched local candidate bundles.** CLI, MCP, and skill candidates can be installed together with checksum verification. Prerelease installs do not replace themselves through the stable update channel.

### Fixed
- **MCP reauthentication without a keychain.** Memory-backed sessions recover inside the MCP process instead of sending users to a separate CLI process that cannot refresh that session.
- **Gateway configuration and session safety.** Configured gateway path prefixes are preserved, sessions are bound to their login context, and concurrent configuration updates no longer overwrite newer session state.
- **Transfer recovery information.** Authentication rejection preserves the transfer's idempotency key even when the local session cache cannot be updated.
- **CLI and package version consistency.** CLI and MCP distributions now use `0.17.0`, and MCP requires `snaplii-cli>=0.17.0`.

---

## [0.16.0] — 2026-09-23

### Added
- **Secure Vault authentication.** `snaplii init --vault-auth --agent-id <id>` exchanges the API key stored as `custom.snaplii` through the vault's Authorization-header helper. The process handles a credential surrogate instead of the raw API key. Subsequent logins can reuse the stored agent ID; `SNAPLII_VAULT_HELPER_PATH` configures the helper directory.
- **OpenAPI 3.1 specification.** `openapi.yaml` documents 19 gateway HTTP operations for API-key authentication, catalog browsing, owned gift cards, balance, checkout, bill payments, and P2P transfers. Includes request schemas, partial response schemas, examples, and transfer idempotency guidance.

### Fixed
- **Vault login error handling.** Vault login uses the existing token validation and business-error messages, reports transport and helper failures through the CLI's structured errors, and restores the Python import path after loading the helper. Failed authentication does not cache a token or persist the agent ID.
- **Package version consistency.** The CLI's `__version__` now matches its package metadata; the MCP package requires `snaplii-cli>=0.16.0`.

---

## [0.15.0] — 2026-09-02

### Added
- **P2P transfers — send Snaplii Cash to a phone number.** Backed by the gateway's `/v2/transfers` endpoints, with a 5-minute undo window before auto-send. CLI: `snaplii transfer create/cancel/finish/status/list`, where `status --wait` polls every 3s until FINISHED/CANCELLED/FAILED. MCP: `snaplii_transfer_*` tools plus P2P server instructions (**26 tools total**). Every request carries a UUID `Idempotency-Key` that is echoed back so a retry reuses the same key, and client-side timeouts map to a retryable `CLIENT_TIMEOUT`. Responses are decorated with `cross_currency_notice` (a recipient in another country receives a different amount/currency) and a human-readable `fail_message` for every documented `fail_reason`. The skill's Step 7 flow asks for the phone number when missing, discloses cross-currency and lets the user keep or cancel, finishes only on an explicit "send now", and polls status after `finish`/`auto_finish_at`.

### Changed
- **`snaplii-mcp` now requires `snaplii-cli>=0.15.0`.** The server imports `snaplii.commands.transfer`, which only exists from 0.15.0; the old `>=0.12.1` floor would have let a resolver pair the new server with a CLI that has no transfer module, failing at import.

### Fixed
- **`snaplii init` no longer reports success on a failed login.** A 2xx `/v2/auth/token` response with no `access_token` is a failed login, not a success. It now raises `GatewayApiError` carrying the body's real reason (`rspMsgInf` / `message` / plain-text raw) instead of printing "authenticated" with nothing cached.
- **Readable transfer validation errors.** `TransferApiError` reads per-field validation messages, so a rejected field reads as "amount: amount must be …" rather than "Transfer request failed (HTTP 400)".
- **Retry hints only where a retry is safe.** Only indeterminate outcomes (client timeout, `TRANSFER_INDETERMINATE`, `CONCURRENT_DUPLICATE`, `UPSTREAM_ERROR`, 5xx) get the same-key retry hint. `QUOTE_EXPIRED` now says to create again with a fresh key per the API spec, and terminal 4xx such as `INSUFFICIENT_BALANCE` get no hint at all.
- **Source and editable installs of `snaplii-cli` work again.** hatchling >= 1.32 rejects a readme path outside the project directory, so `readme = {file = "../README.md"}` broke `pip install -e ./snaplii-cli` and `uvx --from ./snaplii-cli`; older hatchling built an sdist with a `snaplii_cli-X/../README.md` member that pip refuses to extract. A CLI-focused `snaplii-cli/README.md` is now in-tree and the sdist carries it with no path traversal. PyPI wheel installs were unaffected either way.
- **Pin `mcp>=1.0,<2`.** mcp 2.x dropped the `list_tools`/`call_tool` decorators from `mcp.server.Server`, so `server.py` died at import with an `AttributeError` and the MCP server could not start on a clean install.
- **Two skill-instruction corrections.** Step 7 rule 5 told agents to confirm an auto-send with `transfer status --wait`, but `--timeout` defaults to 120s against a ~5-minute undo window, so that call always returned `wait_timed_out`; `--timeout` is now documented and a non-terminal return is called out as normal. Step 1 matched the whole `config show` output against `{}` to detect an unconfigured CLI, but a fresh machine now returns `{"credential_storage": ...}`, so the check never fired — it keys on a missing `agent_id` instead. The CLI's 120s default is deliberately unchanged: it is correct when polling after `auto_finish_at`, and raising it would block every caller for 5+ minutes.

---

## [0.14.1] — 2026-06-23

### Fixed
- **Reject gift-card amounts outside the brand's denomination range.** The app blocks an out-of-range amount in its UI, and the agent path (CLI/MCP) now does too. `snaplii_quote` / `snaplii_purchase` and `snaplii quote` / `snaplii purchase` now validate `price` against the card's `faceValueRules` (VARIABLE → `priceStart ≤ price ≤ priceEnd`, FIXED → `price == priceStart`) before quoting or charging, and reject it with a clear message. The guard fails open if the catalog can't be read, so the server stays the final authority.

### Changed
- **Connect routing is purely capability-based.** Dropped the Codex client-name allowlist added in 0.14.0: some Codex terminal sessions share Codex Desktop's client name but can't render cards, so name-based routing would have hidden the URL-mode path. Card hosts are detected positively from advertised capabilities, so falling through to terminal `snaplii init` stays safe.
- **Neutral connect copy.** The connect fallback presents the available paths as equal options and instructs the model not to label either as more/less secure, private, or recommended.

---

## [0.14.0] — 2026-06-19

### Added
- **Off-model API-key entry.** `snaplii_connect` opens a secure MCP Apps card (sandboxed iframe) where the user types the key; it reaches the server via an app-only `snaplii_submit_api_key` tool and never enters the chat/model context. Hosts that can't render the card fall back to `snaplii init` (terminal, still off-model); the key is never accepted in plain chat. (Brings the MCP server to **21 tools**.)
- **Capability-routed connect.** `snaplii_connect` picks the connect channel from the client's advertised capabilities: card hosts (Claude Desktop, VS Code, ChatGPT, Codex) render the secure card; URL-mode hosts get a hosted `/connect` page (key entered off the model **and** off the client, token claimed via a one-time id); terminal-only hosts (Claude Code) fall back to `snaplii init`. A small client-name allowlist routes Codex — which renders the card but doesn't advertise the UI capability — to the card instead of also firing a redundant URL page. Hosts that drop a downward iframe resize (Codex) get a filled "Connected" panel instead of a slim bar over dead space.
- **Already-connected guard.** `snaplii_connect` returns `already_connected` (no reconnect) when a valid token is already cached, and the card self-checks on (re)load — so revisiting an old conversation shows the connected state instead of re-prompting for a key.
- **One-time consent notice.** On successful connect the result carries a generic notice that purchases run within the app-set daily limit with no per-transaction confirmation.

### Changed
- **Smooth, zero-confirmation flow.** Removed the per-transaction confirmation: `snaplii_purchase` / `snaplii_billpay_pay` no longer require a `confirmation_token`, and the CLI no longer prompts before charging (`--yes` removed). Consent is front-loaded into the per-key daily limit set in the app (prepaid balance + scoped, revocable key), which the gateway enforces server-side. `snaplii_purchase` accepts `voucher_option` / `cashback_option` / `specified_voucher` directly so the charge matches the quote.
- **Charges are sent exactly once (no auto-retry).** On an ambiguous bill-pay failure, poll `billpay result` by `paymentNo` before retrying instead of re-paying.
- **Region read from the account, never asked.** `snaplii_browse_tags` now surfaces the account country (`account_country`) and `snaplii_balance` labels currency from the stored country, so the agent filters by region without asking — the country cached at login is authoritative, and a wrong `country` argument is ignored. (Extends 0.13.3.)
- **Non-blocking update check.** The PyPI version check no longer sits in the tool-call path: it reads the cache only and refreshes in a background thread, so the first tool call after a restart never waits on PyPI.

### Security
- **No plaintext token on disk by default.** When no OS keyring is available the access token is held in process memory; writing it to `~/.snaplii/config.json` requires explicit opt-in, and `clear()` purges the in-memory copy.

---

## [0.13.3] — 2026-06-16

### Changed
- **Region is now automatic — `--prov` / `locationProv` removed from `browse`, `purchase`, and `billpay pay`.** The account's country is fixed at login and enforced server-side, so the catalog is already scoped to the user and `locationProv` is no longer sent. `purchase` / `billpay pay` no longer accept `--prov` (it was previously required on `purchase`); `browse tags` takes only `--channel`. MCP tools, skills, plugin README, and README updated to drop the region parameter and to read the user's country from `snaplii config show` instead of asking.

### Removed
- **Dead `card_brands` command module** removed from the CLI (no longer registered or referenced).

---

## [0.13.2] — 2026-06-09

### Fixed
- **Balance currency is no longer hardcoded to CAD.** `snaplii balance` / `snaplii_balance` previously labeled every balance `CAD`, which is wrong for US users. Snaplii Cash is held in the account's local currency, so the label now follows the user's country: pass `--country CA|US` (CLI) or `country` (MCP) → `CA=CAD`, `US=USD`. When no country is given, the currency is omitted (with a note) instead of asserting CAD. Tool/skill/instruction docs updated to pass the country and never assume CAD.

---

## [0.13.1] — 2026-06-05

### Fixed
- **Purchases always pay with prepaid Snaplii Cash.** The payment method is no longer a choice: every purchase uses `SNAPLII_CREDIT`, which draws from the prepaid Snaplii Cash balance.
  - **MCP:** removed the `payment_method` parameter from `snaplii_purchase`; the handler now always uses `SNAPLII_CREDIT` (ignores any stray arg).
  - **CLI:** removed `--payment-method` / `--payment-token` from `purchase` and `--payment-method` from `quote`; both always use `SNAPLII_CREDIT`.
  - Skill + plugin docs updated to stop presenting a payment-method knob.

---

## [0.13.0] — 2026-06-04

### Added
- **Balance query (`snaplii balance` / `snaplii_balance`).** Read the user's real, current spendable Snaplii Cash balance — the same pool that pays for gift cards and bills. Reverses the previous "there is no balance query, never state it" rule now that a real endpoint exists. The recommended purchase flow is now **balance → quote → confirm → buy**: check the balance first to tell the user up front whether an order is affordable, with the quote's `you_pay` still the hard safety net for a specific order.
  - Gateway: new `GET /v2/balance`.
  - CLI: `snaplii balance`. MCP: `snaplii_balance` tool (19 tools total).

### Changed
- Server instructions, autopilot prompt, Claude Desktop project instructions, and all skills updated: the agent now **queries** the balance via the tool instead of refusing to report it — but still never guesses or fabricates a number, and says so if the query fails.

> Requires the gateway deploy that ships `GET /v2/balance`. Claude Desktop users: update (`uvx snaplii-mcp` re-resolves on restart, or update the ClawHub plugin) to get the `snaplii_balance` tool.

---

## [0.12.1] — 2026-06-02

### Fixed
- **`No module named 'httpcore'` on init.** Some environments installed httpx without its httpcore dependency, crashing the MCP server's login. `httpcore` is now an explicit dependency, and the client fails early with an actionable "reinstall / restart the connector" message instead of a cryptic crash. Existing users: update (`pip install -U snaplii-mcp` or restart the ClawHub plugin so uvx re-resolves).

---

## [0.12.0] — 2026-06-02

### Added
- **Exact denominations (no hallucinated amounts).** `snaplii_browse_brand` / `snaplii browse brand` now return a structured `denominations` list — FIXED cards show `amount`, VARIABLE cards show the real `min`/`max` straight from the gateway. Instructions tell the agent to use these and never invent a range (fixes wrong "minimum amount" claims for custom-value cards).
- **One-command Claude Desktop setup** for cloned repos: `python3 scripts/setup_claude_desktop.py` merges the Snaplii MCP server into the Claude Desktop config (preserving other entries). Claude Desktop can't auto-discover a folder, so this does the registration.
- **Editable / git-clone aware updates.** The update reminder and `snaplii update` now detect an editable (`pip install -e` / clone) install via PEP 610 and tell the user to `git pull` instead of `pip install -U` (which would clobber the checkout).

### Changed
- Autopilot + instructions now require the agent to **explicitly confirm the delivery address** (read it back) before placing any delivery/shipping order — never assume a saved/default address.

---

## [0.11.1] — 2026-06-02

### Added
- **Update reminder on every MCP tool response.** When a newer `snaplii-mcp` is on PyPI, an `update_available` field is attached to every tool result (cached once per process, fail-silent) — so the agent surfaces the update no matter which tool it calls, not only on `snaplii_config_show`. Server instructions tell the agent to relay it. Note: end users update via PyPI/ClawHub, never `git` — this checks the actual distribution channel.

---

## [0.11.0] — 2026-06-02

### Added
- **Full-chain autopilot for Claude Desktop (and any browser-capable host).** New MCP `snaplii_autopilot` prompt (shows in the prompt/“+” menu) runs the end-to-end flow: buy a gift card → redeem the code → place the order on the merchant/delivery site, pausing for explicit confirmation before the final "Place Order". Falls back to handing over the code if no browser tool is present.
- Standalone **Snaplii Autopilot** ClawHub skill (`snaplii-autopilot`) for Claude Code / OpenClaw users with a browser tool.

### Changed
- MCP `snaplii_purchase` / `snaplii_giftcard_detail` descriptions now enable **conditional** browser chaining — if the host can control a browser, the agent may redeem + order (with confirmation); otherwise it hands over the code. (Replaces the blanket "never place orders" wording from 0.10.0, which was blocking Claude Desktop's built-in browser flow.)

---

## [0.10.0] — 2026-06-02

### Fixed
- **Payments no longer get refused as "high risk".** MCP tool descriptions and the skill now state the safety model up front — spending is from the user's prepaid Snaplii Cash balance (no card charged), the API key is scoped/revocable/spend-capped, and every purchase needs explicit confirmation — so the agent proceeds confidently after the user confirms instead of refusing.
- **Clear "no order placement" expectation.** The skill and `snaplii_purchase` / `snaplii_giftcard_detail` descriptions make explicit that Snaplii delivers a gift card + redemption code and does **not** place orders on delivery apps or drive a browser. After a purchase the agent hands over the code and how to redeem it in the merchant app (e.g. Uber Eats / DoorDash → Payment → Add Gift Card). This fixes confusing failures when users expected the agent to "order on Uber Eats".

---

## [0.9.1] — 2026-06-01

### Added
- **MCP update check.** `snaplii_config_show` now includes an `update_available` field when a newer `snaplii-mcp` is on PyPI, so the agent can prompt the user to update and restart (a long-running MCP server can't update itself). Same cached, fail-silent check as the CLI.

### Changed
- `version_check.check_for_update(store, package=...)` is now package-parameterized (one daily cache per package); MCP `config_show` hides internal `_`-prefixed fields

---

## [0.9.0] — 2026-06-01

### Added
- **Auto-update mechanism.** The CLI checks PyPI for a newer release (cached once per day, 2s timeout, fails silently) and prints an update notice to **stderr** — never polluting the JSON on stdout. New `snaplii update` command self-installs the latest version via pip. The skill instructs agents to run `snaplii update` when they see the notice.

### Fixed
- Agents must never state or guess the user's Snaplii Cash balance (there is no balance query) — skill + plugin now forbid reporting a balance and direct users to the app. A real balance endpoint is planned.

### Changed
- `config show` hides internal bookkeeping fields (e.g. the version-check cache)

---

## [0.8.0] — 2026-05-29

### Removed
- **API key management removed from CLI and MCP** — `snaplii apikey list/create/delete` and the `snaplii_apikey_*` MCP tools are gone. API keys are created, viewed, and revoked **only in the Snaplii app**. This is intentional: agents should never manage their own keys. (Breaking change for any scripts using `snaplii apikey`.)

### Fixed
- **Spending-limit and business errors now show the real cause.** The CLI surfaces the business error's own message (e.g. "you may have reached a spending limit") instead of a generic "temporarily unavailable".

### Changed
- CHANGELOG renamed from "AI Passport" to "Agent-to-Merchant Payments by Snaplii"

---

## [0.7.0] — 2026-05-26

### Added
- **Bill Pay** — pay utility bills, telecom, and more from Snaplii Cash, with the same vouchers and cashback as gift cards. New `snaplii billpay` commands: `payees`, `detail`, `history`, `save`, `vouchers`, `quote`, `pay`, `result`. 8 matching `snaplii_billpay_*` MCP tools.
- `snaplii-mcp` published to PyPI (depends on `snaplii-cli`), so the MCP server runs via `uvx snaplii-mcp` — no manual path setup.

### Changed
- Bill pay draws from prepaid Snaplii Cash (`SNAPLII_CREDIT`), not PayPal — keeps the agent-autonomous flow with no PayPal redirect when the balance covers the bill.

---

## [0.6.1] — 2026-05-19

### Fixed
- `snaplii init` reads the API key silently from a pipe (`echo key | snaplii init`) without a stray prompt in non-TTY environments
- CLI version now read from package metadata (was hardcoded, drifted out of sync)

---

## [0.6.0] — 2026-05-05

### Added
- **`snaplii quote`** — preview an order before buying: shows voucher discount, Snaplii Cash applied, and the actual amount you pay
- Auto-apply the best available voucher (`--voucher BEST_FIT`)
- Warning when Snaplii Cash doesn't fully cover an order (purchase blocked until topped up)

---

## [0.5.0] — 2026-04-29

### Security
- **API key is never stored.** It's read from hidden stdin input (never a CLI argument), used once to obtain a token, then discarded. Token expiry requires re-running `snaplii init`.
- `agent_id` auto-derived from the API key — no longer required on `init`

---

## [0.4.0] — 2026-04-28

### Security
- **API keys and access tokens now stored in system keychain** (macOS Keychain / Windows Credential Locker / Linux Secret Service) instead of plaintext `config.json`
- `config.json` only contains non-sensitive data (agent_id, base_url, token_expires_at)
- Graceful fallback to config file if keyring is not available (with warning)

### Fixed
- `MACP6005` error message: no longer assumes "insufficient balance" — now says "payment service error, may be temporary"
- `--prov` on purchase: now required (was defaulting to ON, failing for US users)
- `agent_id` confusion: README + MCP clarify it's user-defined, not system-provided

### Added
- `credential_storage` field in `config show` and `init` output — shows "system keychain" or "config file"
- `keyring>=25.0` dependency
- API key creation guide in README (download app → register → create key)

---

## [0.3.0] — 2026-04-26

### Security
- **[CRITICAL]** `snaplii init` no longer prints access_token in output
- **[CRITICAL]** `snaplii apikey create` masks key by default; use `--reveal` flag to show full key
- **[CRITICAL]** `snaplii apikey list` masks all key values (CLI + MCP)
- **[CRITICAL]** Non-localhost gateway connections now enforce HTTPS
- **[HIGH]** MCP `snaplii_config_show` masks `api_key` and strips `token_expires_at`
- **[HIGH]** MCP `snaplii_giftcard_detail` wraps response with `_sensitive` flag and security notice
- **[HIGH]** MCP `snaplii_apikey_create` never returns full key in conversation context
- **[MEDIUM]** Token refresh safety margin increased from 30s to 90s

### Fixed
- MCP server default URL now points to `aipayment.snaplii.com` (was `gateway.snaplii.com`, causing 404)
- MCP + CLI aligned: `payment_method` default `SNAPLII_CREDIT`, `prov` default `CA`
- Empty `error_code` bug: 502/401/404 and unknown errors now return meaningful messages
- Skill no longer has hardcoded user path (`/Users/cz/...`)
- Install path fixed: `pip install -e snaplii-cli/` (was `./cli`)

### Changed
- Default payment method: `SNAPLII_CASH` → `SNAPLII_CREDIT` (payment routing identifier)
- Default prov: `ON` → `CA` (country-level filter, not province)
- API key scope descriptions: `PAY_READ (view cards only)` / `PAY_WRITE (view + purchase)`

### Added
- Comprehensive Claude Desktop MCP setup guide in README (step-by-step with troubleshooting)
- Python 3.10+ installation guide for Mac users
- Partner's skill hardening: dynamic PATH resolution, prompt injection defense, error handling rules
- `--reveal` flag on `snaplii apikey create` for explicit key display

---

## [0.2.0] — 2026-04-24

### Added
- **Smart features**: `snaplii smart cashback` (calculate savings), `snaplii smart dashboard` (card inventory)
- **Purchase command**: `snaplii purchase --item-id CB...-CT... --price 50`
- **Browse commands**: `snaplii browse tags`, `snaplii browse brand --id CB...`
- **API key management**: `snaplii apikey list/create/delete`
- **MCP server**: 12 tools for Claude Desktop integration
- Error code translation: common Snaplii error codes mapped to English messages
- Region-aware filtering: agent asks user's country before showing brands

### Changed
- CLI connects to gateway (`aipayment.snaplii.com`) via `/v2/*` endpoints with JWT auth
- Sensitive card info (code, PIN) requires explicit user confirmation before display

---

## [0.1.0] — 2026-04-22

### Added
- Initial release
- `snaplii init` — authenticate with API key
- `snaplii config show/set` — manage configuration
- `snaplii giftcard list/detail` — view owned gift cards
- MCP server with basic tools
- Claude Code skill definition
- Claude Code skill definition

---

## Version History Summary

| Version | Date | Highlights |
|---------|------|------------|
| 0.21.0 | 2026-11-28 | Phone connection (`snaplii agent`): texted sign-in, Snaplii Cash top-ups, gift cards under the agent's daily limit |
| 0.19.0 | 2026-10-08 | Instinct support: MCP-only, vault-filled connect page |
| 0.18.0 | 2026-10-01 | Muse app update notice in `snaplii config show` |
| 0.17.0 | 2026-09-27 | Muse secure credential store and first-install connection; session caching and recovery |
| 0.16.0 | 2026-09-23 | Secure Vault authentication; OpenAPI specification for 19 gateway operations |
| 0.15.0 | 2026-09-02 | P2P transfers to a phone number (26 MCP tools); `mcp<2` pin |
| 0.14.1 | 2026-06-23 | Reject out-of-range gift-card amounts; capability-based connect |
| 0.14.0 | 2026-06-19 | Off-model API-key entry via MCP Apps card; zero-confirmation flow |
| 0.13.3 | 2026-06-16 | Region automatic — `--prov` / `locationProv` dropped |
| 0.13.2 | 2026-06-09 | Balance currency follows the account country, never hardcoded CAD |
| 0.13.1 | 2026-06-05 | Always `SNAPLII_CREDIT` — payment-method knob removed |
| 0.13.0 | 2026-06-04 | Balance query (`snaplii balance`); 19 MCP tools |
| 0.12.1 | 2026-06-02 | Fix `No module named 'httpcore'` — explicit dep + clear error |
| 0.12.0 | 2026-06-02 | Exact denominations, Claude Desktop setup script, editable-aware updates, address confirmation |
| 0.11.1 | 2026-06-02 | Update reminder attached to every MCP tool response |
| 0.11.0 | 2026-06-02 | Full-chain autopilot (MCP prompt) for Claude Desktop + browser hosts |
| 0.10.0 | 2026-06-02 | Safety framing so payments aren't refused; "no order placement" expectation |
| 0.9.1 | 2026-06-01 | MCP update check in config_show |
| 0.9.0 | 2026-06-01 | CLI auto-update mechanism, never-guess-balance rule |
| 0.8.0 | 2026-05-29 | Remove CLI/MCP API-key management, clearer spend-limit errors |
| 0.7.0 | 2026-05-26 | Bill Pay (utilities, telecom); snaplii-mcp on PyPI |
| 0.6.1 | 2026-05-19 | init pipe fix, version from package metadata |
| 0.6.0 | 2026-05-05 | `snaplii quote` — voucher/cashback preview |
| 0.5.0 | 2026-04-29 | API key never stored, agent-id auto-derived |
| 0.4.0 | 2026-04-28 | System keychain for secrets, user feedback fixes |
| 0.3.0 | 2026-04-26 | Security hardening, MCP fixes, user feedback |
| 0.2.0 | 2026-04-24 | Full purchase chain, smart features, MCP 12 tools |
| 0.1.0 | 2026-04-22 | Initial release |
