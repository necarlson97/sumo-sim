# World map: the archipelago and its stables

A seed-generated archipelago in the viewer's Corporate-Memphis look (`style.gd`),
with every stable's location and a subway joining them. The basho host is
highlighted and each visiting stable's route to it fills in that stable's hue.
Several seeds are generated, one is picked and kept as the canon seed, and a
different seed is "visiting a different archipelago".

## Decisions

- **Generator in Python, offline** (numpy/scipy, training `.venv`). It writes
  `data/world/<seed>.json` plus height and biome PNGs, and Godot only renders
  them. `--sheet N` makes a contact sheet of seeds to pick from. The pick is
  stored as `canon` in a small data file.
- **3-4 main islands**, plus small islets and atolls. Stables share islands
  (7 stables). A small island can have no stable.
- **Live view slightly tilted** (3/4, angle tunable). **Paper view** is an ortho
  top-down render with the print finish.
- **Subway lines have their own colours**, like a real metro (red line, blue
  line, ...), with nothing to do with the stables. At rest they are drawn as
  near-white tints of those colours, so they stay unobtrusive. When a stable
  "takes the line", its route is traced over them in the stable's hue.

## Status

Steps 1-3 (landform, erosion, rivers, climate, biomes) are in
`sumo/worldgen.py`, steps 6-7 (stable sites, subway) in `sumo/worldnet.py`,
with a quick flat preview render in `scripts/world_map.py`:

    .venv\Scripts\python.exe scripts\world_map.py --sheet 24 [--start 0] [--all]
    .venv\Scripts\python.exe scripts\world_map.py --seed 22 [--size 384] [--px 1024] [--host oceaneers]

`--host` draws the trace frame: every other stable's ride to the host in its
hue, side by side where rides share track, and rings round the host. Lines
are at most 4 legs (a long trunk splits at an interchange), and a loop line
is allowed.

The live view is `godot_viewer/world_map.tscn`, reading `--export`ed data
(seed 22 is canon for now). Names and labels: `sumo/worldlabels.py` names each main island (and any
smaller one with a stable) as a modifier and a noun + 島 (jima), each word
(reading, kanji, English): 火亀島 Hikamejima, "Fire Turtle". The youngest
island takes a fire modifier, the oldest a sea creature. The sea is a word +
灘 (nada) with its own English ("Gale Sea"). Each island's English name arches over it and its kanji smile
under it, along a smooth envelope round the island's silhouette, PAD (0.085
map units) out to sea, each stretch centred at whichever 10-degree angle on its
side keeps it clearest of land, stables, the subway, the edge and earlier
labels (steep runs penalised), ordered west to east so letters stand upright. The sea's names are shallow arcs inside the map's
square (MARGIN, more at the bottom where the tilted live camera stops seeing),
the English in the top half and the kanji in the bottom, each where its nearest
point to land or an island name is furthest. The
overlay sets each letter at its place on the path, turned to the chord across
its own width, on a layer behind everything else it draws. Glyphs are always
rasterized at LABEL_FS and scaled, so they don't pop between pixel sizes as the
camera moves. Island names are a shade or two darker than the sea's blue in
both views (on the print, darker than the blue ink on paper: LABEL_PAPER_ISLAND); the sea's are off-white on both, with a faint
key-ink shadow on the print. The live view sets English in the bold sans and
kanji in Dela Gothic One, the sea's lighter (sans 500, Dela Gothic thinned);
the print sets both in the ink banzuke's Yuji Syuku brush (BanzukeInk.font),
the sea's lighter too. In the live view they
ripple as if under the water (`world_label_water.gdshader`: the glyph sampled
a pixel or so off by ripples running in the glyph atlas's pixels, so they move
with the letters, plus a slight shimmer).

Flourishes on the live view: `sumo/worldprops.py` scatters props into
world.json at export (trees by biome on a jittered grid: lollipops in jungle and
grass, pines in the highlands, palms on beaches and mangrove, bushes in scrub;
5-8 houses round each stable, placed before the trees, which keep clear of them;
a torii on each main island's shore facing the sea; boats with a run across open
water; whale spots in the deep). `godot_viewer/world_props.gd` builds them as
toon-flat MultiMeshes (`world_prop.gdshader`, trees swaying), sails the boats to
and fro (slowing and swinging round at each end), and the overlay adds the
boats' V wakes and the whales (a back breaking the water, a ripple, a spout,
every 11 s). None of it shows on the print.
The coast is cut per pixel on a smooth (B-spline) height, with no ink outline
for now (the steepness-gated outline is in git history, commit a920e7d).

