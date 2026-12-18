# Announcer script cheatsheet

Everything a voice-over script can say, on one page. **Living doc:** when a cue,
scene, marker or pose is added, add it here too (the code's own reference is
the docstring of `announce/timeline.py`; syntax in `announce/script.py`).

```text
[scene: desktop sumo]
[cam: close]
[pose: hello] Welcome back everyone!
[load: median_shikiri_rise] [speed: 0.5]
Take a look at what I have here:
[cam: wide] [pose: point_down] a training match between our newest fighters!
[look: bout] [hold: bout]
[scene: ringside] [announcer: left] [cam: left, cut] Here we have...
```

## Writing rules

| Write | Means |
|---|---|
| `[name]` / `[name: argument]` | a cue. Its argument runs to the first `]`, so it can contain anything |
| `\]` inside a cue | a literal `]` (and `\\` for a backslash) |
| `\[` `\]` in spoken text | literal brackets, shown in the subtitle |
| `\n` | a **line break**: in spoken text, in that subtitle card; in `[info:]` `[dyk:]` `[title:]`, in the popup. Other cues keep it as typed (paths like `runs\new` are safe) |
| `# ...` at the start of a line | a comment (ignored) |
| one script line | one subtitle card (split near the middle past ~90 characters, at a `\n` first if it has one) |
| a blank line | a **breath**: about 1 s of silence (see `[breath:]`). Several blank lines in a row are still one breath |
| every line, blank ones too | the announcer **changes pose** (see Poses) |

**When a cue fires:** at the start of the **next spoken word**. Cues after the
last word (of the script, or of a take) fire as that word ends. A run of cues
fires all at once, in order. Names are case-insensitive, and spaces in names
become `_` (`desktop sumo` = `desktop_sumo`).

## Cues

### Scenes and placement

| Cue | Does | Notes |
|---|---|---|
| `[scene: NAME]` | fades to black and back (0.4 s each way), switching to `announcer_scenes/NAME.tscn` | each visit starts at the scene's `cam_default` and `announcer_default` |
| `[announcer: MARKER]` | teleports the announcer to the scene's `announcer_MARKER` | lasts until the next one or the scene changes |
| `[announcer: off]` | takes the announcer off screen (hidden) in any scene; `[announcer: default]` or any marker brings them back | a scene with its own `announcer_off` marker uses that instead; a new scene brings them back at `announcer_default` |
| `[cam: MARKER]` | eases the camera to `cam_MARKER` over 1 s | the camera cuts if this lands at the same moment as `[scene:]` |
| `[cam: MARKER, 2.5]` | ... over 2.5 s | |
| `[cam: MARKER, cut]` | ... instantly | |
| `[cam: MOVE]` | a camera move (`high_pan`, `low_dolly`, ...; see **Camera moves**): cuts to its start and travels to its end over its own time | steady speed with eased ends; the next `[cam:]` takes over from wherever it got to |
| `[cam: MOVE, 20]` | ... over 20 s instead | `[cam: MOVE, cut]` jumps straight to the end; `[cam: MOVE_start]` holds the start |
| `[cam: crowd_east, seed=2]` | a crowd camera (see **Crowd cameras**) from another spectator | `seed=` changes this cue's pick alone; goes with a time or `cut` too |

### The announcer

| Cue | Does | Notes |
|---|---|---|
| `[pose: NAME]` | springs into a pose (list below) for this line | the next line picks an idle pose again |
| `[pose: NAME, 2]` | ... for 2 s, then an idle pose | unless the next line came first |
| `[look: TARGET]` | turns the head toward a target (below) | holds across scenes; `[look: none]` looks ahead |
| `[eyes: ART]` | swaps the eyes for `assets/eyes/ART.png` | `[eyes]` goes back to the gyoji's own; blinks still happen |

Mouth shapes need no cues: they come from the audio (Rhubarb) or the babble voice.

**Poses change by themselves:** at the start of every script line (blank lines
too), the announcer moves to a random **idle** pose, never the same one twice
in a row. The pick is seeded, so it comes out the same every run. A line with a
`[pose:]` uses that pose instead. Several lines starting at the same moment
(cue-only lines before a spoken one) settle on one pose, and a named pose among
them wins.

**Look targets:**
- `cam` (or `camera`): the camera.
- `bout` (or `wrestlers`, `ring`): between the wrestlers.
- `gyoji`: the gyoji's head (falls back to `bout`).
- `none` (or `ahead`): straight ahead.
- Glances that ride with the announcer, for any scene: `up`, `down`, `left`,
  `right`, `up_left`, `up_right`, `down_left`, `down_right`. Left and right are
  the announcer's own, as in pose names: `[look: left]` turns toward screen
  right when they face the camera. Up and down tilt as far as the head goes
  (40°), left and right about 45°, the diagonals about 35° each way. They're
  Marker3D children of the announcer (`LOOK_MARKERS` in `announcer.gd`), and
  they win over a scene marker of the same name.
