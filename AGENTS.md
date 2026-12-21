# tfyx agent guide

TrueFoundry AI Gateway checks that `tfy` lacks. Local use only; never in CI/CD.
Call: `tfyx <cmd> -e <env> --json` (in a source checkout: `uv run tfyx ...`). Read stdout only.

Exit: 0 ok · 1 finding (not a failure) · 2 error: stdout is `{"error":{"code","message","fix"}}`;
do what `fix` says. `fix` starting "user runs" = ask the user.

`complete:false` = partial data: `reason` (code) and `partial` (how to get all). Never report it as final.
`complete:true` is final; do not re-run to double-check. `--max-spans` caps spans, not calls (one call has several spans).
Check commands (routing, guardrails, policies, smoke) list only rows with issues; `hidden` counts the
rest, scalar counts give totals. `-a` shows all rows. Other commands: `--issues-only` does the same.
Shaping: `--summary` lists → row counts · `--fields a,b` keep these row keys · `--limit N` top N by
calls (`omitted` = dropped). Both `--summary`/`--fields` imply `--json`.
Time: `--since 30m|2h|7d`. Watch: `-w ACCOUNT` flags a provider account (default: config).

| cmd | input | JSON keys | exit 1 when |
|---|---|---|---|
| routing | | live,git,flagged,rows[model,routing,targets,flags,diff] | live≠git or targets watched |
| guardrails | `-g GROUP` | same,diffs,groups[group,guardrails[guardrail,type,threshold,categories,state]] | state≠same |
| policies | | configs_set,rules_same,flagged,configs[config,state,watched],rules[rule,state,diff] | watched ref or rule diff |
| smoke | `[NAMES]` | ok,rows[model,status,resolved,note] | call failed |
| traffic | `--since`=30m | spans_scanned,max_spans,via_vm_calls,direct_calls,stale_calls,via_vm[model,target,zone,calls],stale[],watched_callers[] | stale or watched traffic |
| callers | `-a ACCOUNT`, `--since`=7d | calls,direct_calls,unknown_calls,direct[],via_vm[],unknown[] (rows: caller,how,model,calls) | direct or unknown calls |
| usage | `-c SLUG` (bare: email or app name), `--since`=7d | requests,rows[type,asked_for,served_by,calls] | never |
| direct | `--since`=7d | requests,callers,rows[caller,model,calls] | never |
| logins | no `-e` | envs[env,saved,hours_left] | never |
| resave | `NAMES` (virtual model name), `--yes` | applied,rows[model,result] | skipped/failed |
| secret-group-delete | `--fqn TENANT:GROUP`, `--yes` | used_by,result | still used/failed |

WRITE (resave, secret-group-delete): without `--yes` = preview only. `dry run ok: UPDATE` = server
accepts it. Never add `--yes` unless the user asked. `smoke` makes real paid calls.
`diff` items: `target: priority live=1 git=2`, `target: only live`. `unknown` = parent span missing,
so direct or not cannot be told. Times UTC. `caller` = `type:slug`.
