# tfyx agent guide

TrueFoundry AI Gateway checks that `tfy` lacks. Local use only; never in CI/CD.
Call: `tfyx <cmd> -e <env> --json` (in a source checkout: `uv run tfyx ...`). Read stdout only.

Exit: 0 ok · 1 finding (not a failure; see flags/diffs) · 2 error: stdout is
`{"error":{"code","message","fix"}}`; do what `fix` says. `fix` starting "user runs" = ask the user.

Every JSON result has `complete`. `false` = partial data, `partial` says why and how to get all.
Shaping (any command): `--summary` lists become their row counts · `--fields a,b` keep these row keys
· `--limit N` top N rows by calls (`omitted` = rows dropped). `--summary`/`--fields` imply `--json`.
Time: `--since 30m|2h|7d` (decimals ok). Watch: `-w ACCOUNT` flags a provider account (default: config).

| cmd | input | JSON keys | exit 1 when |
|---|---|---|---|
| routing | `-a` all rows (default: flagged only) | live,git,flagged,watched_present,rows[model,routing,targets,flags] | live≠git or targets watched |
| guardrails | `-g GROUP` | diffs,groups[group,guardrails[guardrail,type,threshold,categories,state]] | state≠same |
| policies | | flagged,configs[config,state,watched],rules[rule,state] | watched ref or rule diff |
| traffic | `--since`=30m, `--max-spans`=200000 | via_vm_calls,direct_calls,stale_calls,via_vm[model,target,zone,calls],stale[],watched_callers[] | stale or watched traffic |
| callers | `-a ACCOUNT`, `--since`=7d | calls,direct_calls,direct[],via_vm[caller,how,model,calls] | any direct caller |
| usage | `-c SLUG` (bare: email or app name), `--since`=7d | requests,rows[type,asked_for,served_by,calls] | never |
| direct | `--since`=7d | requests,callers,rows[caller,model,calls] | never |
| logins | no `-e` | envs[env,saved,hours_left] | never |
| resave | `NAMES` (virtual model name), `--yes` | applied,rows[model,result] | skipped/failed |
| secret-group-delete | `--fqn TENANT:GROUP`, `--yes` | used_by,result | still used/failed |
| smoke | `[NAMES]` | rows[model,status,resolved,note] | call failed |

WRITE (resave, secret-group-delete): without `--yes` = preview only, changes nothing.
`dry run ok: UPDATE` = server accepts it. Never add `--yes` unless the user asked.
`smoke` makes real paid calls. Times UTC. `caller` = `type:slug`.