- Any scene marker `look_NAME`.
- In `projector`, `bout`, `wrestlers`, `gyoji` and `screen` all look at the screen.

### Popups

| Cue | Does |
|---|---|
| `[info: TEXT]` | the info-icon popup (`assets/icons/info.png`), top right, with TEXT |
| `[dyk: TEXT]` | the "did you know" star popup (`assets/icons/star.png`), top right |
| `[title: TEXT]` | a large card that fades in at the centre, sized to fit TEXT, which types out |

**Lengths on screen:**
- Side popup (info / dyk): 0.35 s slide in, 0.4 s grow, TEXT typed at 25
  characters a second, 1 s hold, 0.4 s shrink, 0.35 s slide out. That's about
  **2.5 s plus characters ÷ 25**, so 100 characters is about 6.5 s.
- Title: 0.45 s fade in, typed at 25 characters a second, 1.5 s hold, 0.45 s
  fade out.

**Chaining:** popups of the **same kind on consecutive lines** share one box.

```text
[dyk: Sumo wrestlers train in stables called heya.]
[dyk: Most stables are in Tokyo.] Isn't that something?
[dyk: Each one has its own dohyo.]
```

- **One box:** the box comes in once. After each text it stays up.
- **Next text:** when the next line's time comes (but no sooner than the
  previous text has finished typing and held 1 s, or 1.5 s for a title), the box
  resizes to fit (0.3 s) and the new text types.
- **Exit:** only the last text animates out.
- **What breaks a chain:** a different kind, a blank line, or a line without
  one.
- **Timing:** chains keep their own pace, so they may run past the speech. The
  show lengthens to let the last one finish. To have the voice wait for them,
  put `[hold: popup]` after the last one (see the voice clock), e.g.
  `[dyk: Each one has its own dohyo.] [hold: popup]`.
- **`[hold: popup]` ends chains:** a popup after it starts a fresh box, even on
  the next line.
- **Overlaps:** side popups of different kinds share the top-right spot, so the
  newest wins. Space those out.

### The pointing arrow

| Cue | Does |
|---|---|
| `[arrow: TARGET]` | a coral arrow beside TARGET, on its left, pointing at it |
| `[arrow: TARGET, SIDE]` | ... on that side: `left`, `right`, `above`, `below`, `above_left`, `above_right`, `below_left`, `below_right` (also `up` / `top`, `down` / `bottom`) |
| `[arrow: TARGET, SIDE, SECONDS]` | ... gliding there from the last target over SECONDS (default 0.5) |
| `[arrow: off]` | fades it out where it is |

```text
[arrow: a_head, above] Look at his head.
[arrow: b_elbow_r, right, 1] Now her right elbow.
[arrow: subtitle, above] [arrow: off]
```

- **Follows:** it stays on its target as it moves, gliding between targets
  (position and heading). The first arrow, and the one after `off`, pops in.
- **Off screen:** a side that would push the arrow off screen flips to the
  other side; a target off screen gets the arrow on the screen's edge, pointing
  toward it. A target that is hidden or gone (another scene) lets it fade.
- **Targets** are names of things in the scene, any case, `-` for `_`:

| Target | What |
|---|---|
| `a`, `b` (`wrestler_a`, ...), `bout` | a whole wrestler; both |
| `a_head`, `a_chest`, `a_abdomen`, `a_pelvis`, `a_upper_arm_l`, `a_forearm_r`, `a_thigh_l`, `a_shin_r`, `a_foot_l` | a body part (`b_` for the other wrestler, `_l` / `_r` the side) |
| `a_hand_r`, `a_mawashi` | the hand, the belt |
| `a_neck`, `a_shoulder_l`, `a_elbow_r`, `a_wrist_l`, `a_waist`, `a_spine`, `a_hip_r`, `a_knee_l`, `a_ankle_r` | a joint |
| `ring` (`dohyo`) | the ring's edge |
| `gyoji`, `gyoji/head`, `gyoji/gunbai`, `gyoji/hand_r`, `gyoji/foot_l` | the referee and parts of them |
| `announcer` | the announcer |
| `subtitle`, `popup`, `popup_icon`, `title` | the announcer's own screen furniture |
| `name`, `rank`, `stable`, `stats`, `style`, `portrait`, `info`, `body` | parts of a stat card shown in a scene or show (`card_a/name` where a replay has two) |

  `x/y` means a `y` inside an `x`, for when a name is shared. Anything else
  named in the code works too: ask for the name of what you want to point at.
  Things drawn without a node of their own (the card's painted bars, single
  spectators, dust) can't be pointed at. Inside a show on `backdrop` works; on
  the `projector`'s screen it doesn't (the arrow fades).

