# Venues: one arena per stable

Each stable hosts a basho in its own hall (`arena` in `data/stables/<id>.json`).
The idea: a replay arena scene per stable, built round the same dohyo.

## Ground rules

- **The physics geometry never changes.** The mound, the bales, the floor
  height and the camera colliders all stay in `dohyo.tscn` / `dohyo.gd`, as now.
  A venue only adds things outside a keep-out zone: the mound's footprint plus a
  margin a fallen wrestler can roll into (about 1.5 m past the mound's foot),
  and nothing above the ring under the lowest camera's line of sight.
- **Memphis, as everywhere else** (`style.gd`, no blur): flat two-tone
  toon shading, ink outlines, big simple silhouettes, low-detail noise wobble,
  squiggles / dots / zigzags only as sparse accents.
- **The bare dohyo's value.** A venue's overall lightness matches the bare
  dohyo's (OKLab L about 0.87, the middle 90% of pixels within 0.81..0.94), its
  colours in one thin, light band. `scripts/venue_value.py --venue ID` renders
  the same empty shots (`--empty`) of the venue and the bare dohyo and prints
  the difference per view: keep the mean |dL| under 0.03. In venue.gd every
  palette role is a place in `band` (OK-HSL lightness), not a lightness of its own.
- **Quiet during a bout.** The background should vanish from the eye once
  the wrestlers move, and give the eye something to look at only when nothing is
  happening. In practice:
  - *Value*: the background sits in a narrow band of mid-light values with
    low contrast, the wrestlers stay the highest-contrast thing on screen.
    Saturation falls with distance from the ring.
  - *Detail*: no high-frequency patterns behind the wrestlers' heads (where the
    camera usually puts them). Pattern lives low (floor, apron edges) or high
    (roof).
  - *Motion*: ambient motion (flags, water, smoke) is slow and small. A shared
    `calm` dial in the replay clock turns it down from the tachi-ai to the
    bout's end and back up after: the venue "holds its breath" during the bout.
  - *Count*: one hero prop, and the reactive element (below), per venue. If it
    needs explaining, cut it.
