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
- **Kind**: the big one. Stepped terraces carved round the inside of a
  dead caldera, a full crowd (100%), a smouldering cone outside the rim.
- **Look**: dark basalt terraces (warm grey with a red cast), spectators in
  red-to-rust robes, a big cone behind the north side with a lazy smoke plume
  (puffs in the dust style, solid). Red strictly for accents: lava cracks in
  the rim, the cushions.
- **Calm**: the crowd is the "busy" part, so it stays low-contrast; nothing
  bright at head height. The smoke slows to almost nothing during the bout.
- **Reacts**: the stands' cheer wave already exists (`crowd.gd`); the venue
  adds a puff of smoke from the cone on the win touch, and on big thuds a
  few pebbles hop on the terraces. Optional: the plume tilts toward the
  winner's side.
- **Cameras**: a big bowl, so `cam_stands_*` and `cam_high_pan` get the
  best shots here; overrides go up and back to show the crater.

### Oceaneers: Tide Hall (blue, 0.6): on the water
- **Kind**: a dohyo on a wooden platform on stilts over a calm lagoon at low
  tide, spectators in moored boats round it.
- **Look**: plank deck in blue-greys, a few rope bollards at the deck edge,
  flat stylised water (the world map's ocean shader, slowed), a ring of small
  boats with one or two spectators each, a lighthouse or a far reef as the
  hero prop.
- **Calm**: the water is the noisy risk: keep the ripples big and slow, and
  low contrast.
- **Reacts**: gulls on the bollards lift at the tachi-ai. A whale (the world
  map's spout) blows once, far off, on the win touch. A ring-out might send a
  splash ring out from the deck edge on that side.
- **Cameras**: `cam_low_*` along the deck are fine, `cam_floor_up` and
  `cam_clay` stay as they are; boats must stay out of the low cams' views.

### Ancient Lizards: Sunstone Hall (yellow-green, 0.28): ruins by day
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
  - Cutaways: walls hide while the camera is outside them, and the roof
    while it stands between a camera above the eaves and the ring.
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
- Throne Hall's depth fog is option D (4 m to 16 m, 0.8); `--venue-fog=B,E,A`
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

Not yet: cam_* markers in the venue (inherited, overridable) and the
obstruction check; the announcer's and dohyo-iri's venue choice; honbasho
writing "venue" into its replays.
