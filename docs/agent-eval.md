# Small-model evaluation: old vs new agent interface

Does the agent-first interface (`tfyx guide`, `--since`, `--summary`/`--fields`/`--limit`,
`complete`, JSON errors) make tfyx cheaper and more reliable for a small model?

## Method

- Model: Claude Haiku 5.5 as a fresh general-purpose coding agent. 2 runs per version.
- Same prompt for both versions. It names the tool and its folder, forbids reading
  source, `--yes` and `smoke`, and lists 8 tasks. It says nothing about saving tokens.
- Old = commit `d175dfb`. New = the commit that adds this file.
- Live read-only tenant, same day. Ground truth from running the commands directly.

Tasks: routing vs git · guardrails vs git · callers of an account in the last 3 h ·
one caller's requests in 12 h · virtual-model calls and stale routing in 1 h ·
virtual-model calls in 24 h and whether the number is complete · resave preview ·
an environment that is not configured.

## Results

| metric (mean of 2 runs) | old | new | change |
|---|---|---|---|
| tasks correct | 15/16 | 16/16 | +1 |
| tokens per run | 81,009 | 73,509 | −9% |
| tool calls per run | 13.0 | 12.0 | −8% |
| re-runs/corrections | 1 | 0 | −1 |
| duplicate checks (same check as text and as JSON) | 9 | 0 | −9 |
| wall time per run | 237 s | 145 s | −39% |
| cost per run (Haiku 5.5, $0.10–$0.50 per M tokens) | $0.008–$0.041 | $0.007–$0.037 | −9% |

Per run (tokens / tool calls / seconds / correct): old 80,222/14/211/8 and 81,796/12/263/7;
new 75,229/9/140/8 and 71,789/15/151/8. Cost is a range because the run totals do not
split input and output tokens.

## What made the difference

- **Completeness.** Old: a 24 h query silently hit the 20,000-span cap (only a stderr
  warning). One run noticed and re-ran; the other reported a lower bound (168 vs the
  true 619). New: the cap is 200,000 and every result says `complete`; both runs got
  619 in one call.
- **One clear way to call it.** Old: one run ran every check twice (text, then JSON),
  the other ran two checks twice. New guide says "`--json`, read stdout"; no duplicates.
- **`--since 3h`** replaced working out `-d 0.125`; no run had to convert units.
- **JSON errors** with a `fix`: both new runs reported the unknown env and the exact fix.
- The guide is 35% smaller (3,510 → 2,265 bytes) while covering more.

## What did not change much

- Tokens fell only 9%. Most of a run's tokens are the agent's own fixed overhead and
  the docs it reads (both versions read README and the guide), not tool output.
- The agents did not use `--summary`, `--fields` or `--limit` on their own: the outputs
  for these tasks were already small. They matter for large outputs (long windows,
  `routing -a`, busy tenants), which this task set did not stress.
- Tool calls vary more between runs than between versions (9 vs 15 in the new runs).
- 2 runs per version is a small sample; treat the numbers as direction, not precision.
