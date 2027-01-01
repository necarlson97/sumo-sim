# sumo-sim notes for Claude

## Commands for the user: PowerShell on Windows

On the Windows machine the user's terminal is PowerShell. Any command you hand
the user to run there must be PowerShell syntax (`& "C:\path with spaces\x.exe"`,
`F:\` paths, `.venv\Scripts\python.exe`, `$env:X = ...`, `;` not `&&`), in a
`powershell` code block. Your own Bash tool runs Git Bash, so keep its `/f/...`
paths to your own tool calls and translate before showing a command. On Linux
(the user's Ubuntu machines), bash as usual.

## Terminology

`docs/glossary.md` defines the training words (stage, rung, ladder climb, run,
chunk, gate, episode, step, footstep, difficulty, ...). Use them as defined
there: a foot's step is a "footstep", a dial a rung turns up is a "difficulty",
one `ladder.py` invocation is a "ladder climb".

## Running the Godot viewer on Windows

The Godot builds in `F:\godot\Godot_v4.7.2_release\` are export templates and refuse
`--path`. Use the Steam editor binary instead (PowerShell):

```powershell
& "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe" --screen 3 --path F:\godot\sumo-sim\godot_viewer -- --live
```

`--screen N` (an engine flag, before the `--`) picks the display. Godot's numbers on the
user's Windows machine (not Windows' own DISPLAYn order):

| `--screen` | display |
|---|---|
| 0 | right |
| 1 | Wacom tablet |
| 2 | middle (the main monitor) |
| 3 | left |

Put `--screen 0` (right) on every Godot launch on Windows, yours (shots, labs, checks)
and the commands you hand the user, so it stays off the main monitor. The exception is the
live viewer (`--live`, `scripts\live.ps1`), which belongs on the left: `--screen 3`.

`--live` shows `scripts\live.py`'s episodes: by default a running ladder's rung, else
whichever run saved a policy last, ladder or not (`--run NAME` picks one). Runs outside
the ladder (one-offs) are read from the `run_info.json`
train.py writes into every run (stage, wrestler, dials, stage_set) and shown at their own
difficulty. Beside training it stays light: 40 fps focused, 24 not, 5 minimized (`--live-fps=F,U`), and
live.py records only while the viewer's heartbeat (`replays/live_watch.json`, `_pace_live`) says it is open and not
minimized, else idles at ~0 CPU (`live.py --always` records regardless; an older viewer without the beat leaves it
idle: restart both). **Restarting them** (the user's `scripts\live.ps1` runs in their terminal, where you can't type):
`.venv\Scripts\python.exe scripts\live_restart.py live|viewer|both` writes `replays\live_restart.txt`, which live.ps1
acts on (whole process trees) and answers in `replays\live_restart.done` with the new pids; exit 1 after `--timeout`
(10 s) with the live processes listed if no live.ps1 answered (none running, or one started before 2026-12-26: ask
the user to restart it once). Use `live` after editing code live.py imports (its replays record with the code it
loaded), `viewer` after editing `godot_viewer/`, `both` for both; don't kill them by pid. `--msaa=MAIN[,INK]` (any scene; 8x by default) tries other anti-aliasing: 4x looked the same
as 8x and saved ~10% of the viewer's GPU, off is jagged (`runs/msaa_live/`). The header's icon (`status_icon.gd`, from live.py's `live_status.json`) says what is working: a
pulsing mint ring the ladder training the shown run, a mint / lilac split disc an A/B's arms (`ab_arms`,
`ladder_pid.ab_arms()`: the shown arm's half pulses, both still on the ladder run it paused; lilac header; the training card then has the A/B's line and lilac
bar, `train_info.ab_bar`: arms' training, a tick, then evals timed by the last A/Bs, verdict ETA; an open trial a butter bar
under its line, `train_info.trial_bars`: its touches as chips, window chunks, verdict ETA, queued count; a verdict whose switch
is still in the code a coloured line; the gate head a "trial NAME" tag when the episode's type is one a trial touches,
meta "trials"), an
hourglass evals only, a skull nothing, a stopped clock a hung trainer. Clicking a past rung in the ladder card (passed below, or ↺ / ◐ above a detour) has
live.py play that rung's stage with the same policy, as its rehearsal workers see it (curricula
finished; passed: top dials, worked on: its own difficulty), its goals on the number keys;
clicking the climbing rung goes back (live_goal.json "stage"; meta "own_stage", "past_rung").
The rungs that can be clicked (off the ladder too) are buttons, boxed on hover; the footer's key hints and live goals (number keys, L, K, D, the
past rung shown) are buttons too (`footer_chip.gd`, in flows that wrap with the window: each presses its key);
what was asked for spins a throbber (`throbber.gd`) until its episode arrives.
The goal buttons are progress bars (`footer_chip.gd` `set_progress`, `replay_viewer.gd` `_goal_progress`; on the
run's own stage): filled to the episode type's own difficulty (full from 100%; "0 random" the rung's), green when its
tests pass every gate row, else coral to butter by its weakest body's passed share over the gate.
The gate block shows the goal on screen's episode type alone ("0 random": the whole mix the gate judges;
`_typed_eval`). On a body-randomized rung its test bodies are buttons too, "A" (all, the default) first: one asks
live.py to draw wrestler A only in that body's region (live_goal.json "body", `SumoEnv.set_body_weights`; meta
"body_req", "body_region").
D cycles the difficulty (live_goal.json "difficulty"): every episode type at the stage's dials at 100% (their
tops, as the gate plays them: pull's B at full strength with no give, no hand-hold drawn), at 0%, or as drawn; the replay's meta
"difficulty_req" says what was asked and "dials" what the episode ran at (the chip's tooltip lists them). B's 82% flex
and wobbly knees in a pull drill are these dials (`strength`, `pull_give`), not the help (K).
Clicking or dragging the viewer's progress bar scrubs (paused while held, playing on after if it was).
`-- --replay=F --reload-bench=N` (`reload_bench.gd`) loads a replay N times as live mode does and prints object
counts and video memory every 10 loads, with any node's or script static's Array / Dictionary that grew: a climb is
a leak (until 2026-12-19 two linked `Skin`s kept each other alive, ~200 objects an episode, and a long live session
ran out of RIDs and crashed).
In `--live` mode, S (or the button under the progress bar) keeps the replay on screen:
a byte copy to `replays/saved_<stage>_<goal>_<pass|fail>_<YYYYMMDD_HHMMSS>.json`, which
O and `--replay=` then find; its path is copied to the clipboard.
F8 snips (`snip.gd`): pauses, freezes the camera, then drag a region (Enter: the whole frame);
it writes `runs/snips/<stamp>/` (`full.png`, `region.png`, `snip.json`: replay, clock, the
camera's exact transform and shake offsets, render size, region, the look; `cmd.txt`; in live
mode a copy of the replay) and copies the folder's path. When the user hands you one, start
with `.venv\Scripts\python.exe scripts\snip_check.py DIR`: it renders the region again
(`--snip=DIR\snip.json --shot=...`, which restores all of that and crops) and diffs it against
`region.png` (expect mean 0.00: tested exact on plain, venue mid-shake, 1080p and live snips);
any flag it doesn't know goes to the viewer, so `snip_check.py DIR --outline-over=0` shows what a
change does to that exact frame (`compare_variant.png`: shown | rendered | difference x4).
`--crop=x,y,w,h` crops any still; `--snip-test=T:x,y,w,h` takes a snip unattended and quits.
Viewer flags go after `--`, e.g. `-- --replay=F:\abs\path.json`, `-- --open[=F:\dir]`
(the OS file picker, in `replays\` by default; Ctrl+O in the viewer; a pick leaves live mode), or
`-- --replay=... --shot=F:\abs\out.png [--at=S]` to save one frame and quit (handy
for checking viewer changes). Place the camera with `--yaw=RAD --pitch=RAD --dist=M`,
and `--look=X,Y,Z` fixes its target (follow off). `--cards=portrait|verbose|body|none`
starts on that stat card mode (C cycles them; verbose is `stat_card_verbose.gd`).
Reach ghosts (`reach_ghosts.gd`, replay "reach" from `Wrestler.reach_ghosts`): translucent hands,
soles and head (a nose nub for the asked gaze) in the wrestler's colour where the policy asks them to
be (its targets plus the gait's, before the slew), an ink line from the real one as wide as that part's
effort; B cycles none (the default) / hands + feet / hands + feet + head / label ghosts alone, held
across replays; `--reach=0|1|2|3` starts on one. Replays recorded before 2026-11-26 have none.
**Label ghosts** (same file, from 2026-12-04 replays): where the step's imitation row asks the learner's
hands, feet and head to be (`Wrestler.label_ghosts`: the policy's action with the label's dims put in),
hollow, in the row source's colour (`imitation_sources.gd`), a dashed line from the reach ghost (mode 3:
from the real part), wider when helped than for a DAgger label. Every imitation row is tagged with its
source (`env.tag_src`: intent, pace, help, label, cue, arm, grip, belt, letgo; replay "train" "imitate"
"src", "ghosts"); the footer's **imitation band** (`imitation_band.gd`, over the progress bar) colours
each step by source (pale: a label, solid: helped) and names the row at the playhead; the body card's
tooltip adds "imitating: ...".
**Weight gauges** (`weight_gauge.gd`, `weight_gauge.gdshader`; lift replays from 2026-12-12, drill_help rows'
"carry"): the weight icon beside each head as a progress bar of where B's weight is: over B, the share the clay
carries (1 - `SlotTracker.carried`), in B's colour; over A, A's honest `lift_share` in A's colour with the assist's
share stacked on it in the robe colour, a solid line at A's own raw share (before the honesty gates) and a dotted one
at 0.6 (`LIFT_FREE` / `lift_gate_carried`); % under each (A's: the honest share). `--weight=0` leaves them out.
The carry rung's replays (from 2026-12-20, `Carry.help_row` / `help_meta`) fill the same gauges (A's fill the carried
share, no assist, the dotted line at the hold's 0.95) and add **carry marks** (`carry_marks.gd`): "39 of 63 kg" over
the pair (kg A bears of what B weighs this episode, "39% of 163 kg" under it when `carry_weight` (drills' lift: `lift_weight`) lightened B; from
2026-12-21's replays, rows' "hold" / "legs": a bar under it, the drop meter (the share not carried over the last
1 s against `drop_share`; full: dropped), mint going to coral as it fills (`meter_bar.gdshader`), "18 kg on A's legs" (`legs_ground`) with a disc where B rests on them,
"hold 0.8 of 1.5 s"; each gauge's solid line the running mean the rule judges against its dotted one, B's fill split
into clay and, stacked in a pale A's colour, A's legs; under A's % the belly icon filling the same way (rows' "belly", from 2026-12-22): the share of B's weight A's trunk holds up, dotted at `belly_cap`; a **hold ring** of `goal_r` at the goal filling as the hold runs,
mint when passed, a coral flash on a break, `--carry-hold=0`; older replays: coral with "feet down 0.4 / 1.0 s"). The
dummy's jolts (`carry_jolt`) are the replay's "pushes" (`Stage.outside_forces`, no bruise), so the gyoji's staff, else
an arrow, gives them (choking up on it, poking up to 50 deg off the push's line, or standing out past the bales where
the full-length hold can't reach from inside them: `gyoji.gd _push_place`; `--staff-log` prints per push how much the
staff held it and why not). And A's balance on the clay: the loaded soles' hull in ink, a ring
at A's own extrapolated centre of mass, a dashed line to two half-size footprints at the pair's (the capture shaping's `pair_xcom`;
A's left foot and B's right in their colours, the line mint inside, butter at the soles' edge, coral past), shown faintly through the legs; `--carry-balance=0` drops those.
drills_advanced's **lift** episodes (from 2026-12-26's replays, meta "carry" "kind" "lift", `Drills._lift_marks`; the
measures shared through `sumo/load_share.py`) keep their lift gauges and add carry's kg label (A's honest share in kg),
the belly icon (no line: lift has no belly pay), the legs disc with "N kg on A's legs, counted" (lift's carried share
takes weight on A's shins and feet as lifted, which carry's `legs_ground` doesn't) and the pair's capture line without
the soles' hull; no hold ring, and in the drop meter's place the stay-up meter (`lift_drop`'s window from B down:
butter filling to mint, coral if A went down in it).
**Gate view** (`gate_view.gd`, replays from 2026-12-12 played by a multi-expert policy, `sumo/moe_policy.py`): the
gate's weights over the experts, recorded per wrestler per frame (replay "gate": `env.note_gate` from `env.drive` /
`Stage.drive_b`, `FrozenPolicy.gate`), in the footer over the imitation band: a band per wrestler on the progress bar's
time scale (each step's weights stacked, expert 1 at the bottom, one colour each) and, over the middle of each band, a dial whose octagon is as tall as the band (a disc per expert at an
E-gon's corner, area its weight now; a dot at the weights' centre with a 1 s trail; beside it in white the leading
expert's atlas caption, the lead sticky: `sticky_lead`, `LEAD_MARGIN` / `LEAD_HOLD`).
Apart from the HUD (H leaves it up), E cycles it (held across replays): the wrestlers' bands only (a drill dummy's or
other prop's left out, `Style.is_prop`), every band, none; `--gate=1|2|0` starts on one (1 by default, 0 with `--clean`
unless `--gate=` is given); not in embedded viewers. The body card's head shows
the same rows quietly (`body_stamina.gd` `set_gate`, from `stat_card.gd`): one dot in the head where the weights
balance, as the dial's centre dot (expert 1 at the top, clockwise), its offset scaled by `GATE_GAIN` (3x) and kept inside
the head, near white in the middle and taking the hue of the experts it leans toward (the dial's colours by direction, a
pastel lighter than the fill: `GATE_LIGHT`) toward the edge, an unbroken 1 s trail shrinking away behind it (weights averaged over ±3 frames; both at 0.6 opacity, `GATE_ALPHA`);
hovering the head adds the shares and the leading expert's (`sticky_lead`) caption. **Expert atlas** (`scripts\expert_atlas.py [--run R | --model Z] [--n 24] [--procs 6]
[--name N]`; docstring has the features): plays the policy on its rung (each episode type) and every rehearsed stage,
keeps each step's gate weights beside what is happening (support, tilt, hip, speed, contact, grips, distance, edge,
facing, help, effort, phase), and writes `runs/atlas/<name>/` (`report.md`: per expert its weight by stage / type,
feature correlations, peak profile; `expert_N/` its top moments as replays, meta "note" saying when it peaks, for the
replay grid; `labels.json` draft captions to hand-edit, `"edited": true` keeps them). The newest atlas installs its labels
as `runs/atlas/labels.json` (`--install DIR`, `--no-install`), which the gate view (beside the dial, the leader's)
and the body card head's tooltip show. `--report DIR` re-analyses saved steps. Each atlas also keeps `bank.npz` (every
8th step's raw observation, `--bank-every`; `--bank DIR` plays an older atlas's episodes again for one), which
**gate drift** (`scripts\gate_drift.py [--atlas DIR] [--model Z | --models a,b | --checkpoints DIR --stride N]`) runs
later policies' gates over (one batched pass, seconds): per expert its share then / now, its identity `r` (its weights'
correlation then vs now over the bank's states) and swaps, the mean JSD and where it moved; exit 1 (RE-ATLAS) past the
thresholds at its top, each result appended to `DIR/drift.jsonl` (docs/multi_expert.md "When to re-atlas").
Ground thuds jolt the view a little, in proportion to their smacking force (`screen_shake.gd`:
Camera3D h / v offset, closed form in the replay clock, feet at a third; ~7 px at 1080p for the
hardest falls); `--shake=K` scales it, 0 off; off in `--shot` stills unless `--shake` is given.
Bodies' outlines (`Style.toon` with `body`) carry on along where a body meets other
geometry (`outline_through.gdshader`, after a stencil mark, `body_mark.gdshader`);
`--outline-debug` paints that pass magenta, `--outline-debug=2` colours every pixel
its hull covers by why it is or isn't drawn. The lines also go over a body's own
face art (`outline_late.gdshader`) and the floor icons; `--outline-over=0` turns
that off to compare. Every scene uses ink outlines (`ink_view.gd`; the autoload `ink_auto.gd` turns them on before bodies are built and gives every world with inked parts and a camera an ink view of its own, the main window's and each SubViewport with its own world (stat card portraits, the pose library's portraits, the replay grid's cells, the versus figures), unless the scene made one, as the standalone replay viewer does; a viewport that changes cameras gets a new one; `--ink=0` plain hulls anywhere, and the `--ink-*` flags work in every scene; each view keeps its own backing material, nothing global; orthographic cameras are handled (`ink_open.comp` `ortho`); ~0.4 ms a replay grid cell (24 cells: 37 -> 45 ms a frame), and the instance uniform buffer is raised to 256 KB for the backing copies; the printed picture banzuke builds its figures with ink off, its print look pulling the plain hulls toward its own ink): it draws the bodies' hulls (every `Style.body_part`: wrestlers, props, the gyoji, picked up from `Style.INK_GROUP` as they come) in a view of their own
(layer 20, a SubViewport sharing the world, camera synced each frame; `ink_hull.gdshader` / `ink_body.gdshader`
riding the skin) and opens them there (`ink_fx.gd`, `ink_open.comp`: every part of a line thinner than 0.45 of
its width taken away, the rest kept, cut ends round), then `ink_composite.gdshader` lays them back in: tapers
become round ends, thin necks break; grip glow by a palette slot of its own per glowing hand; ~2 ms GPU a frame at 720p (`--gpu-bench` also prints the SubViewports' GPU time); spectators and the venue keep plain hulls by choice (an unshaded all-layers ink view measured +5 ms in Throne Hall, +9 ms in Lantern Hall at 720p); inked bodies leave out the late pass, the stencil mark and the through pass: the seams where they meet the dohyo are drawn in the ink view (`ink_seam.gdshader`: outline_through's test, shared through `outline_through.gdshaderinc` with INK_CODE, writing the code of the slot's seam copy, palette slot + 16, which the opening leaves whole) against the dohyo's mound, bales and floor and the flat ground drawn there depth only (the `ink_occluders` group, `ink_occluder.gdshader`), with the ink bodies and hulls marking the stencil so seams never paint over them; seams against venue props are not drawn; the composite is depth tested and writes the nearest depth the ink view has round each pixel (a hull's own depth is its back faces, behind the body: testing that stepped silhouettes), so bales, props and dust in front hide the lines as they hid hulls; parts built in another world (a stat card portrait's SubViewport) get their plain hull back. `--ink-fade=FULL,GONE` (px, off by default; 2,0.75 was tried) fades lines by their own width on screen, measured near edge to far edge at each core pixel and averaged over 5x5, full at FULL, gone at GONE (so lines thinned by a body in front fade too). `--ink-soft=PX` (1.1 by default, 0 off) blurs the lines in the composite (5x5 Gaussian, sigma PX/2, colours blended by cover, depth from the most covered neighbour). `--ink-width=K` (1.3) scales the lines from the hull's 1 cm, `--ink-tone=K` (0.4) mixes their colour toward the part's own (`Style.ink_line`), `--ink-rim=K` (0.04) is inked bodies' pale rim (toon `rim`, 0.12 elsewhere). Where two parts' lines overlap the part in front owns the line: an owner view (layer 18, MSAA off, its camera synced like the ink view's; each part's `InkOwner` copy draws its hull's front faces with its palette code, `ink_owner.gdshader`, its colour buffer handed over by `ink_owner_fx.gd`) gives every line pixel its colour in `ink_open.comp` mode 0, rather than whichever hull's back faces were nearer (wedges of one colour inside the other); `--ink-owner=0` turns it off to compare (cost within the bench's noise). Where the opening cuts a line's spike into a concave corner of a body (the neck, between head and shoulder) the inner edge pulled off the skin and the background showed in the notch: `ink_open.comp` offers such a cut back (out w, the notch fill: cut ink touching only the kept line and bodies in front of the hull) and `ink_composite.gdshader` draws it at full cover only where the main view has something `notch_far` (0.5 m) behind (so a line tapering over the chest stays cut); `--ink-notch=0` turns it off to compare (`runs/ink_notch/compare.png`). Each inked part also gets an `InkBack` copy in the main view (`ink_backing.gdshader`: its hull 1.5 px out in its line colour, only where its world's ink view has a line, `ink_out` / `ink_view_h` set on the view's backing material), so the body's anti-aliased edge blends with the line rather than the background (that left a pale hairline inside every line). The gunbai (`gunbai.gdshader`, blended, priority 7, before the composite; `gunbai_depth.gdshader` writes its depth where solid) hides the lines and eyes behind it, takes the lines' soft edge over it, and is pushed 4 cm back round the grip so the hand's line lies over its handle. An underwater lens (`underwater.gdshader`, whose screen copy is taken before the transparent pass) lays the ink in itself: lens meshes join the `ink_lens` group and ink_view.gd hands them `ink_tex` / `ink_palette`.
Screen-space outlines were tried instead of hulls and dropped (2026-12-01;
`docs/screen_outlines.md`: what we learned, and the commit to start from). `--sky-watch=S[,DIR]` (`sky_watch.gd`) pauses and watches the top of
the screen for S seconds, saving the frames either side of any jump to DIR (`sky_jump_NNNN_a/b.png`):
for chasing the intermittent cloud flicker (not caught in 2 x 2 min paused on Caldera, cards on or off). The sagari (`sagari.gd`) can be
torn off for a shot with `--tear-sagari=S` (X in the viewer), and drawn stiff or as
ropes with `--sagari=auto|stiff|rope|mixed|none` (Z cycles). `auto`, the default, puts
none on in training replays, and in bouts stiff ones on sanyaku and up (by roster rank)
and ropes on everyone else.

**Gradient and grain** (after Going Under; `look.gdshaderinc` bottom, `look.gd` autoload `Look`): one pass for
every shader that includes look, its knobs the `look_*` global shader parameters in project.godot. **Grain**:
`look_shade` is a macro (it adds light()'s FRAGCOORD and matrices) whose light / shade edge, and a directional light's
cast shadow edge, become film-grain specks (each pixel fully lit or shaded; noise stuck to the surface in its object's
frame, rebuilt from the pixel's depth, its scale stepped by powers of two with distance so a speck stays
`look_grain_px` 1.5 px, worked out only on the light / shade band and in penumbras: ~0.3 ms at 720p saved;
`--look-set=grain_spread=5;grain_px=16` blows it up to check it holds still);
a directional light's shadow floor (1 - shadow_opacity) reaches the shader as its `light_specular` (look.gd sets it
on every DirectionalLight3D; read as SPECULAR_AMOUNT), so full shadows stay solid. **Shade strength**: `look_shade_k` scales every
look_shade (1 full, 0.5 halfway back to the lit colour; `--shade=K`); on the background (meshes under a venue, the
crowd, the dohyo or the flat floor: look.gd `BACKGROUND` sets the `look_bg` instance uniform) times `look_bg_k` 0.5 as
well (`--bg-shade=K`), so wrestlers, gyoji and props keep the stronger shade. **Gradient** (`#define
LOOK_GRADIENT`: toon, kesho, wraps): each object deepens toward its bottom in OKLab (`look_grad` dL, chroma x(1+y),
hue turn, curve; measured off the references: ~-0.03 L, +12% chroma, -4° hue at the bottom), over its mesh's box
(look.gd gives every mesh `look_box_c` / `_h` as it enters the tree) or a whole figure's world height
(`Look.figure(parts)`: replay_viewer, posed_wrestler, portrait). **Flush** (`#define LOOK_FLUSH`, toon): skin
turns pinker toward the hands and feet (`Style.FLUSH_CORE` per limb geom, `look_core`; grey dummies go brownish, wanted).
`--grain=K --grain-px=PX --shade=K --gradient=K --flush=K` (0 off) and `--look-set=grain_spread=1.5;grad=-0.04,0.12,-0.07,1.6`.
The mound's corners (0.3 m) and top lip (0.2 m fillet) are rounded in the viewer only (`dohyo.gd`
`_rounded_mound`, `MOUND_*`; physics and the camera hull keep the sharp frustum), so the grain ramps across them.
Not yet on: the crowd (MultiMesh, posed in its vertex shader) and venue shaders' gradient (stone, foliage, ...: they
get the grain only). Stills to compare: `runs/look_pass/`.

