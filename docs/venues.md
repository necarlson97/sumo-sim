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
    fins at the corners; vomitories through the east and west sections; a
    bolted tubular steel column at each corner (base plate, splice, cap, bolt
    heads), X-braced every other bay. Its seats are the tiers' (pillows with
    `"cushion": false`: crowd.gd draws no cushion, they sit on the concrete),
    all past the podium at 7 m (keep-out ends at 5.5 m); two ground rows round
    the mound inside it.
  - `oculus_roof.gd`: I-beam ribs over the columns arching up (`dome`) from a
    rim ring at 10.5 m to a compression ring round a 5.4 m oculus at 15.5 m,
    purlin rings, panels lit flat (all face down, away from the sun: toon
    shading put the whole underside in shade). No shadows from the roof.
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
    A distant volcano (Volcano group: azimuth 196°, just left of the sun's 200°
    so the sun sets behind its right shoulder; 18° half base, 6.5° high,
    `volcano_strength` 0.35; 0 removes it): a stratovolcano silhouette with a
    crater notch and a low-detail wobble, the flank toward the sun a step
    lighter across a wobbly ridge, its base sinking into the horizon haze, a
    faint crater glow; it hides the sun and its rings (the bare sky behind
    it; the plume dims them too, 2.5 times its own opacity, so the sun shows
    through it as smoke, `sun_add`) and its edge near the sun catches a thin rim
    in the inner ring's colour; and a plume (puffs rising on the clock, bent over by the
    wind, thickest at the crater (`plume_base` times the strength) and thinning
    and reddening toward the tip, `plume_tip`). Drawn after the clouds (it hides the far, faded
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
    (`cell_*`: 2.4 m cells whose points circle, corners rounded so each cell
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

Cutaways are off by default, so a camera can stand amongst the crowd or
behind a wall. `-- --cutaway` turns them on for every venue (`venue_part.gd`
`cutaway()`, which every part with a camera cutaway checks: hall_walls,
tsuriyane, bleachers and its crowd cut, oculus_roof, fire_pit; never in the
editor). `venue_value.py` passes it, as its views were set with them.

Not yet: cam_* markers in the venue (inherited, overridable) and the
obstruction check; the announcer's and dohyo-iri's venue choice; honbasho
writing "venue" into its replays.
