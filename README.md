# tfyx: extra commands for the TrueFoundry CLI

**Coding agents:** run `tfyx agent-guide` and read only that. It is the full usage guide.

> [!WARNING]
> **For local use only. Do not use it in CI/CD pipelines.**
> This is a new personal project. It has not had a security review and is not
> hardened. Use it at your own risk, and read the code before you run it against
> an environment you care about.

`tfy` applies manifests well, but some everyday AI Gateway questions need the web UI.
tfyx answers them from the terminal:

- Does what is live match git? (virtual model routing, guardrails, guardrail rules)
- Who is calling this provider account, directly or through a virtual model?
- Which zone is still serving old routing?
- Does every virtual model answer? (one tiny real call each)
- Does a model have a price, does the account discount reach it, and can it use `public_cost`?
- What did each call cost, and which target really served it?
- Does one provider model answer, without a virtual model in between?
- Re-save a resource that `tfy apply` skips because nothing changed.
- Delete a secret group nothing uses any more.

Read commands are safe. The two WRITE commands only preview unless you add `--yes`.

## Built for coding agents

tfyx is designed to be used by AI coding agents, including small models, with as few
tokens, tool calls and guesses as possible:

- **One short guide.** `tfyx agent-guide` prints [AGENTS.md](AGENTS.md) from the installed
  package: every command, flag and JSON key in about 1,200 tokens. `tfyx -h` points to it.
- **Ask only for what you need.** `--summary` (counts and totals only), `--fields a,b`
  (selected keys), `--limit N` (top N rows by calls). One-line JSON with `--json`.
- **Complete or not, said plainly.** Every JSON result has `complete`; when it is
  `false`, `partial` says why and how to get the full answer.
- **Errors an agent can act on.** Exit 2 prints `{"error":{"code","message","fix"}}`.
- **One way to say time.** `--since 30m`, `2h`, `7d` on every time-based command.
- **Safe by default.** Write commands preview unless given `--yes`.

[Measured with Haiku](docs/agent-eval.md): same tasks, old vs new interface.

## Security notes

- **Local only.** tfyx runs with your personal `tfy login` session, not a service
  account. In a pipeline, use `tfy` with a scoped API key instead.
- **Saved tokens.** Each run saves your access and refresh tokens in plain JSON under
  `~/.truefoundry/tfyx-logins/` (files only your user can read). Anyone with access to
  your user account can use them. Delete the folder when you no longer need it.
- **Write commands change live resources.** `resave` and `secret-group-delete` act on
  the tenant once you add `--yes`. Always run the preview first.
- **Real calls cost money.** `smoke` and `smoke-model` send real requests only with
  `--yes`; without it, they only print what would be sent.
- **Internal APIs.** tfyx calls the same HTTP endpoints as the TrueFoundry web UI and
  uses parts of the SDK that are not public. A TrueFoundry update can break it or change
  what a command does. It is tested only with `truefoundry==0.17.7`.
- **Output may contain personal data.** Caller names (user emails, account names)
  appear in the output. Take care where you paste or store it.

Found a security problem? Please open a GitHub issue without secrets in it, or
contact the maintainer through GitHub.

## Install

```bash
uv tool install git+https://github.com/odedyohanan/truefoundry-extended-cli   # or: uv tool install .
mkdir -p ~/.config/tfyx && cp config.example.yaml ~/.config/tfyx/config.yaml   # then edit it
tfy login --host https://<your-tenant>.truefoundry.cloud
```

Needs Python 3.11+ and [uv](https://docs.astral.sh/uv/). Tested with `truefoundry==0.17.7`.

## Logins for several environments

`tfy` holds one login at a time. Each tfyx run saves a copy of the current `tfy login`
under its env name in `~/.truefoundry/tfyx-logins/` (files only you can read). Later,
`-e <env>` uses that copy, so you can switch environments without logging in again.
Tokens are renewed with the refresh token when close to expiry. `tfyx logins` shows
what is saved. Delete the folder to forget all of them.

## Examples

```bash
tfyx logins
tfyx routing -e dev                           # live virtual models vs git
tfyx traffic -e prod --since 1h -w old-account # last hour of calls; flag one account
tfyx callers -e prod -a old-account --since 7d # who still uses it
tfyx usage -e prod -c my-service --summary     # totals only, as JSON
tfyx guardrails -e dev -g my-guardrail-group
tfyx smoke -e dev my-model                    # prints the request; add --yes to send it
tfyx catalog --provider openai --model gpt-5.5   # is public_cost available?
tfyx prices -e dev                            # model prices vs git, discount, missing prices
tfyx costs -e dev --since 1h --model my-account/my-model   # cost per call, served target
tfyx costs -e dev --since 1h --by-model       # totals per requested + served model
tfyx smoke-model -e dev my-account/my-model   # prints the request; add --yes to send it
tfyx resave -e dev my-model               # dry run; add --yes to apply
tfyx secret-group-delete -e dev --fqn my-tenant:old-group
```

Add `--json` to any command for machine-readable output. The old `-m MINUTES` and
`-d DAYS` flags still work; `--since` replaces them.

## Notes

- Uses the same HTTP APIs as the web UI: `provider-accounts`, `spans/query`, `apply`,
  `secret-groups`, `llm-gateway/config/*`, and the gateway's chat/embeddings endpoints.
- Trace queries are cut into 1-hour slices and fetched 8 at a time (`TFYX_WORKERS`),
  because the trace API pages are slow over long windows.
- `catalog`, `prices` and `costs` read TrueFoundry's public price list (`ai-models.json`). Your
  login is not sent there. Prices are the ones of the model's region (`region`, or
  `deployment_type` on Azure), else `*`. A Bedrock inference profile ARN is not a catalog name,
  so it shows as `NOT_IN_CATALOG`. `prices` works without a GitOps repo, live only.
- The account `discount_percent` applies to `public_cost` only, not to `per_1000_tokens`
  (measured on one tenant, not documented; `costs` shows what yours does). A manual price that already has the discount in it is recognised by
  comparing it with other providers' list price for the same model name.
- `costs` leaves the list cost empty, with the reason in `note`, where the billing rule is not
  verified: long-context tiers, 1-hour cache writes, image tokens. Traces do not split audio tokens.
- Deleting resources removed from git needs no tfyx:
  `tfy apply --dir <env dir> --diffs-only --sync --ref <commit before the change>` (try `--dry-run` first).

## Development

```bash
uv run pytest
```

Not affiliated with TrueFoundry. MIT license.