**The repo tour** (`scripts\tour.py [--cut short|long] [--only NAME,..] [--list] [--fresh]`): a video of the
viewer's scenes one after another for the README (`docs/tour/tour_<cut>.mp4`), each scene its own Godot run under
the movie writer (`--write-movie`, `--fixed-fps 30`), driven by the autoload `Tour` (`tour.gd`, inert without
`--tour=F:\abs\segment.json`): a lead of cream while the scene settles (trimmed off), a fade in, a caption popup
naming it, timed key presses / scene method calls (`"key"`, `"call"`, `"mouse"`, `"click"`, `"caption"` events;
the montage's `tour_select(tick, task)`), a fade out to cream, quit; ffmpeg trims and joins them. Segments are
cached in `runs/tour/<cut>/` by their spec at x264 CRF 18 (`--only` re-records some and re-joins; the join
re-encodes at `--crf`, 26). The movie writer records the root viewport at the project's base size (1280x720)
whatever the window, so `--resolution` can't change it and a scene that fits the window to its content (ukiyo-e
and tegata labs) is held to it and re-centred by tour.gd `_hold_frame`. A segment can end on the scene's own
`finished` signal (`until="finished"`: the interviews). The README poster is `POSTER`'s stills from the short cut. The short cut also writes `runs/tour/tour_short_web.mp4` (`web_cut`: 960x540, two-pass under GitHub's 10 MB attachment cap): the README's inline player is that file dragged into README.md on github.com (only uploaded attachments play inline; no API uploads them), so a new short cut means a new drag-in. The replay segments play drills_advanced episodes on today's body from `replays/tour/` (gitignored: a hall each, a different episode type; picked from `probe.py --unassisted` batches, the command atop `BOUT`), each restarted and slowed as the fade lifts (`replay_play`). A new scene worth showing gets
an entry in `segments()` (short, long or both). Re-record it after large additions, not every change.

**F3 in any scene** opens the scene switcher (`scene_switcher.gd`, autoload `Switcher`): a
filterable menu of the viewer's scenes with their defaults (live training, replay viewer / grid,
showcase, montage, world map, banzukes, dohyo-iri, parade, the newest interview, announcer
timelines, every lab), "← Back" to where this window came from (`user://scene_switcher.json`). Picking one
relaunches Godot on it in the same window spot (live training: `--screen 3`) after the scene's
close handlers run; it doesn't change scenes in-process, since ~40 scripts read the command
line and ~30 keep static state. A new scene gets an entry in `_build_entries()`; it should run
with no args or get a default there (the grid opens `SceneSwitcher.newest_replay_dir()` on its
own, the interview `newest_interview()`). `-- --switcher-list` prints the entries as JSON and quits.

Don't launch Godot from Git Bash (your Bash tool): it hangs there with no output and
never writes the `--shot` (the hit lab sometimes gets through, replays don't). Launch it
from the PowerShell tool instead, with a deadline so a hang can't block you:

```powershell
$p = Start-Process -FilePath "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe" -ArgumentList "--screen","0","--path","F:\godot\sumo-sim\godot_viewer","--","--replay=F:\abs\r.json","--shot=F:\abs\out.png" -PassThru -NoNewWindow -RedirectStandardOutput F:\abs\out.txt -RedirectStandardError F:\abs\err.txt
if (-not $p.WaitForExit(180000)) { $p.Kill(); "timed out" }
```

Replays from before 2026-11-24 may carry recover's planned catch footstep (the removed
`recover.FootstepPlan`; replay "footstep_plan"), drawn on the clay by `footstep_plan.gd`: the planned
foot's footprint at the re-aimed spot (faint until the foot lifts), a dashed line from the
sole, ink rings at `sigma` and `near`; on closing a green (paid) / red (past near) footprint
with "miss  +pay", or an X and "dropped".

