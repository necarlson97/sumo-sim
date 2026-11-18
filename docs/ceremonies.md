# Ceremonies: plan (not built)

Pre- and post-bout rituals, for filming. They have nothing to do with winning a
bout. They could be canned animations, but the point of the project is watching
a policy learn them, so they get trained like everything else.

## The list

| ritual | what it takes | how hard |
|---|---|---|
| stand neutral | what `stand` already does | easy |
| stand, arms behind back | a posture with the arms moved (`announcer_poses.gd` has `hands_behind`) | easy |
| bow | the centre of mass goes forward, so the pelvis has to go back (`announcer_poses.gd` has `bow`) | easy |
| smack the mawashi | arms only, standing; the hit is an impact event, so it can get sound/fx | easy |
| tegatana o kiru | three hand chops (left, right, centre), standing | easy |
| take the prize money | a reach plus a grip on a small prop (the envelopes on the gyoji's gunbai) | easy |
| chiri-chozu | squat, rub the hands, open the arms palms up | easy-moderate |
| salt throw | an arm swing; the grip action going 1 -> 0 is the release that starts the viewer's salt | easy-moderate |
| stand -> shikiri | the reverse of `shikiri_rise`, ending on `stages.shikiri_for`'s pose | moderate |
| **shiko** | one leg raised high to the side and held, then stamped down, by bodies of up to 285 kg. No rung so far has had a foot off the clay except through the gait | **hard** |

## Approach: one policy tracking motion clips

A hand-written reward for "a nice bow" tends to give a strange-looking bow.
Instead, every ritual is a **clip**: keyframes of what the policy already
controls (hand, foot and head targets, pelvis pitch, gaze, grip) in the heading
frame, scaled per body the way `shikiri_for` scales the shikiri pose.

- **Command** (a new block, in at the rung that first fills it, per
  `strategies.md` "When the inputs go in"): the clip's targets for now and for
  ~0.3-0.5 s ahead. Not a one-hot ritual id and a phase. So:
  - one policy does every ritual;
  - chaining ("salt, then lower into shikiri") is two clips joined with a blend,
    with no extra training per pair;
  - a new ritual is a new clip, not a new observation layout.
- **Reward**: how closely the body tracks the clip, plus the usual balance
  terms. Losing as usual (any non-sole touch), except where a clip puts the
  hands down (the end of stand -> shikiri).
- **Warm start by imitation** (as `scripts/warm_start_walk.py` does for the walk
  command): first clone "copy the command's targets into the action". PPO then
  only has to learn what can't be copied: staying up through the movement,
  effort, where the pelvis and feet go. That's the part worth watching it learn;
  the choreography is given, the physics isn't.
- **Clip authoring**: extend the pose library (`pose_library.tscn`, IK
  dragging) to save keyframe sequences instead of single poses. A static
  balance check like `shikiri_lab.py --check` can flag keyframes no body can
  hold before any training.

## Where it trains: a branch, not the ladder

A **branch run** starting from `goto_facing`'s `best.zip`, rehearsing
`goto_facing` so the walk stays, kept off the main ladder so the combat policy
never sees it.

Sequencing ("shiko here, then go over there and throw salt") is a director
script (Python, like the `sumo/controls.py` adapters): goal command, clip, goal,
clip. The policy never has to learn the whole sequence.

The stand -> shikiri clip ends on the shikiri table's pose, which is also where
the `sumo` stage starts a bout, so the bout policy can take over the body there
without a cut.

## Shiko gets its own difficulty

Prototype it first: if one-leg balance won't come, the rest of the plan
changes. Its difficulty raises the lifted foot (a small lift -> full height)
and the hold time. Fallback: a low practice shiko, which heavy rikishi often
do anyway.

## Estimates

Throughput is ~7.5M steps/hour (harder_perturbed, 5M per ~40 min). Past rungs
for scale: walk_forward ~7 h, strafe ~3 h, walk_perturbed ~28 h, crouch_walk
~2.5 days, harder_perturbed 1.5+ days and not passed yet (2026-11-17).

- The easy and moderate rituals together, with the warm start: likely 10-30M
  steps, 2-5 h per attempt. Building it (clips, the stage, the director, props
  in the viewer) costs more, a few days.
- Shiko: like walk_perturbed / crouch_walk, 1-3 days, with a real chance of
  getting stuck.
- It shares the GPU with the ladder: side by side, each runs about half as fast.

About a week of calendar time for a first ceremony policy without shiko.

## Order

1. Shiko prototype (one-leg balance, its difficulty) on the branch.
2. Clip format, the tracking command block, the tracking reward; a few clips
   (stand, arms behind, bow, stand -> shikiri).
3. Warm start, then PPO on those clips with `goto_facing` rehearsal.
4. The rest of the clips; props and fx in the viewer (salt, envelopes, the
   mawashi slap).
5. Director script and a showcase adapter, so rituals can be called live.