- **Colour from the stable's hue.** Each venue is painted from a palette
  worked out from the stable's `hue` (ground, walls, spectators' robes, most
  props): a few near-white tints and mid shades of the hue, one dark shade
  for ink-adjacent parts, plus one accent (the hue's complement, or gold) used
  sparingly. Props' materials take a *role* (base / shade / tint / accent)
  rather than a colour, so a venue recolours itself from the hue alone. A
  side effect: any venue can be shown in another stable's colours for testing.
  - Lost Spirits' belt is off-white but its hue is 0.13 (warm yellow): use
    `hue`, not `belt_rgb`.
  - Wrestlers of the host stable wear mawashi near the venue's hue, so the
    venue stays paler and greyer than any belt to keep them readable.
- **Closed form in the replay clock.** Like the dust, skin and crowd: every
  reaction is planned once from the replay (tachi-ai time, the `win_touch`,
  thuds, who won and from which side) and evaluated as a function of `t`, so
  scrubbing, slowmo and the replay grid all just work.

## Structure (proposal)

```
godot_viewer/venues/
  venue.gd              base script: palette from hue, calm(t), cue planning API
  venue_base.tscn       the dohyo instance, WorldEnvironment/sun slots, Crowd,
                        and a Cams node holding every cam_* marker
  royal_bloods.tscn     inherits venue_base.tscn, adds its own props, may move
  ...                   some cam_* markers
  neutral.tscn          today's look, for training replays
```

- **Cameras through scene inheritance.** The cam_* markers move from
  `announcer_scenes/ringside.tscn` into `venue_base.tscn`. An inherited venue
  stores only the markers it moves (Godot writes just the overridden
  properties), so a marker changed in the base updates every venue that left it
  alone. A venue can also add markers only it has (`cam_volcano`, say). Ringside
  then instances whichever venue the replay's host needs, and keeps the
  announcer markers.
  - Weak spot: renaming a marker in the base leaves broken overrides in the
    venues (Godot warns, it doesn't fail). So treat marker names as an API,
    and the check below catches the rest.
  - Alternative if inheritance gets annoying: a `cam_overrides` dictionary
    exported on each venue's root. It's less visual, but survives renames
    loudly. I'd start with inheritance.
- **An obstruction check, so testing isn't onerous.** `venue_check.tscn`
  (headless-ish, like the museum's `--sheet`):
  1. For every venue × every cam_* marker, sweep rays from the camera to a
     handful of points (ring centre, both shikiri lines at head height, the
     tawara edge) against the venue's props (each prop adds a camera-layer
     collider, as `dohyo.gd` already does). It prints any blocked pair.
  2. The same for the wrestler-following cams (`announcer_cams.gd`) over a
     few reference replays (a ring-out at each compass point, a long
     yotsu bout), frame by frame.
  3. A contact sheet per venue: one still per marker, for the eye.
- **Selecting a venue.** The replay meta's host (or `--venue=ID`,
  `--venue-hue=H` to try another stable's colours) picks the scene. Training
  replays keep the neutral one.
- **Venue hooks.** `venue.gd` gets `plan(replay_data)` once (it receives
  tachi-ai time, win touch, winner side and direction, big thuds, bout end) and
  `pose(t)` each frame. That's all a reactive element needs.

## Kinds of ring

Covering the spread you listed, with one stable per slot:

| Kind | Stable | Hall |
|---|---|---|
| Close, traditional (pillars, tsuriyane) | Royal Bloods | Throne Hall |
| Wide open, natural, hermits | Wind Walkers | Cyclone Hall |
| Stadium, a full crowd | Volcanics | Caldera Hall |
| On the water | Oceaneers | Tide Hall |
| Ruins, outdoors by day | Ancient Lizards | Sunstone Hall |
| Night, outdoors | Lost Spirits | Lantern Hall |
| Modern / architectural | Angular Solids | Prism Hall |

## The seven venues

### Royal Bloods: Throne Hall (purple, 0.77): close and traditional
- **Kind**: intimate indoor hall, the old style with four great pillars at the
  corners instead of hanging tassels only, and a tsuriyane roof above.
- **Look**: fat Memphis pillars wrapped in cloth of four tints of the purple
  (a nod to the four seasonal colours, kept within one hue), a deep shrine
  roof with a gold ridge, big purple fusa tassels. Tatami-lit walls close in
  behind a single row of cushions: the nobility. Few spectators (shimpan and
  a 10% crowd), all formal. The hero prop: an empty throne on a dais at the
  north side, under a canopy.
- **Calm**: dark wood and deep purple soak up behind the wrestlers; the gold
  is only on the roof ridge and the throne.
- **Reacts**: the fusa tassels swing as one on the win touch (a damped pendulum
  in the replay clock, heavier for harder thuds). Maybe: the throne's canopy
  curtain twitches on a ring-out toward it.
- **Cameras**: the pillars are the risk. They likely override
  `cam_low_*`, `cam_corner` and `cam_stands_far`.

### Wind Walkers: Cyclone Hall (teal, 0.47): wide open, hermits
- **Kind**: a dohyo built by a handful of hermits on a high mountain saddle,
  above the cloud line.
- **Look**: a flat ledge of grass, the dohyo's clay rammed by hand, a
  low drystone wall on one side. Strings of prayer-flag pennants in teal tints
  between two poles, well behind the ring. A sea of clouds below, two or
  three distant peaks as flat cut-out layers. A few hermit spectators
  sit on rocks (the crowd's shimpan setting, robed in teal).
- **Calm**: almost empty, lots of sky. The clouds drift very slowly.
- **Reacts**: a hawk or two perched on the poles take off at the tachi-ai
  and circle out of frame. The pennants snap toward the loser's side on the
  win touch. Optional: a kite on a long string that dips when the bout ends.
- **Cameras**: open, few overrides. `cam_stands_*` have no stands: point them
  over the wall into the valley.

### Volcanics: Caldera Hall (red, 0.03): the stadium
(The user's brief, superseding the dead-caldera idea: the opposite of Throne
Hall.) Clean, sporting, massive, high-ceilinged. Tiered bleacher rows full of
spectators, spotlights, a roof that arches up to an open oculus, light ash
drifting down through it. Small next to a real stadium, but in its design
language: thick angular concrete, raker fins, I-beams, bolted tubular steel,
a square ring truss for the lights. Lightness as even as Throne Hall's and
very few hues: concrete near-neutral, steel and robes in the stable's red.

### Oceaneers: Tide Hall (blue, 0.6): out at sea
(The user's brief, superseding the stilts-over-a-lagoon idea.) The dohyo on a
square wooden platform floating in open sea, like an aquaculture platform:
rope bollards, tyre fenders, cleats. The platform holds only the dohyo and the
shimpan; every other spectator sits on smaller rectangular rafts moored to it.
The water is almost completely flat, with gentle white lines spreading from
where each floating thing meets it. Far off, a whale surfaces, blows exactly
on the bout's end, and dives. (Later: a venue-specific bout-aftermath replay,
the loser toppling off the platform with a splash and bobbing in the water.)

### Ancient Lizards: Sunstone Hall (yellow-green, 0.28): ruins by day
(The user's brief, superseding the sunny-courtyard idea below: forest ruins.
Mossy ruins, paths of large flat paving stones, low cobblestone walls; ferns,
camphor trees, waving grass, hanging vines, plush moss; spectators in a small
amphitheatre on stepped cobblestone walls; four simplified tōrō at the corners,
mossy, a small flame in each with moths round it; intimate: the yellow-green
fog close, the dense trees soon an opaque barrier. Built: see Status.)
- **Kind**: an open-air courtyard in old, mossy ruins, hot sun.
- **Look**: a stepped stone platform with mossed edges, a ring of broken
  standing stones (the sunstones) at a respectful distance, ferns and cycads
  as big flat Memphis leaves, a low sun disc. Spectators sit on the steps.
- **Calm**: warm yellow-greens with little contrast; strong flat shadows
  from the stones (they're the shape interest).
- **Reacts**: lizards basking on the warm stones scuttle off at the tachi-ai
  (and creep back after the bout). One tortoise doesn't care: it crosses
  the background once over the whole replay, in the replay clock (a running
  joke when scrubbing). Optional: a stone's shadow as a sundial hand that
  turns with replay time.
- **Cameras**: the standing stones; space them so they fall between the
  marker views, or override the few that clip.

### Lost Spirits: Lantern Hall (warm yellow, 0.13): night
(The user's brief, superseding the clearing below: an imperial graveyard at
night, tsuijibei, torii, hinadan of graves, a sakura. Built: see Status.)
- **Kind**: a forest clearing at night, an abandoned shrine at its edge, a
  great willow overhanging (not over the ring).
- **Look**: deep blue-violet night (the one venue whose ground isn't in its
  hue: the hue is the lantern light), paper lanterns on poles round the ring
  lighting it warm, the willow's hanging strands as long flat ribbons, faint
  mist as flat layered bands. Spectators are pale, flat, half-there figures
  (the spectator rig in a near-white, no face); there are never quite as many
  as there seem.
- **Calm**: the dark makes the lit ring pop. The willow sways very slowly.
- **Reacts**: moths round the lanterns scatter at the tachi-ai. A crow on the
  shrine roof leaves on the win touch. One lantern lifts off and floats up
  after each bout (the bout's "spirit").
- **Cameras**: the willow and lantern poles. Lighting must keep the
  wrestlers' toon shading readable: test against the follow cams early.

### Angular Solids: Prism Hall (magenta-pink, 0.91): architectural
(The user's brief, superseding the pavilion below: a modern geodesic dome of
trussed concrete and glass sunk into a lawn, its bottom rows opaque, the door
in the first glass row; concentric octagonal tiers; a Calder-spirit mobile
over the ring; fire barrels with a pale blue-to-pink flame; spherical pendant
lights; stairs from the door down to the ring, a 1970s studio camera and an
aquarium among the stands. Built: see Status.)
- **Kind**: a modern pavilion, all facets: a geodesic or folded-plate roof,
  stepped pyramidal stands.
- **Look**: flat-shaded faceted surfaces in pink-greys, crisp light/shade
  pairs on each facet (Memphis does this well), primitive solids as
  sculptures (a cube balanced on its corner as the hero prop). A medium crowd
  sits in the stepped stands.
- **Calm**: the facets are the risk of noise: keep them big, and the
  value steps between them small.
- **Reacts**: a hanging mobile of solids over the stands turns slowly to face
  the winner after the win touch. Or: a band of light from a skylight prism
  sweeps the floor over the replay as a clock.
- **Cameras**: mostly open; the mobile and its strings are what to check.

## Training halls

Each stable also has a training hall, `venues/<stable>_training.tscn` (the keikoba), for
training bouts rather than honbasho: highlight replays from self-play, drills, the live view.
Each is one part, `parts/training_room.gd` (its docstring has the settings), on the dohyo:

- **A closed room, no windows**: walls ~2.25 m past the mound's foot (`half` 6.25 m), a
  3.8 m ceiling (raise `height` if the camera needs it), no crowd and no shimpan
  (`crowd_mode = "off"`, venue.gd `shimpan_seats = false`).
- **One doorway**, mid south wall, with a wall `baffle` m behind it so the view out stops
  there (as Lantern Hall's torii gap does, closer).
- **The stablemaster's shrine** on the north wall: their ukiyo-e portrait as a kakejiku and
  one incense cup smoking on the floor under it. The portrait is the scroll's whole
  page (no mount), `scroll_height` 2.3 m tall, washed `scroll_wash` (0.5) toward the wall's
  colour so it sits back into the room (the cellar's: its earth). North because a kamidana or butsudan is set
  on a north (or west) wall facing south (or east), the ruler faces south, and the honbasho's
  shōmen is north. The master is the canon's at the replay's instant
  (`canon_ledger.gd stablemaster_at`, the stable file's `masters`), their portrait once
  exported (`scripts\ukiyoe.py --export`), else the unknown figure under their name.
- **The showtime hall's surfaces, none of its props**: Royal Bloods Throne Hall's walls,
  closer, under a plain gable; Lost Spirits the tsuijibei panels, clay floor, coffered
  ceiling; Ancient Lizards a cellar of bumpy grey earth in the clay's texture, a little
  darker (`room_clay.gdshader`, the dohyo's clay on any face), Sunstone's paving on the
  floor, thick moss over ~30% of its walls in patches (`moss_threshold`, moss.gd on the
  earth meshes, `moss_any` / `root`); Angular Solids concrete behind steel I-beams, a ceiling of beams both ways with
  square node plates; Oceaneers Tide Hall's dock planks, clay floor, the coffered ceiling;
  Volcanics concrete behind Caldera's round columns, X braces over the ceiling; Wind Walkers
  the pagoda's cream plank walls and posts, a concrete pad, a ceiling of the summit's gravel.
  Angular Solids and Volcanics have concrete floors (not in the brief).
- **Fast to load**: none of the showtime effects (no wind, glare, sky, particles, fog
  banks, moths, flames); the incense threads are a closed-form shader. The same pendant
  lamps everywhere, on 6 cm cords. They are fixtures, not lights: the room is lit by the
  venue's key from above (`key_min_elevation` 72, leaning to each stable's hue by `key_tint`)
  and the ambient, and the ceiling and lamps cast no shadow (else the ceiling shades the
  whole room). So wrestlers' shadows fall nearly straight down, under them, as on the bare
  dohyo. Each hall's lightness is within 0.011 of the bare dohyo's (`venue_value.py`,
  2026-12-18).
- **Cutaway always**: the room is small, so a wall hides while the camera is outside it and
  the ceiling (with the lamps) while the camera is above it, whatever `--cutaway` says.

In the viewer the venue dropdown (V) picks the stable, and the hall button beside it
(Shift+V) switches between its training and showtime halls; both stick across replays.
`--venue=royal_bloods_training` asks for one directly. A training episode (top-level
"training"; older replays: any props) that names no venue opens in wrestler A's stable's
training hall, so an episode whose A is made up ("random", every training replay so far)
stays on the bare dohyo.

## Decisions

1. **Which venue**: a honbasho bout's replay names its venue (the host's;
   to be implemented in `sumo/honbasho.py`'s replay meta). Any replay can be
   tried in another with a flag (`--venue=ID`). Replays that name none keep
   today's mostly empty dohyo, and the flat ground stays for stages that
   don't wrestle on the dohyo.
2. **Seating is the venue's**: each venue places its own seats (empties the
   seater fills, in place of `spectator_pillows.gd`'s layout). Spectators may
   sit inside the keep-out zone (being knocked over is well defined now), but
   only on the ground plane; outside it they can sit higher (bleachers, stone
   walls, ...).
3. **Dohyo-iri and the announcer** can name a venue; otherwise they use the
   replay's, or the default.
4. **Sky and lighting are the venue's** to set.
5. **First venue**: Throne Hall (Royal Bloods), to learn the lessons the
   others inherit. Wanted: thick pillars, taiko drums, a tsuriyane, fusa
   tassels swinging with heavy impacts, small and intimate with interior
   lighting, the fog drawn in as if the air were smoky, few cushions and
   not all of them full.

## Status

Built so far (Throne Hall first, to learn from):

- `godot_viewer/venues/venue.gd`: the base (palette from the stable's hue,
  parts, environment + key light + fog, seats, reactions). `venue_base.tscn` is
  it with the Dohyo; each venue inherits it (`royal_bloods.tscn`).
- One sun per venue, placed by the dohyo's compass (north -Z, the shomen; east
  +X): `sun_time` (local solar), `sun_date` (MM-DD) and `latitude` (35° N)
  give its bearing and height (`sun_compass()`, `sun_dir()`), so it rises in the
  east, stands due south at noon and sets in the west. The key light shines from
  it (a full moon opposite it once it is down: Lantern Hall), and any sky that
  draws a sun reads `sun_dir()`, so disc and shadows agree. `key_min_elevation`
  lifts only the key light (Caldera: a 6° sunset in the sky, the ring lit from
  62°). Times and dates now: Throne 11:05 08-26, Sunstone 10:55 09-12, Lantern
  22:45 09-18, Tide 11:05 10-03, Caldera 17:36 09-15 (the old looks, but
  Caldera's sun moved from the SSW to the west). Try others with
  `-- --sun-time=HH:MM --sun-date=MM-DD [--latitude=DEG]`.
- `venues/venue_part.gd` and `venues/parts/*.gd`: @tool props built from the
  palette by role (`block`, `pillar`, `tsuriyane` with the fusa, `taiko`,
  `throne`, `hall_walls`, `seat_row`), so they show in the editor too.
  `venue_mesh.gd`: lathe / prism / hull-outline helpers.
- The replay viewer: `--venue=ID` (or meta "venue"; `--venue=none` the bare
  dohyo), `--venue-hue=H` to try another stable's colour; `--bare` hides the UI
  for stills. The crowd sits on the venue's SeatRows, in its colours, as full as
  its `crowd_mode` unless `--crowd=` / A says otherwise.
- Lessons so far:
  - Stable `hue`s are HSV hues; the palette converts them to OK-HSL.
  - Value first: the first pass (dark plum interior, a lamp pool) averaged
    L 0.36..0.67 against the bare 0.87. Now `band` (0.70, 0.92), the default
    sun's brightness, a light haze for background and fog, and a faint lamp:
    mean dL -0.02. Hard-edged darks to watch: fusa (lifted into the band),
    shimpan robes (the "shade" grey), undersides in toon shade.
  - Local lights: toon `light()`s now scale local lights by
    `look_reach()` (look.gdshaderinc), or the light clusters show as blocks.
  - Cutaways (only with `-- --cutaway`, see below): walls hide while the
    camera is outside them, and the roof while it stands between a camera
    above the eaves and the ring.
  - Gold and white pull the eye hardest: keep them muted, off head height.
  - Footwork thuds reach 4 kN, a body hitting the clay 2.5 kN: the fusa count
    a foot's thud at a third.

- Reactive ground fog, `venues/parts/ground_fog.gd` (reusable: drop one in a
  venue, tune it in the inspector; the replay viewer lays one on the bare
  dohyo with `--ground-fog=1`, colours from `bare_colors`). A low,
  translucent bank whose depth is measured up from the local ground: the
  floor (`depth`) and, with `on_mound`, the mound's slopes and clay
  (`mound_depth`, thinner so the ring stays readable), so the wrestlers' feet
  and bodies push it about on the clay too.
  - Moves with a steady `wind`, a slow `churn`, and curl noise (`curl_*`: the
    curl of a drifting noise potential, applied twice at two sizes, so it
    turns in eddies rather than only sliding).
  - Wrestler parts in it clear a spot that refills (`refill`) and drag the
    bank along; thuds and the bout-ending touch send a ring across it.
  - One see-through layer: a flat tint (`tint` opacity, one colour, crisp
    edges), no soft mush. `halftone` swaps in dots instead (one colour,
    `fill` of each cell covered), sitting on the fog where each ray comes
    in, a `dot_m` (2 cm) grid over the ground drifting with the wind, so
    they hold still as the camera moves (a screen-fixed grid swam); cells
    under `dot_min_px` fade to the flat tint they average to. The user
    preferred the flat tint. `--fog-tint=A` / `--fog-halftone` try others. A
    pixel shows it where its ray runs through at least `min_run` of fog
    before the scene: bodies from the depth texture (so they stand in it),
    the ground worked out in the shader (the dohyo's clay and floor are
    transparent, so they aren't in the depth texture; marching on under them
    drew mirrored ghosts of the legs). Sphere-traced above the fog (bounded
    by its steepest slope) so thin layers aren't stepped over. (Stepped bands
    and ink contours were tried first; the user picked one halftone layer.)
  - Closed form in the replay clock: plan() bakes the stirs into a float
    texture, a small viewport (`ground_fog_field.gdshader`) draws the bank's
    depth each frame, `ground_fog.gdshader` raymarches it. About 1.3 ms a frame;
    `--ground-fog=0` leaves every venue's out. On the bare dohyo it moves the
    value by dL +0.003..+0.006. `keep_out` can still clear a square (< 0: the
    clay's top); keep `depth` under raised floors (it lies on the floor).
- Ground fog is parked (committed as it stood): flat layers weren't the look.
- Ground fog fixes (Lantern Hall): the bank jerked between the wrestlers'
  feet, and its edge was stair-stepped.
  - Motion: every stir's drag came in at full strength at once, and a foot
    leaves a stir every 0.06 s / 12 cm, so overlapping ones summed into metres
    of pull in a frame, tearing patches out of the bank. Each stir's drag now
    eases in over `drag_in` (0.4 s) and the summed pull is soft-capped at
    `drag_max` (0.5 m). Measured on crowd_cheer_test with the bank thickened
    onto the clay: 26% fewer fog pixels flipping per frame, the torn patches gone.
  - Edge: the field is read with a B-spline bicubic filter (four bilinear
    taps, `field_at`) instead of linear, so the edge curves rather than
    following the 8 cm texel grid; a ray's entry into the bank is refined by
    bisection (a big step over a thin sliver at the edge lost part of its run:
    notches); and the cut on the run is anti-aliased over about a pixel from its
    own screen slope (`fwidth`; a fixed ramp in metres blurred thin edges).
  - `--fog-set=key=value;...` tries any setting (values as GDScript, e.g.
    `coverage=0.2;drag_max=0.3`), `--fog-test` draws it red (`test_color`).
- Ground-hugging smoke, `venues/parts/smoke_trails.gd` (reusable like the
  fog; on the bare dohyo `--smoke=1`; Throne Hall has one at its defaults, value unchanged: mean dL +0.001). `count` particles (1300 by default, over a square 10 m either side: `half_size`)
  low over the ground (1 cm to `home_max`, 0.4 m, over the floor and the
  mound), each leaving an even-width trail (`width`, `trail_time`) in one flat
  translucent colour (creamy lavender at 30%), no shading or outline; the trails
  merge where they cross (the stencil lets each pixel be tinted once), or
  `halftone` draws them as a dot screen. A trail's end slides smoothly
  between its last two samples (no jitter as it ages) and tapers over
  `tail_share`: `tail` shrink (to a point, the default) or fade (can seam
  where it crosses another trail, through the stencil).
  - Carried by a steady `wind` and curl-noise swirls (a pure function of
    time), sprung toward their own height with a little bob; nudged by each
    thud's (and the bout-ending touch's) unseen wave, which runs out quickly
    (`ring_speed` 60 m/s, fading over `ring_life` 1.8 s of travel: about 90%
    left 10 m out; each particle gets its whole push as the front passes,
    however many metres it crosses a step) and pushes them out (`push` 0.8 m/s at 3 kN, no `lift`); pushed out of and dragged along by
    the wrestlers' parts (the whole replay uploaded at plan()) and, live each
    frame, the gyoji's and the spectators' (`capsules_at()` on `gyoji.gd` and
    `crowd.gd`); wrapped round a world-space square (out downwind, back in
    upwind), so every camera sees the same smoke. Each trail sample carries
    its particle's wrap count and the ribbon skips the jump, so an old trail
    ages out (shrinks away from its tail) where it was while the new one grows.
  - Steps on the GPU: `smoke_trails.glsl`, a compute shader on the main
    RenderingDevice (Forward+ / Mobile only), at a fixed 1/60 s on the replay
    clock; scrubbing back starts over from the seeds (with a pre-roll of
    `trail_time` + 1 s, so trails are full length from the first frame) and
    catches up in one frame. The trail ring lives in a float texture that
    `smoke_trails.gdshader` reads to draw one MultiMesh of camera-facing
    ribbons. Within frame-time noise even at 3000. (While catching up after a
    scrub the gyoji and spectators stand where they are now.)
  - `--smoke-set=key=value;...` tries settings (values as GDScript, e.g.
    `count=900;wind=Vector2(0.15,0.05)`), `--smoke-halftone`, `--smoke=0`
    leaves every venue's out. The `.glsl` is imported by the editor (open the
    project once, or `--headless --import`); without it there's no smoke.
- Throne Hall's depth fog is option C (5 m to 20 m, 0.75; set in royal_bloods.tscn, venue.gd keeps D as its default); `--venue-fog=B,E,A`
  tries others (and `venue_value.py --fog B,E,A --tag NAME`).

- Lamp moths, `venues/parts/lamp_moths.gd` + `lamp_moths.gdshader` (reusable:
  list the lamps in `lights`, the node in the room's middle): `per_light` cream
  spheres (4 cm) round each lamp, each trailing a dotted line of rounded dashes
  (2 cm). Nothing is simulated: a moth's path is closed form in the replay clock
  (an orbit whose angular speed is wobbled by two slow sines, so it hesitates and
  sometimes turns back; a breathing radius; a tilting, bobbing plane; a dart in at
  the lamp every `dart_every` s or so; a small flutter; kept `back` m off the wall
  behind), so the trail is just the path at earlier times on a fixed grid
  (`dash_every`: laid dashes stay put). Hard thuds and the win touch startle them
  out and on. One MultiMesh of view-space quads cut by SDF; the CPU sets `now`
  and the last few thuds each frame. `--moths=0` leaves them out. Throne Hall has
  three at each of its eight wall lanterns; they read close up (a few px at the
  ring's distance), which suits "quiet during a bout".

- Caldera Hall (`volcanics.tscn`), the second venue: a 12-sided stadium bowl.
  - `bleachers.gd`: per section a podium (a band in `strong` along its face),
    8 stepped tiers, a concourse and outer wall; thick angular concrete raker
    fins at the corners; vomitories through the east and west sections (no podium coping or coloured band there: they ran across the doorway); a
    bolted tubular steel column at each corner (base plate, splice, cap, bolt
    heads), X-braced every other bay. Its seats are the tiers' (pillows with
    `"cushion": false`: crowd.gd draws no cushion, they sit on the concrete),
    all past the podium at 7 m (keep-out ends at 5.5 m); two ground rows round
    the mound inside it.
  - `oculus_roof.gd`: I-beam ribs over the columns arching up (`dome`) from a
    rim ring at 10.5 m to a compression ring round a 5.4 m oculus at 15.5 m,
    purlin rings, panels lit flat (all face down, away from the sun: toon
    shading put the whole underside in shade). No shadows from the roof.
    `open_to_volcano` leaves the panels out of the bay facing the venue's
    volcano (read from the sky part's `volcano_azimuth`; bay i faces compass
    360 i / sides). Its ribs and rings stay, framing the cone and plume, a
    quiet nod to it. Caldera has it on (section 1, NNE).
  - `light_truss.gd`: a square ring truss (four chords, zigzag lacing, cube
    corners) on cables at 11 m, 16 spot cans; `spots` (4) of them are lit.
    Every lit can shares one `light` colour (feb95e, the fire's tip): the
    bulb (a little hotter), the halo, the beam, the pool and the ash it
    catches. One cone (`spot_angle` 7°) is both drawn and cast: the
    SpotLight3D sits at the cone's point behind the lens (`_apex_back`, where
    the cone is the lens's width at the lens), so the beam drawn from the
    lens and the pool it casts match. The can and truss cast no shadows.
    - Lens halo (`spot_lens.gdshader`, `halo`): a flat disc and crisp rings
      laid in the lens's plane, so in perspective they sit round the can's
      mouth. They grow as the lens turns to face the camera (`facing`
      82°..35° off the axis). A camera-facing halo would hardly ever show:
      the viewer's pitch stops at 0.3 rad, so no camera looks up a beam.
    - Beam (`spot_beam.gdshader`): a see-through tint of the cone
      (`beam_alpha` 0.125, a quarter of the flame tip's opacity), lightened
      toward white (`beam_lighten` 0.5) to the value of the light it casts on
      the pale clay. Both faces draw the tint (no culling). Over it go
      halftone dots in world space on the cone's own surface: rows
      `dots_cell` (6 cm) apart down the beam, each row as many dots round as
      fit, odd rows staggered. They are half a cell across down to
      `dots_full_above` (6 m over the clay) and shrink to nothing by
      `dots_above` (3 m). The dots go on the side you see: the front face from
      outside the cone, the back face from inside it, looking up the beam.
      Front faces alone left a camera inside the cone with no dots. The dots are on the
      near side only: the far side's grid behind the near one's read as
      noise. Screen-space dots came first. The beam softens against geometry
      (depth fade) and is gone right by the camera.
    - Pool: each lit can is a SpotLight3D of the same cone (energy 0.15,
      matched to the faint beam; full-opacity shadows) that casts a
      hard-edged coloured circle. The
      edge is hard because `spot_angle_attenuation` is low (0.05): in Godot
      4 a low value keeps the cone flat out to its rim; a high one (40)
      gave soft blobs. The toon shaders end a local light's pool crisply
      (`look_reach`) and give none of its light in its shadow, so wrestlers
      cut hard shadows into the ring. The pools don't add up where they
      overlap: a light with `light_specular` 0.25 is "capped".
      `look.gdshaderinc` `look_light`, which every toon light() calls, puts
      a capped light on SPECULAR_LIGHT with max() (times the albedo), so a
      surface takes the brightest capped light, never more than one light's
      colour. Every other light still adds, as before. On the bodies a
      capped light used to leave ragged blotches: the soft shadow filter's
      penumbra is dithered, and look_reach's cut near 0 turned the dither
      into hard specks, worst near each body's terminator. So
      `look_reach_at` (look.gdshaderinc) cuts a capped light at the middle
      of the penumbra (attenuation 0.4..0.6) and lights only surfaces facing
      it, and the spot's `shadow_normal_bias` is 2.5. The edge on a body is
      now the clean terminator, and the pools on the clay keep the
      wrestlers' shadows.
    - Bulb: near white (`bulb_white` 0.85 of the way from the light's colour,
      and the halo's glare 0.9 of that), with a bloom (`spot_glow.gdshader`,
      `glow` 0.5, `glow_size` 1.6 m), fading out close to the camera (2..6
      m) and drawn before the halo (its `render_priority` 1). Up close it
      had washed out the lens and the rings, which then seemed lit or not
      depending on the angle. The halo's rings fade in smoothly as the lens
      turns to face the camera; they used to pop in at set angles. The bloom is an additive camera-facing
      quad that eases to nothing at its edge, strongest as the lens turns to
      the camera and gone from behind, and softened by depth. Over the pale
      roof it mostly clips; it reads against the truss and the sky band.
    - Following: each lit can's parts (can, lens, halo, beam, light) hang
      on a pivot. `plan()` gives wrestler A and wrestler B each the lit can
      aimed nearest where they start; the other two go dark (`static_spots`
      keeps them lit and still). It then plans
      each follower's aim over the replay: toward the clay under the pelvis,
      clamped to `follow_limit` (15°) from rest (outside it, the nearest
      point inside), and eased very slowly (`follow_lag` 1.6 s,
      exponential). The aims are stored at 1/30 s steps that `update(t)`
      reads, so it is closed form in the replay clock and scrubbing just
      works. The ash re-reads `beams()` every frame.
    - Lit ash: `beams()` hands the cones to other parts. Ash flakes inside
      one take the light's colour (`beam_lit`), crisply at the cone's edge.
  - `drifting_ash.gd` + `drifting_ash.gdshader` (reusable): grey two-tone
    flakes falling from the oculus, spreading, swaying and tumbling (the flip
    with the sway), landing on the mound, floor and tiers (`tiers`), puffed up
    and out by hard thuds and the win touch. Closed form, like the moths.
    `--ash=0` leaves it out.
  - `sunset_sky.gd` + `sunset_sky.gdshader` (reusable; any part with `sky(env)`
    replaces the venue's flat background): a smoggy sunset. Two gradients by
    elevation (toward the sun, away from it; OK-HSL stops off the stable's hue
    with small hue shifts, gold low toward the sun, mauve high) mixed by
    azimuth; a low squashed sun with three crisp halo rings; long flat smog
    bands over the horizon (noise wrapped round, no seam) crossing the sun,
    their tops lit; chunky toon clouds on a plane overhead (a low-frequency
    mask scalloped by round puffs), rim-lit on the edge toward the sun, their
    far side halftone dots (in cloud space, so they drift with them) going to
    solid shade, ink-lined, fading into the haze low down. Drifts on the
    replay clock. `--sky=0` keeps the flat background. Colours handed to the
    shader in arrays skip `source_color`, so the script converts them to linear.
    `venue.gd` `floor_fade` ends Caldera's floor just past the bowl (19..21 m)
    so the sky's land colour lies beyond it.
    A distant volcano (Volcano group: azimuth 22.7°, NNE, the bearing of
    Caldera's nearest active cone on the world map, `volcanoes` in world.json,
    9 km off on its own island, whose smoke the map draws too; the sun sets in
    the west, away from it; 18° half base, 6.5° high,
    `volcano_strength` 0.35; 0 removes it): a stratovolcano silhouette with a
    crater notch and a low-detail wobble, the flank toward the sun a step
    lighter across a wobbly ridge, its base sinking into the horizon haze, a
    faint crater glow (a thin lip just under the ridge inside the notch,
    `max(0.25°, 1.2%` of its height) deep; it used to be everything above a
    flat level near the top, which on the true 31° cone cut a hard line
    across both peaks); it hides the sun and its rings (the bare sky behind
    it; the plume dims them too, 2.5 times its own opacity, so the sun shows
    through it as smoke, `sun_add`) and its edge near the sun catches a thin rim
    in the inner ring's colour; a rim light, a crisp band just inside the
    whole ridge in the clouds' rim colour, only on the flank toward the
    sun (`volcano_rim`: width 0.3°, opacity 0.8, none on the far flank), and a cream aura over the sky round its outline fading fast, as
    the far islands have (`volcano_aura`: opacity 0.1, reach 2.5°, falloff
    2). Both measure across the ridge (the vertical gap corrected for its
    slope), so they stay even on the steep flanks, and both sink into the
    horizon haze; and a plume (puffs rising on the clock, bent over by the
    wind, thickest at the crater (`plume_base` times the strength) and thinning
    and reddening toward the tip, `plume_tip`; below the crater its field
    narrows to nothing, so its foot rounds off behind the cone: a flat cut there
    drew a hard line where it began). Drawn after the clouds (it hides the far, faded
    ones) and before the smog bands, which pass in front of it. 6.5° so its top
    clears the outer wall from raised cameras; from ringside it is hidden and
    only the plume shows. Nothing in the sky shader may call `fwidth` inside a
    branch on the pixel (or on a value that jumps, as the sun's distance did
    behind the viewer): the derivative is garbage along the branch's edge and
    draws a dashed line.
  - `fire_pit.gd` (reusable) + `fire.gdshaderinc`, `fire_flame` / `fire_glow` /
    `fire_embers.gdshader`: a barrel-sized concrete cylinder (a dark shadow-gap
    reveal 10 cm under the rim, a burnt bed on top) burning. The flame is a
    teardrop lathe rippled by noise rising up it, its tip swaying and
    flickering, unshaded white-hot at the base to an orange tip, edges cooler;
    a camera-facing additive glow (depth-softened, gone by 12 m: added light
    shows through fog) and a faint flickering OmniLight (stronger ones made
    round pools on the wall behind). Embers are stroked shapes with round caps
    (circle, rounded square, rounded triangle, squiggle) in the tip's orange,
    born inside the flame's upper part where the flame is at that moment (the
    flame's motion is a shared function of the clock), so they slip out of it,
    then rise, drift and spin, and un-draw: the stroke's start runs after its
    end until nothing is left. All closed form in the replay clock. Fire
    colours are its own (`hot`, `mid`, `tip`), not palette roles. One pit, or
    `count` in a `ring`; `cut` hides those on the camera's side with the bowl's
    cutaway. Caldera has 12 on the concourse (one per section, 15 m out).
    `--fire=0` leaves them out; `--venue=fire_lab` is one pit by the ring under
    the sunset sky, for close-ups.
    Embers stay hidden inside the flame and trace themselves on (`draw_in`)
    once they leave its edge (the shader steps along their path to find
    when). The tip and the embers are half see-through.
  - Wind: `venue.gd` `wind` (m/s over the floor; `local_wind(node)` turns it
    into a part's frame) is the hall's air: the flames lean downwind
    (`lean`), the embers and the ash (on top of its own `wind`) drift with
    it. Caldera: (0.12, 0.05).
  - Cutaway (only with `-- --cutaway`): a section, its roof and its crowd
    hide while the camera stands outside the section's podium plane. The crowd's half is in the shader
    (`crowd.gdshaderinc` `crowd_cut`, fed by `venue.crowd_cut()`).
  - Palette: `venue.gd` `roles` overrides roles per venue; Caldera takes the
    saturation out of the concrete roles (paper, haze, tint, floor, light,
    shade), so only steel, the podium band and the robes carry the red.
  - Value: fog 8 m to 40 m at 0.5 (Throne's 5..20 at 0.75 washed the far
    stands into pink haze); mean dL -0.019 (worst -0.046, the crowded
    `throne` view).

- Tide Hall (`oceaneers.tscn`), the third venue: a floating platform at sea.
  - `floor_hidden` (venue.gd) drops the dohyo's floor plane; the platform's
    deck replaces it at the floor's height (the physics' floor is unchanged).
  - `float_deck.gd` (reusable): a wooden deck on its top (planks over a dark
    underlay, a timber rim), pipe floats under each edge half in the water
    (`freeboard`), tyre fenders, cleats, rope bollards at the corners. With
    `rows` it is a spectator raft: stepped rows of cushions facing its +Z
    (pillows(), as seat_row.gd), and a `moored` one runs two sagging lines
    from cleats on its front edge, over both rims, to the nearest ties
    (`ties()`: cleats' horns, the corner bollards' coils) of the nearest deck
    that isn't moored itself (the side rafts to the platform's cleats, the
    corner ones both to its corner bollard). Tide Hall: the 12 m platform (deck at the floor, 0.45 m
    freeboard), four 10.4 x 3.2 m rafts of three rows 1.6 m off its sides and
    four small two-row rafts on the diagonals, 0.3 m freeboard. Nothing bobs:
    the crowd's seats are fixed.
  - The camera and the decks: each deck is a camera collider down to its
    floats, with water under it, so the replay viewer's orbit camera keeps
    its own position (`camera_collide.gd` `follow()`): each frame it moves
    from where it was, in short steps along the orbit's arc, sliding round
    the decks' edges, and the orbit (yaw, pitch, distance) is taken back from
    where it got to, so a drag or zoom into a deck never winds up behind it.
    Stills' views (`--view`) and a camera found inside a collider are placed
    afresh from the target (`place()`, the old per-frame sweep, which can't
    get under a deck: the sweep from the target hits its top).
  - `calm_sea.gd` + `calm_sea.gdshader` (reusable): a 3 km plane at the
    water's height, flat colour with big slow low-contrast patches, taking
    the sun's cast shadows, lighter at a glance and deeper looking down
    (`water_down`, `incidence`), its hue turned a touch greener near the
    camera and bluer far off (`hue_turn`, as `tint_near` / `tint_far`), and
    a toon sea's foam over it: a churning Voronoi net of lines in `foam`
    (5% lighter than the water at a glance)
    (`cell_*`: 3.84 m cells whose points circle, corners rounded so each cell
    is a blob and the fillets between them filled, the rounding varying
    across the sea, bent by two octaves of warp, `cell_warp` / `cell_warp2`,
    with noise widening (never thinning) the lines, `edge_bump`, so no edge
    stays straight; a halftone round the top net (`dot_*`): dots off a
    line's edge, biggest by it and shrinking to nothing by `dot_reach`
    (35 cm), not an even screen but one dot per 41 cm cell at a random spot
    and of a random size, both wandering slowly (each dot sized by the
    pixel's own distance from the line, so they swell into it); gone far off
    before they'd speckle; the nets change shape at `churn` (half) of the clock; the top net drifts at `drift_share` of the venue's `wind`, the
    bottom one at `drift2_share` of that;
    finer noise wiggles the lines (`wiggle`, ~70 cm, and `wiggle2`, 5-20 cm
    features) and swells them along their length (`splotch*`), never under
    4 cm across (`cell_w`), the junctions' fillets as blobs) over a second, larger net in a deeper, greener blue (`cell2_*`,
    `line2`) with its own points and drift. Lines are antialiased on their
    own screen slope (crisp at a glance too), and far off, lines thinner
    than a pixel widen to one and fade by the same share, so the distance
    keeps the net's tone without shimmering. The top is translucent
    (`calm_sea.gdshader`, drawn first of the transparent things to read the
    depth behind it; the shared code is `calm_sea.gdshaderinc`): what is under
    the water (floats, hulls, the whale, a pillar's foot) shows as a light
    silhouette (`sub_color`) fading over `sub_depth` of water along the eye's
    ray. The underside is its own opaque mesh (`calm_sea_under.gdshader`) so
    the underwater pass sees it. The lines spreading from a body grow from a
    hair and thin back to nothing rather than fading. Tuned in the sea lab (`res://sea_lab.tscn`).
    Every part with `waterline()` (a rounded rect,
    optionally only while it floats, `in` / `out`) gets a white contact line
    hugging it and, every `period` (8 s, a phase per body), a line born there
    that travels out `travel` (1.8 m), slowing and fading, wobbled by
    low-detail noise: closed form in the replay clock. Far off the water
    fades into `horizon` (as emission), which the sky's `below` matches.
    `--sea-set=key=value;...` tries shader settings.
  - `whale.gd`: 14 m, 300 m out to the north-west, past the fog's end (off the wrestlers from the
    default camera). It surfaces up to 3.5 s before the bout-ending touch
    (`win["t"]`, else a decided result's t; none, no whale), blows exactly on
    it (toon puffs that rise, spread and shrink away, outlined so they read on
    the pale sky), tips nose down with the flukes up and sinks, all within the
    replay's time left (the viewer holds the end only 1.5 s). Its waterline
    has lines too, wider. `--whale-at=S` makes it blow at S.
  - Far islands (`far_islands.gd` + `far_islands.gdshader`, reusable): the
    land that really lies round the stable's station on the seeded world map.
    `scripts/far_islands.py --stable oceaneers` puts the venue off its station
    in the most open water (`--offshore`, here ~22 km west of the Oceaneers'
    island at 300 km a map unit), casts a ray every 0.0125 degrees round the
    compass over the height field with the earth's curvature and paints each
    column front to back: `data/world/<seed>/far_islands_<stable>.png` (distance,
    lit share, land coverage) and `.json` (bearing and elevation ranges).
    Heights are exaggerated (`height_m * h**peak_power` plus `--crag` detail
    noise) so the islands read as peaked: the home island fills bearings
    ~63-126 (the east) up to ~3.7 degrees, the far main island's peaks
    over it. The part wraps the band on a 1.2 km arc at the water (north -Z,
    as the map), unshaded and out of the fog: two flat greens (split by N.L
    toward the sun at 160, the band's `--lit-share` lit), edges and split cut
    crisp with a low-detail wobble, pulled into the sea's `horizon_color` in
    four flat steps by distance; the edge is alpha-to-coverage, so MSAA
    smooths it. A cream aura (`far_islands_aura.gdshader`, the land's next
    pass) follows the outline over the sky and fades fast (`aura_shape`:
    opacity, reach, falloff, flat steps), from the band's distance-to-edge
    channel (`--aura-texels`). `--islands=0` leaves them out; rerun the
    script after a new world or `--canon` seed.
  - Under the sea: `floor_hidden` also drops the camera's floor collider
    (each deck has its own, down past its floats) and `pitch_max` (1.3 here,
    0.3 elsewhere; replay_viewer.gd `_pitch_max()`) lets the orbit camera
    look up from below, so it can dive. The sea's underside is a toon Snell's
    window: a bright disc of sky in two flat bands overhead, a crisp ring at
    the critical angle (48.6 degrees), the water's dark reflection past it in
    two bands, drawn as halftone dots sparse by the ring and solid only near
    grazing (`tir_solid`), so what's above still shows through at a slant. The window itself is see-through (discarded), so the platform,
    ropes and sky above show, but for the foam as dark slivers and a band of
    screen-space halftone dots growing toward the ring. The pass fogs only a
    ray's stretch of water (to the surface, `water_y`), so what is above
    stays clear. While the camera
    is under, calm_sea.gd shows a full-screen pass (`underwater.gdshader`):
    barrel distortion (`barrel`), fog by depth toward the water's colour
    (darker looking down, `visibility` 28 m, at most `fog_max` 0.85), a grade (desaturate, tint, lift)
    and a gradient vignette. Colours in calm_sea.gd's `under`;
    `--under-set=key=value;...` tries the pass's settings.
  - Sea smoke: smoke_trails.gd (the Throne Hall's ground smoke) at the
    water, `count` 220 over a 60 m square, riding up to 3 m, in a 1.7 m/s
    wind: long white wind-blown streaks across the ring. `stuck_share` 0.1: a
    particle slower than a tenth of the wind (caught behind a raft or the
    crowd) starts over at a seeded spot, its old trail ageing out as a wrap's
    (smoke_trails.gd, off elsewhere).
  - Sky: sunset_sky.gd as a calm, pale day (no smog, volcano or plume, the
    sun high behind the usual cameras, few clouds); its new `below` export is
    the colour under the horizon (the sea's far colour here). Fixed there: a
    NaN in its azimuth weight made black specks exactly opposite the sun.
  - Palette: wood roles turned to a weathered blue-grey (the stable-hue's
    walk to warm passed through pink). Fog 20 m to 200 m at 0.35. Value:
    mean dL -0.024 (worst -0.031, `throne`).

- Sunstone Hall (`ancient_lizards.tscn`), the fourth venue: forest ruins. A
  kerbed, crazy-paved square round the mound, paths out east and west through
  the forest to broken gateways, a small amphitheatre of stepped cobblestone
  walls on all four sides (aisles east and west), a tōrō at each corner, ruins
  and low walls beyond, then a wood of camphors. New reusable parts (all @tool,
  venue_part.gd), sharing `venues/forest_kit.gd` (materials, the moss rule's CPU
  twin, thud stirs, the sway clock) and `venues/forest_scatter.gd` (ground
  scatter):
  - Stone, `stone.gdshader`: toon two-tone like toon.gdshader; `cobble` > 0
    cuts a world-space 3D Voronoi of stones (squashed, so wider than tall) with
    crisp even joints (IQ's distance-to-edge), each stone a touch lighter or
    darker. Moss (`moss.gdshaderinc` `moss_score`): where a face turns up past
    `moss_up` or lies within `moss_creep` of the floor, patch noise plus
    `moss_amount` past 1 is moss, crisp-edged, its deep middle a lighter
    tone (`plush`); joints add `moss_joint`, so moss settles there first.
    World space, so a wall, its cap and a tōrō's roof share one set of patches.
  - Sway, `forest.gdshaderinc` (`foliage.gdshader`, `foliage_outline.gdshader`,
    world_vertex_coords): weights baked in vertex COLOR (r bend, g flutter, b
    phase). The gust is a slow wave rolling downwind (the venue's `wind`) whose
    phase comes from each vertex's world position, so a tree's crown leans as
    one and the wave visibly crosses the grass; the flutter a faster, smaller
    sway on each vertex's own phase. Thuds (`plan_stirs`: from 2.5 kN, full at
    9 kN, feet at a third, the win touch full) send a ring out at `stir_speed`
    (18 m/s) that pushes plants away from it, a damped swing (`stir_decay`
    0.9 s), fading out by `stir_reach` (14 m). Closed form in the clock.
  - `stone_tiers.gd`: a section of `rows` steps (tread 0.85, riser 0.42)
    under rows of flat cap stones (a few missing, sunk or askew, seeded). Each
    block is real stones in mortar: a rounded box of mortar set back `recess`
    (4.5 cm) on every side (a face shared with the stones flickered), mossy on every face (stone.gdshader `moss_side`: a cover every
    face has, whichever way it faces), and through the block a 3D Voronoi of
    stones (`cobble` 0.55 m, about half a paver; wider than tall, courses
    staggered; forest_kit.gd `stone_block_into`), so one stone happily wraps
    an edge or a corner. Each stone is the exact convex polyhedron of its
    cell: the block's box clipped by the bisector plane with every
    neighbouring seed (shifted `gap` / 2 toward it), each cut closed by a new
    face, then every edge cut by a small `chamfer` (2.5 cm, like the pavers'
    corners) along the plane halving its two faces' normals; flat-shaded,
    hard-edged, ink-outlined, each stone its own tone. (A rounded version, a
    smooth minimum of the planes' distances, was too organic.) The higher
    steps are shorter at the ends (`end_step`), a ragged
    back wall, an optional `aisle`. Its seats are pillows() with no cushion,
    on the caps, past the keep-out (front face at 7.2 m).
  - `paving.gd`: a kerb of long mitred stones round the mound's foot, then
    crazy paving: Voronoi cells of a jittered grid (clipped by half-planes,
    shrunk by `gap` and rounded with Geometry2D offsets), each slab its own
    height and tone (stone.gdshader `color_vary`), over the square ring
    `inner`..`outer` and the `paths` rects. Flat, so it lies in the keep-out.
  - `cobble_wall.gd`: a low wall along a polyline, in lengths of different
    heights, some crumbled (`ruin`) or gone (`gaps`), with a cap course; each
    length built like the tiers' blocks (mossy mortar, 3D Voronoi stones).
  - `ruins.gd`: broken columns (drums on a plinth, the top one's rim tilted and
    jagged, flat-shaded), some with their fallen drums beside them, half-sunk
    blocks, and gateways (`gates`: Vector3(x, yaw degrees, z)), one post cracked
    lower so the lintel sits askew, tipped down onto it.
  - `toro.gd`: a simplified stone lantern (six-sided foot, collared shaft,
    six-sided deck, an open firebox of four posts, a broad square hip roof with
    turned-up eaves, a jewel finial; flat-shaded facets, hull outlines), mossy.
    Its flame is fire_pit.gd's (`FirePit.teardrop()`, fire_flame / fire_glow on
    the replay clock), 17 cm, no embers, a faint flickering OmniLight; `--fire=0`
    leaves the flames out. `count` / `ring` / `phase` as fire_pit.gd; lamps()
    gives the fireboxes for lamp_moths.gd's `lights` (three moths at each,
    radius 0.42 m, no wall limit).
  - `camphor_trees.gd`: `count` trees through a ring, `min_gap` apart, out of
    the `clear` rects (the paths). Each instance (own turn, size, slight lean)
    is one of `variants` templates grown by space colonisation (Runions et al.
    2007): attractors fill a broad low dome of crown; from a short trunk each
    node grows a `step` toward the mean direction of the attractors nearest it
    within `influence`, attractors within `kill` of a node are spent, a node
    pulled the same way twice makes no twin; radii by the pipe model
    (exponent 2.4), then made cartoonish (`_shape`): radii to the power
    `taper` (1.6, thin boughs thinner), a thick foot (`trunk_radius` 0.9 m)
    narrowing to `top_share` (0.1) by the crown's middle, a `flare` at the
    foot, and the whole tree bent through an
    S (`s_curve` 0.9 m out one way then the other up to the crown's middle,
    sin(1.5 pi t), so the crown carries the last offset on with no kink);
    boughs are continuous tapered tubes (the foot closed by a dome under the
    ground, as a leaning tree lifts one side of its root ring), rings carried down by
    parallel transport. The twig tips, grouped by `clump`, become big lumpy
    canopy clumps (low-detail noise, flattened undersides), ink-outlined.
    Templates are cached per session. Gust bend by height squared; clumps
    flutter. Their ink lines (`leaf_outline`, `bark_outline`) are softened
    `outline_soften` (0.8) back toward their fill (forest_kit.gd `line_color`,
    which every forest part's line goes through: 0 the usual ink, 1 gone).
    No shadows (`canopy_shadows` / `bark_shadows`): the crowns' and
    boughs' shadows reached into the ring. Trees within `collide_within`
    (16 m) are camera colliders (trunk capsule, clump spheres). hang_points()
    and ground_covered() for the plants below.
  - `grass.gd` + `grass_blade.gdshader`, `grass_ground.gdshader`: a thick
    carpet in the BotW manner. Single blades, gently tapered with a rounded
    tip (a fan), three to a MultiMesh instance (`per_clump`, each from its own
    root `clump_spread` round the instance's, its own height, heading, phase
    and lean, in UV2 / COLOR), `density` 70 clumps per m² (~210 blades),
    0.24-0.4 m tall, 3.4-5 cm wide, taller and shorter in low-noise patches
    (`tall_patches`, in the shader). Each blade bends along a circular arc
    (it keeps its length; the tip goes furthest, falling off to the root),
    by a small rest lean downwind, its own lean, a little sway, the thuds'
    rings (forest.gdshaderinc, gust and flutter off) and the breeze: a
    two-octave noise field drifting downwind (`push_scale`, `push_speed`)
    whose bands push blades over by up to `push_strength` rad. Colour runs
    root (`body` 15% toward `moss`, 20% into shade: `base_ground`, `base_shade`, picked from `runs/venues/grass_root_shades.png` for a subtle gradient; `--grass-set=k=v;...` tries others) to body (`grass`, at
    `body_at`) to a slightly yellower sunlit tip (`grass_light` toward gold,
    `tip_yellow`); pushed blades catch a lighter `sheen`, so the breeze rolls
    across as light bands. Shaded as the ground (normal up, both faces),
    takes shadows, casts none. Under it, a sheet in the root colour
    (`ground`), so gaps read as depth, not pale floor.
    - Where it grows: everything within `outer` (22 m) and outside the
      mound's square (`keep_square`, from the dohyo's shape: the mound is
      built after the venue), but where something stands on the ground. That
      is found, not declared: every MeshInstance3D in the venue whose bounds
      cross a plane `slice` (1.2 cm) over the floor is cut by it, and each
      mesh's cross-sections are filled even-odd into an 8 cm mask (`cell`),
      OR'd together (trunk flares, stones, walls, lanterns, paving, ruins);
      blades keep `margin` + the clump's spread clear. Upright instances of
      one mesh share a slice. The build is deferred to after the rest of the
      venue's. (GDScript trap met here: a packed array handed to a function,
      or read out of a Dictionary, is a copy once written.)
    - Drawing: one MultiMesh per 4 m `chunk` (culled whole), filled from a
      buffer; instances in random order, so trimming each chunk's
      visible_instance_count by its distance from the camera (`lod`: full
      within 7 m, down to 22% by 22 m) thins it evenly, and the shader
      widens far blades (1/sqrt of the share, at most 1.8x) to keep the cover.
    - Cost (RTX 2070): Sunstone builds ~220k blades in ~0.5 s (mask ~0.2 s,
      placing ~0.3 s); GPU +0.65 ms from the default ringside camera, +1.2 ms
      down in the forest; the lab's open 22 m field +2 ms.
      `-- --grass-bench=S` toggles the grass every second for S seconds and
      prints the GPU frame time with and without, then quits; `--grass=0`
      leaves it out. The grass lab, `--venue=grass_lab`
      (`venues/grass_lab.tscn`): the bare ground with a mound, two blocks, a
      tōrō and a column to grow round, lighter fog.
  - `ferns.gd`: rosettes of arching fronds (a Bézier spine, pairs of big
    leaflets, each the forest's rounded diamond narrowed), scattered like the grass plus
    `spots` (by each tōrō here).
  - `vines.gd`: strands from every part's hang_points() (a share `take`) and
    its own `points`, three-sided stems (`thick` 1.8 cm) with alternating
    leaves (`leaf` 30 cm, every `leaf_every` 28 cm), each the forest's
    rounded diamond (forest_kit.gd `leaf_outline()`: a diamond with every
    corner well rounded, drawn as a fan), the stem's end closed by a little
    dome; drawn flat (foliage.gdshader `shading` 0: no light / shade split,
    which caught thin stems oddly from some angles); the
    top rides its tree's gust (the same metres at the same spot), the rest
    swings slowly as a pendulum.
  - `falling_leaves.gd` + `falling_leaves.gdshader`: `count` (375)
    rounded-diamond leaves dropping from under the canopy clumps
    (camphor_trees.gd `leaf_sources()`: clumps more than `keep_out` + 2 m out
    and within `reach`, up to 64 spread round), each falling at `fall_speed`,
    zigzagging and tumbling with the swing, drifting down the wind, and riding
    the trees' gust wave and thud rings (forest.gdshaderinc, bend weight
    `breeze`, faded out over the last half metre so it settles); then lying
    flat on the floor until it shrinks away and starts again elsewhere
    (`period` 40 s, its own give or take). Never drawn inside the square
    `keep_out` (5.5 m), so none over the ring. All closed form in the clock;
    two flat tones (leaf_light / leaf: subtle, they mostly vanish into the
    background). `--leaves=0` leaves them out.
  - `moss.gd` + `moss_shell.gdshader`: moss carpets of an even thickness,
    their edges straight lines, bending down over the stone's edges. Every
    mesh another part marked "mossy" whose material is stone.gdshader gets a
    stack of `layers` (5) shells: copies with normals averaged by position
    (so they stay closed round hard edges), pushed out `lift` to `lift` +
    `thick` (3.6 cm). A world-space 3D Voronoi (`cell` 0.36 m) decides where the
    moss is, a whole cell at a time, from patch noise at the cell's own point
    plus the stone's `moss_amount` (plus `creep_bonus` near the floor), past
    `threshold` (1.2): mossy neighbours join into one carpet, each edge where
    a cell's plane meets the surface. The top shell is the carpet (`line_w` >
    0 draws an ink line along its outer edge only, borders with a cell that
    isn't moss; off here, the user preferred none); the lower ones, seen edge
    on, are its side, a step darker. The stone's painted moss
    (stone.gdshader `moss_paint`) is turned off under it, but for the mortar's
    (`moss_side`), which stays. Last in the tree (the venue builds in order).
    (Plush cushions on the painted patches came first; the user wanted
    straight-edged carpets that follow the surface.)
  - The shimpan sit on moss-green cushions: venue.gd `shimpan_pillow_role`
    (any venue may name one; crowd_opts() hands it to crowd.gd as
    "shimpan_pillow", else its grey).
  - Palette (`roles`): stone a warm grey (stone, stone_light, stone_joint),
    moss / moss_light, leaf, bark, grass, fern, vine (each with a lighter tip
    role), floor a mossy green, haze toward yellow. Fog 6 m to 26 m at 0.82.
    Value: mean dL -0.026 (worst -0.048, `throne`, the crowded tiers).
  - Building it takes ~1.5-2.5 s (trees, grass scatter, stones and moss shells).
  - Sizes after the user's looks: ferns 1.4-2.4 m fronds (0.12
    per m²), vines twice as thick, their leaves four times as big.

- Lantern Hall (`lost_spirits.tscn`), the fifth venue: an imperial graveyard
  at night (the user's brief, superseding the forest-clearing idea above). A
  walled courtyard round the paved square; the ground rises outward in tiers of
  graves with the crowd sitting among them. New parts (all @tool), reusing
  Sunstone's systems:
  - `tsuiji_wall.gd`: a tsuijibei along `line`, built like the stone walls but
    every block the wall's full height and cut only vertically, so panels differ
    only in width (`panel`): beige plank-fill panels (`panel` role) `proud` of a
    cream plaster core (`plaster`) showing in the `joint`s, on a plinth of long
    stones cut the same way; flat-shaded, chamfered, each panel its own tone.
    Corners are mitred (panels, plinth, roof and ridge meet on the bisector:
    a hip outside, a valley inside); free ends are square, the roof running on
    `end_eave` to a ridge-end tile. The roof: a gable with small `eave`s at
    `pitch`, round tiles (half tubes, capped) down both slopes every
    `tile_step`, `ridge_layers` stacked courses under a round cap.
  - `torii.gd`: a stone torii (pillars leaning in a touch on footstones, nuki,
    gakuzuka, shimaki, a kasagi sweeping up at its ends). In the south wall's
    gap: the only way in.
  - `hinadan.gd`: a raised plot, `size` x `rise`, ringed by long kerbstones, its
    own lawn (a grass.gd child with `rect`: grass.gd's new patch mode, short and
    sparse), a grid of `slot`s: graves (`grave_kit.gd`: wagata mostly,
    `hokyo_share` hōkyōintō, a gorintō at `gorinto_slot`, two stone tones, each
    grave its own tone), seats (`seat_share`, cushions; `grass_holes()` keeps
    the lawn out from under them, a hook grass.gd now reads from any part) and
    a few empty. `incense_share` of the graves have a sand-filled cup with a
    cluster of sticks, every third tip smoking a thread (`incense.gd`: the
    jōkōro's threads, now shared by jokoro.gd too). Four rings of plots (rise
    0.25 / 0.5 / 0.75 / 1.0 m, 1.6 m deep, a 0.4 m path between) split by the
    paths; the gorintō is on the north back ring.
  - Sakura: camphor_trees.gd with `spots` (an explicit tree at a ground height)
    and `lean` (the tree sheared over by its crown's middle, height^`lean_power`,
    toward `lean_to`: a bonsai's curve, the S-curve on top), white `blossom`
    clumps, leaning over the ring (first on its own 1.3 m plot in the NE corner; moved twice, below).
    Petals: falling_leaves.gd with `shape` "petal" (rounded, notched); leaves
    now land on any part's `raised_ground()` (block.gd, hinadan.gd).
  - `night_sky.gd` + `night_sky.gdshader`: a gradient by elevation in the stable
    hue's complement (`hue_shift` 0.5: a warm stable's night is blue-violet),
    lighter at the horizon; stars on a 3D grid of cells over the direction sphere
    (`star_share` of cells), small crisp discs in three off-whites (warm, cool,
    pale) with a little bloom, a slight twinkle; shooting stars in `lanes`
    (period, duration, length), each a tapering streak drawn in the gnomonic
    plane round its start. Closed form in the replay clock; `--sky=0`.
    Real stars (`real_stars`, on by default; `--stars=hash` brings back the hashed
    grid): the night sky's own stars to magnitude 5.5 (`star_mags`: faintest,
    brightest, size power; `real_size`, `faint_alpha`), sized by magnitude and
    tinted by B-V among the same three off-whites, turned for the venue's sun
    time / date / latitude (venue.gd `sky_frame()`: local sidereal time from the
    sun's right ascension, so Orion is up on a winter night and Polaris stands at
    the latitude over north). `scripts/star_catalogue.py` writes `data/stars.json`
    (d3-celestial's HYG stars to magnitude 6) and `data/stars_index.png` (an
    octahedral map naming the two brightest stars within reach of each texel; a
    faint third that close is left out); `sky_catalogue.gd` loads them raw for
    `sky_stars.gdshaderinc`, which reads one texel a pixel. Summit's faint day
    stars are the real ones too.
  - Also: crazy paving (inner square and four paths), Sunstone's tōrō and
    moths at the corners, ground fog (0.2 m deep, under the lowest plot), floor
    #D9D9CC (a fixed-hue `floor` role), grass on the floor between plots.
  - Value: mean dL -0.106 (worst -0.196, `low`, mostly sky). Night and the
    prescribed ground conflict with the bare dohyo's lightness: even the ground
    views are -0.05 (#D9D9CC is L 0.86, darker in toon shade); left there, for
    the user to decide.
  - Fixed on the way: grass.gd's slicer only reads ArrayMeshes (raised lawns
    crossed the fog's box and the tōrō's glow quads).
  - After the user's first look: walls 4.2 m (the torii 5.3 m to stay the
    gateway), a short wall 4 m outside the torii (`WallOuter`) closing the view,
    a gorintō in a random plot of each wing (the generator's seed), seats to
    graves 1.27 (was 0.95: `seat_share` 0.56, `empty_share` 0.07; the crowd fills
    60% of them), ground fog 0.45 m deep, subtler grass tips (`grass_light`
    nearer `grass`, `tip_yellow` 0.06; hinadan.gd `lawn_tip_yellow`), the sakura
    1.6x on the paving where the NE tōrō stood (toro.gd `skip`), its petals from
    every clump outside the clay (falling_leaves.gd `source_margin` 0,
    `keep_out` 4.2).
  - `fireflies.gd` + `fireflies.gdshader` (reusable): `count` small glowing
    spheres in the stable's hue with a small bloom, each pulsing on its own slow
    period, meandering round a home (two sines a side) on the replay clock. Under
    `max_height` (3 m), out of the ring's square (`keep_out`), and clear of
    obstacles: once built (after two physics frames) rays down onto the camera
    colliders every `cell` (0.33 m) give a height field (seats count as
    `seat_height`), dilated and smoothed, that they fly over; what is taller than
    `max_height` - `clear` (walls, trunks) pushes them off (`push_reach`).
    `--fireflies=0` leaves them out.
  - `rising_mist.gd` + `rising_mist.gdshader` (reusable): faint plumes of
    merged round puffs (metaballs) rising out of the ground at `vents` (25)
    seeded spots outside the ring, each on whatever raised ground is there
    (`raised_ground()`). One box per vent in a MultiMesh; each pixel
    sphere-traces the plume (`puffs` 5 born under the ground on staggered
    cycles of `period`, swelling from `r_start` to 1.0-1.6 m as they rise `rise`
    m, each vent its own size (`size_range` 0.5-1.5x: puffs, wobble,
    wander), drifting with a share of the venue's wind and wandering, merged by a
    smooth minimum, wobbled by low-detail noise rising with them, cut at the
    ground) and draws one flat colour (the ground fog's, `paper`) at `tint`
    (0.18) where the ray first meets it, fading to nothing by `fade_height`
    (2 m) over its ground and over the ring. Real 3D with the scene's depth and
    round puffs, so it holds as the camera moves; closed form in the replay
    clock. Puffs are born wholly underground and shrink away (out past the
    blend's reach) over the last 30% of their cycle, so a restart never pops.
    Lantern Hall: 50 vents, `tint` 0.3. Over the pale graves it nearly vanishes; it reads against the walls
    and the sky. `--mist=0` leaves it out, `--mist-set=k=v;...` tries the
    shader's settings. (The fragment stage's MODEL_MATRIX lacks a MultiMesh
    instance's transform: the vertex stage hands the box on.)
    Each trails `trail_dots` (3) small dots out to `trail_len` (4 cm) behind it
    along the way it's heading (no bloom on the dots).
  - After the second look: the sakura on a square 3.2 m plot, 0.7 m high, by
    the ring where the NE tōrō stood (the ring-0 plots there cut short), and a
    big 3.6 m, 1.3 m high plot in the SW corner by the walls (`PlotCorner`, with
    graves) to break the rings up. Incense cups, sticks and threads 2x
    (hinadan.gd `cup_size`, `smoke_scale` 1.5; grave_kit.gd cup `size`): the
    cups now stand on the plot in front of their grave, the graves set back
    `grave_back`. Moss (moss.gd, Sunstone's carpets) over the paving only (the
    paving's `moss` 0.5, everything else 0), in the crowd's robe colours (`role`
    tint, `side_role` base). Petals 3x (0.21 m), half as many (80). grass.gd's
    build printout only with `-- --grass-log`.
  - Third look: firefly trails 8 cm, the sakura's trunk 1.2x (`trunk_radius`
    0.36) leaning further (`lean` 3.0), its bark 10% lighter, 25 petals, moss
    pulled back to a few patches (paving `moss` 0.3), the SW corner plot graves
    only.
  - Fourth look: moss sides the top's colour (`side_role` tint). `WallOuter`
    pushed 20 m further out (z 39.6, the south path paved out to it), and the
    depth fog brought in from 28 m to 46 m at 0.8: nothing in the garden is
    further than ~30 m from a camera inside it, so it stays clear, and the
    outer wall seen through the torii (~44 m) takes on the cool haze, apart
    from the warm walls round the garden. `floor_fade` 60-90 m.

- Cyclone Hall (`wind_walkers.tscn`), the sixth venue: a dohyo on the summit
  of the archipelago's highest mountain, above a sea of cloud (the user's brief,
  superseding the saddle idea above). New parts (all @tool), reusing the other
  halls' systems:
  - Map: `scripts/far_islands.py --stable wind_walkers --summit --peak-power 1.0
    --below-deg 10 --sun-az 259 --sun-el 20` stands the venue on the map's
    highest point (the eye at its height, 6966 m with `--peak-power` 1.0) with
    a cloud sea at `--cloud-m` (5000): only land above it is drawn, the cloud
    hides what's behind it, and the summit's own massif (the cells above the
    cloud, as crag could lift them, joined to the summit) is left out: at the
    map's 0.78 km cells it is 10-20 km across and would ring the venue in land.
    What's left is the one other peak above the cloud, 65 km off at bearing
    ~284 (WNW). The json carries `summit_m` / `cloud_m` / `refraction`, which
    the sky reads. far_islands.gd draws the band at `radius` 3600 m (past the
    summit cone), in snowy lit / shade tones hazed to the sky's horizon. Over a
    summit scan's cloud (far_islands.gdshader `cloud_on`) each pixel knows its
    height over the cloud (its distance, its elevation, the cloud's dip there):
    the land greens toward its foot in flat steps (`foot_lit` / `foot_shade`,
    `foot_height` 450..1000 m), and its first `cover` (140 m, plus as much again
    in puffs along the band) can be cut away (Cyclone: 0, the cloud layer below
    covers its foot). `lift` (degrees, Cyclone 2.0) draws the band higher than
    the scan saw it: the scan's cloud is ~2 km down, the real layer 10 m, and
    unlifted the peak would sink under that layer's rim; heights over the cloud
    (the greening) keep the scan's.
  - `cloud_layer.gd` + `cloud_balls.gdshader`: the cloud, being rebuilt step by
    step. Now: a field of real metaballs, tops `below` (10) m under the floor,
    `ball_d` (20) m across, +- `size_var` (0.35) of the radius per ball, one per
    `spacing` (16) m, each wavering up to
    `waver` (5) m round its origin (`waver_rate`), the field drifting with the
    venue's wind (x `drift`), merged by a smooth minimum (`blend` 4 m), out
    to a square `radius` (3.8 km: past far_islands.gd's band, a real mesh at
    3.6 km, so the same balls cover the far peak's foot, `lift` 1.75 setting
    where it meets them); sphere traced in a slab box (its back faces, writing
    depth, so it covers the pillar and the ridge) whose floor, the balls'
    origins' level, counts as solid, which bounds the march at grazing angles.
    Flat two-tone as the clay dust's (a hard step at `shade_at` on n.sun):
    lit a near-white of the stable's hue (`lit_tone`, OK-HSL [0.97, 0.2]), the
    shade `shade_step` (0.05) darker; unshaded, the
    venue's fog hazes it. Earlier tries, removed: a cloud sea in the sky
    shader (at infinite distance, so it covered nothing and flattened into
    stripes from the ring), then a flat disc with contour-stepped domes. The
    sky now shows one flat horizon tone under its cloud horizon (`cloud_depth`
    12).
  - `summit_sky.gd` + `summit_sky.gdshader`: extends night_sky.gd (its stars are
    now `sky_stars.gdshaderinc`, shared by both skies; night_sky.gd has a new
    `star_strength` and an overridable `_shader()`). A pale gradient (hue shift
    0), the stars at `star_strength` (no shooting stars here), a small harsh sun
    disc with one thin ring where the venue's key light comes from (venue.gd
    `sun_dir()`; Cyclone's sun is `sun_time` 16:30, az ~259, el ~20), and under
    under its cloud horizon (`cloud_depth` m under the eye on the curved earth,
    else the far_islands json's; Cyclone 12) one flat horizon tone: the cloud
    itself is cloud_layer.gd's. The stars show at `star_strength` 0.9. `horizon_color()` for far_islands.gd. (Banded funnel
    vortices drawn in the sky came first; the user wanted them as smoke, below.)
  - `twisters.gd`: twisters from the incense smoke (incense_smoke.gdshader's new
    twist mode: `strands` 2 wound round each other, `twist` across, `twist_pitch`
    a turn, spinning `twist_spin`, widening `twist_grow`, on the usual waving
    centreline, eaten away near the top). Each stands on the cloud as it would
    at its own distance (30-52 km: its foot at that distance's dip, the earth's
    curve and all, from the sky's depth) and climbs to its own elevation (18-26
    degrees), drawn on a 3.3 km ring, scaled to match, so the far plane keeps it;
    they orbit the venue's centre once every `orbit` s (900). The smoke's own
    colour (`paper`, as the pavilions' smoke), faint.
  - `summit.gd` + `snow.gdshader`: the plateau (`radius` 21 m with `lobes` and
    `bulges` north for the pagoda and south for the path) is the floor
    (`floor_hidden`, its own camera floor collider): gravel at the floor's height
    in the dohyo floor's own clay shader (dohyo.gdshader as a floor, `gravel`
    roles), under a slab of snow `thick` (4 cm) cut away round the mound
    (`clear_half` 5.6) and along `paths` (south off the edge, east and west to the
    pavilions, north to the pagoda), the cut edge a rounded `lip` bulging over
    the gravel. The edge follows a Voronoi of jittered sites (`edge_cell` 0.42
    m) over a band round the smooth outline, a whole cell gravel or snow by its
    site's distance to the outline nudged by low-detail noise (`edge_noise`
    0.35 m), as moss.gd places its carpets: straight lines, organic course. The
    lip runs along every edge a snow cell shares with a gravel one, its normals
    averaged where those edges meet. `clear_rects` clears the buildings' bases
    the same way (each base plus 0.2 m: the pavilions' floors, the pagoda's
    plinth). `clear_sdf()` / `on_path()` for other parts. Past the edge the mountain, flat facets (a cone with spurs came
    first; it broke up): a rock pillar falling sheer from the plateau's edge
    and flaring out lower down (at a share u of the way to the cloud its walls
    stand `flare` x depth x u^`flare_power` out, never stepping back in on the
    way down), fluted by `columns` (72) that
    stand out up to `fluting`; and the ridge the hikers came up, leaving where
    the south path does (`ridge_bearing`, heading `ridge_heading`), bending
    through an S (`ridge_bend`) for `ridge_length` (3.4 km) down to under the
    cloud: a fin with a snowy crest `ridge_crest` wide (3 m at the top, 16 m
    at its foot) and rock flanks going out `ridge_flank` m per m down. Its crest
    drops ~u^`ridge_steepen` (2): a gentle saddle first, gentler than the eye's
    line from the ring (~0.06), so it shows past the signpost; anything steeper
    hides behind the plateau's edge.
    Snow (snow.gdshader): bluish white, toon two-tone, faint wind bands, rock
    on faces steeper than `rock_slope`, cut along a wobbly line at the cloud's
    top so the cone sinks into the sky's cloud, and glitter: grains on a
    world-space grid (cells picked per pixel from sizes a factor 4 apart so they
    stay a pixel or two across), each a facet turned any way (`glint_tilt` 2.5),
    glinting where the half vector between the sun (`sun_dir`, the venue's) and
    the eye lines up with it (`glint_cone`): they flash on and off as the camera
    moves and hold still when it doesn't, all over the snow (narrower facets
    gather them toward the sun). A glint is a crisp dot, a share of them little
    four-pointed stars, in one of four colours (`glint_a`..`glint_d`, set by
    summit.gd `glints()`, shared with the roofs' snow): white for now (pastels
    round the stable's hue were tried; white on near-white is subtle). In shadow
    they go back to the snow's shade.
  - `pagoda.gd`: the gojū-no-tō, north (z -17.5): cream wood storeys (corner and
    middle posts, a door each side, a beam band), bracket courses, curved hip
    roofs (concave, corners swept up `lift`, thick fascia, the `roof` role) each
    with a cap of snow, a balcony rail, the sōrin (nine rings, water flame,
    jewel). Its static `roof()` (eave and top rectangles, rise, lift, thickness,
    optional hole with a rim, and a snow layer from a share of the way up) is
    shared with:
  - `pavilion.gd` (extends pagoda.gd): east and west (the west one turned to
    face the ring), four posts on stone pads, beams, a wooden floor and `rows`
    (5) of `seats` (14) on tiers stepping up `tier_rise` (0.3 m) away from the
    ring, its own pillows(); the middle `fire_seats` (2) of rows 2 and 3
    (`fire_row` 1, `fire_rows` 2) are the fire_pit.gd hearth (0.68 m radius,
    a 1.1 m flame), which the pavilion moves to fire_spot() (on row 2's tier,
    between the two rows, under the roof's smoke hole; row 3's tier notched
    round it; the wall
    plate under the roof is a frame, so the hole shows from below), whose smoke
    rises out through the hole as a tall incense.gd thread leaving the flame's
    tip: `fire` names the hearth, whose `tip_offset(t)` (fire_pit.gd, the flame
    shader's tip mirrored) the pavilion samples every `trail_dt` over the last
    16 steps into the shader's new `src_trail`; each height of the thread takes
    the tip's offset from when that smoke left it (height / rise), so a gust's
    lean climbs the column rather than swinging it.
  - Fire in the wind: fire.gdshaderinc `gust` (fire_pit.gd `gust`, and `lean`
    now exported): the wind's push swells and drops, the upper flame lagging,
    flicking the tip sideways; the embers follow the same flame. 0 elsewhere.
    `ember_wind` (fire_embers.gdshader `wind_share`): the share of the wind the
    embers take, 1 elsewhere (blown like snow); Cyclone's 0.3 with a faster
    `rise_speed`, so the heat's lift keeps them near the smoke, just a little
    more wind-blown.
  - `cairn.gd`: a cairn of flattened, jittered icosahedra (flat facets) by the
    south path, `scatter` (12) small ones of 3-4 stones over the snow (off the
    gravel, the plateau's edge and the props' `keep_out` rects), and a
    flat-topped signpost whose arrow boards (`board_len` 1.5 m) point along the
    map's bearings from the summit to every other stable's hall (`arena`),
    lettered with the name and the distance in km.
  - `hawks.gd`: two hawks circling 26 and 31 m over the ring, banked, gliding
    on raised wings with a few beats now and then; closed form.
  - `lens_flare.gd` + `lens_flare.gdshader`: octagonal ghosts, near-white with
    faint tints off the stable's hue, crisp, along the line from the sun's
    screen spot through the centre; fades as the sun leaves the screen and with
    how much of the sun's disc the depth texture says is open sky. `--flare=0`.
  - Snowflakes: drifting_ash.gd with two new settings, `upwind` (each fall
    starts that share of its drift upwind, so a high wind carries the cloud
    across the ring rather than off it) and `corner` (1: round flakes).
  - Wind: smoke_trails.gd as Tide Hall's sea smoke (220 streaks, 2.6 m/s).
  - Palette (`roles`): snow / snow_shade at a fixed blue hue (0.68), rock,
    gravel, wood_cream (the pagoda's faded cream), roof; key light white
    (`key_warmth` 0), ambient the snow's shade (a warm key and teal ambient
    turned the snow green).

Cutaways are off by default, so a camera can stand amongst the crowd or
behind a wall. `-- --cutaway` turns them on for every venue (`venue_part.gd`
`cutaway()`, which every part with a camera cutaway checks: hall_walls,
tsuriyane, bleachers and its crowd cut, oculus_roof, fire_pit; never in the
editor). `venue_value.py` passes it, as its views were set with them.

- Smoke sky, `venues/parts/smoke_sky.gd` + `smoke_sky.gdshader` (reusable, for
  indoor venues): a sky part (like `sunset_sky.gd`: the venue calls `sky(env)`),
  swirling smoke in three flat greys a few OK-lightness steps (`steps`) under the
  venue's background, nearly unsaturated. A balatro-style swirl: the 3D view
  direction (no seam) twisted about the vertical, warped by rounds of sines, two
  layers mixed, cut at `split` with crisp edges, faded into the fog colour
  just over the horizon (`fade`) so it meets the floor without a line; turns on
  the replay clock. Throne Hall uses `swirl_scale` 24, speed and spin 1.3x the defaults, and half the default steps (subtler). A
  sky, not a dome: the depth fog covers a sky only by `fog_sky_affect`
  (`fog_affect`, 0.15), so it shows past dense fog with nothing to place or cull.
  Seen through the doors and over the walls. `--sky=0` leaves it out. The venue
  builds sky parts before the rest, since parts read `environment()` (cached)
  while they build.

- The jōkōro, `venues/parts/jokoro.gd` (reusable): a big incense cauldron on
  three legs, a rolled gold lip round a dome of sand, bundles of 3 cm incense
  sticks with ember tips. Its two smokes explain the hall's haze:
  - Threads off the tips (`incense_smoke.gdshader`, the "anime cigarette"
    look): a quad per smoking tip turned to the camera, the thread drawn by
    distance to three strands that share a waving centreline and part and
    rejoin (holes, knots), laminar for `laminar` m then waving more with
    height, the waves functions of y - rise * now so every kink rides up;
    widening upward, eaten by rising noise at the top (`erode`, the dissolve),
    a sharp fade in off the ember and a long one at the top; leaning
    downwind, whipped by hard thuds; thinning out toward the quad's sides
    (`quad_w`, which incense.gd's bounds follow), so a thread blown wider than
    its quad fades rather than being cut off (Cyclone's pavilions size theirs
    from their lean and the flame's sway). Closed form; `--incense=0` drops them.
  - The heavy smoke pouring over the lip: a second `smoke_trails.gd` in
    source mode (`source_radius` > 0) at the pot: each particle born on the
    sand on a fixed, seed-staggered `life` cycle (so it is steady and
    scrub-proof), rising, spilling over the rim, sinking down the pot's side
    and then drifting on the floor like the rest (its trails merge with them,
    same stencil).
  Throne Hall has three: one opposite the throne, its stands cut open for it
  (the south platforms split, the south rows given aisles), and one in each
  corner of the throne wall, up on the side platforms behind the raised
  rows, their pour mingling with the room's smoke up there. The smoke's
  ground takes in raised boxes: every `block.gd` under a metre tall
  (`raised_ground()`, `smoke_floor`), the nearest 8 to each smoke node, so
  smoke rides over the platform tops and spills off their edges.
  Its threads are drawn at `smoke_scale` 1.6; past the rim the pour falls
  straight down the side. Both Throne Hall smokes take `push` 0.025: a thud's
  wave only shifts them ~15 cm (the 27 kN fall in crowd_cheer_test), in
  proportion to its smack.

- Prism Hall (`angular_solids.tscn`), the seventh venue: a modern geodesic
  dome sunk into a lawn (the user's brief). New parts (all @tool), reusing
  the other halls' systems:
  - `geodesic_dome.gd`: an icosahedron turned vertex up, each face cut into
    `frequency`² (5) triangles pushed out onto a sphere of `radius` (18 m)
    round `centre_y` (1 m over the floor); triangles wholly under the floor are
    left out. A vertex's row is its distance from the top in edges (with the
    vertex up the rows near the equator come out almost level: row 6 lies
    between 5.3 and 6.0 m over the centre). Every triangle reaching below row
    `glass_rows` (6) is an opaque concrete panel (two value steps by a hash,
    `panel_role` / `panel_role_b`), the walls of the pit; the rest are glass.
    `ground_y()` is the lowest vertex of row `glass_rows` (6.32 m over the
    floor), where the lawn lies, so no glass goes under it and the concrete
    shows above it only in points, a zigzag skirt round the dome.
    - Struts: every edge a trussed precast strut, an outer chord (`strut`)
      in the panes' plane, an inner chord `truss_depth` (0.5 m) in and a zigzag
      web between (`chord`), a hub at each vertex with a face square to
      each strut meeting there (pentagons where five meet, hexagons where six
      do; pendants hang from the hub's inner face, `hang_point()`). Ink outlines; no
      shadows from the struts or the glass (the sun lights the room whole: a
      net of strut shadows over the ring would fight the wrestlers).
    - Glass (`prism_kit.gd` `glare_mat`, `glare_glass.gdshader`): one flat
      see-through tint, unshaded, both faces, no shadow, no blur or
      refraction; two tints by a hash (`glass_role` / `glass_role_b`, alpha
      0.14 / 0.2). The toon glare acts as a reflection: two bright bars hung
      round the sun, in the space of reflected directions, so a pane shows
      them where the eye's ray reflected off it lands on a bar. They slide
      over the pane as the camera moves and run edge to edge, cut by its
      frame. A whole pane takes part or not by the reflection at its centre
      (carried in CUSTOM0 by `pane_into`) lying within `glare_window` (0.6
      rad) of the sun, so the glare passes from pane to pane rather than
      ending mid-pane (`glint_alpha` 0.6). Outside, with the sun at your
      back, a few panes catch it; from inside none reflect toward the sun,
      as real glass by day. (The earlier fixed stripes, `streaks_into`, broke
      as the camera moved.)
    - The door: the up-pointing pane of the first glass row whose base lies
      lowest and level (its base is at ground level: 4.17 m wide, 2.73 m to its
      apex), the dome turned so it faces `door_bearing` (180, south). A
      concrete vestibule passes through the pane (`door_size` 1.5 x 2.3 m,
      `vestibule` in / out), glass double doors with bar handles at its outer
      end, a path out over the lawn (`path_length`), and inside a solid landing
      at the sill (`landing`), where the stair starts. The door's pane and
      the two panes beside it (across its sloped edges) are one flat opaque
      concrete panel (fitted through their five corners, `_door_panel`),
      their two inner struts left out, with a notch cut for the vestibule
      (its outline carried along the way out onto the panel's plane). The
      panel leans in, so the door is moved in from the pane's base just far
      enough (`_door_in()`) that the vestibule's inner end passes it by 0.3 m
      at the roof (no open seams); the vestibule's outer end stays put and
      the landing moves in with the sill, so the stair is steeper. The
      door's clear height drops below `door_size.y` if the hub over the
      panel's apex (or the chords meeting there) would reach into the
      vestibule's 12 cm roof (`_door_h()`: 1.98 m here).
      `door()` gives the sill, the way out and the landing's inner edge.
    - Shadows: the frame and the pendant lamps cast theirs only from the
      faint half of a split sun (venue.gd `soft_share` 0.2: the key light
      at 80% casts every other shadow, a twin at 20% pointing the same way
      casts only meshes on render layer 19, `soft_layer()`, via
      `Light3D.shadow_caster_mask`), so the dome's net lies on the ring as a
      faint lattice while the wrestlers' shadows keep full depth (`shadows`
      on geodesic_dome.gd and pendant_lights.gd; off: none at all).
    - Mounting shoes: a grey block (`shoe_role`, `shoe`) on the floor round
      each strut where it passes down through a floor at `shoes_at` (here the
      concourse, 4.05 m), the whole truss's depth.
    - `rows(r)`, `apex()`, `radius_at(y)` for other parts.
  - Seating: bleachers.gd at `sides` 8, concentric octagonal tiers (`podium`
    0.45 m, 8 rows, 0.45 m risers: each a tier higher, so they see over the
    row in front), seats fed as Caldera's. New settings, all on by default
    (Caldera unchanged): `fins`, `columns` (and braces), `outer_wall`,
    `podium_band`, `vom_portal` (false: a vomitory is an open slot, and one
    running through every row cuts the concourse too, for a stair),
    `skip_sides` (sections with no tiers or seats: the aquarium's) and
    `keep_clear` ((x, z, radius): no seats there, the camera's platform),
    `nose_round` (0: sharp; 5 cm here: each tier's front top edge rounded, a
    capped round along it).
    The concourse (4 m) runs out under the dome's concrete rows.
  - `stair_flight.gd` (reusable): a straight flight of solid concrete steps
    (each its own block to the floor, a lighter nosing strip on each), from
    `top` to `bottom`, or with `dome` set from the dome's landing down to
    `reach` (6 m) out on the door's bearing; 35 risers of 0.18 m down 6.3 m,
    through the south section's full-height slot. A handrail runs down the
    middle: posts every `post_every`, a round rail at `rail_height`, bent down
    at the foot and out at the top. `nose_round` (4 cm) rounds each step's
    front and side edges (each a rounded block running on under the next
    step).
  - `prism_mobile.gd` (the hero prop): a mobile in the spirit of a Calder,
    hung from a hook under the apex (17.9 m over the floor); its shape is
    TREE (wire drops, arm lengths, solids). Every arm is a thin rod bowed up a
    little (`bow`) hung at its balance point by the lever rule on the masses
    below each end (a solid's volume, `prism_kit.gd volume()`, or a whole
    subtree). Solids (`prism_kit.gd solid()`, flat-shaded so every facet is
    a crisp light or shade): an octahedron in `strong`, a cube balanced on a
    corner in `paper`, a tetrahedron in `deep`, a small icosahedron in `gold`
    and a pyramid in `base`. `scale_all` (2) sizes the whole mobile against
    TREE, `solid_scale` (2.5) the solids again on top (the balance points
    don't move: every solid scales alike), `drop_scale` (0.7) the wires
    below the top one and `top_drop` (3.5 m) the top wire, so the lowest
    solid stays about 9 m over the floor. `rounding` (0.07 of a solid's
    size) rounds their edges and corners (`prism_kit.gd rounded()`: any
    convex polyhedron swept by a ball, smooth normals on the rounding, so
    the toon light gives each edge a crisp band).
    Closed form on the replay clock: each arm turns about its wire at its own
    rate (the top one is the whole mobile orbiting, `orbit` 240 s a turn; the
    rest 70..130 s, `arm_period`, alternate ones the other way, drifting by
    `wander`), each solid on its wire (`solid_period`). Thuds from 1.5 kN (a
    foot's at a third) and the win touch kick every wire into a small damped
    swing (`SWING` 0.035 rad at 5 kN, capped at 0.07), away from where it
    landed, near instantly (`SHAKE_SPEED` 3500 m/s, sound through the
    frame up to the hook); each wire swings at its
    own length's pendulum rate, so the arms below lag and whip. Nothing on it
    casts a shadow.
  - `pendant_lights.gd` (reusable): a glowing near-white globe (unshaded,
    ink outline) on a thin cable under a small cap, from every `every`-th
    vertex of a dome `row` (3: fifteen at ~11 m out), drops between `drop`
    (1.8..3.2 m) and sizes between `globe` by a hash; or a `ring` without a
    dome. With `over` (stands with `pillows()`) and `above` > 0 the drops come
    from the crowd instead: each globe's bottom hangs `above` (2 m here) plus
    up to `above_spread` (0.8 m, the same hash) over the seated heads under
    it (the highest seat within 2 m, else within 4 m: the one over the
    stairwell hangs by the tiers beside it). `light_energy` > 0 adds a faint
    OmniLight each (0 here: by day).
  - `broadcast_camera.gd` (reusable): a 1970s studio camera on a pedestal, up
    on its own platform among the east stands (flush with row 4, its seats
    kept clear), looking at the ring: a boxy two-tone body with a `band_role`
    stripe and the round hatches of its three pickup tubes, a long zoom lens
    with grip rings and a flared hood, the viewfinder on top hooded toward the
    operator, a soft grey front glass on the lens (`lens_glass`, about the
    clouds' shade), a tally lamp on air (`tally`: unshaded, from the muted
    rose of `band_role` up to that rose more saturated and a little brighter,
    `tally_saturate` / `tally_bright`, never darker; a crisp see-through
    shell twice its size round it swelling and fading with the slow pulse, and
    a subtle bloom, light_truss.gd's `spot_glow.gdshader`, `tally_glow`,
    `tally_period` 3.2 s, closed form in the replay clock), a pan / tilt head with two pan
    bars (zoom and focus grips), a skirted base on three castors, a
    telescopic column, a steering ring, and its cable coiled on the platform.
    A camera collider round it. It follows the bout: head, pan bars and
    camera pan together and the camera tilts on the head, aimed at the point
    between the wrestlers' pelvises (plan() / update(), a path at 1/30 s
    eased by `follow_lag` 0.5 s, closed form in the replay clock); at rest it
    looks at the ring's centre.
  - `aquarium.gd` (reusable with bleachers' sections): the north eighth
    (`side` 0, left out of the stands by `skip_sides`): a concrete plinth and
    side piers, the glass front (a faint tint with the reflected glare, its
    bars hung up over the ring: a pane per bay) on the
    section's inner face, coping and mullions, water to `water_top` in one
    flat tint (`water`, a pale lavender: the stable's hue turned toward blue,
    the one cool note; with the camera inside the tank, Tide Hall's
    underwater lens, `underwater.gdshader`, in the water's colours: barrel,
    depth fog, grade and vignette, the fog only along a ray's stretch inside
    the tank, new `bounds` / `bound_count` planes, `under_lens`,
    `under_visibility` 9 m; no surface underside or Snell's window yet; while the lens is on, the floor round the dohyo wears an opaque twin, `dohyo.gdshader`, as its fade made it transparent and so missing from the screen copy the lens reads), a near-white bed undulating a few cm (`bed_y()`, a grid
    with a skirt) in `pebble_bed.gdshader` (small round world-space pebbles and
    finer grains, crisp, each a little lighter or darker: the dohyo clay's range
    of shades, pale and all dots), clusters of faceted crystals (edges
    rounded, `Kit.solid(..., 0.05)`), two streams
    of translucent bubbles (`bubble.gdshader`: a faint tint, `bubble_alpha`,
    and a crisp white rim where the surface turns edge-on; `BUBBLES` 4 a
    stream), a school of 200 small (22 cm, `school_size`) near-white fish as boids (`fish_school.gd`, `school`: keep apart,
    line up, close in, off the walls, bed and surface, round the crystal
    clusters and away from the bigger fish; stepped at 20 Hz from a seeded
    start and recorded at 10 Hz ahead of the playhead, `sim_recording.gd`,
    looping every 600 s, played back smooth along a Catmull-Rom curve through
    the frames, heading on its tangent (`pose()`); one MultiMesh, a tail wag in the transform) and 7
    bigger angular fish (0.64..1.2 m, `fish_scale` 2; `fish_roles` without white, which
    is the school's; every fish outlined in white, `fish_outline`) (diamond bodies and thin wedge
    tails, both with rounded edges and ink outlines, `Kit.rounded()`, in
    the stable's pinks and one gold), each swimming its own slow Lissajous
    loop, nose along its path, tail beating; all closed form.
  - Fire barrels: four fire_pit.gd pits on the concourse at the diagonals,
    with a pale blue-to-pale pink flame (`hot` / `mid` / `tip`) and pink
    embers: fire_pit.gd's new `ember_color` and `glow_color` (alpha 0: the
    old colours from the flame, so the other halls are unchanged). No bloom
    (`glow` 0: the soft disc read as blur), a faint light.
  - Outside: grass.gd at `ground_y()`, faint and short in the stable's hue
    (roles `grass`, `grass_light`, `moss`; `tip_yellow` 0), past the dome
    (`inner` 17.2 m, which now clears the ground sheet too), and its ground
    sheet run on as a far lawn by the new `sheet_outer` (600 m; blades only to
    `outer`, unmasked past it). The path's and vestibule floor's tops stand
    over the grass's slice plane so they cut it.
  - Sky: sunset_sky.gd as a day sky: pale pink stops, the sun round (new
    `sun_flat` 1; Caldera's 0.85 squash stays the default) at 14:40 on
    09-20, whiter clouds (new `cloud_light`, added to their lightness), smog
    (`smog_top` < 0), volcano and plume off. Seen through the glass.
  - Palette (`roles`): the concrete roles (paper, tint, light, floor, haze,
    shade) greyed to pink-greys; `band` (0.74, 0.93). Fog 8 m to 50 m at 0.55.
  - Value (`venue_value.py`, at setup): mean dL -0.024 (worst -0.049, the
    `low` view: the struts against the sky and the crowd).

Not yet: cam_* markers in the venue (inherited, overridable) and the
obstruction check; the announcer's and dohyo-iri's venue choice; honbasho
writing "venue" into its replays.
