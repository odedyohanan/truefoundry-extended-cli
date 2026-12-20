# tfyx: extra commands for the TrueFoundry CLI

`tfy` applies manifests well, but some everyday AI Gateway questions need the web UI.
tfyx answers them from the terminal:

- Does what is live match git? (virtual model routing, guardrails, guardrail rules)
- Who is calling this provider account, directly or through a virtual model?
- Which zone is still serving old routing?
- Does every virtual model answer? (one tiny real call each)
- Re-save a resource that `tfy apply` skips because nothing changed.
- Delete a secret group nothing uses any more.

Read commands are safe. The two WRITE commands only preview unless you add `--yes`.
For agents and scripts: see [AGENTS.md](AGENTS.md) (one table, `--json` output).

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
tfyx routing -e dev                       # live virtual models vs git
tfyx traffic -e prod -m 60 -w old-account # last hour of calls; flag one account
tfyx callers -e prod -a old-account -d 7  # who still uses it
tfyx usage -e prod -c my-service
tfyx guardrails -e dev -g my-guardrail-group
tfyx smoke -e dev my-model
tfyx resave -e dev my-model               # dry run; add --yes to apply
tfyx secret-group-delete -e dev --fqn my-tenant:old-group
```

Add `--json` to any command for machine-readable output.

## Notes

- Uses the same HTTP APIs as the web UI: `provider-accounts`, `spans/query`, `apply`,
  `secret-groups`, `llm-gateway/config/*`, and the gateway's chat/embeddings endpoints.
- Trace queries are cut into 1-hour slices and fetched 8 at a time (`TFYX_WORKERS`),
  because the trace API pages are slow over long windows.
- Deleting resources removed from git needs no tfyx:
  `tfy apply --dir <env dir> --diffs-only --sync --ref <commit before the change>` (try `--dry-run` first).

## Development

```bash
uv run pytest
```

Not affiliated with TrueFoundry. MIT license.