### The voice clock (all optional)

| Cue | Does |
|---|---|
| `[hold: 2.5]` | pauses the voice for 2.5 s while the show goes on |
| `[hold: bout]` | pauses until the playing replay's bout ends, plus 0.5 s, at its current speed |
| `[hold: bout+1]` | ... and 1 s more |
| `[hold: popup]` | pauses until every popup on screen (and the rest of its chain) has gone |
| `[hold: popup+0.5]` | ... and 0.5 s more |
| `[breath]` | a breath: 1 s of silence (what a blank line does) |
| `[breath: 2.5]` | ... 2.5 s of silence (`[breath: 0.5]` for a short one) |
| `[take: file.wav]` | the words after this are in their own recording (path relative to the script), so one take can be re-recorded alone |
| `[take: bebebese]` | the words after this are babbled |

A breath counts silence that's already there: with a recording, a 1 s
breath after a word you already paused 0.6 s on adds only 0.4 s. So a breath is
"at least this much quiet", while a hold always adds its full time.

A hold (or breath) starts in the silence after the previous word. Cues before it in the
same run fire as it starts, cues after it as it ends:
`[info: ...] [hold: bout] [scene: ringside]` shows the popup during the bout,
then changes scene.

Without any `[take:]`, the recording is the file beside the script with the
same name (`script.wav`, `.mp3`, `.m4a`, `.flac`, `.ogg`, `.aac`; from Drive,
the audio named like the doc). With no recording, everything is babbled.

### The replay clock

| Cue | Does |
|---|---|
| `[load: NAME]` | loads `replays/NAME.json` (or a path), playing from 0 at ×1 |
| `[play]` / `[pause]` | resumes / freezes the replay |
| `[speed: 0.25]` | replay speed (slow motion < 1) |
| `[seek: 3.2]` | jumps to 3.2 s into the replay |
| `[loop: on]` / `[loop: off]` | loops the replay (no `[hold: bout]` while looping) |
| `[unload]` | hides the replay |

The replay keeps playing across scene changes and shows on whichever replay
stage the scene has (in the ring, or on the projector screen). To start paused,
write `[load: x] [pause]`.

### Shows: whole Godot scenes

`[load:]` also takes any Godot scene from `godot_viewer/` (a "show"): the same
clock cues pause, slow, seek and loop it.

| Cue | Does |
|---|---|
| `[load: world_map]` | the scene `godot_viewer/world_map.tscn` (when no replay has that name; `world_map.tscn` or `res://...` to be explicit) |
| `[load: world_map, host=ID, paper]` | ... with options, which the scene reads like its own `--host=ID --paper` |

Where it shows depends on the scene you're in:

