The multi-expert fertility A/B's source (docs/multi_expert.md phase 5): the run rung's state files from
runs/pre_multi_expert_run, with the live policy (runs/pre_multi_expert: the distillation's teacher) as latest.*
and its noise caps (noise_cap.json), so every arm (teacher and students, which carry the teacher's log-std)
starts under the same caps.
