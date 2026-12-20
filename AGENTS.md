# tfyx: agent guide

CLI for TrueFoundry AI Gateway checks that `tfy` lacks. Read this file only; the code is not needed to use it.
Local use only (personal login, not reviewed for security): never run it in CI/CD.

Run: `tfyx <cmd> -e <env> [flags]` (or `uv run tfyx ...` in this folder).
Add `--json` for one-line JSON (same fields as the table). Prefer `--json` when parsing.
Exit: `0` ok · `1` flagged/refused: a finding, not a failure (output says why) · `2` setup error (stderr says the fix).

Common flags: `-e/--env NAME` (required, from config) · `--host URL` (override) · `--json`.
`-w/--watch ACCOUNT` (repeatable) marks a provider account to flag. Default: config `watch:`; if that is empty, nothing is flagged as watched.
`-d DAYS` takes decimals: `-d 0.0834` = 2 h. `-m MIN` = minutes. Pick the flag that fits the window asked for.

| cmd | kind | extra input | output (JSON keys) | exit 1 when |
|---|---|---|---|---|
| `logins` | local | no `-e` | `envs[]: env,host,saved,expires,hours_left,tfy_cli` | never |
| `routing` | read, git | `-w`, `-a` all rows | `providers, watched_present, live, git, rows[]: model,routing,targets,flags` (rows = flagged only unless `-a`; empty = all match) | any flag |
| `traffic` | read | `-w`, `-m MIN`=30, `--max-spans`=20000 | `via_vm[], direct[], stale[], watched_last_call, watched_callers[]` (callers only for watched targets) | stale routing or watched traffic |
| `policies` | read, git* | `-w` | `configs[]: config,state,watched; accounts[]; rules[]: rule,state` | watched ref or rule diff |
| `guardrails` | read, git | `-g GROUP` (repeatable) | `groups[]: group,live,git,updated,guardrails[]: guardrail,type,threshold,operation,enforcing,categories,state` | diff from git |
| `callers` | read | `-a ACCOUNT` (req), `-d DAYS`=7, `--model NAME` (best for "who calls account X") | `calls, direct[], via_vm[]: caller,how,model,calls,last_call` | any direct caller |
| `usage` | read | `-c SLUG` (req; bare slug: email or virtual account name, no `type:` prefix), `-d DAYS`=7 | `requests, rows[]: type,asked_for,served_by,calls,last_call` | never |
| `direct` | read | `-d DAYS`=7 | `requests, callers, rows[]: caller,model,calls,last_call` | never |
| `smoke` | real calls | `[NAMES...]` (default all in git), `-w` | `rows[]: model,status,resolved,region,secs,candidates,note` | call failed or watched in routing |
| `resave` | WRITE, git | `NAMES...` (req), `--yes` | `applied, rows[]: model,result,at`; result `dry run ok: <ACTION>` = server would accept it (ACTION: UPDATE/CREATE) | skipped or failed |
| `secret-group-delete` | WRITE | `--fqn T:G` (req), `--yes` | `fqn,id,keys,used_by,result` | still referenced or failed |

Kinds: `git` = compares with manifests under `repo.dir` (config); `git*` = only if `repo.dir` is set.
WRITE commands change nothing without `--yes`; run once without it and show the preview first.
`smoke` sends one tiny real request per model (costs a few tokens).
Times are UTC. In output, `caller` is `<subjectType>:<slug>` (e.g. `user:a@b.com`, `virtualaccount:my-app`). Progress lines go to stderr; read stdout only. `traffic` row `routing="(no routing info)"` = virtual-model request span without routing attributes (e.g. failed attempt).

Setup errors (exit 2) and fixes:
- `no host for env` → add it under `envs:` in `~/.config/tfyx/config.yaml`.
- `no saved login` / `expired` → user runs `tfy login --host <host>` (interactive; ask the user).
- `set repo.dir` → command needs the git repo path in config.