| Scene | The show |
|---|---|
| `projector` | on the screen, in its own world with its own camera and on-screen cards |
| `backdrop` | fills the window behind the announcer (the overlay's markers) |
| `dohyo_iri` | built into the set itself, the announcer standing beside it; `[cam: show]` is the show's own camera |

Shows so far:

| Show | Options | Notes |
|---|---|---|
| `world_map` | `host=ID`, `basho=N`, `seed=S`, `paper`, `yaw=` `pitch=` `dist=` | one showing for the host, then holds the end (it fades to paper); `[loop: on]` repeats it. Use it on `projector` or `backdrop` |
| `makuuchi_dohyo_iri` | `first=west`, `seed=N`, `orbit=S` (s per side), `cards` / `cards=off` | east, then west, then round again. On `dohyo_iri` the cards are off unless `cards` |

Other scenes load too, but only these two follow the clock exactly; any other
just runs, pausing with `[pause]` and restarting when sent back, ignoring
`[speed:]` and forward seeks. `[hold: bout]` doesn't wait for shows.

## Scenes and their markers

| Scene | Looks like | `announcer_` | `cam_` | `look_` |
|---|---|---|---|---|
| `overlay` | the announcer bottom-left on a transparent background | `default` (= `left`), `middle_left`, `middle`, `middle_right`, `right` (screen left to right) | `default`, `close` | |
| `projector` | a standing desk, with the replay on a screen behind | `default` | `default` (wide), `close`, `screen` | `screen` |
| `desktop_sumo` | a giant announcer behind an action-figure dohyo on their desk | `default` | `default`, `wide`, `close` (wrestlers' level), `announcer` (face) | |
| `backdrop` | the overlay's announcer in front of a show filling the window (sky without one) | as `overlay` | `default`, `close` | |
| `dohyo_iri` | the dohyo-iri's dohyo, the announcer on the floor beside it (load `makuuchi_dohyo_iri`) | `default` (front right), `left`, `right` | `default`, `close` (announcer), `wide` (high), `left`, `right`, `show` (the ceremony's orbit) | `ring` |
| `ringside` | beside the ring (the bare dohyo until a replay is loaded) | `left`, `right` | `default` (wide), `left`, `right`, `bout`; low from the corners `low_front_left`, `low_front_right`, `low_back_left`, `low_back_right`; seated mid-side `judge_front`, `judge_back`, `judge_left`, `judge_right`; `high` (quarter view from above), `overhead` (straight down); b-roll stills, camera moves and wrestler cameras below | |

Markers are `Marker3D` nodes in `godot_viewer/announcer_scenes/NAME.tscn`.
Move them in the editor, or add new ones (`cam_high`, `announcer_back`, ...)
and they're usable straight away. `announcer_stage.gd` explains their metadata
(`target`, `fov`, `face`, `on_floor`).
In cues, `-` and `_` in a marker name are the same: `[announcer: middle-left]`.

### B-roll (ringside)

Shots for while the ring is empty or being set up. `ringside` shows the bare
dohyo until a `[load:]` brings a replay (and again after `[unload]`).
`[announcer: off]` clears the announcer out of the shot.

| Still | Shot |
|---|---|
| `stands_high` | high in the stands, a quarter view down on the whole dohyo |
| `stands_far` | the far back of the hall, long lens, establishing |
| `tawara` | down on the clay, along the curve of the ring's bales |
| `corner` | crouched on a top corner of the mound, across the ring |
| `floor_up` | from the floor at the mound's foot, up at its edge |
| `clay` | just above the clay, the starting lines ahead |

### Camera moves

A move cuts to its start (`cam_NAME_start`, usable on its own as a still) and
travels to `cam_NAME` over the time given, turning like a pan head (the horizon
stays level). Pair one with a `[hold:]` as long as the move to see it through.

| Move | Time | Shot |
|---|---|---|
| `high_pan` | 12 s | high in the stands, panning from the hall on one side across the ring to the hall beyond |
| `low_dolly` | 14 s | low across the front of the ring, the bales sliding past close, looking over the clay |
| `orbit` | 16 s | a quarter circle round the ring at stand height, from front left to front right |
| `crane_up` | 9 s | from just above the clay up and back to a high view of the whole dohyo |
| `push_in` | 10 s | from the back of the hall slowly in to the ring's front edge |

```
[scene: ringside] [announcer: off] [cam: high_pan] [hold: 12]
[cam: low_dolly, 10] [hold: 10]
```

To make another: add `cam_NAME_start` and `cam_NAME` markers, and give `cam_NAME`
the metadata `from` = `"NAME_start"` and `time` (s); `orbit` = a `Vector3`
swings it round that point instead of straight across. Any scene can have moves.

### Wrestler cameras

In scenes with the replay on the set itself (`ringside`, `desktop_sumo`; not the
projector's screen) these cameras follow the wrestlers of whatever replay is
loaded. Use them with `[cam:]` like any marker; easing between them works too.
The `_a` / `_b` ones are about wrestler A (east, the left card) or B (west).
In the corner and judge names above, "front" is the side the scene's default
camera looks from; the equilateral ones go by the wrestlers instead. With no two-wrestler
replay loaded, they wait at the scene's default camera.

| Camera | Shot |
|---|---|
| `equilateral_front` | level with the pair, square on to the line between them, A on the left |
| `equilateral_back` | the same from the other side, B on the left |
| `first_person_a` / `_b` | from that wrestler's eyes, looking at the other (very close in a clinch) |
| `third_person_a` / `_b` | behind and above that wrestler |
| `over_shoulder_a` / `_b` | behind that wrestler's right shoulder, at the other's face |
| `eye_level_a` / `_b` | facing that wrestler at their eye height, from beside the other |
| `hip_level_a` / `_b` | out from that wrestler's right hip, looking at the other |
| `ground_level_a` / `_b` | by that wrestler's right foot, looking up at the other |

They're smoothed over a fraction of a second so they don't shake with every
hit, and scrubbing or rendering gives the same shot every time.

### Crowd cameras

In the same scenes, when the replay's crowd is seated (a venue: `venue` in the
replay's meta), these put the camera just in front of a spectator's face,
watching the bout (turning slowly with the wrestlers, like a head):

| Camera | Whose face |
|---|---|
| `crowd` | anyone in the crowd (never a shimpan) |
| `crowd_east` / `crowd_west` / `crowd_north` / `crowd_south` | someone on that side of the ring (compass as the venues': north is -Z, in `ringside` the far side from the default camera; within 45° of it, wider if nobody sits there) |

Who is picked is seeded, so it's the same every run: each cue for a camera gets
its own spectator (the first `[cam: crowd_east]` one, the second another, so
adding or removing an earlier one moves the later picks), out of those who
can see the ring clear (no other head in the way, no pillar or wall
filling the shot). Don't like one? Add `seed=1` (or any number) to that cue:
`[cam: crowd_east, seed=1]` picks someone else for it and leaves every other
cue as it was. With no crowd seated they wait at the scene's default camera.

## Poses

| Group | Poses |
|---|---|
| base | `stand` |
| everyday | `hello`, `hello_wave`, `hands_on_hips`, `arms_crossed`, `hand_on_chin`, `thinking`, `present_left`, `present_right`, `hands_clasped`, `hands_behind`, `shrug`, `thumbs_up`, `listen`, `explain`, `open_arms`, `bow`, `attention`, `hand_on_heart`, `check_watch`, `raise_hand`, `weight_shift`, `facepalm` |
| at a desk (top at 1.05 m) | `hands_on_desk`, `lean_desk` |
| microphone (right hand; the post-bout interview draws the mic, interview.gd) | `mic_self` (to their own mouth), `mic_out` (held out ahead and to their left, to the one answering) |
| pointing | `point_left`, `point_left_high`, `point_left_low`, `point_right`, `point_right_high`, `point_right_low`, `point_forward`, `point_forward_high`, `point_forward_low`, `point_up`, `point_down`, `point_down_feet`, `point_behind`, `point_behind_high`, `point_behind_low` |
| joy | `joy_arms_up`, `joy_fist_pump`, `clap` |
| surprise | `surprise_hands_up`, `surprise_cheeks`, `surprise_gasp` |
| anger | `anger_fists`, `anger_shake_fist`, `anger_stomp` |
| sadness | `sad_slump`, `sad_face_in_hands`, `sad_scuff` |
| fear | `fear_cower`, `fear_back_away`, `fear_tremble` |
| disgust | `disgust_turn_away`, `disgust_hold_nose` |
| excitement | `excite_jump`, `excite_fists`, `excite_star` |

Poses tagged **`idle`** are the ones picked automatically on each line:
`hands_on_hips`, `arms_crossed`, `hand_on_chin`, `thinking`, `present_left`,
`present_right`, `hands_clasped`, `hands_behind`, `shrug`, `listen`,
`explain`, `open_arms`, `attention`, `weight_shift`. To change the set, add or
remove `"idle"` in a pose's tags in `announcer_poses.gd`. The pose library's
Save keeps tags.

"Left" and "right" are the **announcer's own**: facing the camera,
`point_left` points to screen right. Edit or add poses in the pose library's
Announcer tab (`res://pose_library.tscn`). The source is
`godot_viewer/announcer_poses.gd`.

## Eye art

For `[eyes:]`: `beady`, `closed_soft` (a blink; `closed` is the same), `closed_hard`
(screwed shut), `glare`, `gyoji`, `half_lidded`, `hollow`,
`less wide`, `small squint`, `squint`, `thin beady`, `tired beady`,
`tired squint`, `tired wide`, `wide` (any `assets/eyes/*.png`).

## Running it

```powershell
.venv-voice\Scripts\python.exe scripts\voiceover.py                 # Drive scripts: pick, watch, auto-rebuild
.venv-voice\Scripts\python.exe scripts\voiceover.py --pick 1 --render --size 1920x1080
.venv-voice\Scripts\python.exe scripts\announce.py voiceover\demo\script.txt --watch   # a local script
```

**Viewer keys:**
- Space: pause / play.
- ← / →: back / forward 2 s.
- `,` / `.`: back / forward one frame.
- Home: restart.

The viewer reloads the timeline when it's rebuilt, keeping its place. With
`voiceover.py` watching, saving a change to the viewer's own code or art
(`godot_viewer/` scripts, scenes, shaders, or `assets/`) restarts the viewer. It
comes back at the same moment, paused or playing as before, in the same window
spot. `--no-restart` turns that off.

**The build report** lists anything it couldn't follow: words not heard in the
recording, unknown cues (passed through and ignored), `[hold: bout]` with no
replay playing, and replays that weren't found. A missing pose or marker shows
as a warning in the Godot console instead.