The print (`--paper`, P in the viewer) is `world_paper.gdshader`: five riso
spot inks overprinted (multiplied) on cream paper, each plate sampling the
fields at its own small offset (misregistration) and a fine noise wobble
(ragged edges), then thinned in broad patches and starved in specks. Blue
prints the sea by depth band (coast echo lines and reefs knocked out, seigaiha
in the deep), rivers and a screen over the land's shade side; yellow, green and
coral mix the biomes (tints per biome in YELLOW / GREEN / CORAL / BLUE); the
navy key plate draws every other terrace's contour, hatching on steep shade and
a double-rule frame. No clouds or cloud shadows on the print.
`--param=NAME=V,...` sets shader uniforms for checks like this.

    .venv\Scripts\python.exe scripts\world_map.py --export 22 --canon

Output goes to `runs/world/`. About 1 seed in 8 passes the filters (3-4 main
islands, 7-30% land, nothing touching the map's edge).

## Pipeline

### 1. Landform: a volcanic hotspot chain
- 3-4 main volcanic peaks along a slightly curved line (a hotspot track, like
  Hawaii's), each with an age: young ones are tall, sharp and active, old ones
  worn down and sinking. A few small seamounts make the islets.
- Darwin's atoll sequence follows from the age: a young island has a fringing
  reef, an older one a barrier reef with a lagoon, and the oldest is a ring atoll.
- Height = cones/Gaussians at the peaks + domain-warped fBm (Inigo Quilez) +
  a little ridged noise for spurs, with a falloff toward the map edge.
  Grid 256-512.
- Calderas: subtract a small disc at the summit of young peaks (lava glow later).

### 2. Erosion and rivers (cheap)
- Priority-flood depression fill (Barnes et al.), so every cell drains to the sea.
- D8 flow accumulation, then a few passes of stream-power incision (Cordonnier
  et al. 2016; Red Blob Games' mapgen4; Martin O'Leary, "Generating fantasy
  maps"), for radial gullies and valleys.
- A few thermal-erosion passes to soften cliffs.
- Rivers: cells above a flow threshold become polylines (Douglas-Peucker, then
  Chaikin smoothing), width ~ sqrt(flow), small deltas at the mouths.

### 3. Climate
- Trade wind from one side. Moisture marched along it rains out on windward
  slopes and leaves a rain shadow on the lee (as mapgen4 does).
- Temperature = latitude band + altitude lapse rate (snow cap on the tallest peak).
- Biome from a small Whittaker table (temperature x moisture), about 6 pastel
  classes: mangrove/marsh, jungle, grassland, dry scrub, highland forest,
  bare rock/snow.

### 4. Ocean
- Bathymetry bands from a distance field (scipy EDT, or jump-flood in a shader):
  reef turquoise, then shelf, then deep indigo, posterized with soft band edges.
- Offset coast echo lines, as on old charts, rippling slowly outward.
- Faint seigaiha (wave-scale pattern) in deep water, drifting.
- Noise-driven foam on the coasts and reefs, glints, caustic shimmer in the lagoons.

### 5. The Memphis look
- Land as smoothed blobs (marching squares, then Chaikin) with a solid offset
  drop shadow on the sea (as `style.with_shadow`).
- Height posterized into 4-6 terraces, each with its own soft gradient (stacked
  paper cutouts).
- Two-tone hillshade: the toon step, with shade multiplying toward lilac `SHADE`.
- Scatter sprites by biome (Poisson disc): lollipop trees, triangle peaks, smoke
  puffs, bean-shaped clouds with flat shadows, a boat, a whale spout, a torii.
- Memphis confetti (squiggles, dots, triangles) only in the margins and the cartouche.
- Island and sea names in bold Poppins curved along paths, plus kanji.

### 6. Stables
- A suitability score per cell (as O'Leary's city placement): river flow,
  coast distance (with a bonus for sheltered bays), low slope, moderate rain,
  not too high, plus a spacing term so the stables spread out.
- Each stable has a preferred kind of place, matched to sites by Hungarian assignment:
  - Volcanics: flank of the active volcano
  - Oceaneers: harbour or atoll
  - Wind Walkers: windward headland or ridge
  - Ancient Lizards: hot mangrove lowlands
  - Lost Spirits: misty highland forest
  - Royal Bloods: the biggest river mouth (the capital)
  - Angular Solids: basalt-column mesa or cliff
- Dot: a circle in the stable's `hue`, its icon (`assets/stables/<id>.png`,
  tinted as `icon_tint`), a white ring and a flat shadow. A few tiny houses around it.

### 7. Subway
- Topology: Delaunay of the stations, then a Gabriel or relative-neighbourhood
  graph, then an MST plus a couple of extra edges for loops. Edges are grouped
  into 2-3 named lines, each with its own colour.
- Geographic routing: A* on the grid per edge. Cost rises with slope and altitude.
  Water crossings are heavily penalized, with a bridge (short) cheaper than a
  tunnel or ferry (long).
- Schematize, octilinear (Harry Beck): simplify the path, snap the segments to 8
  directions, round the corners with fixed-radius arcs. Stations stay at their
  geographic places.
- Tunnels (drawn only, `world_map_overlay.gd` `tunnel_*`): where the track runs over
  ground from `tunnel_height` (0.4) up it goes underground: the line dotted there (rides
  stay solid), a 3D stone portal at each mouth facing out along the track
  (`world_props.gd` `portals`: grey from above, the dark arch shows from in front; a
  flat arch on the print). Runs shorter than
  `tunnel_min` stay open, gaps shorter than `tunnel_gap` are tunnelled through, mouths
  keep `tunnel_clear` from stations (map units). `-- --tunnel=HEIGHT[,MIN[,GAP]]`.
- Lines sharing track are drawn as parallel offset ribbons. Interchanges are
  white pills with an ink outline.
- Trace: a visitor's route is the Dijkstra path through the network to the host,
  parametrized by arc length. A shader `progress` fills it in the stable's hue,
  led by a little train. Where routes merge, the shared track fills into
  side-by-side stable hues.

### 8. Two finishes from one 3D scene (as the English `picture_banzuke`)
- **Live**: low-poly heightmap mesh in toon shading (lilac shade, grain,
  hatching, soft outline, as on the dohyo and wrestlers), an animated ocean
  plane, cloud shadows, lava glow, a tilted camera.
- **Paper**: ortho top-down, materials flattened to two tones (`_flatten`), then
  `banzuke_print.gdshader` (thinning, specks, rough edges) and paper grain.
  Wobbly inked contours and coasts (`banzuke_ink.gdshader`), stippled forests,
  hatched slopes. Optionally a risograph finish: 3-4 spot inks printed
  slightly off-register.

### 9. Seeds
- Rejection filters: land fraction, 3-4 main islands, every stable reachable,
  no absurd sea crossings.
- `--sheet N` contact sheet with seed numbers. The canon seed goes in a data
  file, and `--seed=S` in the scene overrides it.

### 10. The host animation
1. Pause on the map, nothing highlighted (ocean, clouds and smoke still moving).
2. Concentric rings pulse out from the host's dot in its hue.
3. Each visitor's route fills in that stable's hue, staggered.
4. The camera eases in toward the host (a small rotation helps), then fades out.

The host comes from `banzuke_data.host`, as on the banzukes.

## Sources
Red Blob Games (Amit Patel): "Polygonal Map Generation", mapgen4 · Martin
O'Leary: "Generating fantasy maps" · Azgaar's Fantasy Map Generator · Barnes,
Lehman & Mulla: priority-flood · Cordonnier et al. 2016: large-scale terrain
from uplift and fluvial erosion · Inigo Quilez: domain warping, fBm · Whittaker
biome diagram · Darwin's coral-reef subsidence theory · Harry Beck's Tube map ·
Nöllenburg & Wolff, Stott & Rodgers: automated metro-map layout (the full
methods; we use the toy version) · jump-flood distance fields (Rong & Tan).
