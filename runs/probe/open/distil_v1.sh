#!/bin/bash
# The multi-expert migration's distillation (docs/multi_expert.md phase 3): the live policy (runs/pre_multi_expert)
# into four students sharing the states: xP (main), m (fresh LayerNorm MLP control), xF, xPC.
cd /f/godot/sumo-sim
export SUMO_EARLY_CUT=1 SUMO_GAIT_SET=torso_kp_jog=0.92 SUMO_GOTO_CAPTURE=1 SUMO_NOISE_FEET=3 SUMO_RISE_PACE=0.7 SUMO_RUN_HEAD=1.5,2.0 SUMO_RUN_TRACK_POW=3 SUMO_SELF_SEGS=1
.venv/Scripts/python.exe scripts/train.py --stage drills_advanced --run-name distil_v1 --steps 30000000 \
  --rehearse stand,shikiri_rise,stand_perturbed,walk_forward,walk_backward,strafe,walk_perturbed,crouch_walk,harder_perturbed,recover,run,goto_opponent,drills_simple \
  --rehearse-frac 0.75 \
  --dials hand_hold=1.0:-1.0,strength=0.8:1.0,style=1.0:0.3,shikiri=0.0:0.4,advance=0.3:0.5,still_press=1.0:0.5,dodge_touch=1.5:0.5,body=0.5:1.0 \
  --difficulty 0.8693 --difficulty-up 0 --difficulty-down 0 --no-best --allow-unimitated \
  --arch moe --experts 8 --expert-hidden 256,256 --expert-inputs P --mirror 1.0 \
  --distil-from runs/pre_multi_expert/latest.zip --distil-also "m:1:512-256-128:F;xF:8:256-256:F;xPC:8:256-256:PC" \
  --distil-beta 3e6,10e6 --distil-pool 1000000 --distil-grad-steps 12 \
  --n-envs 12 --n-steps 1024 --obs-window 1e7 --wrestler median --seed 11
echo "exit $?"
