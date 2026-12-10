# The live policy before the multi-expert migration (2026-12-10 01:16)

Copied from `runs/_live/median_drills_advanced` when the ladder was stopped for the migration
(`docs/multi_expert.md`), at code commit tagged by branch `pre-multi-expert`. Ladder on drills_advanced,
difficulty in `difficulty.json`; switches it trained under in `switches.json` (SUMO_SELF_SEGS=1 had been
promoted by the `self_segs_cost` A/B and was 1 chunk into its 4-chunk probation, never judged).

To resume the old ladder: `git switch pre-multi-expert`, copy this folder's files back to
`runs/_live/median_drills_advanced/`, `switches.json` to `runs/ab_queue/switches.json`, start the ladder.
`runs/pre_multi_expert_run/` is the run rung's policy (v16, self_segs rescaled) that the run A/Bs started from.