Diagnosis stills (`shot_plan.gd`; use these to check what a reward, hand-hold or
fix actually does, rather than reading logs alone): `--clean` drops the HUD, cards,
panel, expert bands and gyoji (a venue keeps its crowd, cheering) but keeps the event icons in the scene (hand-hold arrows, holds,
verdicts); `--extra-clean` drops those too. Both only set how it starts: H brings
the HUD back, C cards, T the training panel, G gyoji, A crowd, I icons, E the expert bands; `--at=` takes seconds,
moments (`start end result contact grip a_grip b_grip a_tilt b_tilt a_fall b_fall a_down
b_down a_out b_out win plan plan_lift plan_land plan_drop`, offsets `contact+0.3`) and ranges (`a_tilt..end:4`); `--view=`
`side,far_side,above,three_quarter,a,b` is placed from the pelvises at each still (A on the
left); `--stamp` labels them, `--sheet` adds `<out>_sheet.png` (rows times, columns views),
`--events` prints the moments and quits, `--size=WxH`. More than one still saves
`<out>_NN_<moment>_<view>.png`. Batches to feed it: `scripts\probe.py --goal G --n N
[--unassisted] [--helped on|off] [--set dial=v] [--stage-set attr=v] [--which best | --model
F:\snapshot\latest.zip] [--seed S] [--features] [--trips S]` records episodes as training (or
the gate) runs them into `runs/probe/<goal>/`, one verdict line each, at below-normal priority so
it can run beside the ladder (`--trips S` adds A-leg / B-leg contacts and, per A loss, whether
one came within S s of the end). latest.zip changes while the ladder trains: compare variants
on a copied snapshot (`--model`, with its `_vecnormalize.pkl` and `rung_start.txt` beside it)
and the same seeds, then `scripts\probe_stats.py BASE VARIANT...` (globs merge folders) pairs
them by seed: win rates with Wilson intervals, flips each way, paired difference and McNemar
p, and how many seeds a given difference needs. Sizing: variants flip 30-45% of seeds on
drills_simple, so use ~128-150 paired seeds per variant for a 15-point difference (16 seeds
only show ~35 points), and confirm a winner on fresh seeds (the best of several on the same
seeds is partly luck). probe.py follows the ladder's current rung unless `--run` pins one. `scripts\gate_replays.py --stage S [--model Z] [--bodies a,b]` records a rung's gate episodes
exactly as the ladder judges them into `runs/gate_replays/<stage>/<body>/`, each meta "note" saying
what the start was, for the replay grid (`--dir=` one body's folder). The sumo rung keeps
**highlights** of every self-play round (`sumo/highlights.py`, the rung's `highlights` key: the
match and tinker bouts' replays go to a scratch folder, the top 6 of each category (longest,
thud, tachiai, kick, photo finish, edge escape, lift, each kimarite, oddest, ...) are kept in
`runs/highlights/<run>/round_NNN_genGGG[_crowned]/` with an `index.json`, the whole folder
capped at 30 GB, worst-ranked files evicted first); `scripts\highlights.py [--table] [--cat C
[--round N | --rank K]] [--usage] [--prune]` lists them and prints the replay grid command
(meta "note" names each bout's categories and ranks). After
diagnosing, hand the user the matching viewer command (`--clean`, no `--shot`) so they
can confirm the reading:

```powershell
& "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe" --screen 0 --path F:\godot\sumo-sim\godot_viewer -- --replay=F:\abs\r.json --clean --shot=F:\abs\out.png --at=contact,a_tilt..end:3 --view=side,above --sheet
```

The crowd (`crowd.gd`, main.tscn's Crowd, off by default): A cycles (its footer dropdown picks) off / shimpan only /
10% / 50% / 100% of the cushions, `-- --crowd=off|shimpan|N%|N` (N: a head count) starts
on one, `--crowd-faces` gives them faces. Cushions are `spectator_pillows.gd` (venue
layout; dohyo: three single rows then a ring of masu boxes, hanamichi gaps east and west,
compass north -Z), `spectator_seater.gd` fills them nearest the ring first with noise
(seeded: denser settings keep sparser ones' heads) and picks colours: opts `robe`, `skin`,
`pillow`, each a Color (a barely perceptible hue shift) or a `[from, to]` range; defaults
robe d6cfde (the ground plane's), skin e3dbde, pillows the robe's a shade darker, so the
crowd almost blends in. `spectator.gd` is the figure (the announcer's rig and shapes, no
face), poses in `spectator_poses.gd` (pose library "Spectators" tab, the announcer editor
on that file). Moves are clips (`spectator_clips.gd`): each seat into overhead / pray /
point and back, 3 variants, recorded from the spring body into `spectator_clips.json` by
`res://spectator_bake.tscn` (`-- --rebake` after changing a pose or the clips' VARIANTS;
`--from=pray` plays them from another arm pose; `--shot= --at= --yaw= --pitch= --dist=`). The crowd is drawn by
`spectator_instances.gd`: a MultiMesh per seat (`Spectator.crowd_mesh`, low poly, each
vertex's part in UV2.x), every spectator an instance posed in the vertex shader
(`crowd.gdshaderinc`, `crowd_toon` / `crowd_outline.gdshader`) from a bone texture (per
row, a clip played from a still pose: every frame's part matrices, `announcer_figure.gd`
`part_xforms`), with its own row, start time and colours in INSTANCE_CUSTOM, so the CPU
sets one uniform a frame; the bake scene draws through it too. Shimpan are kneeling
spectators in grey robes (seater `SHIMPAN_DARKER` below the robes' OKLab lightness, unless
`shimpan_color`) on grey cushions at the spectators' cushions' lightness (a venue's `shimpan_pillow_role` names another); everyone sits in a seat's neutral pose for now (seater `ARMS`).
`MIRROR_SHARE` (half) of them are drawn mirrored: their base transform flips their x, so
colliders, faces, figures and a knocked one's simulation (run in that frame) follow, and the
instances go on a second MultiMesh per seat whose mesh has its winding reversed.
On top of any clip each one idles in the shader: breathes (a per-vertex breath weight in the
mesh's UV2.y: shoulders, arms and head rise, the chest swells) and bobs their head, rate and
phase per instance (`crowd.gdshaderinc` `crowd_idle_offset`; numbers in `spectator_instances.gd`
`IDLE`, whose `head_offset` is the CPU copy that keeps faces on the heads: change both together;
`--crowd-idle=K` scales it, 0 still).
The replay cues reactions (`crowd.gd` `_plan_reactions`, one clip at a time each: a cue
landing mid-clip is dropped, but the win cheer waits for it): `TACHIAI_SHARE` cheer at the
clash (event_icons `clash_t`); a wrestler's pelvis coming within `EDGE_IN` of the bales has
those in the `EDGE_SLICE` pie slice toward it point or pray (`EDGE_ODDS`); and at the
bout-ending touch (event_icons `win_touch`, else a decided result's t) everyone cheers
("overhead") in a wave out from the nearest spectator (who goes exactly then; `WAVE_SPEED`
20 m/s). Knocks: `LEAD` before a wrestler part first touches a
spectator (found once per replay) the still one is swapped for a simulated one, the
gyoji's active ragdoll (`point_body.gd`, shared with `gyoji.gd`: springs to a pose, knocked
over clutching the hit with both hands and slowly curling up), which the wrestler then really hits. Only a
wrestler's touch does that: still spectators are fixed colliders (`STILL_CAPS`,
`colliders_near`, the gyoji's too) that falling ones land against, so no pile-ups. The
gyoji and the crowd's bodies are recorded (`sim_recording.gd`) ahead of the playhead, so
playing and scrubbing just look up frames; the crowd's run coarser (`SIM_H` 1/60 s,
`SIM_ITER` 4). `replay_geoms.gd` is the replay's wrestler parts as capsules for both. `--crowd-bench=S` prints frame times for
every setting (a full house now costs ~0.4 ms, wave included); `--crowd-bake=0` draws
live parts, `--crowd-shadows=0` drops their shadows.

Venues (`docs/venues.md`, `godot_viewer/venues/`): a stable's arena round the dohyo,
`venues/<stable_id>.tscn` inheriting `venue_base.tscn` (venue.gd: palette by role from the
stable's hue, environment / key light / fog, seats, replay-clock reactions; props are @tool
parts in `venues/parts/`). The viewer shows one when the replay's meta has "venue" or with
`-- --venue=royal_bloods` (`none`: the bare dohyo); V cycles the bare dohyo and every venue on a dohyo replay, keeping the moment (the footer's venue dropdown picks one; it, the sound's and the crowd's are `footer_menu.gd`), and each stable has a **training hall** too (`venues/<stable>_training.tscn`, one `parts/training_room.gd`: a closed keikoba with the showtime hall's wall / ceiling / floor styling and none of its props or effects, no crowd or shimpan, one south doorway with a baffle wall behind it, the stablemaster's portrait as a kakejiku on the north wall over a smoking incense cup, walls and ceiling always cut away round the camera; docs/venues.md "Training halls"): Shift+V (the footer's hall button) switches a stable's training and showtime halls, `--venue=royal_bloods_training` asks for one, and a training episode naming no venue opens in wrestler A's stable's (none for a made-up A: the bare dohyo), `--venue-hue=H` recolours it, `--sun-time=HH:MM --sun-date=MM-DD [--latitude=DEG]` moves its sun (venue.gd `sun_time` / `sun_date`: solar time by the dohyo's compass, north -Z; key light and sky follow it), `--bare`
hides the UI but keeps crowd and gyoji (for venue stills), `--empty` drops the wrestlers,
gyoji, sagari and icons too, `--cutaway` hides walls, stands and roofs between the camera and
the ring (off by default, so shots can stand amongst the crowd). A venue must match the bare dohyo's overall lightness:
`.venv\Scripts\python.exe scripts\venue_value.py --venue royal_bloods` renders matched empty
shots of both and prints each view's OKLab lightness difference (aim: mean |dL| < 0.03), with a
sheet in `runs/venues/value/`; palette roles sit in venue.gd's `band`. `--venue-fog=BEGIN,END,AMOUNT` tries other depth fog. A venue can lay a reactive
ground fog (`venues/parts/ground_fog.gd`: a translucent raymarched bank over the floor and
the mound, carried by wind and curl noise, cleared and dragged by wrestler parts and rippled
by thuds, closed form in the replay clock; `--ground-fog=0` leaves it out, `--ground-fog=1`
lays one on the bare dohyo; one see-through flat tint, `--fog-tint=A` its opacity, `--fog-halftone` dots instead, `--fog-set=k=v;...` any setting, `--fog-test` draws it red). A venue (or the bare dohyo, `--smoke=1`) can
have ground-hugging smoke (`venues/parts/smoke_trails.gd`): GPU particles (`smoke_trails.glsl`,
a compute shader stepped on the replay clock, restarted and caught up on a scrub back) carried
by wind and curl noise, pushed by wrestlers, gyoji and spectators (`capsules_at()`) and nudged
by a fast wave from each thud, each leaving an even, flat, merged trail that tapers at its end; riding over raised boxes (block.gd platforms, `raised_ground()`); `--smoke-set=key=value;...` tries settings,
`--smoke-halftone`. Lamp moths (`venues/parts/lamp_moths.gd`): cream dots flitting round a venue's `lights` with dotted trails, a closed-form path in the replay clock (no sim), startled by thuds; `--moths=0` leaves them out. A jōkōro (`venues/parts/jokoro.gd`): incense cauldron, its sticks sending up anime-style threads (`incense_smoke.gdshader`: strands parting and rejoining, closed form; `--incense=0`), and smoke pouring over its lip from a `smoke_trails.gd` in source mode (`source_radius` > 0). An indoor venue can have a smoke sky (`venues/parts/smoke_sky.gd`: balatro-style swirl in three flat greys, seen through the doors; `--sky=0` leaves it out). A new or changed `.glsl` needs an editor import (`--headless --import`). Throne Hall (`royal_bloods`) is
the first: pillars, tsuriyane with fusa that swing on hard thuds, taiko, a throne. Caldera Hall (`volcanics`) is
the stadium: a 12-sided concrete bowl of tiers (`parts/bleachers.gd`, seats without cushions,
sections and their crowd cut away round the camera via `crowd_cut` with `--cutaway`), a roof arching to an open
oculus (`oculus_roof.gd`; `open_to_volcano` leaves the bay facing the sky's volcano unpanelled), a ring truss with spot cans (`light_truss.gd`: one `light` colour for bulb, lens halo, see-through beam with world-space halftone dots on the cone, full size to 6 m over the clay and gone by 3 m, `spot_beam.gdshader`, a hard-edged SpotLight pool that wrestlers shadow, two of the four following wrestler A / B slowly within `follow_limit` 15° and the other two dark (`static_spots`), a near-white bulb with a bloom `spot_glow.gdshader`, and ash lit inside the cones; pools don't add where they overlap: a light with `light_specular` 0.25 is capped, `look.gdshaderinc` `look_light`, which every toon light() calls) and ash falling
through the oculus (`drifting_ash.gd`, puffed by thuds; `--ash=0` leaves it out) and a smoggy
sunset sky (`sunset_sky.gd`: gradient, ringed sun, smog bands, halftone-shaded toon clouds on
the replay clock, a faint distant volcano and plume on the horizon; `--sky=0` leaves it out) and fire pits on the concourse (`parts/fire_pit.gd`,
reusable: concrete drum, rippling teardrop flame, glow, embers as stroked Memphis shapes that
un-draw; `--fire=0` leaves them out, `--venue=fire_lab` one pit up close); a venue's
`roles` overrides palette roles (Caldera greys its concrete). Tide Hall (`oceaneers`) floats at sea: the dohyo on a wooden platform (`venue.gd` `floor_hidden` drops the floor plane) with spectator rafts moored round it (`parts/float_deck.gd`: deck, floats, tyre fenders, cleats, bollards, `rows` of seats, `moored` lines to the nearest `ties()`), a calm sea (`parts/calm_sea.gd`, `calm_sea.gdshaderinc` shared by the translucent top `calm_sea.gdshader`, which shows what's under the water as a light silhouette, and the opaque underside `calm_sea_under.gdshader`: a toon foam net of rounded Voronoi cells, `cell_*`, and white lines spreading from every part's `waterline()`, closed form; `--sea-set=k=v;...`; under it, a toon Snell's window and `underwater.gdshader`'s lens, depth fog, grade and vignette, `--under-set=k=v;...`; drag the camera down or `--look=0,-1.5,13 --dist=6 --pitch=0.6`), high sparse sea smoke (smoke_trails.gd) and a far whale that blows on the bout-ending touch and dives (`parts/whale.gd`, `--whale-at=S` to see it on any replay). Sunstone Hall (`ancient_lizards`) is forest ruins: a kerbed crazy paving round the mound (`parts/paving.gd`) with paths east and west to broken gateways, a small amphitheatre of stepped walls (`parts/stone_tiers.gd`: a 3D Voronoi of flat-faced, chamfered stones (exact convex cells) through each block, wrapping its edges and corners, over recessed mossy mortar, `forest_kit.gd stone_block_into`; seats on the cap stones), low walls built the same way (`parts/cobble_wall.gd`), broken columns and blocks (`parts/ruins.gd`), a mossy tōrō at each corner (`parts/toro.gd`: fire_pit.gd's flame, small, no embers, `--fire=0` drops it; moths round the fireboxes) and a camphor wood (`parts/camphor_trees.gd`: templates grown by space colonisation, pipe-model boughs tapered hard and bent through an S (`taper`, `flare`, `s_curve`), lumpy canopy clumps, no shadows) with a BotW-style grass carpet (`parts/grass.gd`, `grass_blade.gdshader`: rounded-tip blades in chunked MultiMeshes with distance LOD, bent along an arc by a drifting breeze-noise push, root-to-yellow-tip gradient, no shadow casting, grown wherever the floor is clear: it slices every venue mesh just over the floor into a mask; `--grass=0`, `--grass-bench=S` prints its GPU cost, `--grass-log` each node's build, `--venue=grass_lab` a test field), ferns and vines (`parts/ferns.gd`, `vines.gd`, hanging from parts' `hang_points()`, rounded-diamond leaves, `forest_kit.gd leaf_outline()`) and falling leaves (`parts/falling_leaves.gd`: from under the canopy clumps, `leaf_sources()`, riding the trees' gust, lying a while on the floor, never over the ring; closed form; `--leaves=0` leaves them out). The forest parts share `venues/forest_kit.gd`: stone is `stone.gdshader` (world-space cobbles, moss where faces turn up or near the floor, `moss.gdshaderinc`), plants `foliage.gdshader` swaying in world space by `forest.gdshaderinc` (weights in vertex COLOR: bend, flutter, phase; a gust wave downwind of the venue's `wind`, thuds' rings push them, closed form in the replay clock), scattered by `venues/forest_scatter.gd` off any part's `ground_covered()`; `parts/moss.gd` (last in the tree) lays moss carpets on meshes tagged `mossy`: stacked shells of the mesh (`moss_shell.gdshader`), a whole 3D Voronoi cell mossy or not, so the edges are straight and the carpets bend over the stone's edges. Lantern Hall (`lost_spirits`) is an imperial graveyard at night: a tsuijibei round the courtyard (`parts/tsuiji_wall.gd`: beige plank-fill panels of one height cut only vertically, proud of a cream plaster core, on a stone plinth, mitred at corners, under a small tiled gable roof with round tiles and a stacked ridge), a stone torii in its south gap, the only way in (`parts/torii.gd`), the ground rising outward in four rings of hinadan plots (`parts/hinadan.gd`: kerbstones, its own grass.gd lawn via `rect`, a grid of graves from `venues/grave_kit.gd` (wagata, some hōkyōintō, one gorintō) with seats among them, incense cups on some graves smoking jōkōro threads, shared through `venues/incense.gd`), crazy paving and paths at ground level, Sunstone's tōrō with moths, a bonsai-curved sakura on its own square plot where the NE tōrō would be (camphor_trees.gd `spots` / `lean`, toro.gd `skip`), moss over the paving only (moss.gd, in the crowd's robe colours) dropping white petals (falling_leaves.gd `shape` "petal", landing on any part's `raised_ground()`), ground fog, and a night sky (`parts/night_sky.gd`, `night_sky.gdshader`: a gradient in the stable hue's complement, small crisp off-white stars with a little bloom, the real sky's stars by magnitude turned for the venue's sun time / date / latitude (`sky_catalogue.gd`, data from `scripts\star_catalogue.py`; `--stars=hash` the old hashed ones), shooting stars in lanes, closed form; `--sky=0`), and fireflies (`parts/fireflies.gd`, `fireflies.gdshader`: glowing dots in the stable's hue meandering under 3 m on the replay clock, flying over what the camera colliders say stands there and pushed off walls and trunks, each trailing three dots; `--fireflies=0`), and rising mist (`parts/rising_mist.gd`, `rising_mist.gdshader`: faint single-colour plumes of metaball puffs rising from vents through the graveyard, sphere-traced in 3D, fading out by 2 m; `--mist=0`, `--mist-set=k=v;...`). Cyclone Hall (`wind_walkers`) is a summit above the
clouds: the plateau is `parts/summit.gd` (`floor_hidden`; gravel in the dohyo floor's clay shader under a
4 cm slab of snow whose cut edge follows Voronoi cells with a rounded lip, then a faceted rock pillar falling
sheer and flaring out ~2 km down into the cloud, a ridge bending down from it south; `clear_rects` clears the buildings' bases too), snow in
`snow.gdshader` (bluish toon, white glitter dots that flash as the half vector between sun and eye meets a
grain's facet); a five-storey pagoda
(`parts/pagoda.gd`, whose static `roof()` curved hip with snow cap `parts/pavilion.gd` reuses: east and
west, four posts, five tiered rows of its own seats, the middle two of rows 2 and 3 a fire_pit.gd hearth with the
wind's `gust` under a smoke hole, its smoke an incense.gd thread whose source follows the flame's tip,
`src_trail`); `parts/summit_sky.gd` (extends
night_sky.gd, stars shared via `sky_stars.gdshaderinc` at `star_strength`: pale gradient, small harsh sun at
venue.gd `sun_dir()`, a flat tone under the horizon; the cloud is `parts/cloud_layer.gd`, being rebuilt: for now a field of
two-tone near-white metaballs in the stable's hue (~20 m, sizes varied) 10 m under the floor, wavering and drifting with the wind,
out past the far peak's band so they cover its foot, `cloud_balls.gdshader`); twisters (`parts/twisters.gd`: incense threads
in the shader's twist mode, two strands wound round each other, orbiting the venue slowly); the far peak from
`scripts\far_islands.py --stable wind_walkers --summit --peak-power 1.0 --below-deg 10` (the map's highest
point, cloud at 5000 m, its own massif left out; far_islands.gd greens its foot and tucks it into the cloud); `parts/cairn.gd` (cairn, a dozen small ones, and a
signpost to every other hall by map bearing), `parts/hawks.gd`, `parts/lens_flare.gd` (octagonal ghosts along sun-centre, hidden when the
depth says the sun is covered; `--flare=0`), snowflakes (drifting_ash.gd `upwind`, `corner`) and wind streaks
(smoke_trails.gd). Prism Hall (`angular_solids`) is a geodesic dome sunk into a pink lawn: `parts/geodesic_dome.gd`
(an icosahedron, vertex up, `frequency` 5 on an 18 m sphere; rows count edges down from the top, every triangle
below `glass_rows` an opaque concrete panel, the rest glass, the ground at the first glass row's lowest vertex,
`ground_y()`; trussed concrete struts, outer chord, inner chord and zigzag web, hubs with a face square to each strut (pentagons, hexagons); glass one flat tint, two by a
hash, with a toon glare that acts as a reflection, `venues/glare_glass.gdshader` (two bars round the sun in reflected-
direction space, sliding over the panes as the camera moves, a pane at a time by its centre's reflection,
`glare_window`; `prism_kit.gd` `glare_mat` / `pane_into`); the door's vestibule in the first glass row turned to
`door_bearing` through one opaque panel over the door's pane and its two neighbours, notched for it, moved in until
it passes the panel, a path out, a landing in, `door()`; grey mounting shoes where struts pass a floor, `shoes_at`),
concentric octagonal
tiers (bleachers.gd at 8 sides with its new `fins` / `columns` / `outer_wall` / `vom_portal` off, `skip_sides`,
`keep_clear`, `nose_round`), `parts/stair_flight.gd` (solid steps from the dome's landing down through a full-height vomitory
slot to the ring, a handrail down the middle), `parts/prism_mobile.gd` (a Calder-spirit mobile of flat-shaded
`prism_kit.gd solid()`s hung from the apex, every arm at its lever-rule balance point, each turning slowly on the
replay clock, the top one the whole mobile's orbit, hard thuds swaying each wire as a damped pendulum; `scale_all`,
`solid_scale`, `drop_scale`, `top_drop`; edges rounded, `prism_kit.gd rounded()`, any convex polyhedron), `parts/pendant_lights.gd` (glowing globes hung from a dome row, `over` +
`above`: each globe's bottom that far over the seated heads under it), `parts/broadcast_camera.gd` (a 1970s studio
camera on a pedestal, up on its own platform among the east stands, panning and tilting to the point between the
wrestlers, `follow_lag`), `parts/aquarium.gd` (the north section: glass front, flat
water tint, Tide Hall's `underwater.gdshader` lens with the camera inside the tank (its new `bounds` planes keep the fog to the tank), a pebbled undulating bed `venues/pebble_bed.gdshader`, crystals, closed-form angular fish, a boids school of 200 small ones `venues/fish_school.gd` recorded ahead of the playhead, and bubbles), fire_pit.gd barrels on the concourse with a pale blue to
pink flame (`hot` / `mid` / `tip`, new `ember_color`, `glow_color`), grass.gd outside (`inner` now also clears its
ground sheet; `sheet_outer` runs the sheet on as a far lawn) and sunset_sky.gd as a day sky (new `sun_flat`,
`cloud_light`; smog, volcano and plume off). A venue can split its sun (venue.gd `soft_share`: a faint twin
light casts only the shadows of meshes on `soft_layer()`, render layer 19), so a structure's shadows (the dome's frame and
lamps here) lie faint while the wrestlers' keep full depth.

The sea lab, `res://sea_lab.tscn` (`sea_lab.gd`, a bare venue: Tide Hall's `calm_sea.gd`,
sky and light round one square pillar, `sea_lab_pillar.gd`, on a real-time clock), is for A/B-ing
the water's surface and the underwater look: `-- [--sea-set=k=v;...] [--under-set=k=v;...]
[--shot=F:\abs\out.png --at=S] [--yaw= --pitch= --dist= --look=X,Y,Z]`; drag orbit, middle-drag
pan, wheel zoom, U dives / surfaces, space pause, `[ ]` speed, R resets the camera.

**Bout endings** (`data/bout_endings.json`, 2026-12-27): how every ending is named (draws: `hikiwake` time up,
`dotai` both at once; `hansoku` the punch foul; the hiwaza fumidashi / tsukite / tsukihiza / koshikudake; every
kimarite we tell apart) is data: inputs (the bout's `end` and `kimarite.features()`'s finish features, each with a
`default` for older replays and a `near` for close calls), named thresholds, derived tests and ordered gates (the first
that fits wins). `sumo/endings.py` evaluates it (`evaluate(features, end) -> (ending, trace)`; `kimarite.name` and
`onto_front` go through it) and `godot_viewer/bout_endings.gd` is its twin; `scripts\ending_check.py [--replays GLOB...]`
checks the rules hang together, kimarite.json's `detected` flags match the endings, and both evaluators give the same
ending and trace (exit 1 otherwise). Edit the JSON, not code, to move a line between endings; a new feature goes in
`kimarite.features()` and the JSON's `inputs`. Replays carry the finish they were named from (top-level "finish":
{winner, t, features}, `FinishTracker.last`; bouts also meta "finish" / "how"; probe's meta "kimarite_features").
The replay viewer's **ending chart** (`ending_chart.gd`; W, the footer's "W ending", `--endings=1` starts on it) draws
the rules as a flowchart along the bottom, the path this replay took lit (swept over the 0.8 s up to the decision),
close calls (one comparison within its feature's `near` would turn a gate) ringed butter, and a card naming the
ending, the closest call and what turning it would have named, with the focused gate's comparisons as bars (hover a
gate or ending for all of it; wheel / drag pans when it is wider than the window).

The kimarite museum is a second scene in the same project: append
`res://kimarite_museum.tscn` after `--path ...`, e.g.
`-- --kimarite=yorikiri --shot=F:\abs\out.png` for one still, or
`-- --sheet=F:\abs\dir [--only=a,b]` for a front + side still of each pose.

The **kimarite deck**, `res://kimarite_deck.tscn` (`kimarite_deck.gd`; F3 "Kimarite deck"): every bout ending
(kimarite.json's 87 plus the rulings hikiwake, dotai, hansoku) as a card, coloured by its category once a replay ended
that way. It opens on the 8 categories (click one, Esc back); Tab / the dropdown picks the deck: all replays, canon
(both sides roster wrestlers), honbasho, or one wrestler's (the endings they won by, "lost to ×n" beside). A seen card's
art takes its first replay's colours (as `Style.recolor`: roster skin, size skin, a drill dummy's greys) and a click
opens that replay with the ending chart (via the F3 switcher, so ← Back returns); unseen cards are grey and washed
(random Memphis skins, or random roster wrestlers on the canon decks, seeded per card); kimarite the rules can't name
(`detected` false) are faint. Counts are `runs/kimarite_deck/index.json` from `scripts\kimarite_deck.py [--show DECK]`
(`sumo/kimarite_deck.py`: replays' head lines only, a per-file mtime / size cache, so a rerun opens only new ones; plus
`data/honbasho/basho_*.json` bouts), which the scene runs itself when the index is missing or a day old (R, `--reindex`);
an ending is what the replay was named when it was recorded (older replays keep older rules' names). The art is
`assets/kimarite_deck/<id>_0|1.png`, the museum's poses (fixed pair) as coverage masks per class (winner / loser skin
and mawashi, clay, straw), baked by `-- --masks [--only=a,b]` on the museum (`deck_masks.gd`, through `KPoses.pose`, so Pairs edits are in
them; `masks.json` keeps each pose's fingerprint, the deck's status line says how many cards' art is out of date, and
`--masks --stale` re-bakes just those) and laid in flat colours by `deck_card.gdshader` (no ink lines: `--card-ink=K` / I to compare; sky, clay and straw near white). `-- [--deck=all|canon|honbasho|ID] [--category=ID]
[--shot=F:\abs\out.png]`.

The hit lab, `res://hit_lab.tscn`, is one wrestler seen face on taking a
scripted run of blows (`hit_lab.gd` SCRIPT, BODY_SCRIPT), for checking hit effects
(`hit_fx.gd`, `nosebleed.gd`, `bruises.gd`): `-- --shot=F:\abs\out.png --at=9 [--cam=face|front|three_quarter] [--wrestler=ID]`;
add `--tilt=ROLL,PITCH [--tilt-at=S]` (degrees, about the head) to see blood follow gravity.
`--blood=FRESH,DRY` (hex) tries other wet / dried nosebleed colours (`runs/nosebleed_palette.png` compares eight).
Bruises are one flat colour a fixed OKLab step (`Bruises.contrast`, ΔE 0.04) from the skin, darker,
greyer and turned toward purple, so they read equally subtle on every skin, with a crisp edge wobbled by
low-detail noise (15 mm); try others with `--bruise-shift=DE[,DARK,GREY,HUE]`, `--bruise-wobble=AMP[,FREQ]`,
`--bruise-tint=HEX[,K]`, `--bruise-blur=M` (`runs/bruise_*.png` compare them).
Lasting marks (bruises, blood) live in a `wounds.gd` per wrestler, shared by the body and its
stat-card portrait (top right in the lab); `--save-wounds=F:\abs\w.json` saves them with the
still, `--wounds=F:\abs\w.json` starts from them with no blows (an after-bout look). In replays,
bruises come from the "events" impacts (`bruise` size from `Wrestler.bruise_size`), and
nosebleeds too (`replay_nosebleed.gd`: nosebleed.gd on the replay clock, each head impact a
blow of strength = its bruise size, re-run from 0 on a scrub back; the `nosebleed` condition
mirrors its rule). Joint injuries (`sumo/injuries.py`: energy taken past a joint's end of range;
the `joint_injury` condition, derived from measurements) show as bandage wraps either side of
the joint (`wraps.gd`): in bout replays from meta `"wraps"`, on cards and posed wrestlers from
the canon ledger (`areas_now`).
The skin moves without the physics knowing (`skin.gd`, `skin.gdshaderinc`, included by
toon / outline / toon_mark / wraps / face_art / blood, world space, uniforms per body part so
marks, hair, wraps, face art and nosebleeds ride it; anything new drawn on the skin rides too
if its shader includes it, calls `skin_displace` in `vertex()` and its mesh hangs under its
part node, where `skin.gd` finds it): a dent and ring per blow (size from the smacking force, sharpness from the
closing speed; replays log every one from `HitConfig.ripple_force` up as "ripples"), the skin
pulled toward a gripping hand and snapping back (grip rows carry the anchor and pull), and
soft parts jiggling from the body's acceleration, and the belly and chest **squashed** where a body presses in
(`skin_squash`, read off the posed capsules each frame, no replay data: two soft parts meet on a flat face halfway
through their overlap, a firm part leaves its shape, the skin round it swells by ~0.6 of the depth, `BULGE_*`; the
other wrestler's Skin from `Skin.link`, own parts only where the physics lets them collide; `--jiggle=0` drops the jiggle, `--squash=0` the squash, `--bulge-max=M` caps the swell round a press (0.03 m; 0 no cap), to
compare; docs/soft_belly.md). All closed-form in the replay clock, so
slowmo and scrubbing work; spreads through joints (`MAX_HOPS`, `HOP_FADE`). In the hit lab:
`TAPS` / `GRABS` / `JOLTS`, G + drag grabs, J jolts, `[ ]` or `--slow=K` slow the clock,
`--skin=K` scales it (0 off), `--cam=side` shows it in profile, holds slide and tear as the
physics' do at full strength (`GripConfig.reach_*`, the stretch where a hold slips: 6 cm flesh,
8.5 cm mawashi; `--reach=FLESH[,MAWASHI]` to try others), `--grip-max=M` the most a grip pulls the skin. `--profile` runs the lab's script once,
vsync off, one step a frame, and prints per-frame costs (skin update / record and jiggle vs
sources, each part of the hit effects' redraw, CPU / GPU render time); `--skin=0` for a
baseline, `--profile-hits=N` adds N spent blows first.

The dust lab, `res://dust_lab.tscn`, is the dohyo's clay dust (`dust.gd`) on its own:
a looping script of ground impacts (a ball dropped on the clay, 2.5 kN to 12 kN smacking
force) and foot slides (a sole dragged over it, light shuffle to hard plow). Light dust is
puffs merged into one metaball cloud, medium is slugs (pellets whose trail is the pellet's
own width, slightly tapered), heavy adds a ring on the clay (`dust_ring.gdshader`). Each
source is one cluster raymarched by `dust.gdshader` in a box round it: smooth union for the
puffs, round cones for the slugs, flat two-tone light, a world-space ink line (`outline_w`, inner ones
too), depth written. Closed form in time like the skin. Sources take physical units
(`impact(t, at, smack N)`, `slide([t, at, vel, load])`) so replays can feed them directly.
In replays the feet's slides feed it (`event_icons.gd` works them out from the frames into
`slides`, with the per-frame foot loads; `replay_viewer.gd` builds the dust), and so do ground
impacts: the events' "thuds" (`SumoEnv._note_thuds`, recording only: each own geom's ground
force spike, measured like the impacts, from `ripple_force` up; none in the first `THUD_SETTLE`
s while the bodies settle), so stomps, falls and hands slapping down raise dust. The bout-ending touch (`event_icons.gd`
`win_touch`, the loser's first touch at the end) gets a ring and echo in the winner's colour
whatever its force (`dust.win`, `WIN_*`), with dust too if its thud (same part, within
`WIN_THUD_DT`) reached `IMPACT_MIN`. Blows landing on a wrestler (the impacts that used to
get the "hit" icon) fling 1-3 pellets in the hit wrestler's colour off the spot (`dust.hit`,
`HIT_*`; `event_icons.gd` `hits`), shrinking away in the air after `hit_life` 0.3 s (`--hit-life=S`, -1: falling to the clay and sinking like the dust's); the lab plays two (`--only=win`, W makes clicks win touches).
`-- [--only=impact|slide|win] [--shot=F:\abs\out.png --at=S] [--yaw= --pitch= --dist= --look=X,Y,Z]`;
click the clay for an impact (1-5 force, shift hardest), `, .` step while paused.
Clay marks (`clay_wear.gd`, on by default, `--clay=0` off): the `clay_dent` / `clay_skid` conditions
(thuds from 1.5 kN, loaded foot skids; read from replay head lines, so they agree with
`canon_ledger.gd dohyo_at`) dent the mound's top a tone darker and scrape it a tone lighter,
both smoothing the clay's grain (dohyo.gdshaderinc `wear_*`). Every dohyo replay shows this bout's
(appearing on the replay clock) and, for a honbasho bout (meta basho / day), its basho's
earlier bouts from the canon ledger, one sweep per canon day; `--clay-from=DIR[,DIR/*_x_*.json]`
paints those replays (name order, via `CanonLedger.from_replays`) under it as the earlier
bouts, `--clay-per-day=K` (10) bouts a day, each day's sweep fading old marks to the lightest
tone (`DAY_FADE`, `KEEP`), `--clay-bouts=N` the last N; `--clay-tone=DARK,LIGHT` per-step shares.
Replays without a head line are read whole (slower; `scripts\measure_replays.py` fixes that).
The thud and win rings have no ink rim (`--ring-ink=M` draws one M wide, 0.006 the old). `--dust=0` in the replay viewer leaves all of it out (dust, hit pellets, the win ring), e.g. to snip what it would cover. Impacts raise dust from 2 kN and ring from 8 kN (`IMPACT_MIN`, `RING_FORCE`); every colour is
mixed 35% toward the dohyo's clay (`clay_mix`, `--clay-mix=K`; `runs/dust_clay_mix.png` compares).

The makuuchi dohyo-iri, `res://makuuchi_dohyo_iri.tscn`, shows each side (east,
then west) in kesho-mawashi (`kesho_mawashi.gd`, `kesho.gdshader`; a fringe of sagari
tassels on the hem, `kesho_fringe.gd`, sagari.gd's sim reading a posed wrestler) standing round
the dohyo while the camera circles once. It emits `finished` after both sides and
loops when run on its own. For a still: `-- --shot=F:\abs\out.png [--at=S]
[--side=east|west] [--view=DEG] [--back=M]`; `-- --orbit=2` runs it fast.
Shikona kanji come from `data/kanji.json` (`shikona_kanji` in each wrestler file);
on the aprons they are white Dela Gothic One packed by glyph outline, with the stable
icon on the top section in a near-white tint of the wrestler's hue.
The stat card of the wrestler nearest the camera is on the right; on the left, the
English text banzuke (`text_banzuke.gd` with `embedded`: drawn once off screen, column
rects in `columns`) dimmed but for a box sliding onto that wrestler's column
(`banzuke_focus.gdshader`, ringed in their tegata hue), hung as a scroll (`unfurl.gd` kakejiku, drawn live
with `set_page`) that unrolls as each side fades in and rolls up as it fades out, and their tegata above it.

The kenshō parade, `res://sponsor_flag.tscn` (`sponsor_flag.gd`): one yobidashi per
sponsor string, evenly round a circle just outside the bales, facing out and
sidestepping once round with a banner (a `Style.TRAIT_HUES` pastel; on the face, out
to the crowd, the English in stacked capitals down the left, a word a column up to 3,
and the kanji down the right edge, Yuji Syuku emboldened, ink; the rear plain cream
backing inside a 6 cm border of the banner's colour). Sponsors are `ENGLISH=漢字` (or
just English); none given, `--count=N` (6) made-up ones from `sponsors.gd` `PRODUCTS`,
picked by the seed. Fade in,
hold, the lap (eased; its speed comes from `--length`, default 40 s; pulsed: everyone slows as each
walker passes in front of the camera, `PULSE_*`, the quick speed fitted so the length holds; the
first walker starts in front and one stands there at the end, `--pulse-log`), hold, fade out,
`finished` (loops alone). Closed form in time (`set_time`, `set_show_time` for shows).
The banners sway (`banner_sway.gd`): the cloth's middle line as two point masses from the
crossbar (carried rigidly) with gravity, a bending spring, air drag (strong across the cloth),
a light breeze and the pole as a stop, the bottom bar's twist a bifilar pendulum; stepped at
120 Hz over the whole scene as it starts (a poster's again when its page arrives) and looked up,
so scrubbing and stills hold; `unfurl.gdshader` `sway_*` (`UnfurlPaper.set_sway`) bends the page (its rows kept along the bar, a swing along it shearing the page, so the top corners stay on the bar)
along it and the bottom rod follows. The sponsors' faces are drawn once into a texture (`_face`)
and hung as paper too. `--sway=0` hangs them straight, `--sway-log` prints each one's.
Ground as the replay viewer's: bare dohyo, or `--venue=ID` with its light and crowd
(the scene hands crowd.gd an empty `replay`). `-- [--flags="KUMO SAKE=雲酒|CARP RICE"]
[--count=N] [--length=S] [--venue=ID] [--seed=N] [--start=DEG] [--shot=F:\abs\out.png --at=S]
[--yaw= --pitch= --dist= --look=X,Y,Z]`. The yobidashi (`yobidashi.gd`) is the gyoji's
figure and rig (`announcer_figure.gd`), kinematic: skin a random point on the wrestlers'
gradient (`Style.memphis_skin`), cream robe, poses stand / move 1 / move 2 with the pole
held to their right, `walk_pose(dist, dir, stride)` planting each foot as the other steps.
By default (`--banners=posters`; `--banners=sponsors` or any `--flags` for the sponsors' banners above) they carry
the league's posters as hanging scrolls on the crossbar (`unfurl_paper.gd`, each unrolling as its walker comes in front of the
camera, rolling up staggered before the fade out): the world map's print (borderless and square, `--borderless`, 1.6x as wide: `POSTER_WIDE`), the English, kanji and picture banzuke, the ukiyo-e
crowd banzuke (`ukiyoe_crowd.gd`) and the top of the order's ukiyo-e portrait, drawn
off screen as the scene starts by `poster_pages.gd` (`make(kind)`, `made`); a `--shot` waits for them.

Two banzuke posters, each drawn at a fixed page size in its own viewport
(`--size=1800x2400`) and hung as a scroll that unrolls (`unfurl.gd` kakejiku, `poster_from`; `--flat`: the
page fitted flat to the window); `-- --shot=F:\abs\out.png` saves the page. `res://text_banzuke.tscn` is the printed sheet, in English by default; `-- --kanji` gives
the kanji sheet: kanji only, East right / West
left, top ranks at the outer edges, three tiers, column width, size and stroke weight
(`banzuke_ink.gd`, FontVariation embolden) by rank; stable kanji (`kanji.json`
"stables") stand where a real one has the birthplace; the ink is textured by
`banzuke_ink.gdshader` (patchy thinning, specks, rough edges; tune its uniforms), rules
wobble and a few spatters (`SPATTERS`, seeded) land on it. The English sheet
(the default, `english`): capitals in Yuji Syuku's Latin
(`--font=PATH` for another face; a "wght" axis is used if it has one), letters
stacked (`--layout=rotated` turns them like a book spine), a much wider stroke range
by rank (`_strength`), and each stable's icon in place of its name:
`assets/stables/<stable_id>.png` drawn as an ink silhouette (alpha only), else the
placeholder `assets/icons/spiral.png`. Both centres list the elders (each stable's
`master` / `master_kanji`) and close with the basho at its host's `arena` and "written on
an auspicious day" (吉日); stables (which also carry a `hue`) host in turn by id
(`banzuke_data.host`). `res://picture_banzuke.tscn`
(English and inked by default; `-- --kanji` the kanji poster, rendered; `--inked` / `--no-inked` override)
is the same order as a poster of posed wrestlers in kesho-mawashi (ortho camera),
names by the heads, and four gyoji (`announcer_figure.gd`) down the middle. `--mode=poses` stands each
wrestler in their "a_" stat card's pose (`poses.gd for_wrestler`, still in kesho-mawashi); `--mode=ukiyoe` lays
their ukiyo-e figures (and the exported gyoji's, else the 3D one) at the same spots and sizes, cut as the crowd
banzuke cuts them (`ukiyoe_crowd.gd figures` / `gyoji_figures`), printed lightly washed (`UK_WASH`), mirrored to face
the centre by where the chin points. The gyoji
(names, kanji, rank, skin / robe / gunbai colours) are `data/gyoji.json`, most senior
first (`banzuke_data.gyoji`); both banzukes show the first four. The English poster
(`english` + `inked`) is where its print look is being tuned: figures
rendered in their own transparent viewport with every toon material flattened to hard
two-tone (`_flatten`, `PRINT_SHADE`), laid on the paper through `banzuke_print.gdshader`
(thinning, specks, rough edges), lettering through `banzuke_ink.gdshader` with spatters, no
foot or cast shadows (they banded the bodies; the shade comes from the side light,
`PRINT_SUN_YAW`), the host's icon and arena (stacked, boxed from the heading's rule) over the gyoji, which are packed low (`EN_GYOJI_STEP`), every stable's icon between BY YOUR LEAVE and BANZUKE N; gyoji sized to `GYOJI_HEIGHT` of a wrestler's head height. Ranks come from
`banzuke_data.gd`, which reads only the wrestler files' `rank` (the single source:
`sumo/honbasho.py` rebuilds its banzuke from them and writes them back; a new roster
is ranked alphabetically, `honbasho.seed_ranks`); `--titles=Y,O` hands the top Y
yokozuna and O ozeki for a preview.

The banzuke shuffle, `res://banzuke_shuffle.tscn` (`banzuke_shuffle.gd`), animates either banzuke
from one basho's order to the next. The text sheet draws embedded twice (text_banzuke.gd `part`
"frame" / "columns", with `columns`, id -> page rect), the frame cross-fades and every wrestler's
column flies on a paper slip with a hard shadow; `--picture` moves the poster's own figures live
(`picture_shuffle.gd`, extending picture_banzuke.gd: built once with everyone, each holder moved,
scaled and turned per frame, names and ranks redrawn by the head, old fading into new, no slips).
Both follow paths from `shuffle_planner.gd` (generic: id ->
Rect2 before / after; bowed curves, a dip in size, delays, picked by coordinate descent to overlap
least; exits off the nearest edge, then moves, then entries; closed form, `set_time`). Before is the
histories' last basho (`banzuke_data.order_at`), after the files' ranks; `--demo [--seed=N]` (and
with no history yet) a made-up shuffle with a retiree and a newcomer. `-- [--picture] [--demo]
[--kanji] [--titles=Y,O] [--length=S] [--hold=S] [--paths] [--shot=F:\abs\out.png --at=S]`; space
restarts, P the paths.

The walk lab is another scene: `res://walk_lab.tscn`. It needs the Python side
(`scripts/walk_lab.py --serve`), which the scene starts itself from `.venv` if
nothing is listening on port 8765, and stops on exit. For a still:
`-- --shot=F:\abs\out.png --at=5 --cmd=1,0 [--grid=3]`; add
`--height=0.8 --params=helpers_idle=1` for a crouch. Headless checks of the
gait don't need Godot: `.venv\Scripts\python.exe scripts\walk_lab.py --eval`
(`--height 0.9,0.8 --set helpers_idle=1` for crouched).
The forward and backward walks each have their own parameters (`GaitParams.*_fwd`
/ `*_back`); retune one alone, leaving every other walk untouched, with
`scripts\tune_gait.py --space fwd` (or `back`).
Speed past the walk is the same command (`docs/locomotion.md`): the forward walk command runs
from -1 to `GaitParams.c_top` (3.5), +1 the walk's 0.6 m/s, each unit past it `v_ext` x sqrt(k)
m/s more (~4.1 m/s at the top on the median); past +1 strides are sized for the body's own speed
plus `stride_lead`, and the jog's own `*_jog` params blend in by that speed up to `v_jog`, while
the feet's target slew (`RUN_FOOT_SPEED`) and the joint PD's velocity target (`Wrestler.qd_des`)
open up by the jog share (`Gait.jog`); past `v_fly0` (1.8 m/s x sqrt(k)) the swing share rises into a flight phase (`swing_fly`), the gait clock reward and touchdown bonus following it (`Gait.swing_now`). Below +1 nothing changed. The action vector is 39 wide
(the march and the sprint were removed 2026-11-24; older 38-wide policies lose their last two
outputs on load; the pelvis roll, `A_ROLL` 36, came 2026-12-12: 36-wide policies load with a zero row for it
and their Adam moments carried, `train.py _carry_adam`; the elbows' swivel, `A_SWIVEL` 37-38, came 2026-12-14,
inert unless `BodyTune.elbow_swivel`, on since the new body's bake (2026-12-16): docs/body_pipeline.md "The elbows'
swivel"). Actions are clipped to per-dim caps, +-1 but for the
high shiko's (`wrestler.A_LO / A_HI`: feet up 2.2 and out 1.8, feet's yaw +-2, roll +-1.7, head sideways +-1.4,
hip height down to `HEIGHT_MIN` 0.42), under `BodyTune.wide_caps` (HUMAN, both wrestlers; without it +-1 and the 0.6
floor, as policies before 2026-12-12 were clipped: docs/ceremonies.md "What the high shiko needs"). In the lab: hold F (or the right trigger) to take the forward command toward
c_top, `--cmd=2,0`; `walk_lab.py --eval --run`, `tune_gait.py --space jog`. Ghosts in the walk lab
(G, `--ghosts=0`): where the gait sends each foot (discs) and hand (balls). The asked speed past
1 m/s is compressed in the observation (`env.encode_vel`) and its two VecNormalize columns frozen
(`env.FROZEN_OBS`, `sumo/frozen_rms.py`); the `run` rung (`stages.Run`; its `running` type starts mid-stride from motion capture, `sumo/run_starts.py`: Mixamo clips dumped by `scripts/mocap_dump.gd`, built by `python -m sumo.run_starts --build`) sits after recover, its
intent label the walk command for the asked speed, and its info has `authority` (body speed / gait
speed while jogging). The lunge and the tachiai drill are planned in `docs/running.md`.
`tune_gait.py` has modes (docstring has the details): `tune` (pycma CMA-ES; ends a run on
convergence/`--patience`, `--restarts N` for BIPOP restarts, `--minutes`/`--max-evals` bound it),
`screen` (Latin-hypercube map → CSV, parameter-importance report, `*_starts.json` for
`tune --starts`), `rescore` (does the cheap ranking hold at full fidelity?) and `probe
--param NAME` (one-parameter sweep). `--fidelity cheap` (middle body, 5 s) is for quick
probes and never writes `data/gait_params.json` by default.
On the human-goal body (H 1.0) the scripted gait alone no longer stands (passive damping, gains and the
damping ratio each sink it; docs/experiments.md "What keeps the run slow on the human body?"), so
tune the jog with the policy in the loop: `scripts\tune_gait_policy.py --name N [--seeds 12] [--gens 25]
[--workers 6]` (CMA-ES over tune_gait.py's JOG_SPACE, each candidate scored by the frozen humanized
policy's run rung episodes: success + hold speed / asked; `runs/gait_tune_policy/<name>/`), then
`--validate --seed0 1000` on fresh seeds, and `--write` to merge best.json into data/gait_params.json
(backup beside it; the ladder's next chunk trains on it). Its scores are chaotic (float rounding flips
episodes): use many episodes, and A/B a winner trained before adopting it.

The shikiri lab (`scripts/shikiri_lab.py`, `sumo/shikiri.py`; no Godot scene) finds
each body's shikiri crouch that balances on flat soles with the fists just off the
clay: a static CMA-ES solve in task space through the wrestler's own IK, then a
refine with physics in the loop (posed, joint targets frozen at `HOLD_EFFORT`, a few
noisy starts). `--build [--grid 5] [--depths 0.55,0.6,0.65]` writes
`data/shikiri_postures.json`; `--check [--roster] [--old]` holds the table's (or the
old fixed `SHIKIRI_POSE`'s) starts on the eval bodies / roster. Every shikiri start
(`shikiri_rise`, harder_perturbed's shikiri share, the `sumo` stage) goes through
`stages.shikiri_for`: the nearest grid body's joint angles and pitch (elbows bent
further for long arms), or the old pose without a table (`SUMO_SHIKIRI_TABLE=none`
forces that; `=path` tries another table).
To watch it: `res://shikiri_lab.tscn` plays every roster wrestler (`--eval`: the eval
bodies) held in their pose side by side, O swapping in the old pose, from
`runs/shikiri_lab.json` (`shikiri_lab.py --record`, which the scene runs itself if
the file is missing; `--rerecord` after a new table). Still: `-- --shot=F:\abs\out.png
[--at=S] [--old]`.

The lift lab (`scripts/lift_lab.py`, `res://lift_lab.tscn`) finds the best scripted
belt lift (tsuri) per pair of eval bodies against the drill dummy: CMA-ES over a plan's
knobs (grip spot, sink, rise, pull in, lean back, hips, timing), scored on the share of
the lifted one's weight carried (`strategies.SlotTracker` `carried`, Newton on their whole
body) plus time held off the clay. Bodies are eval bodies by name or `pNN` (height and
weight at the league's NNth percentile). Each `--set NAME` is a folder `runs/lift_lab/<NAME>/`:
`core` (default) lifts with p10 / p90 against p0 / p75 (what most wrestlers face),
`extremes` is the eval bodies (`--pairs diag`). `--search [--set S] [--pairs core|diag|all|A:B,..]
[--warm extremes] [--gens 20] [--procs 6]` merges into the set's `best.json` (`--warm`
starts from another set's top plan); `--record` writes the replays and `index.json`
(the scene records them itself if only best.json exists); `--show A:B` prints one run.
The scene plays each pair's replay (main.tscn embedded) with a carried-share graph
(coral bands: off the clay). `-- [--set=core|extremes] [--pair=p10:p75] [--shot=F:\abs\out.png --at=S]`;
arrows switch pairs, `[ ]` speed. `scripts/lift_probe.py` is the earlier one-plan probe.

The leg lab (`scripts/leg_lab.py`, no scene: watch its replays in the replay grid) tests the
planned "legs" slot's two moves and their sticky-contact helps before any training: a scripted
**hook** from a clinch (hands on the belt, a foot swung behind B's near leg, the drive only once
it is there; help: the sliding foot, a capped force drawing A's foot round behind B's shin once A's
lower leg is within 20 cm of it; `LEG_LATCH=1` adds the older latch, `LEG_SLIDE*` env vars try others; `LEG_FADE` how a help fades with its level)
and a scripted **grab** (in low, both hands to one thigh, lift and drive; help: the sticky thigh,
`grip_snap` within 20 cm onto it and a wrap-strength hold), against the drill dummy. A win is judged
by the legs slot's own rule, `strategies.LegsWatch` (B down after I worked on one of their legs while
its foot bore weight, that foot then unloaded; docs/strategies.md "Legs"), not by kimarite's names.
`--search [--move hook|grab] [--set S] [--pairs core|A:B,..]` (CMA-ES over each plan, 4 seeds a
plan) merges into `runs/leg_lab/<set>/best.json`, `--levels [--seeds 16]` plays the best plans on
fresh seeds at help 1 / 0.5 / 0 (`--level-list` others), `--record` writes help-1 and help-0 replays
(`--record-seeds N --record-levels 1 --out DIR`: N seeds each, named `..._sNNN_pass|fail.json`, meta
"success" the rule's verdict, for the replay grid's PASS / FAIL), `--show move:A:B`.

The reach lab (`scripts/reach_lab.py`, no scene: its replays go in the replay grid) scripts the grip menu
(`sumo/grip_menu.py`, the holds a grip rung would cue: belt anywhere, belt behind the hips, a hand on each wrist, both on
one wrist, a hug, hooks behind the head / on the shoulder blades / behind the hips; each a path of waypoints round B and a
hand test by where it touches, contact or hold) against each dummy posture (pull's four and the lab's "reach"), per eval
body: by default from a stand start (the pair face to face at the grip's gap, A's pelvis held until placed) against a
stone B (pose held, braced and anchored with drills' brace / anchor), the policy keeping the legs, then a whole-body test
pull; per plan placed, time on the grip, the pull it carried (along B's facing plus down) and that pull counted only while
A's own XCoM is inside its own feet ("balanced"), A / B down, a FIRM count. `--start moment` / `--dummy rung|statue` play
from the live policy's moment of reach against pull's dummies. `--record N` writes `<out>/replays/`.

The strike lab (`scripts/strike_lab.py`, `res://strike_lab.tscn`) A/Bs drills_advanced's strike
help (`Drills.thrust_*`, `strike_walk`, `hh_dist`) with the help forced on, on the eval bodies,
the same seeds per setting: `--search [--set S]
[--grid "thrust_back=0.1,0.3;thrust_hz=2,3"] [--seeds N --seed0 S] [--dummy rung|still|limp]
[--difficulty D]` (gate dials by default; `--difficulty 0` the hand-hold's start; `still` B standing,
`limp` standing with slack arms holding nothing) writes `runs/strike_lab/<set>/results.json` (wins,
A falls, open blows over 300 N and on B's arms, B advancing vs standing), `--show` prints it,
`--record --settings a,b [--seeds 2]` the replays (also a replay grid folder). The scene plays them
side on with a stem per blow (smack N, 300 N line; left hand sky, right lilac, fists coral):
`-- [--set=core] [--setting=NAME] [--episode=BODY_SEED] [--shot=F:\abs\out.png --at=S]`; left /
right episode, up / down setting (the same start), `[ ]` speed.

The replay grid, `res://replay_grid.tscn` (`replay_grid.gd`), plays several replays side
by side on one shared clock, for comparing matched episodes (same seed, different variant):
each cell is main.tscn's viewer embedded in its own SubViewport (own world), labelled with
the file name and meta "note", and once its episode ends it holds the last frame with a frame
and tag in the verdict's colour (A WON / A LOST / TIME UP, kimarite, PASS / FAIL, return R);
until then a counter bottom left sums its "train" "reward" up to the clock.
Each wrestler (props aside) has the viewer's body-only stat card in the cell, A left, B right,
fitted to its height, off by default (hard to read at grid size): C toggles them, `--cards=body` starts with them on.
`-- --replays=F:\abs\a.json,F:\abs\b.json` or `-- --dir=F:\abs\dir [--match=*_hiki_*.json]`
(comma-separated globs, sorted by path; a glob with a `/` matches the path under `--dir`, so `--match=*/w100_*.json`
takes every subfolder's, and `--recurse` makes name-only globs search subfolders too; such cells are labelled
`sub/name`), `[--cols=N]` (default: biggest cells), `[--shrink=K]`
(cells at 1/K resolution), `[--page=N [--start-page=K]]` (N at a time, 6 by default, rounded up to whole rows when `--cols` is given: 8 for 4 cols, 10 for 5; cells sized to the page's;
PgDn / PgUp, Home / End step pages, only the page's replays loaded), `[--fx=icons,sagari]` (the default; add `dust`, `skin`, `gyoji`, or
`all`, which is ~11 fps at 24 cells against a steady 60), one camera for all with the usual
`--yaw= --pitch= --dist= --look=`. Space pause, arrows step, R restart, `[ ]` speed, F follow,
the bottom bar scrubs, click a cell to toggle it full-window (Esc back; `--solo=N` opens on cell N), drag orbit, wheel zoom.
`--bench=S` prints medians of the frame, script, render-CPU and all viewports' GPU time (vsync off) over S s once the page
has loaded, then quits (with the ladder training, frame times swing ~30% run to run: interleave runs to compare). A hidden cell's
SubViewport stops drawing and its ink view follows (`ink_view.gd` mirrors its host's update mode): before
2026-12-19 the hidden cells' ink kept drawing, grown to the full window, so a solo cell was slower than the grid.
`-- --shot=F:\abs\out.png [--at=S]` saves the whole grid. For example:

```powershell
& "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe" --screen 0 --path F:\godot\sumo-sim\godot_viewer res://replay_grid.tscn -- --dir=F:\godot\sumo-sim\runs\hand_probe --match=*_advancing.json
```

The policy showcase, `res://policy_showcase.tscn`, puts a trained policy under the
user's control (keys, gamepad, on-screen stick / turn bar / panel). Two modes (`--mode=`,
the panel switches): **play** (default, `controls.PlayControls`) drives the ladder's best policy
like a game character in crouch_walk (whose command carries velocity, facing and hip height):
left stick / WASD walks relative to the camera within the walks' trained speeds (an ellipse
of forward / back / sideways tops), right stick / drag turns the camera, B / Shift held sprints
to the run rung's top at its dials (facing turns to the stick, hips stand, the asked speed
ramps at the run's rates and only as far as the hips face the way), L3 / C toggles the crouch,
d-pad / Q E its depth, R3 / F held faces the camera's way; other buttons left free (bindings
are the schema's "keys" / "pad"); for policies that trained crouch_walk (run_info's rehearse
list counts). **rung**: the stage's own command, as below. Like the walk lab
it starts its server, `scripts/showcase.py --serve` (port 8766), from `.venv` and
stops it on exit (its output in `runs/showcase_server.log`, whose last line the scene shows if
it dies); `scripts\showcase.ps1 [-Mode play|rung] [-Run R] [-Which W] [-Stage S] [-Check] [-List]` runs the server
in the terminal and the scene beside it, restarting the server if it dies; `-- --run=median_crouch_walk --which=best|latest --stage=NAME`
pick the policy (default: the ladder's current rung) and the stage it runs in (its
own or one it rehearsed); the panel switches both live. What it can be asked for
comes from the stage, not the policy: `sumo/controls.py` has an adapter per stage
family (none / walk + turn / + hip height) that sends a control schema and writes
the inputs into the stage's command; a new stage family needs a new adapter there,
not viewer changes; the run rung has its own (`RunControls`: the stick sets Run's target speed,
its own ramp carries the asked speed there). In its own stage a run plays at its dials where
training has got to (run_info + difficulty.json; no hand-hold), so the controls' ranges are what
it trains at now. Turning is steered (the policies never trained on it; see
`WalkControls`). The scene embeds main.tscn's replay viewer in streaming mode
(`load_replay_data`, `stream_pose`). Still: `-- --shot=F:\abs\out.png [--at=S]
[--inputs=move=1,0;height=0.8;turn=0.5]`. Headless drive of a policy through every
control: `.venv\Scripts\python.exe scripts\showcase.py --check [--run ...]`.

The hair lab, `res://hair_lab.tscn`, is one wrestler seen from behind wearing
body hair (`body_hair.gd`: two patches on the upper back and one on each upper
arm, in a style from `assets/body_hair/<style>.png`: straight, curly, ...): `-- --shot=F:\abs\out.png [--cam=back|high|three_quarter|side]
[--wrestler=ID] [--hair=STYLE|none] [--amount=A]` (amount scales the patches). Each wrestler starts in their roster style (`"body_hair"` in their
data file, absent for none; `roster.assign_body_hair` deals them out); H cycles the styles, then none.

Self-play replays carry meta "gen" (`sumo/generations.py`: per prefix the generation and role, challenger /
champion / former champion from `ladder.match`, learner / pool from `live.py`), which the stat card shows as a pill
beside the rank; self-play's B (a stage with an `opponent_pool`) is no longer drawn as a prop. Mawashi
mark training (`Style.mawashi_kind`, after real sumo's black / white practice belts): every training episode's
wrestlers (replay top-level "training", from `sumo/replay.py`; older replays: any with props) wear a cream one
tinted by their mawashi hue, self-play's new generation (challenger / learner) a charcoal one, the past
generation cream; bouts keep the full colour, props their greys (`Style.TRAINING_MAWASHI`). (A topknot lab
for the same job was tried and dropped as too detailed for the look: commit 1c2376c.)

The post-bout interview, `res://interview.tscn` (`interview.gd`): one wrestler on the floor off a
corner of the dohyo (a venue with a prop there shifts the spot, `SPOT_SHIFT`: Caldera's slides off
its corner fire barrel, which then stands between them; ring-side, the venue's empty cushions behind them: crowd at 0%, no shimpan,
crowd.gd `shimpan`; with `--crowd=` anyone seated on the line to the camera is hidden, the host's
`crowd_clear`), shot waist up, wearing what the bout left on them (from the replay, as the viewer
derives it: bruises, the nosebleed's sim run through the bout on the posed head, joints hurt in it
flushed red by swelling.gd, the wraps worn into it via posed_wrestler.gd `wrap_areas`; a hurt or
wrapped arm swaps hands-behind poses for hands-in-front; `--marks-debug` prints them), answers the
announcer's question in one line, then fades (`finished`; `set_show_time` for announcer shows). The
announcer (announcer.gd, to the wrestler's screen left, a two-shot) asks it holding the mic to
themselves (pose `mic_self`), then swings it out (`mic_out`); the mic is `assets/icons/microphone.png`
as a flat card in the right hand (icon_cutout.gdshader: the gunbai's look, but solid, so the
outline passes sort against it), aimed at whoever speaks.
`--announcer=0` (or a file without a "question") leaves them out: the wrestler alone, a single. Both
speak bebebese with Rhubarb mouths; each line shows in a speech bubble by its speaker's head
(`speech_bubble.gd`: a plain rounded box in `Style.PAPER`, no border or tail, words appearing as
spoken, sized for the whole line; placed up on a side, centred above, or beside the head, whichever fits on screen without
covering it), and a rounded name plate with the shikona sits by the wrestler's belly; the scene fades
in and out through the same cream (the dohyo-iri's). It plays an
`interview.json` from `.venv\Scripts\python.exe scripts\interview.py REPLAY [--b] [--explain | --dry]`
(`sumo/interview.py`, docstring has the rules), which derives everything from the replay: wrestler a
(east), or b with `--b`; the venue (meta "venue", else the east wrestler's stable's hall); win / loss;
and the reason: a kept highlight's best-ranked interviewable category, else the most remarkable one,
each scored on one rarity scale (-log10 of the share of bouts at least that remarkable: the
highlight rounds' pooled `quantiles` / `event_counts` in index.json once 300 bouts apply, until
then a rough typical / notable pair per category, `ROUGH`); `--explain` / `--dry` list every
category's value, score and source. For the role reasons (tachiai, thud, hand_smack, kick, blows,
foot_plow, belt_hold, drain, lift) whether the wrestler is the category's subject ("me") or the
opponent is ("them"), from `highlights.roles` (half score with no clear subject). `kimarite_<name>`
only when rare: under 3% of the bouts in honbasho results and highlight rounds' `kimarite_counts`,
real sumo's shares (`KIMARITE_PRIOR`) until 200 are seen. `--wrestler ID`, `--reason R`,
`--venue ID|none`, `--corner` override; it then plays the interview in Godot (`--no-and-play`: just build;
`--no-announcer` passes `--announcer=0`). The question is `data/interviews/questions.txt` (quotes.txt's
headings, one `ask:` each, written to suit all six personalities' answers), looked up at the key the
answer was found at, voiced at `ANNOUNCER_PITCH`; the file always carries it, the scene decides.
Each wrestler's two special traits name one of six personalities (`data/personalities.json`: stoic,
showman, submissive, grump, worrier, philosopher; anchors, voice semitones and rate, resting mouths,
pose; "pairs" by `--assign`, hand-editable); pitch from height and weight z. Lines are
`data/interviews/quotes.txt` (one per reason x outcome x role x personality, fallbacks; `--check`
finds gaps and repeats, questions too). `-- --interview=F:\abs\interview.json [--announcer=0] [--venue=ID|none] [--corner=]
[--no-subs] [--shot=F:\abs\out.png --at=S]`; space restarts; for checking the look, V / W (shift: back)
reload the scene at the same moment in the next venue (replay_viewer.gd `venue_ids`) / with the next
museum_bodies.json wrestler (the line, question and marks stay the interviewed side's).

**Gyoji as people** (`data/gyoji.json`, `sumo/gyoji.py`, twin `godot_viewer/gyoji_dress.gd`): each has a `debut`
(and maybe `retired`) date; rank is never stored, the gyoji serving at a day hold seats by seniority (0-1 tate, 2-4
sanyaku, the rest makuuchi). A honbasho day's bouts go out by prestige (the senior tate takes the top bout; meta "gyoji"
on the replay, "gyoji" on the bout entry); every other replay (training, self-play, probes: `replay.build_replay`,
`gyoji.training_meta`) names a list, one per gyoji the viewer draws (the gyoji, then a jolting stage's staff gyoji),
from the lowest rank up (canon today's makuuchi shuffled, then sanyaku, then tate; the same episode the same draw), and
`GyojiDress.of_meta(meta, which)` reads either; a gyoji left unnamed (older replays, nobody serving) is the anonymous
one (colours triadic to the wrestlers, solid robe, plain butter gunbai). The seat dresses them: the robe's pattern
(`robe_pattern.gdshaderinc`, in toon, on each robe part's own material: small dots, triangles, chevrons, squiggles,
large dots, seigaiha, ichimatsu, confetti, bolder up the seats) in a close shade of the robe drifting in hue head to
toe, every line one weight (2 cm and up, a gyoji's own), projected as a garment is cut (sleeves and legs as tubes
running on across elbows and knees, `GyojiDress.limb_bases` turning each limb capsule about its axis to the bend; the
torso wrapped round its outline; joins only at shoulders, hips and the back centre), and the gunbai's rim and handle
in the rank's tassel colours (`gunbai.gdshader` `rim_*`: purple, purple and white, red, red and white) as its outline,
two colours split left / right (the default), along the contour (`GyojiDress.gunbai_dashes`, baked from the icon), or radially. Each has
their own eyes and mouth (`eyes` / `mouth`, from the file's `face_pool`: the reserved ones near the anonymous gyoji's own "gyoji",
which training keeps). The banzukes show today's top four, dressed; the picture banzuke poses them as announcer_poses.gd's
`gyoji_*` (tagged "gyoji": the announcer never picks them; `GyojiDress.BANZUKE_POSES`, most senior first), each fan held as
`GyojiDress.GUNBAI_HOLD` says (part along the forearm, so moving the hand carries it), and the pose library's Announcer tab draws
that fan on any "gyoji" pose (`--mode=announcer --pose=gyoji_declare`). `res://gyoji_lab.tscn` stands them all in seat order with the anonymous
one: `-- [--only=0,3,anon] [--pattern=N] [--front] [--yaw=DEG] [--day=Y-MM-DD] [--dist=M] [--look-y=M] [--dl=L] [--turn=T]
[--stroke=M] [--rim=out|in] [--rim-split=contour|side|radial] [--dashes=N] [--shot=F:\abs\out.png]`.

The tegata lab, `res://tegata_lab.tscn`, shows wrestlers' tegata cards (`tegata.gd`,
print drawn by `tegata.gdshader`): `-- [--wrestler=ID] | [--sheet [--only=a,b] [--cols=N]]
[--zoom=Z] [--shot=F:\abs\out.png] [--flat]`; one card curls in (`unfurl.gd` curl, `--flat` not). The prints are per-band 2D signed distance PNGs in
`data/tegata/` from `scripts\tegata_lab.py --export` (a capsule hand SDF, warped per
wrestler); `tegata_lab.py` alone writes slice/print/noise sheets to `runs/tegata/`.

Icons (`assets/icons/`, `assets/icons/strategy/`, `assets/stables/`, `assets/body_hair/`) are the user's Google
Drawings in Drive `sumo-sim/icons` (subfolders `strategies`, `stables`) and `sumo-sim/body hair`, rendered by `scripts\icons.py` (`--pull` fetches what changed
and renders it, `--pull --all` everything, `NAME ...` renders from the pulled copies, `--watch [--every S]` follows
Drive; docstring has the rest): resvg (`resvg-py`) on Drive's SVG export at the page's size (720 / 1080 px) in the
drawing's own colours, with every stroked line given round ends (Drawings exports them flat; the corporate-Memphis
look); joins and corners are the drawing's own. Otherwise it matches Drive's PNG export, which the icons were before
2026-12-22, to the edges' anti-aliasing (`--check`: per icon, and `runs/icons/compare.png` for those the round ends
change). `--circles` lists the hand-placed end circles the round ends made redundant. A new drawing becomes
`<its folder's assets dir>/<name>.png`; `AS` writes a few elsewhere (`strategies/sprint` is `icons/sprint.png`, the
body hair styles drop their "body hair " prefix), `SKIP` names the drawings that aren't icons. The Drive side
(`scripts\drive_drawings.py`, run in `.venv-voice`) is shared with `ukiyoe.py --pull`.

Ukiyo-e portraits (`docs/ukiyoe.md` has the drawing conventions): the user's
Google Drawings in Drive `sumo-sim/ukiyo-e` (face sheets at the top, poses in `wrestlers/`, gyoji poses in `gyoji/`:
`ukiyoe.py --gyoji top|all|ID,.. [--export]`, boneless, cyan robe / blue its pattern shade / red gunbai, unseeded
regions robe, docs/ukiyoe.md "Gyoji") (black ink, red bone chains, blue fill boundaries, small filled
circles as colour seeds), skinned to the bones and fitted to each wrestler's height and girth by
`scripts\ukiyoe.py [--pull] [--drawing POSE|NAME] [--wrestlers extremes|all|id,..] [--seed [VARIANT:]X,Y=material] [--size WxH] [--hair STYLE] [--lines dark|hair|all] [--hair-mix T] [--line-mix T] [--look K]` (the replay's look pass printed in: skin and robes deepening toward the feet, a wrestler's skin flushing toward hands and feet by region along the bones; `--look 0` off),
each wrestler from the pose's template nearest their weight (`<pose>_light` / `_median` / `_heavy`, drawn for the
lightest, median and heaviest roster bodies; faces are the 3D art, `assets/eyes` / `mouths`, mapped onto the
drawing's yellow eye ovals and green mouth oval, skinned with the head; body hair, the roster's style, as tapered ink strokes over the drawing's light purple patches (`--lines`: hair, or hair and
outlines, as shades mixed from black toward their colour); drawn at any size: each drawing is put on one scale by its
body's height times the pose's share of standing height, `POSE_STAND`, and every portrait is a `--size` 1080x1440 canvas, one scale
and ground for the roster, heights checked), which writes `runs/ukiyoe/<pose>/` (per wrestler, `sheet.png` ruled in cm,
`check_<template>.png`: bones, skinning, line ends). In Godot: `ukiyoe_portrait.gd` (a Control like `tegata.gd`,
`setup(id)`): the wrestler in their personality's pose (`ukiyoe.py POSE_FOR`, else salt) over their background, the
English name across the top left bare in the sky, a red seal of the shikona kanji top right, the stable's symbol near
charcoal in its hue bottom left, the figure printed by `ukiyoe_figure.gdshader`; its pictures from `scripts\ukiyoe.py
--export` (`data/ukiyoe/<id>.png` clear-backed, `meta.json`; re-export after a drawing changes); the background is drawn in Godot
(`ukiyoe_bg.gd` plans it per wrestler, `ukiyoe_bg.gdshader`; `drift` moves the clouds, `time` sets their clock), sharing
the print's texture with the figure (`ukiyoe_print.gdshaderinc`, one seed);
Face features are drawn too (Drive drawings `eyes` / `mouths`, a named box each; `scripts\ukiyoe_faces.py [--drawing eyes|mouths]` parses them into a preview sheet: tapered ink, the pupil moving within the white; docs/ukiyoe.md "Faces"); the portraits draw their eyes and mouths from them (`ukiyoe.py --faces sheet|art`), and noses and brows from Drive `noses` / `eyebrows` (a pose drawing's light-green nose box places the nose and the brows; a wrestler file's `"nose"` picks a set of their own; docs/ukiyoe.md "Noses and brows").
Every face (replay wrestlers, gyoji, announcer, interview, cards, crowd: all `face.gd`) is drawn ukiyo-e with brows and no
nose by default (`face_ukiyoe.gd` `DEFAULT_MODE`, `face_ukiyoe.gdshader`; in the replay viewer Y or the footer's "faces" button
cycles cartoon (the 3D art) / ukiyo-e with brows and nose / without the nose / plain, `--faces=cartoon|ukiyoe|ukiyoe-brows|ukiyoe-plain`
starts on one in any scene, `--face-scale=K` their size over the 3D art's frame, 1.3 by default): the sheets' eyes and mouths
(`scripts\ukiyoe_face3d.py` exports them to `assets/ukiyoe_face/`), pupils looking at the other head, the portrait brows
moved by effort, balance, stamina, hits and the result (kept 12 px over their eye's top edge, `brow_clear`; the outer part
stretched so they run 1.25 eye widths outward, `--brow-run=K`), and the noses sheet's front noses (`fr`, a wrestler's own set or their build's).
`res://ukiyoe_lab.tscn` `-- [--wrestler=ID] | [--sheet [--only=a,b] [--cols=N]] [--gyoji[=ID,..]] (today's top four
gyoji, `setup("gyoji:" + id)`, their rank's robe pattern laid flat on the exported `<id>_robe.png` mask) [--zoom=Z] [--drift[=K]] [--time=S] [--flat] [--step=T,..] [--shot=F:\abs\out.png [--at=S]]` (D toggles the drift; one portrait hangs as a loose curl, the arrows / space curl it up and away while the next wrestler's rises from below and uncurls upward behind it, `--flat` the plain card).
The crowd banzuke, `res://ukiyoe_crowd.tscn` (`ukiyoe_crowd.gd`) `-- [--seed=N] [--per-row=N] [--flat] [--shot=F:\abs\out.png]`
(N / B step the seed): the roster as one mass in rank rows (top ranks front) from the same exported pictures (meta.json's
`head` circles and `chin`s), heads and faces never covered (placed front to back), printed as the portraits on one sheet (`print_u`; figures
through `ukiyoe_figure.gdshader` at `page_at`) over a #cedbcf panel (`ukiyoe_bg.gdshader` `sky_rect` / `sky_pigment`), a
stable-tinted kanji stamp on each shoulder (`ukiyoe_stamp.gd`, shared with the portrait's seal) and the stamps with bold
stacked English in two strips (the upper half of the heads' names on top, the rest along the bottom, English over the stamps; each strip in rank order), today's top four gyoji
off its corners facing in (`CORNERS`: seats 0 / 1 front right / left, 2 / 3 back; each in their seat's pose, `ukiyoe.py GYOJI_SEAT_POSES`, robe patterned, the back two slid in behind the crowd until their head would be covered, the front two in front of it until they would cover a head or stamp, grey name stamps at the strips' ends by corner); the
page lightly inked (figures washed toward grey and the paper, `WASH` / `WASH_GREY`, paper and panel washed to match);
alone it hangs as a scroll (`--flat`: not).

The unfurl (`unfurl.gd`, `unfurl_paper.gd`, `unfurl.gdshader`): any page texture (banzuke sheet, tegata, map print,
portrait) as paper unrolling flat or rolling back up. `unfurl_paper.gd` is the paper, a Node3D for any world (the
kenshō parade's scrolls; `progress_at(t, open_at[, close_at])` closed form, `max_width`, `top_stick`), lit as toon is;
`unfurl.gd` a Control drawing one in its own SubViewport world so 2D scenes can lay it over themselves (`show_at`,
`poster_from(vp)`: a scene's page copied mipmapped, then unrolled) (`texture`, `style`, `wear`; `unfurl()` / `furl()` in real time, `set_time(t)` from a show clock,
or `progress` 0 rolled .. 1 flat). Live pages: `set_page(node, px[, live])` draws a Control (sized outright) or a
whole show (world_map.tscn `embedded`, driven by its `set_show_time`) into a SubViewport every frame and unrolls that
(no mipmaps: render it near the size it shows at). Closed form: the rolled part on an Archimedean spiral (`core`, `thickness`),
rolling without slipping toward the viewer, so its back shows. Styles: `kakejiku` (hanging scroll: down from a
top stick, rod with knobs; `mount` adds a silk border round the art, none by default), `makimono` (hand scroll, rightward), `split` (from the middle out),
`curl` (a loose curl, for cards). `wear` frays the edges with a crisp noise cut, bites and a darker band.
Lab: `res://unfurl_lab.tscn` `-- [--page=banzuke|kanji|focus|map|tegata|ukiyoe|F:\abs\img.png] [--style=] [--wear=W]
[--mount=M] [--progress=P] [--tilt=P,Y] [--yaw=RAD --pitch=RAD --zoom=K] [--set=uniform=v;...] [--clean]
[--shot=F:\abs\out.png --at=S]`; space unfurl / furl, 1-4 style, P page, `[ ]` wear, `, .` step, drag orbit,
middle-drag pan, wheel zoom, C resets the view (unfurl.gd `view_*`, `place_view`); `focus` is live (the dohyo-iri's highlight sliding over the banzuke),
`map` the world map's print on its show clock. Used by the dohyo-iri, the banzukes, the map's print, the tegata lab
and the kenshō parade.

The Turing lab, `res://turing_lab.tscn` (`turing_lab.gd`), is an animated reaction-diffusion
labyrinth for trying the look (the sim is `turing_field.gd`, which the versus screen uses too): a ring of HDR SubViewports each runs one
activator-inhibitor step (`turing_step.gdshader`, state stored 0..1 since canvas output clamps
below 0; each step blurs first so pixel noise dies), the inhibitor's radius and stretch drifting on
slow noise so it never settles; `turing_show.gdshader` draws ink on paper with a crisp edge.
`-- [--cell=PX] [--steps=N] [--scale=K] [--ink=HEX] [--paper=HEX] [--set=stretch=0.25;rate=0.1]
[--shot=F:\abs\out.png --at=S]`; space pause, R reseed, `[ ]` pattern size, `- =` drift speed,
left drag seeds noise, right drag erases.

The versus screen, `res://versus.tscn` (`versus.gd`): two wrestlers' stat cards over a crawling
Turing labyrinth (`turing_field.gd`) whose ink is A's colour and paper B's (Style.recolor's pair
skins just paler than the cards' panels, `--tone=L,S` (0.99,0.2); three times the lab's speed, `--speed=K`); fades in from and out to cream, holds `--hold=S` (10), emits
`finished`, loops alone. Modes (M / Tab cycles, `--mode=`): `cards` (verbose cards, A left, B right,
a VS badge between), `stand` (the same at the edges, the two roster bodies standing between them,
posed_wrestler.gd's neutral pose, turned to each other), `compact` (compact cards, A over B, for
tall screens: `--size=720x1280`). `-- [--a=ID] [--b=ID] [--seed=N] [--scale=K] [--shot=F:\abs\out.png --at=S]`;
no ids: a random roster pair (N another, space restarts). A honbasho bout (`--bout=B:D:I`, as in
`data/honbasho/basho_NNN.json`, or `--replay=` a bout replay) puts its names over the cards: a plain bubble ("Bout #4,
Day 7, July 00") and the poetic one in italics on its month's colour, from `scripts\bout_names.py --canon B:D:I`
(`sumo/bout_names.py`, the lexicon `data/bout_names.json`; derived in a thread, never stored); `--names=before` (the
default: the card name, no winner), `after` (the result name), `off`; R switches. Honbasho bouts keep their first
fight's `seed`, which the name follows; `bout_names.py --mock-honbasho DIR` writes a made-up year to try it on.

The pose library, `res://pose_library.tscn`, shows the stat-card portrait poses
(`poses.gd`) on roster wrestlers. Dragging a hand, foot or the belt poses them by IK,
and letting go (or Save) rewrites the `POSES` block of `poses.gd`: `-- --shot=F:\abs\out.png [--mode=pose|poses|roster]
[--pose=NAME] [--wrestler=ID] [--flip]`. Card poses are picked per side (id + "a_"/"b_")
unless the wrestler's roster file sets `"pose"`, so one wrestler can show two.
Poses named `scene_<body id>` belong to a posed scene's body (`data/scene_bodies.json`, from
`scripts\scene_bodies.py`, which builds them under the new-body switches): cards never pick them, the
library lists those bodies after the roster (not in its roster grid) and opens such a pose on its own body.
The first is the stare-down, `res://stare_down.tscn` (`stare_down.gd`: a 1.81 m 287 kg wrestler crouched
over his knees glaring at a 1.86 m 127 kg one with his fists down, after the famous shikiri photo), which
only places `scene_stare_heavy` / `scene_stare_lean` at its `SPOTS` or where the Pairs tab moved them (R re-reads poses.gd and the spots after a Save;
`-- --side` a profile; `--shot= --yaw= --pitch= --dist= --look= --focal=MM` (full-frame equivalent; or
`--fov=`); middle drag moves the anchor, Ctrl+wheel the lens, Shift+wheel a dolly zoom, P copies the camera's flags; L cycles how the two look at each
other (`--look-at=eyes|head|none`): eyes only (face.gd `look_target` on the other's head), head and eyes (the default: each head also turned
on its neck toward the other's, posed_wrestler.gd `look_toward`), neither (the posed heads); the heavy one's right knee and wrist wrapped (`WRAPS`); ink outlines as every scene, `--ink=0` the plain hulls; F3's "Stare-down"). posed_wrestler.gd takes a
poses.gd pose as `"j"` (its `pelvis` too) plus `"shift"` (the pelvis_shift).
Poses can lift and bring forward the collarbone (`"clavicle"` / `_l` / `_r`: Vector3(lift, forward, 0)
degrees, `sumo/girdle.py`'s joints and range; the upper arm's angles are then in its frame, as in the
physics): `Poses.add_clavicles` puts the pivot into portrait.gd's and posed_wrestler.gd's bodies, and the
pose library has a shoulder ball for it (the hand held still) beside the elbow / knee balls. A reaching hand carries its collarbone
as the sim's does (posed_wrestler.gd `_girdle`, sumo/girdle.py `solve`: lifted with the arm, then the shoulder moved
toward a target past the arm's reach, within its range; and brought forward by the hand's direction, forward and
across the chest, `girdle.PROT_K` 0.4 (posed_wrestler.gd `G_PROT_K`, baked 2026-12-31; `--girdle-prot=K` to try
another)) unless the pose sets that clavicle; `--girdle=0` leaves it to
compare (before 2026-12-30 the posed hands fell short of what the sim reaches). A foot reaching the clay is held to
the sim's ankle range (`_ankle_stop`, config.py `ankle_flex` -0.80 .. 0.70 rad; the trial ankle_dorsi's `$SUMO_ANKLE_DORSI` raises the stop, read from switches.json there too): a flat foot under a shin leaning past
the stop is turned back to it, heel up, as the sim's is, and the Pairs tab flags it when its toes sink over 1 cm into the
clay (`ANKLE_SINK_TOL`; the sink is how much higher the sim would stand that body).
The library's **Pairs** tab (`pair_editor.gd`; `-- --mode=pairs [--kimarite=ID | --scene=stare_down]
[--pair=W,L] [--refs] [--overlay[=ALPHA]] [--ref=N]`) edits two-wrestler poses together on the dohyo: the kimarite
museum's finishes and the stare-down. Drag a hand, foot, elbow, knee, the head (bends the trunk: abdomen and chest, half each) or the pelvis, each in the camera's plane; a foot dragged below the clay stands flat on it; any edit pins the pelvis height ("y"), so nothing re-rests on the clay. T (the view's top-right Move / Rotate toggle, `--rotate[=W:head]`) swaps the balls for three rings round the picked one (pelvis: yaw, lean, roll; head: the trunk's twist and bends; a foot: its yaw on the clay, its three axes when free). A kimarite's
edits go to `data/pair_pose_edits.json` (`pair_poses.gd`), laid key by key over `kimarite_poses.gd`'s pose
(`KPoses.pose`; `code_pose` is the code alone; a null deletes), so the museum, the deck's masks and `--audit` follow;
a hand or foot let go within 10 cm of a body becomes a reach onto that geom (geom, angle, height, out: it holds on
any pair of bodies), near the clay a spot on it, else the limb goes free with its joint angles (Shift on release
always frees); an arm whose elbow was dragged, let go free or typed is named in the side's `posed_arms`, which
posed_wrestler.gd `clear()` leaves as posed. The stare-down's spots go to the same file (stare_down.gd `SPOTS` the defaults, `spec()` shared), its
joints to poses.gd's `scene_*` poses. Revert drops an entry's edits; Copy gives the merged pose to fold into code.
**Reference photos**: `references/kimarite/<id>/` or `references/scenes/<scene>/` (gitignored: study copies, never
committed or shipped) show at the top of the tab's right panel (R, [ ] step); O lays one over the view, cropped to its shape, at the slider's
opacity, and "Save view" keeps the camera beside it (`<photo>.view.json`), restored whenever it is overlaid.
`--pair-selftest --pair-edits=F:\abs\scratch.json` drives the real drag handlers unattended and prints what each stored.
**Grip entries** (the list's top, `--grip=ID [--grip-pair=A,B]`; `grip_poses.gd`): the grip rung's poses
(docs/grip_rung.md), A against the stone B, B exactly as the sim holds it (posed_wrestler.gd's "frame" spec: each part
where `scripts\grip_poses.py --build` found it, per eval body and posture, `data/grip_stones.json`; bodies
`data/grip_bodies.json`), not draggable. Edits go to the pair edits file's "grips": median : median is the base, any
other pairing its own layer over it (pairings like with like for now, A and B the same body: `GripPoses.LIKE_WITH_LIKE`); A's "at" is stored as the gap between the bellies' fronts and its "y" as a share of
its standing pelvis height, so a pose carries to every pairing. Each grip has one B posture, the one that invites it,
for every pairing (the file's "grip_postures", set by the tab's posture picker;
`sumo/grip_menu.posture_of` the Python side): the rung draws B in it with jitter, never in another. "Export grips for the lab" (or `--grip-export[=A,..]
[--grip-only=g,..]`, ~20 s for all) writes `data/grip_poses_solved.json`: per grip and "A:B@posture" A's hands, elbows,
shoulders, knees, feet, head, chest and pelvis in B's heading frame, for the reach lab. `scripts\grip_poses.py --check [--grips g,..] [--pairs A:B,..] [--record]` (~1 min) plays every
exported pose in MuJoCo (A set by its own IK, pelvis propped, held 1 s, grips closing at their spots) and says which
fail on contacts past the allowances, grips not held or A down ("plush": only a hard part <= 6.5 cm into B's belly;
docs/grip_rung.md roadmap 1, where the allowances were read off its depth against force). The tab colours what fails:
a handle coral when a limb it moves is past its allowance, the A body / B body / B posture options dotted green / red
(checked on hidden figures in the background; `--shot-wait=S` before a still).

The world map, `res://world_map.tscn` (`world_map.gd`, `docs/world_map.md`), is the
seeded archipelago with each stable's dot and the subway, seen tilted: land
`world_terrain.gdshader`, sea `world_ocean.gdshader`, everything drawn over it
(lines, rides, rings, dots, smoke, clouds, boat wakes, whale spouts, island and sea names curved
along paths from `sumo/worldlabels.py` (English names like "Fire Turtle" over each island, kanji under
it; the sea's English up top, kanji below, off-white; sans live, Yuji Syuku on the print), islands in a shade of the sea's blue, rippled as if under the
water by `world_label_water.gdshader` on their own layer, fading as it zooms) `world_map_overlay.gd`, and
the props (`world_props.gd`, `world_prop.gdshader`: swaying trees by biome, houses round each
stable, a torii per main island, sailing boats; placed by `sumo/worldprops.py` into world.json). One showing per host:
pause, rings on the host, each visitor's ride filling in its stable's hue, zoom in, fade
(`finished`); alone it loops through the hosts (left/right steps, space restarts):
`-- [--seed=S] [--host=ID | --basho=N] [--shot=F:\abs\out.png --at=S] [--yaw= --pitch= --dist=] [--paper]`;
the subway goes into tunnels over high ground (dotted there, rides solid; a 3D stone portal at each
mouth, `world_props.gd` `portals`, a flat arch on the print), `--tunnel=HEIGHT[,MIN[,GAP]]`.
`--paper` (P toggles) is the print: straight down (ortho), the map drawn by `world_paper.gdshader`
as riso spot inks overprinted on paper (blue sea and shade, yellow / green / coral land, a
navy key plate for contours, hatching and the frame), each off register, wobbled, thinned
and starved as `banzuke_ink` / `tegata`, and the overlay through `banzuke_ink.gdshader`. Started
with `--paper` (no `--flat`) the print hangs as a hand scroll opening from the middle (`unfurl.gd` split), rolling up
as each showing fades and opening on the next: the scene holds an embedded copy of itself drawn live (an embedded
map never does this, so nothing nests); P, space and the arrows reach it. `--borderless` (with `--paper`) leaves the frame's rules off and frames the map's square alone (the parade's scroll).
It reads `data/world/<seed>/` (default `data/world/canon.json`), made by Python
(`sumo/worldgen.py` terrain, `sumo/worldnet.py` stables + subway):
`.venv\Scripts\python.exe scripts\world_map.py --sheet 24` (contact sheet to pick from),
`--seed S [--host ID]` (flat preview), `--export S [--canon]`.

## Launching Python jobs (CPU cores)

Launch training, A/B tests and probes however is convenient: from your Bash or PowerShell
tool with `run_in_background`, or the user's terminal. Importing `sumo` opts the process out of
Windows power throttling (EcoQoS, `sumo/__init__.py` -> `sumo/full_speed.py`), which would
park it and its workers on the E-cores (CPUs 12-15) at ~1/3 speed; spawned workers import it
too. Don't pin affinity: P-cores only measured ~10% slower than all 16. A new heavy script
that doesn't import `sumo` should `import sumo` first. Measurements, and how to tell a running
job is throttled (per-core load; Windows 10 can't read the state back): `docs/cpu_cores.md`,
`scripts\core_check.py`.
Importing `sumo` also fills in the ladder's `$SUMO_*` switches (`runs/ab_queue/switches.json`; `sumo/__init__.py`) where the
environment has none, so every probe, lab, showcase and gate replay sees the ladder's opponent (its dummies) and open
experiments with nothing kept by hand; a variable already set wins, and `$SUMO_SWITCHES_FIXED=1` (the goldens, live.py's
replays under a run's own switches, A/B arms) turns it off.
Importing `sumo` also sets `OPENBLAS_NUM_THREADS=1` (unless already set) before numpy loads: OpenBLAS
otherwise commits ~490 MB a process for 16 threads' buffers, ~12.5 GB over an A/B's 26 training
processes, and running out of commit crashed both leg_ik arms (2026-12-14). Env steps measured
bit-identical and as fast; a script that loads numpy before `sumo` keeps the 16 threads.

**Game mode** (`scripts\game_mode.py on [--procs 6] [--close-viewer] | off | status`, `sumo/game_mode.py`; 2026-12-26):
for the user to play a game beside training. `on` drops every running `.venv` process to below normal priority at
once (importing `sumo` lowers any started while it is on), and train.py keeps at most `--procs` worker processes from
its next save (the same envs and samples per update: learning per step unchanged; a restart at save is asked for),
the ladder's eval pools too (`ladder.py eval_workers`); `--close-viewer` closes the live viewer (GPU). `off` puts it
all back. Both write a NOTE in ladder.log with the last steps/s. A/B arms keep their own worker counts.

**Hangs** (`sumo/hang_watch.py`, after a chunk sat 5 h blocked starting its workers on 2026-12-16): train.py
beats `<run>/heartbeat.json` as it moves on (phase, steps); with no beat for 15 min every thread's stack goes to
`<run>/hang/train_<pid>.txt`, and a worker command running 10 min to `hang/worker_<pid>.txt` (the "where"). ladder.py
kills a chunk whose beat is 20 min old (`$SUMO_STALL_S`) with its workers and runs it again (`HANG_RETRIES` 2, a NOTE in
ladder.log naming the dumps); live.py reports runs silent 10 min (a ladder: 30 min) as live_status.json "stalled",
which the viewer shows as a stopped coral clock (status_icon.gd `LIVE_HUNG`). A/B arms beat and dump too, unwatched.

**Code changes reach the ladder at the next save** (`ladder.py RESTART_AT_SAVE`): after editing code the ladder's
training imports (stages, env, rewards, train.py), run `.venv\Scripts\python.exe scripts\ab_queue.py restart-at-save "why"`.
The running chunk's train.py stops just after its next checkpoint save (500k steps, ~15-20 min; `--restart-file`, the steps
it did in `<run>/restart.json`) and the ladder runs the rest of the chunk's steps from latest.zip on the code on disk: no
steps lost, no re-gates, the chunk's eval when it would have been. Don't stop and relaunch the ladder for a code change,
nor wait for the next chunk. Edit behind `runs/ab_queue/ladder_paused` as before: no chunk (or rest of one) starts while
it exists. A request older than the running train.py is ignored, and a chunk start clears it. Switches (the ladder's
environment) and ladder.py itself still need a relaunch.

**No visible windows.** The user works on this PC while jobs run, and every console window that opens grabs
focus. Start background jobs (probes, batches, waiters, detached launchers) with no window, their output to
a file: PowerShell `Start-Process ... -WindowStyle Hidden -RedirectStandardOutput ... -RedirectStandardError ...`
(or `-NoNewWindow` from a tool call), Python `subprocess` with `creationflags=subprocess.CREATE_NO_WINDOW`
(`ab_queue.NO_WINDOW`), `ab_queue.launch_detached` for jobs that must outlive the session. Never run a waiter
under `pythonw.exe`: with no console of its own, every console program it starts (`powershell`, `python`,
`taskkill`) opens a new window unless started with CREATE_NO_WINDOW (2026-12-16: a pythonw waiter polling
through ab_queue opened a PowerShell window every 15 s; a probe batch opened a dozen python windows).
Godot launches for shots are the exception (they open on `--screen 0`, off the main monitor).

In the user's Terminal panel (`run_in_terminal`, PowerShell 5.1 on Windows 10), a command that has
printed nothing ~2 s in is taken as never started and gets a Ctrl-C, killing a Python job mid
import. Start every command that runs longer than a moment with `Write-Host`:
`Write-Host launching; powershell -ExecutionPolicy Bypass -File ...ps1` or
`Write-Host launching; .venv\Scripts\python.exe scripts\train.py ...` (tested 2026-12-01: 2 of 2 fine with it,
every long command without it cancelled, pure cmdlets included).

## Hand-holds and imitation

A hand-hold that overrides the policy's actions wins episodes PPO then credits to the
policy's own sampled action, so overridden dims learn nothing from helped wins.
Before writing or changing one, read `docs/hand_holds.md`: carry the help out only
through `Stage.apply_help`, declare it per episode type in `Stage.action_help`
("imitate" with the rung's `imitate`, "blend", or "unimitated: <evidence>"; `Stage.label_types`
labels unhelped steps with the help's action too, DAgger; replays log each step's target in
"train" "imitate", and the body card rings whatever shows the imitated actions (limbs, hand icons,
walk pad arrows, sprint chevron, crouch figure), wider the further the policy's action is from the
target, thinner on a label, green toward more of what it shows (effort, grip, that arrow, sprinting,
standing taller), red toward less, soft ink for neither: `body_stamina.gd` `IMI_*`), check it
wins helped first (`scripts\help_check.py gap --goal G --model <snapshot>`), and run
`.venv\Scripts\python.exe scripts\help_check.py` (the audit; exits 1 on an undeclared
or unimitated override). ladder.py and train.py refuse an imitated help without `imitate`.

## What the policy sees of the opponent

The observation layout is documented block by block at the top of `sumo/env.py` (`OBS_LAYOUTS`; a new
block needs a layout, `observe`, and the mirror map in `sumo/mirror.py`; `scripts\check_layouts.py`,
`scripts\check_mirror.py --stage drills_advanced`). Until 2026-12-08 the opponent was only their pelvis,
CoM and effectors (hands, feet, head). Layout `v15_reach` adds two blocks (switched on for the live
policy 2026-12-10; zeros to older policies, `FrozenPolicy` feeding any policy zeros where its normalizer says an
input never varied): `reach` (per hand, the vector to their
nearest collider surface, its class belt / trunk / arm / leg / head, and the class held) and `opp_segs`
(every segment's joint point and its velocity, in my heading frame), after the
two-character papers (Won et al. 2021, SMPLOlympics, Zhang et al. 2023, Rhythm 2026). Layout `v16_self_segs`
adds the same for my own body (`self_segs`: positions beside the joint angles, which
Reda et al. 2020 found sped learning). A two-arm comparison can train on a past rung (`ab_queue.py` spec
`from_run`, e.g. the run rung from `runs/median_run`). Switching a block on under a policy that trained with it
off is safe: on `--init`, train.py zeroes the first-layer weights (gate, experts, critic) of every input that
never varied (`silence_flat_inputs`: they never got a gradient, so they were still the random start, which moved
xF's actions 0.26 sigma the moment opp_segs / reach came on), and `MeasureSilencedCallback` sets those inputs'
normalizer stats from the first rollout where each varies (50+ nonzero samples), free while their weights are 0. Inputs silenced in an earlier chunk and still zero count too (all-zero weights at mean 0: under a long-memory normalizer their placeholder variance stays ~1). Frozen teachers (goal distill, anchor, self-distilled cues) load through `frozen_teacher`, which treats them the same way.

## Rituals: the pose follower (branch off the ladder)

`docs/ceremonies.md` is the plan and what's built: pre-bout rituals (shiko, salt, ...) by a
pose-following policy trained on the `choreo` stage (`sumo/stages/choreo.py`; poses, care mask, clips
and random sequences in `sumo/choreo.py`; the observation's `pose` block, layout `v17_pose`, which is
not yet today's: processes that need it set `$SUMO_OBS_LAYOUT=v17_pose`), trained as a branch run by
`scripts\choreo.ps1`, never beside the ladder. The **choreo lab** (`res://choreo_lab.tscn`, `scripts\choreo_lab.py
--record [--clips a,b] [--lift K --speed K] [--wrestler ID | --body NAME]`) plays the clips on a puppet that
follows the poses exactly (IK into the joints, no physics), the poses' exact targets as reach ghosts (G cycles; parts
the pose doesn't set hidden: a negative effort in a "reach" row), and a timeline of the care groups, keyframes, hip
height and where the IK falls short; `-- [--clip=shiko] [--rerecord --lift=0.3] [--shot=F:\abs\out.png --at=S]`.
Clips from video: `scripts\mocap_clip.py FILE.bvh [--side SIDE.bvh] [--travel]` (`--travel`: the clip's own path, else it stays on its spot) (`sumo/choreo_mocap.py`, a `choreo.TrackSequence` in
`data/choreo_mocap/`; `--side` merges a side-on fit, forward from it; hand targets inside the body are put on its surface, `choreo_mocap.hands_on_body`, `--no-hands-on` to skip; it also writes `<name>.curves.json`, the clip as a few editable keys per point, grounded (hands, feet, head in a ground frame, a `pelvis` track the hip height is read from; the lab's puppet stands its pelvis on it), `sumo/choreo_curves.py`, built back into `<name>_keys` by `scripts\choreo_curves.py NAME --build [--check]`, the keys diamonds on the lab's timeline; edited in the lab with `-- --edit=NAME`, which starts `scripts\choreo_edit.py NAME --serve` (port 8767: every edit re-poses the clip, ~3 s; drag a key's ball or its diamond, spin boxes, K add, Del, F / S slopes, H hold (pins a planted foot), Ctrl+Z, Ctrl+S saves the curves `edited` and the `_keys` clip; the puppet takes `runs/ab_queue/switches.json`); `choreo_lab.py --record --mocap PATH`, which cuts the
clip's footage (info "video", found beside the BVH) into frames: the lab stands each view beside the puppet on its clock,
life size, facing where its camera stood (1 front / 2 side / 3 three-quarter views, O overlays them behind it, V hides them); docs/ceremonies.md "Clips from video", the shiko pilot). Post-bout: `scripts\bout_tails.py` (`BoutSpec.tail`)
records bouts played on past the decision, viewing only (canon ignores what comes after).

## Is the policy full? (capacity check)

`docs/capacity.md` is the writeup: interference vs plasticity loss vs capacity, how to read
the tools, what was found (the actor's last layer has run on 16 of 128 units since
crouch_walk; ELU units stuck at -1), and the plan for resets in training. Reach for it when
a rung stalls, rehearsed stages seesaw, or someone asks whether the net is too small. It also has
why new inputs on the old net learn ~nothing (placeholder scale: `rescale_inputs.py`; the trust region
at the noise cap) and `train.py --input-lr BLOCK=K`; how big a net, against Won, Gopinath & Hodgins
2021; and the plan, cost and tradeoffs of distilling into a fresh net.
`.venv\Scripts\python.exe scripts\capacity_check.py [--run R] [--which best|latest | --model Z]
[--stages a,b] [--steps 2048]` reads a snapshot (stuck / flat units, effective rank, explained
variance, gradient cosines per stage; reports in `runs/capacity/`, `--history` lines them up).
`sumo/unit_reset.py` resets stuck units without changing the policy;
`scripts\unit_reset_check.py [--run R] [--model Z] [--steps N] [--out Z]` resets a copy and
checks it on held-out steps (exit 1 past KL 0.03 on a step, mean KL 1e-4, value 1e-2).
`train.py --reset-stuck` does it once a chunk in training (units that never fired over
settled rollouts, rolled back past KL 0.03; `<run>/unit_reset.json`); off by default and not
on the ladder: not on the live run mid humanization window (docs/capacity.md).

The planned move to a mixture-of-experts actor (bootstrappable default for fresh runs; the live policy
migrated once by distillation, the pre-migration code and policy kept on branch `pre-multi-expert` and in
`runs/pre_multi_expert/`) is designed in `docs/multi_expert.md`.

## Why does a gait stall? (gait exploration)

`docs/gait_exploration.md`: the order of questions for a gait that plateaus below its gate (learner health and
noise caps, what training asks and pays, the gate's failures split into launch and cruise, asked vs reached, forcing a
channel on paired seeds), with the tools for each and what the run rung's 2026-12-05 plateau taught (A/B pitfalls
included). Read it before trying a reward or help for a gait.

**Changing training: trials** (`docs/trials.md`, since 2026-12-28; the three-phase A/Bs are gone). Every change we
aren't sure of goes on the live run behind a `$SUMO_*` switch for N ladder chunks, judged against the rollback point
(the snapshot when the switch went on) by a rule written first, `probation.py`: HARMED (the runner rolls the run and
the switch back), HELPED (bake it: one commit, `bake: SUMO_X=V (trial NAME)`, value made the code's, env read,
losing branch and `ab_queue.SWITCHES` entry deleted, goldens rewritten), NOT HELPED (not harmed: the switch stays on,
set aside for the session that asked to bake, delete, or extend with a trial `"extends": "NAME"` judged against the
first one's rollback point). The rule has a helped test (the behaviour itself, unhelped, paired seeds, a bar ordinary training won't clear
alone) and a harm guard (rehearsed stages pooled p < 0.01, the rung p < 0.05). A trial is a queue item,
`"phase": "live"`: `scripts\ab_queue.py check|add SPEC`, `status`, `wait NAME --final` in the background (the ladder never stops for it). The spec's
`touches` (episode types, `body`, ...) lets trials that share nothing run side by side; overlapping ones queue. Tell the session waiting on it what the verdict will say and when. The ladder's
switches live only in `runs/ab_queue/switches.json` (`ab_queue.py switches [VAR=VALUE]`; `ladder_switches.ps1` reads
it); `ab_queue.SWITCHES` lists only open trials'. Settings meant to stay are arguments or config, not switches.
Older runs play under today's code; to replay one exactly, check out its run_info.json "commit" (train.py records
it). A frozen policy is fed zeros on inputs it never saw vary (`FrozenPolicy.flat`), so an observation block added
since it trained needs no switch either. Two-arm comparisons (the queue's `behaviour` / `cost` phases) only when a
trial can't answer (docs/trials.md "When a trial isn't enough").

## Can the legs swing a run? (muscle limits)

`.venv\Scripts\python.exe scripts\swing_check.py [--need | --rig | --trace CLIP:F] [--body B,...|all|human75]
[--variant V,...] [--tendon S,...] [--parallel K]` holds the pelvis in the air and plays the running clips' strides at tempos: `--need` the
torque the ideal swing needs against the muscles' capacity (no controller), `--rig` the real slew -> IK ->
PD -> muscles chain; variants patch the leg muscles in-process. Findings, every limit's origin and the
human measurements (sources) are in docs/experiments.md "How fast can the legs swing?". `SUMO_LEG_TEST="hip_flex.vmax=120,knee.pos_peak=160,..."`
(`sumo/config.py _leg_test`) swaps LEG spec fields in a process and its workers, to judge a candidate body with
the ladder's own evals without editing LEG. It moves the PD stiffness with the peaks; `SUMO_MUSCLE_TEST`
(`sumo/muscles.py _muscle_test`) raises capacity only, so a trained policy acts the same until a limit binds, and
`SUMO_MUSCLE_SAT=path.json` counts where limits bind per joint and direction. Whether the heavy bodies fall for lack
of strength (no, for the 2026-11-25 policy) is docs/experiments.md "Do the heavy bodies fall for lack of strength?".
A rounded sole was tried and removed (docs/experiments.md "Box sole or a rounded one?"; `git cherry-pick 79c1335`).

## The body: the human one

`docs/body_pipeline.md` lists every stage from the policy's action to the body in the world
(filters, slews, IK, PD, effort, activation, muscle curves, MuJoCo damping) with its value now,
the measured human one and its source. The rule: match a human sumo athlete where we can, and
let no technical stage limit a movement a human could make; no special cases to lower a limit.
The body's values are `sumo/body_tune.py`'s `HUMAN`, both wrestlers' (B's since 2026-12-16, its dummies in
`runs/dummies/new_body`, `stages.bout.find_policy`; the old B body, `PAST`, is in git history). The policy was moved there
gradually by a schedule (`sumo/human.py`, `train.py --human`, a pacer and a ladder brake; 2026-11-26 to 2026-12-04, removed
once done: git history, body_pipeline.md "The schedule"). A big change to the body under a trained policy is worth easing
in the same way. Held tension (`stages.COCON_W`) and locked joints (`LOCK_*`, `lock_units`: a knee's straight stop
carrying load, elbows hung straight; measured by `scripts\lock_check.py [--model Z | zero]`) are plain
`Stage.posture_terms` costs. Hand targets are clamped to just inside the arm's reach (`BodyTune.reach_inset`,
`Wrestler.set_action`; docs/body_pipeline.md "The reach clamp"): past reach the exploration noise moved nothing, so the
policy parked its hands there. The IK (`Wrestler.plan`) re-bends a knee it had straightened once its foot target is back
within reach (`_unlock_knees`, `KNEE_STRAIGHT` / `KNEE_REACH`); re-seeds an arm jammed at its elbow and shoulder stops
from forward-folded seeds (`BodyTune.arm_reseed`, `Wrestler._arm_reseed`; docs/body_pipeline.md "The arms' re-seed");
solves a leg whose foot is left more than `LEG_TOL` (3 cm) off a reachable target again with its six joints together
(`BodyTune.leg_ik`, `_legs_step`; docs/ceremonies.md "Two views merged"); and caps each effector's error per pass
(`wrestler.IK_CAP`, 5 cm). The hips' rotation and abduction limits move with the hip's flexion and abduction
(`sumo/hip_envelope.py`, `BodyTune.hip_envelope`; docs/hip_envelope.md): the loaded stance leg keeps the stiff ±0.7 rad
rotation end, the lifted shiko leg opens to 57°; one wider fixed range lost the balance stages (runs/ab_queue/hip_wide);
`scripts\hip_sweep.py` measures such changes untrained. The trunk's PD is a human servo (`BodyTune.trunk_servo`).
**Girth** (`sumo/body_density.py`): each part built from its mass at 1.0 kg/L (an athletic BMI-25 man plus the extra
mass laid 52 / 33 / 15 % on trunk / legs / arms; the trunk solved as its capsules' union, the arms' and thighs' overlap
given back; ~22 ms a body), where the old body set masses (de Leva) and radii (`build`) apart and came out at 0.56-0.89
kg/L: the median waist 166 -> 146 cm; shoulder joints `SHOULDER_IN` 3 cm inside the chest's side at their own height,
dropped to 0.806 H (`SHOULDER_Z`); the resting arm solved round the belly (`rest_arm`, Wrestler.q_nom); the arm at Drillis
& Contini's length (`ARM_K` 1.13, through Long Reach's `ka` and hand box); hip joints at the human 0.10 H apart (`HIP_HALF`;
the neutral hip abduction opened 3-6 deg so the feet stand where they did, pelvis sites `stance_l/r`; a wrestler's own
thighs don't collide); the belly deepened with the BMI (`BELLY_DEPTH` 1.2) and eased past a knee (`BELLY_RMAX` 0.275,
slope 0.3: Konishiki 0.67 -> 0.59 m deep; res://girth_compare.tscn); belly and chest as soft as their fat
(`soft_tissue`, docs/soft_belly.md); 1 cm of cloth over the belt (`body.BELT_CLOTH`); Leggy's / Low Centre's legs a
proportion, the stated height kept (`body.length_scale`). **Tapered limbs** (`sumo/limb_shape.py`): thighs, shins and
forearms as straight round cones (convex meshes plus a `<numeric>` per geom that `limb_shape.cone` reads; radii from
ANSUR II fits, the thigh's hip end capped 1 cm inside the belt; the replay sends a lathe "profile"; docs/body_audit.md
"Tapered limbs"). **The girdle** (`sumo/girdle.py`, `BodyTune.girdle`): an invisible collarbone per side turning about
the sternoclavicular point (`girdle_elev` / `girdle_prot`), NOT in joint_list (obs, actions, muscles, mirror map
unchanged; own PD motors after every other actuator), placed from the hand's target before the arm's IK; hands reach
15-19 cm further forward than on the old body (`runs/body_grid/`). The neck extends to 80° (`HUMAN.ranges`).
`scripts\body_audit.py` measures the body against the human form (docs/body_audit.md). The crouch and shikiri tables
are `data/crouch_postures.json` / `data/shikiri_postures.json`, the body's own (a new body's are built beside and moved
over them). Every tool builds this body; there is no switch back to an old one (a checkout of an older commit is).
After any body change, `docs/body_change_checklist.md` lists everything built or tuned on the body (tables, lab plans,
helps, costs, viewer poses, checks) with how to rebuild and judge each.

## Milestones and the training montage

`runs/milestones/<wrestler>/{before,mid,passed}_<stage>/policy.zip` (and events saved by hand, `humanized`, `new_body`:
`milestones.EVENTS`, placed inside their rung's box) (`sumo/milestones.py`) are the
ladder's history for the planned training montage (`docs/training_montage.md`): the policy before
it ever saw each rung, halfway, and as passed; written once, never overwritten. ladder.py writes
them as rungs start and pass; `.venv\Scripts\python.exe scripts\milestones.py [--extract [--dry]]`
lists them and fills in missing ones by tracing the folder line to today's policy (a run's first
checkpoint has its parent's weights). Before pruning a rung's checkpoints or archived attempts,
make sure its milestones exist: they are what extraction reads. The montage itself is `res://training_montage.tscn`
(rung boxes; the task tick under them runs into a border round the screen, the policy tick over
them curves up to A's card; marks coloured pass / fail; "?" over the head for an ask the policy
never heard; `-- --tick=passed_stand --task=run:lunge [--shot=F:\abs\out.png --at=S]`), playing
`scripts\montage.py --all` replays (`runs/montage/<wrestler>/`, idempotent: records what's
missing, only for ticks on today's body: `BODIES` names each tick's body era by when it was saved, and an
older era's cells come from a throwaway checkout of an old commit, docs/training_montage.md "Which body";
which cells to redo after a body change is picked by hand, moving their files aside): each task in situations, typical and
the hardest draws a screening of 150 seeds found (hardest shove, furthest tip, fastest ask, ...), the
ones a reference policy passed and failed, chips under the task tab, ↑ ↓ to switch.

## Snapshots (continuing a bout)

`env.snapshot()` / `env.restore(snap)` (`sumo/snapshot.py`, docstring has what's in one)
put a running SumoEnv back at a moment, bit-exact, recording logs included, so a
continuation (same or other policies from there) writes one seamless replay; a snapshot
can be restored again for another branch. In memory, same model build only, for now.
After touching env / stage / wrestler state, run
`.venv\Scripts\python.exe scripts\snapshot_check.py [--cases sumo,recover] [--seed S --at T --until T]`
(exits 1 on a difference; it also catches state leaking from one episode into the next).
New state that lives outside a `SumoEnv`'s `__dict__` (module globals, class attributes
changed at run time) or a new model constant a stage changes (`MODEL_FIELDS`) isn't
snapshotted until added.

Changing hands mid-bout is `sumo/continuation.py` (docstring has the API): a `Bout`
steps both sides through `Driver`s (a frozen policy plus a `Role`, what that wrestler
is asked in place of the stage: command, hip height, strategy and clock inputs, and
`height_base`; `SumoEnv.roles`, None = the stage's), `hand_over(side, driver, why)` at
any step, the stage's decision kept as the replay's result while the episode plays on
(`env.play_on`, closed by `bout.end()`), segments in meta "segments". Roles so far:
`Stand` (recover's still command). `scripts\continue_bout.py [--seed 2] [--then PATH]
[--winner-then PATH|fight] [--after 4]` writes one to `runs/continue/`; `--check` tests
that a Bout without hand-overs matches the stage driving B to the bit and that branches
off a snapshot repeat.

## Canon time, measurements and conditions

When things happened in the story is apart from when they were simulated. Nothing
time-dependent is stored as a running number: a wrestler file has `born` and `debut`
dates (the old `starting_age` / `sim_years` are gone; ages are worked out at any instant),
and the story's present is the calendar's `today` (unset: just after the latest basho). Events
keep sim keys (basho, day, bout index); `data/canon/calendar.json` maps them to
dates (year 0 the league's first; defaults: six basho a year, odd months, starting
the second Sunday; per basho `start`, `name`, `omit`, `days` swaps, `slots` moves a
bout; `births`, `events`, optional `today`). `sumo/canon_time.py` (docstring is the
reference) and its twin `godot_viewer/canon_time.gd`. Day numbers, not datetime:
no library takes year 0.

Nothing about injuries, bruises or the clay's marks is stored. Every bout's
**measurements** (`sumo/measure.py`: sparse peaks above low floors: joint-limit
excursions, head jolts, impacts, pushes, strikes, grip spans, thuds, touches, foot
slides) are kept on the replay file's first line (`{"head":{...},` then the rest on
line two: still one JSON; `measure.read_head` / `godot_viewer/measurements.gd` read
only that line) and in each honbasho bout entry's `"measure"` list (one per fight,
refights too; bouts always record in memory now, the file only with a replay dir).
`scripts\measure_replays.py DIR` gives older replays a head line (`--show` to
print). **Conditions** (`data/canon/conditions.json`, `sumo/conditions.py` whose
docstring has the definition format, twin `godot_viewer/conditions.gd`: signal,
group, where, value, reduce, min, severity, days / until, stack, look; expressions
run in Godot's Expression too, so write floats) are derived on demand: edit a
definition, move a bout in the calendar or add a condition and every answer
follows. `canon_ledger.gd` asks them up to a cutoff: `record_at`,
`basho_record_at`, `rank_at`, `age_at`, `bouts_before`, `conditions_at`,
`injured_at` (wrap areas), `skin_at`, `dohyo_at`, `history_at`; `at_meta(meta)` a
bout replay's instant, `now()` otherwise, `Conditions.after_bout(t)` just after a
bout; `CanonLedger.from_replays(paths)` interviews replays in a vacuum (training,
probe). The sim's own wraps come from `conditions.History.wrapped`. Cards'
injuries and ages and `wraps.gd areas_now` use it. Change one side, change the
other and run `.venv\Scripts\python.exe scripts\canon_check.py [--replays GLOB...]`
(both answer a fixture, and with --replays real replays' conditions and slides;
exits 1 on a difference).

**The canon timeline**, `res://timeline.tscn` (`timeline_viewer.gd`; the layout is
`canon_timeline.gd`, derived on load from the ledger, calendar and files, nothing stored):
time left to right by month, basho banded on the axis with their host's icon, and lines held
level in slots that swap in an S-bend when a banzuke takes effect (13 days before day 1; the
riser drawn over): **stables** (7 thick lines in the map's subway colours, `world_map_overlay.gd
stable_colour`, by the mean banzuke place of their members), **wrestlers** (one line each in their
colour, slotted by banzuke place, from debut or their first banzuke to a calendar `retire...` /
`death...` event or a banzuke without them) or **top** (the top of the banzuke: every sanyaku, made up
with maegashira to `TOP_MIN` 10, `--top=N` another count; a wrestler further down sits in an off slot
just under the bottom, so lines rise in and drop out fading, `slot_alpha`). Lines fill their slots with
no gap; from `CASED_PITCH` 40 px a slot they get a white outline and their bends are drawn as bands of
fixed vertical height (a thick polyline folds inside a tight bend), each banzuke's swaps as long as
keeps `BEND_KEEP` 80% of a band's height across the curve at the current zoom, capped by the room to
the next banzuke (`_bend_for`); thin lines swap in `BEND_WRESTLERS` 9 days. Bubbles (line-sized, a
white rim, the line's colour darkened, white icons) are
events (birth, debut, host, yusho, host + yusho as one, promotion / demotion, kinboshi, joint
injury, retirement, calendar notes), merged with a count when they would overlap; hover a bubble
or line (the other lines ease down to `DIM` over `FADE_SECS`, the hovered one held `HOVER_LINGER` after
the pointer leaves it, so moving line to line leaves the rest dim). Everything stops at today, running lines fading after it, nothing later shown unless
`--future` (F). It is drawn on a hand scroll (unfurl.gd style "scroll": the two rolls hold the
canon either side of the window, their girth following the scroll; `--flat` draws it straight).
**Portraits** (`timeline_panel.gd`, on unless `--portraits=0`): a strip of the backdrop left of the scroll
(`WIDTH_K` 0.4 of the height), its own 3D world (ortho camera, the unfurl's sun, a backdrop plane taking the
shadows), where the lit line's face hangs: a wrestler's ukiyo-e portrait uncurls from the top down
(unfurl_paper.gd "curl_down", no rods) and their stat card slides in under it as a paper card (a flat "curl"); a
stable's stablemaster then uncurls (**stablemasters** are prior wrestlers, `data/wrestlers/prior/<id>.json`: off the
roster, no rank, traits or record, with whatever is known (height, weight, `personality`, no skin or face yet); the stable
file's `masters` [{wrestler, from}] says who ran it when, `canon_ledger.gd stablemaster_at(stable, t)` / `stablemaster`,
`roster_data.gd stablemaster(stable[, t])`, and `load_entry("wrestlers", id)` finds prior ones too; `scripts\ukiyoe.py --export`
draws them with the unknown's defaults for what their file lacks: the dummy's greys without `skin_rgb`, the face in shadow
without eyes / mouth, the median body without a size, their personality's pose) over the stable's
card (`stable_card.gd`: icon, name and kanji, description, master, hall, members by rank at the hovered day,
their record together). The lit line is the one hovered (on the scroll only: the host maps the pointer onto
the page, the embedded page ignores raw input) or the one **pinned**: a click (moving under `CLICK_SLOP` px) pins
the line under it, lit and shown whatever is hovered; a click on it or off any line lets go, on another line pins
that. Another line curls it back up and skids the card away first (`SWITCH_DELAY`); with none lit it clears
after `CLEAR_DELAY`; a new view clears it and the pin. Pages are drawn once at
`PAGE_RES`, cropped and mipmapped.
`-- [--view=stables|wrestlers|top] [--top=N] [--today=Y-MM-DD] [--future] [--demo[=SEED] [--basho=N]] [--at=Y-MM-DD]
[--months=M] [--flat] [--portraits=0] [--shot=F:\abs\out.png [--hover=X,Y[;X,Y...] [--hover-wait=S]]]` (hover points
in the 1280x720 canvas's px, each held 1.5 s, the still `--hover-wait` after the last; `cX,Y` clicks there); wheel / drag scroll, ctrl+wheel or
+ - zoom, Home today, Tab / V view. `--demo` is a made-up canon (`canon_timeline_demo.gd`, a retiree
and a newcomer included) for while the real one has no basho. A new kind of event is a function in
canon_timeline.gd's `_init` list.

## Sound

`docs/sound.md` is the plan: the catalog of replay events that can sound (clip ids, triggers,
emitters), the replay-clock playback rules, and the tooling. Clips are `assets/sounds/<family>/<id>_<n>.ogg`
(families realistic, cartoon, chiptune, acoustic; same ids in each), specified by `assets/sounds/clips.json`
(kind, length, attack, loudness, variants). `.venv-voice\Scripts\python.exe scripts\sound_tool.py`
`report` (coverage, `runs/sound/audition.html` to compare families), `check`, `gen chiptune|acoustic`
(`sound/chip.py`, `sound/modal.py`), `source realistic|cartoon` (Freesound via `sound/queries.json`, key in
`sound/.freesound_key`; candidates page `runs/sound/candidates_<family>.html`, `pick` swaps one in), `fetch`, `split`, `put`.
The replay viewer plays them (`replay_sound.gd`: off by default; M cycles (its footer dropdown picks) acoustic, chiptune,
realistic, cartoon, off; crowd clips are tiered `.low` / `.medium` / `.high` by heads seated, and are bebebese walla in every family (`sound/crowd.py`, `sound_tool.py crowd [--install]`); `--sound=0`,
`--sound-family=NAME`, `--sound-volume=DB`, `--sound-log` prints the plan; silent in stills, absent from embedded viewers).
Voices are bebebese from **bonemes** (the bebebese's crude phonemes, `sound/bonetics.py`;
docs/sound.md "Voices: bonemes"): the user records `docs/voice_sheets/<voice>.md`, `sound_tool.py bonemes split`
cuts them, `sound/bebe.py` builds utterances and dresses them per family through `sound/formant.py` (envelope
transfer onto instrument carriers, Q*bert-style pulse for chiptune); no human words in the world, the gyoji's
calls included. `sound_tool.py voices bake` (`sound/voices.py`) bakes every utterance per family and pitch band
into `assets/sounds/voices/baked/` with mouth tracks; `replay_sound.gd _plan_voices` decides who says what when and
sets the faces' `mouth_spans` (in stills too). The interview's and the announcer's bebebese (`BebebeseVoice`) use the same
bonemes (`sound/speech.py`), a WAV per family; `interview.tscn` / `announcer.tscn` take `--sound-family=NAME` (default
realistic). I can't hear: judge by `analyse` / `check` numbers, `--sound-log`, and the envelope of a `--write-movie`
render's audio; leave taste to the user's audition.

## The announcer (voice-over scenes)

A script with bracket cues plus a recording becomes a timeline JSON (Python),
which `res://announcer.tscn` (`announcer_director.gd`) plays: voice, word-timed
subtitles, info/dyk popups, fades, the announcer (`announcer.gd`, the gyoji's
body as a spring ragdoll over `announcer_poses.gd`) in scenes
`godot_viewer/announcer_scenes/<name>.tscn` (markers `cam_*`, `announcer_*`,
`look_*`; `announcer_stage.gd` explains them), with any replay on the scene's
embedded `main.tscn` (`replay_viewer.gd` `embedded`), or a whole scene, a
"show" (`[load: world_map]`, `makuuchi_dohyo_iri`), on the scene's `Show`
node (a SubViewport: `projector` screen, `backdrop`; or in-world: `dohyo_iri`).
Shows clock exactly when they have `set_show_time`, `embedded` and
`shared_world` (`announcer_stage.gd` "Shows" has the contract; an embedded show
must not read the command line, where the director's `--shot` would make it
quit). `voiceover/show_test/script.txt` exercises them. `[arrow: TARGET, SIDE, S]`
(`pointer_arrow.gd`) points a screen arrow at anything by node name, found by
`anchors.gd` (BFS from the director, "x/y" for an ancestor; replay bodies and geoms
by their replay names, joints from body origins, `ring` a director special, a
backdrop show's SubViewport via `announcer_stage.gd viewport_map`); so name a node
in code (`.name = "..."`) to make it pointable; `voiceover/arrow_test/` exercises it. Cue list and timing
rules: `announce/timeline.py` docstring; script syntax: `announce/script.py`.
`docs/announcer_cheatsheet.md` is the user's writing reference (every cue,
scene + markers, pose, eye art): update it whenever a cue, scene, marker or pose
is added or changed.

```powershell
.venv-voice\Scripts\python.exe scripts\announce.py voiceover\demo\script.txt [--voice bebebese] [--watch]
& "F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe" --screen 0 --path F:\godot\sumo-sim\godot_viewer res://announcer.tscn -- --timeline=F:\godot\sumo-sim\voiceover\demo\script.timeline.json
```

The recording sits beside the script with the same name (`script.wav`, `.mp3`,
...), or per take with `[take: file.wav]`; without one the bebebese babble voice
stands in. WhisperX lives in its own venv, `.venv-voice` (CPU torch, so it can't
disturb the training `.venv`); Rhubarb is unpacked in `tools/`. Both cache in
`voiceover/<name>/.cache`, so cue-only edits rebuild instantly; with `--watch`
running and the viewer open, saving the script updates the viewer in place.
Stills: `-- --timeline=... --shot=F:\abs\out.png --at=S`. Video: add
`--write-movie F:\abs\out.avi --fixed-fps 30` before `res://announcer.tscn`
(renders every frame with audio and quits at the end), then ffmpeg to WebM.
Mouth art is `assets/mouths/rhubarb/` (Rhubarb A-H, X = mbp, tween, e, ai, o,
wq, fv, l, x).

Scripts usually live in Google Drive (`sumo-sim/scripts`, Google Docs, plus any
recording named like the doc). `scripts\voiceover.py` (run with `.venv-voice`)
lists them, mirrors the picked one to `voiceover/<name>/`, builds it, opens the
viewer and rebuilds whenever the doc or audio changes on Drive, and restarts
the viewer (same time, paused state and window spot, via `--state`) when
`godot_viewer/` or `assets/` files change (`--no-restart` to stop that); `--render`
makes `voiceover/<name>/<name>.webm` instead, `--pick N` skips the menu. The
service-account key is `voiceover/my-claude-*.json` (gitignored).

## Tests (pytest, goldens, coverage)

`tests/README.md` is the reference. `.venv\Scripts\python.exe -m pytest -m "not slow and not golden"` is quick,
plain `-m pytest` is everything (~13 min). **Golden trajectories** (`tests/golden.py`): every stage x episode type x
its rung's bottom / top dials, 3 s from a fixed seed with pinned policies (`tests/.pinned/`, `golden.py --pin`) under
the pinned switches (`tests/golden_switches.json`), each step's observation, reward, ending, info and imitation
target digested. A change meant to change nothing (cleanup, a switch baked in at its live value, an optimization)
must leave them green; a behaviour change rewrites the ones it touches (`golden.py --update -k ID`) in the same
commit, saying why. Coverage: `.venv\Scripts\python.exe -m coverage run -m pytest` (follows subprocesses), then
`coverage combine` and `coverage html` (`runs/coverage/html`). The clean-up audit is `docs/cleanup_audit.md`.
