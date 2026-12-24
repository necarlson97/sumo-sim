# Ukiyo-e portraits (spike, 2026-12-15)

A wrestler portrait in the style of a sumo woodblock print, built entirely in 2D: one line drawing per
pose, traced over a reference print, fitted to each wrestler's body. `scripts/ukiyoe.py` (docstring has
the flags) does it all in Python for now; the outputs are PNGs in `runs/ukiyoe/<pose>/`.

## Drawings

Google Drawings in the Drive folder `sumo-sim/ukiyo-e` (shared with the voiceover service account;
`--pull` exports them as SVG into `runs/ukiyoe/src/`, through `.venv-voice`, which has the Drive client): the face
sheets (eyes, mouths, noses, eyebrows) at its top, the wrestlers' poses in `wrestlers/` (pulled flat, `<pose>.svg`),
the gyoji's in `gyoji/` (pulled to `src/gyoji/`; see Gyoji).
What the pipeline reads from a drawing:

| drawn | means |
|---|---|
| black line, width W | ink, weight W x `INK_W`; free ends taper, ends that meet a line keep full width |
| red polyline (5) | bone chains, vertices = joints: spine pelvis -> chest -> neck -> head; arms shoulder -> elbow -> wrist -> knuckles (or stopping short where the arm goes out of sight, as humble's behind the back); an arm wholly hidden (crossed's far arm) may be left out, and the drawn arm mirrored across the spine stands in for it; legs hip -> knee -> ankle -> toe. Told apart by position (spine nearest the middle, arms higher), checked against how they join (legs' roots at the spine's pelvis end, arms' by its chest and neck, head up): a reading that joins far better wins (ceremonial, both arms reaching one way); either direction |
| blue line | a fill boundary, never printed (close a gap, or split two colours with no ink between) |
| small filled circle (< 25 units) | a region seed. A preset colour is a material: cyan mawashi, black hair, white background, magenta or orange skin (printed in the wrestler's skin). Any other colour is a region printed in that very colour (light grey #efefef: salt) |
| yellow / green oval (stroked or filled) | an eye / the mouth: where the face art goes and how big (see Face) |
| a seed's own outline (a line lying on its circle) | ignored on a material seed (skin, mawashi, hair, bg may be drawn outlined; short lines merely near a seed are ink); kept on a seed of its own colour (a salt grain's outline prints) |
| light purple filled shape (#ead1dc) | a body hair patch (see Body hair): chest, belly trail, ... |
| orange filled shape (#ff9900), bigger than a seed | a cover patch: skin in front of the face (nauseous's hand over the mouth). Skinned with the body; the eyes, mouth, nose and brows painted inside it are taken back out, so only the ink over it shows. A feature wholly hidden needs no oval (nauseous has no mouth oval) |
| anything else | ignored (the reference image, and anything off the page: spare copies parked beside it) |

Bone points closer than `MIN_BONE` (8 units) to the one before are a doubled click and merge. A chain with
more points than the usual joints puts its last girth on the extra segments.

## Templates

A pose is up to three drawings, `<pose>_light`, `<pose>_median`, `<pose>_heavy` (each drawn freely: folds
and shapes may come and go), each drawn for one roster body (`TEMPLATE_BODIES`):

| template | drawn for |
|---|---|
| light | bulging_iguana, 180 cm / 131.7 kg (the lightest) |
| median | the roster median, 183.5 cm / 155.6 kg |
| heavy | gilded_throne, 188.5 cm / 235.6 kg (the heaviest) |

Each wrestler is fitted from the template nearest their weight (light below 143.6 kg, heavy from 195.6 kg),
so the whole roster is covered and no body is stretched further than halfway to the next drawing.
`--drawing salt` runs the pose; `--drawing salt_light` one drawing alone.

**Scale is the pipeline's, not the drawing's.** Draw at any size on any page, following the references. On
loading, each drawing is scaled so its ink, ground to top, is its template body's height times the pose's
share of standing height (`POSE_STAND`: salt 1.0, crouched 0.65, philosopher 1.0, chiri 0.70, humble 0.96, flex 0.70, thinking 1.0, rushing 0.75 (launching at the camera: at 1.0 its head came out ~30% larger than the other poses'), stargazing 1.0, crossed 1.0, nauseous 0.60 (the lowest), rigid 1.0, ceremonial 0.68 (between crouched and chiri) (set by eye: a body's head and trunk the same size in every pose); a template
drawn in a posture of its own can have its own key, `flex_light` 0.88 (it stands more upright than the other two); a pose not listed is taken as 1.0 with a
warning; a template without its bones yet is skipped with a warning, the pose's others standing in), at `UNIT_PER_CM` (3) drawing units per cm, so the tolerances below (`SNAP`, `CLOSE`, `REACH`,
...) mean the same on every drawing. The skeleton cross-checks the share: legs (hip to ankle) plus spine times
`STAND_PER_BONE` (1.233, from the salt templates) gives the share the bones imply, printed per template, with a
warning past `BONE_TOL` (10%) off the pose's (the bones are clicked loosely, about ±5% apart on salt, too loose
to set the scale from; in a crouch the thighs and shins are foreshortened, so they read tall: crouched_light's say 87%; philosopher_heavy's neck-to-head bone is clicked twice salt's length, so they read 89% though its hips sit as high as salt's). A bone vertex within 5 cm of the one before is taken as a double click and dropped (`merge_clicks`).

**The canvas.** Every portrait is `--size` (1080x1440) at one scale for the whole roster: the tallest roster
wrestler standing reaches `TALLEST_AT` (0.9) of the height, the ground at `GROUND_AT` (0.96), feet (the two
ankles' middle) centred. It is drawn at `--scale` (3 px per unit, 1507 x 2009 at 1080 x 1440: smaller, gaps
between lines open and fills leak) and shrunk. Each figure's height on the canvas (ground to the first row off
the background) is printed against its body's height times the share, with a warning past `HEIGHT_TOL` (3%) or
when it runs off the canvas. A figure wider than the canvas (ceremonial's outstretched arm on the heaviest bodies) is drawn
whole on a wider page (noted, not an error). The sheets and checks crop it at the canvas, so the frame cuts the limb as a print's frame
would; `--export` keeps it whole (below) and leaves that choice to Godot. `sheet.png` lays the portraits side by side on that scale, ruled every 10 cm, a red
tick where each head should reach.

Unseeded enclosed areas print as skin (or as the mawashi / hair a bridge cut them off from, if that outvotes the skin
across its bridges). A background seed (a pocket of air, as between an arm and the belly) counts only while its
region stays within `BG_GROW` (4x) its area as drawn: on a heavier body the pocket can close and its seed land in
the body, which would print as background; anything
reaching the page edge is background. Ends within `SNAP` (3 units) of another line are moved onto it, and
stay on that spot of it on every body.

## What it does

1. **Skinning.** Every ink point, boundary point and seed gets weights over the 15 bone segments by its
   distance in units of each segment's own half width (measured off the ink by rays square to the bone)
   inside that flesh, and from its surface in units of at most `REACH` (15) outside it, so a fat bone's
   pull doesn't carry far (the thumb by the hip goes with the hand). Along each ink line the weights are
   smoothed (Gaussian over the arc length, `LINE_SMOOTH` 3 cm), so a line changes bones gradually: ceremonial's
   forearm crossing the chest had its first stretch on the trunk, which a heavy body widens far more than the
   forearm, and that stretch slid out past the rest, folding the line into a hook. Past a joint the flesh thins to the
   next bone's over that bone's half width (collarbones just over the neck joint go with the chest, ears
   with the head). The **head zone** (`HEAD_ZONE`): an ellipse round the cranium circle (1.3 radii across,
   1.6 down the head's axis, its centre 0.25 radii below the circle's, so it takes in the jaw and chin) whose
   points go with the head bone alone, and past 1.3 times it nothing goes with the head (a blend between): on a
   tall light body the arms narrow and the head doesn't, so half of chiri's jaw, which the wide upper arm had
   reached, was dragged off the face, and flex's upper trapezius stayed up on the head as the shoulder came in.
   The upper arm's flesh past its shoulder end (deltoid, upper trapezius) comes in toward the joint by the
   arm's slimming as well as across the bone (`Skin.apply`), so the trapezius slopes down with a slimmer shoulder.
   Where a drawing roots the trapezius high on the head's side (humble, flex) the root stays there.
2. **Fitting a body.** Lengths scale with height (against the template's body), about the ground under the
   spine. Widths across each bone scale by body.py's `BUILD_LEAN` / `BUILD_MASSIVE` girth for that segment
   against the template body's build; the shoulders and hips spread by its
   `shoulder_spacing` / `hip_spacing`, the arms and legs moving out rigidly with them. The build is read at the
   weight the body would have at the template's height with the same build (weight x (template height / height)²),
   and then the soft parts (`GIRTH_SOFT`: belt, belly, thighs, arms, shins) are scaled together so the mean width
   of belt, belly and thighs (`GIRTH_CORE`) is √((m / h) / (m₀ / h₀)) of the template's: a body's width for its
   weight per height. So a tall light body's curves come in toward the bones (204 cm, 97 kg: ~0.8 of the
   template's width, where weight alone drew it ~1.05). The chest, shoulders, hips and feet are the frame and
   keep the build's own ratio (narrowing the chest under the neck's full width kinked the trapezius lines).
3. **Ink.** Each line a polygon: tapered at free ends, a slow brush swell along it, supersampled.
4. **Colour blocks.** Each free end is bridged to the nearest line within 2 x `CLOSE` (8 units; a paint
   program's "close gaps"), and the ink, bridges and blue lines are flood-filled from the page edge and the
   seeds, then grown in under the lines: first along the paper the lines leave open (their 1 px guard, the
   bridges), never across a line, then under the ink. The lines are never fattened, so thin pockets (ear, toes) fill
   whole. Where two lines come within the guard of each other they cut a region in two and leave a sliver between
   (ceremonial's belt where the belly line meets the thigh's, as drawn and more on a heavy body): an unseeded sliver
   (no wider than 2 x `SLIVER` px) whose only neighbours through the guard are of one material other than skin
   takes it, a chain of slivers in turn. Each block is printed a little off register on grained paper, trapped (also kept where it was),
   so the offset leaves no paper slivers.
   Colours: the wrestler's Memphis skin (as their card) toward the paper, the mawashi its complement.
   **The look pass**, as the replay's (`look.gdshaderinc`; its `look_grad` / `look_flush` values read from
   project.godot, so the portraits follow the viewer's tuning): the skin and a gyoji's robe blocks deepen toward the
   figure's foot in OKLab (`look_grade`: darker, more chroma, hue turned, over the printed figure's top to its
   ground), and a wrestler's skin flushes toward the hands and feet (`flush_core`: `Style.FLUSH_CORE`'s 0 at the
   shoulder / hip, 0.45 at the elbow / knee, 0.9 at the wrist / ankle, 1 on the hand / foot). The flush follows the
   drawing: a pixel's core blends every bone's by the skin weights (distance in bone half widths, as the skinning),
   counting only the bones that run through its region (`FLUSH_SHARE` of a bone's length inside it; a bone brings its
   limb's segments nearer the root, a shin its thigh; a region with none takes its enclosing region's). Those regions
   are found with the lines thickened by `FLUSH_CLOSE` for the flush alone, so a fist drawn in open strokes still
   bounds its flush while the print keeps the gaps; the regions are grown back out to the real lines, and the straight
   seams they leave inside a gap are smoothed where no line is drawn (`soften_seams`). Inside a limb part's flesh
   (`FLUSH_OVER` of its half width, eased to its edge) that part's own core wins, so a forearm folded over its upper
   arm, or a hand over the chest, flushes as itself. `--look K` scales both (0 off, to compare).

5. **Face.** For now the 3D faces' art (`assets/eyes`, `assets/mouths`: the wrestler's own resting `eyes` and
   `mouth`). Each yellow oval in the drawing is an eye, the green one the mouth: its centre and axis ends are
   skinned like the ink, and the art's whole frame is mapped (affine) with its centre of area (alpha-weighted;
   each piece of art has its own) on the posed oval's centre and `EYE_CANON` (230 x 115 art px, the image-left
   eye's opening) / `MOUTH_CANON` (250 x 120, a small mouth) spanning the oval's axes times `EYE_SCALE` (1.4) /
   `MOUTH_SCALE` (1.2): the ovals give placement and the drawings' relative sizes, the art is drawn bigger. The
   screen-left oval takes the eye as drawn, the other it mirrored. Bigger art (wide eyes, a broad flat mouth)
   stays bigger, as on the 3D face. Draw the far eye's oval narrower for a turned
   head. A bowed head (`POSE_FACE`, humble: 0.8, 0.85) flattens the features to 0.8 of their height and moves each eye's pupils (dark blobs wholly inside the white; one touching a lid stays) 0.85 of the way to the white's bottom, `look_down`. Body hair: a root density fading toward a patch's edge over `HAIR_CORE` of its depth, scaled down for a patch shallower than `HAIR_FULL` (5 cm) so small tufts fill to their edge; a hair meeting an outline is cut there (kept if `HAIR_KEEP` 0.4 of it is left), so hairs run up to a line rather than vanish. A drawing without ovals falls back to a sphere fitted to the cranium, turned `FACE_YAW` (rays from the
   head bone's top joint, a circle refitted without the ear and jaw). Black prints in the ink, white in the paper.

**Body hair.** Wrestlers with a roster `"body_hair"` style (straight, wavy, curly, stubble: the 3D's
`assets/body_hair` styles; `--hair STYLE` gives everyone else one, to try them) get hair over the drawing's light
purple patches, after the woodblock prints' chest hair: each hair a tapered ink stroke as thick as the outlines
(`HAIR` width 1.0 of `INK_W`), drawn with the ink. The patches' outlines are skinned with the body (after the ovals' points); roots
are a staggered, jittered grid (`HAIR` spacing, cm) inside the posed patch, kept by depth, `HAIR_EDGE` (15%) at the
edge rising to all from `HAIR_CORE` (0.6) of the deepest point's depth, so a patch is dense in the middle and
thins out. Each hair grows away from the patch's centre leaning down, or, for a patch centred below the middle of
the abdomen bone (a belly trail), downward and drawn in a little; its shape by style: straight (a slight bend),
wavy (an S), curly (an open hook curling tighter), stubble (a short tick); lengths `HAIR` (cm, ±20%). A hair is
dropped unless it lies wholly on skin and `HAIR_CLEAR` (2 px) clear of the outlines, so none cross a contour or
the belt. Hairs are drawn on a layer of their own, after the fills (as ink they would wall the regions in).

**Line colours (`--lines`).** `all` (the default): the outlines and face art each a near-black shade of what they
outline, dark as a print's but in its hue, and the body hair a lighter shade of the skin, the way prints draw fine
hair in a lighter line. `hair`: the hair alone shaded, every other line in `INK`. `dark`: every line in `INK`, as
ukiyo-e prints keep their outlines dark whatever the subject. A shade
(`shade`) is a point on the mix from black (0) to the colour it matches (1), in sRGB (the colour times t): its hue,
and as saturated for its brightness, never more vivid than the colour (HSL lightness was tried: past ~30% it
turned electric, 50% being HSL's most saturated). `HAIR_MIX` (0.5), `LINE_MIX` (0.16); `--hair-mix T` /
`--line-mix T` try others. The colours are the unpapered ones (the skin as the 3D's, the mawashi its complement),
not the print's paler blocks. A line's owner (`line_owners`) is read off the fills `LINE_SIDE` (4 px) either side:
one region both sides, that; between two, the side the line curves round (an edge in front wraps its own body: the
belly's lower edge over the belt is the belly's), by its total turn past `LINE_TURN` (0.3 rad); too straight to
tell, the skin.

Left-handed wrestlers (`"handedness": "left"`) get their portrait mirrored, for variety (in `main()`, after
`render()`, so its coordinates stay unmirrored).

Regions are labelled in one pass (`Regions`: each row's runs, joined to the runs they touch in the row above):
PIL's flood fill, pixel by pixel in Python, was 85% of a render. A portrait takes ~3 s, the roster ~2.5 min.
Each wrestler's randomness (brush swell, register offsets, grain) is seeded by their id (crc32), so a portrait is
the same every run.

`check_<template>.png` shows the drawing's fills (faint), the bones with their half widths, each point coloured by its
dominant bone, the line ends (green snapped, blue joined, red free) and the bridges in magenta. A wrong
bridge: move that line's end, or draw a blue boundary.
Seeds of two materials in one region mean a gap leaks: the run prints both seeds and the narrowest point
on the path between them, which the check image rings in orange.

`--pull` downloads through each drawing's export link: Drive's export API refuses anything over 10 MB, which
an embedded reference print easily is.

## The portrait in Godot

`godot_viewer/ukiyoe_portrait.gd` is one wrestler's print as a Control (like `tegata.gd`: `setup(id)`, `CARD`
360 x 480, scale it as any Control); `res://ukiyoe_lab.tscn` lays them out (`-- [--wrestler=ID] | [--sheet
[--only=a,b] [--cols=N]] [--zoom=Z] [--drift[=K]] [--time=S] [--flat] [--step=T,..] [--shot=F:\abs\out.png [--at=S]]`,
D toggles the drift, F3 "Ukiyo-e lab"). One portrait hangs as a loose curl (`unfurl_paper.gd` "curl_up",
held at its bottom edge, no rods): the arrows (right / down / space on, left / up back) step through the
roster, the portrait curling up to its top edge ("curl_down" backwards) as the next rises rolled from below
the screen, starts uncurling upward with the old half curled, and opens as the old curl lifts off the top
(the leaving page drawn `FRONT` in front, scaled to look unmoved, so the curls never cut through each other;
`FURL_SECS`, `RISE_SECS`, `OPEN_*`, `LIFT_*`; presses mid-swap queue); `--flat` the plain card, `--step` steps at those seconds for stills.

Its pictures are Python's: `scripts\ukiyoe.py --export [--wrestlers all|id,..] [--procs 6]` (~3 min for 42)
writes `data/ukiyoe/<id>.png`, the figure on a clear background (the background region's alpha is the lines'
own coverage, so the outer line's soft edge is kept, and a block misregistered past the line stays), without
the paper grain; `data/ukiyoe/meta.json` (canvas, px per cm, ground; per wrestler the pose, template, height on the canvas,
the figure's box, its head's circle, centre and radius, and its chin, where a ray from the circle's centre down the head's axis meets the first line, for the crowd banzuke; all in the canvas's px, and `frame`: where the canvas's top left sits in the picture). A figure wider than the canvas is exported whole: its picture is wider by the same margin either side, `frame` [margin, 0], so its box can run below 0 or past the canvas's width. What to do with it is each scene's choice, through `ukiyoe_portrait.gd figure_image(id, whole)`: the card (`whole` false, the default) takes a canvas-sized window slid sideways only as far as brings the figure `FIT_MARGIN` (18 card px, the seal's inset) inside both edges (`_fit_x`; clear where the window runs past the picture), so an arm reaching off one side moves the figure over whole, and only a figure wider than the card is cut, centred; the crowd banzuke keeps it whole. About 0.3 MB a wrestler. Each wrestler stands in their personality's pose
(`sumo/interview.py personality_of`; `POSE_FOR`: grump salt, worrier crouched, philosopher thinking (the earlier
philosopher drawings are unused), stoic chiri, submissive humble, showman flex; `FALLBACK_POSE` salt otherwise), unless their file names one: `"ukiyoe_pose"` (not `"pose"`, the
stat card's), picked by hand so adding a pose never reshuffles anyone. The personalities' second poses (showman rushing,
grump crossed, philosopher stargazing, stoic rigid, submissive ceremonial, worrier nauseous) are drawn at the median body
only, so they go to wrestlers whose weight picks the median template anyway (144-196 kg), each personality's median-weight
wrestlers split between its two poses so every drawing is shared by as few as can be (2026-12-23: 13 of them). Re-export
after changing a drawing or a wrestler.

**The unknown portrait** (`ukiyoe_portrait.gd` `setup(UNKNOWN_ID)`, "unknown"; for a wrestler not yet known): the
median body in the humble pose (`ukiyoe.py UNKNOWN`, exported with every full export, or `--wrestlers unknown`) in a
drill dummy's greys (skin a grey of the median skin's luminance, the belt that darkened, as `style.gd` colours props),
no face, and the head in shadow (`head_shadow`: the head's region and its ears darkened `ANON_DARK` toward the ink,
full from the crown to about the middle of the face, fading out over `ANON_FADE` (0.48 of chin to crown) to nothing at `ANON_END`, just above the chin, measured along the head's own
axis, so a bowed head is shaded as it is turned); "Unknown" across the top, a 不明 (fumei) seal, no stable's symbol,
and a grey sky (`UkiyoeBg.plan` `sky_chroma` 0). `ukiyoe_lab.tscn -- --wrestler=unknown`.

The background is Godot's (`scripts/ukiyoe_bg.py` made it as stills until 2026-12-16; git history):
`ukiyoe_bg.gd` plans it from the wrestler's id (seeded) and the stable's hue: OKLab sky and ground inks, two or
three clouds of overlapping lenses, the ground's dome strokes and slivers (one region of ink: a sliver is cut short where it would shut paper in under it, `_open_flick`); `ukiyoe_bg.gdshader` prints
it. `drift` (0 still, 1 `WIND` 10 print px/s) moves each cloud sideways at its own speed, wrapping round, its lenses
meandering a little in height and length; `time` sets the clock outright (stills). Both background and figure
include `ukiyoe_print.gdshaderinc`, the print's shared texture (baren coverage: worms and weave; paper fibre and
specks), on one seed per wrestler, so the weave runs on through both. Background inks are transparent
(paper x transmit^cover); the figure's colours are opaque pigments over the paper (`mix(paper, colour, cover) x
fibre`), so blue and purple skins keep their hue on the warm paper. A single portrait runs at 60 fps, the lab's
42-sheet at ~30 (≈3 M px).

The layers, bottom up, as a print's blocks:

| layer | what |
|---|---|
| background | `ukiyoe_bg.gdshader`: paper, bokashi sky (lightening downward), drifting clouds left bare, the ground's strokes, the block's rough chipped edge inside a margin |
| name | the English shikona across the top in spaced capitals, paper-coloured: left bare in the sky block, so under the figure (`NAME_RECT`, `NAME_TRACK`; `banzuke_ink.gdshader` with the distance-field sans) |
| figure | the exported png through `ukiyoe_figure.gdshader`: thinning toward the paper (not the sky: under a block is bare paper) in broad patches and fine specks, the lines holding better, the shared baren and paper texture, a fine grain (`grain`), the whole picture cut a little unevenly like the block margin's edge at 1/5 its strength (`warp_wander`, `warp_rag`: looked up a wandering px away, so every line and the silhouette wobble and rag alike), the silhouette alone bitten in at the margin's 1/4 as the stamps (`bite_wander`, `bite_rag`: the alpha looked up a px either side, the lowest kept, so it only moves in), a roughened silhouette, and a veil: broad soft patches where the ink is a little see-through (`veil` 0.05 at most, `veil_scale`), the sky and clouds faint through it; noise in the print's own pixels, so it stays put at any size |
| symbol | the stable's icon (`BanzukeInk.stable_icon`) in a paper-coloured stamp box (as the seal, a little turned; both stamps' edges as rough as the block margin's at 1/4, `ukiyoe_stamp.gd` `rough_box`, `ROUGH`) bottom left, in the faded sky just above the ground's strokes (`SYMBOL`), the box raised until it is `SYMBOL_CLEAR` (8 card px) from the figure's silhouette where they would touch (`symbol_rect_for`), near charcoal in the stable's hue (OK HSL lightness `SYMBOL_LIGHT` 0.22, saturation `SYMBOL_CHROMA`) |
| seal | top right (`SEAL_AT`), red (`SEAL_RED`), as tall as the shikona kanji need, the kanji cut out of it down one column; set on last, a little turned |

## The crowd banzuke

`godot_viewer/ukiyoe_crowd.gd` (`res://ukiyoe_crowd.tscn -- [--seed=N] [--per-row=N] [--flat]
[--shot=F:\abs\out.png]`, F3 "Ukiyo-e crowd banzuke"; N / B step the seed) packs the whole roster into one
mass, after the Meiji group prints of a banzuke, from the portraits' exported pictures, so everyone stands in
their personality's pose: rows of `per_row` (5) in rank order, the top ranks in the front row at the bottom,
each row back `ROW_STEP` of a figure higher and `DEPTH_SHRINK` smaller, odd rows half a slot over, every spot
jittered (`JITTER`, the seed). Bodies hide each other, heads never do: figures are placed front to back, each
spot tried until its head (meta.json's circle and the face below it: out to `HEAD_GUARD` radii from the line from the circle's centre to the chin, at most `CHIN_MAX` 1.7 radii long, as a salt pose's ray misses the jaw) and its name stamp land where no
figure already placed reaches (a coarse mask of their alpha, `GRID` px cells; a warning names any that can't),
then drawn back to front. The mass is laid out a figure wider each side, so the edge figures stay whole, and
the page cropped round it. (A Python spike, `scripts/ukiyoe_crowd.py`, made it as a still until 2026-12-16;
git history.)

**The gyoji** (`gyoji_figures`, `_place_gyoji`): today's top four (their exports, `ukiyoe.py --gyoji top --export`,
each in their seat's pose, `GYOJI_SEAT_POSES`; front right `hold_forward`, front left `start_wide`, back right `hold_up`, back left `start_horizontal`; the crouches drawn at one head size, `GYOJI_STAND`) stand off the
crowd's corners, beside it rather than over or under it (`CORNERS`, by seat: 0 front right, 1 front left, 2 back
right, 3 back left). The front two stand on the front row's ground at full size; the back two have their head's
guard level with the top heads and are as small as the row they stand by. Each faces in (meta.json's `faces`, from
which way the figure reaches past its head, or `GYOJI_FACING`; mirrored when drawn the other way) and slides in
over the crowd's edge at their height (at most `GYOJI_TUCK`, half their width), printed with their rank's robe
pattern as on their portrait: the back two behind the crowd, as far as their head and shoulder stamp stay clear of
it; the front two in front of it, as far as their body leaves every wrestler's head and stamp clear. Their name
stamps carry the given name alone (`given_kanji`: 木村 / 式守 left off, `GYOJI_HOUSES`; the English keeps the house),
a pale grey with charcoal kanji (`GYOJI_STAMP`, `GYOJI_KANJI`), on the shoulder and at the
strips' ends as they stand: the back two's at the ends of the top strip, the front two's of the bottom, each on its
own side. The strips span the page (crowd and gyoji), each spreading its names evenly across it.

Printed as the portraits are, as one sheet (one seed, and `print_u` in `ukiyoe_print.gdshaderinc` keeps one
grain over the page, the figures' as on their portraits at `FIG_K` 0.6 page px per portrait px): the paper, and
behind the crowd a panel in `PANEL` (#cedbcf), the background shader's sky block (`sky_rect`) printed as an
opaque pigment (`sky_pigment`: a pale green-blue can't print as a see-through ink over the warm paper), a bokashi
(`PANEL_FADE`: the pigment's cover thinning from full at the top to 66% at the bottom, the paper showing through) inside the block's chipped edge, torn rougher than the portraits' margin
(`PANEL_ROUGH`: `edge_rough`, `edge_rag`); every figure through
`ukiyoe_figure.gdshader` at its place on the page (`page_at`), so the thinning, grain, warp, bitten edge and
veil (the panel and the figures behind faintly through) are the portraits'. The page is lightly inked: the
figures washed out (the shader's `wash_grey` `WASH_GREY` toward each colour's own grey, then `wash` `WASH` toward
the paper, 35%; the dark lines 0.6 as much; the shader's deepening, each colour printed over itself, washed alike;
then the look pass's top-to-foot gradient laid on again over each figure's height, `REGRADE` of it, since the wash
flattens the one printed in; the flush toward hands and feet is only the printed one, washed),
the paper (`PAPER_WASH`) greyer and lighter to match, and the panel (`PANEL_WASH`) as saturated and a little lighter (OKLab
lightness ~0.87), a pale sage the figures stand off.

Names are stamps (`ukiyoe_stamp.gd`, shared with the portrait's seal and symbol box: the block margin's rough
edge at 1/4, `banzuke_ink.gdshader`'s thinning and specks): a pale tint of the stable's hue (`TINT`) on the
shoulder away from the face (`TAG_AT`, mirrored for left-handers, whose figures are), a little turned, the
shikona kanji down it near charcoal in the stable's hue. Round the crowd the same stamps in rank order in two
strips, each name in the strip nearer its head: the upper half of the heads along the top (each stamp over its
English) and the rest along the bottom (the English over each stamp, its columns bottom-aligned on it), the English in bold stacked capitals (Yuji Syuku emboldened, `ENG_WEIGHT`), at most two columns left to
right (three words: two joined where the columns come out most even), a name's columns close together
(`ENG_COL_GAP`) and held to its stamp's width so names stand apart, and any name taller than the tallest
stamp squished down to it (its letters keep their width).

The page is drawn in its own viewport (`vp`; ~2150 x 2450 px) and, alone, hung as a scroll that unrolls
(`unfurl.gd`; `--flat` and `--shot` show it flat); `poster_pages.gd` "crowd" draws it embedded for the kenshō
parade's scrolls. Laying it out takes about a second.

## Faces (eyes, mouths)

Two drawings in the same Drive folder, `eyes` and `mouths`: one box per feature (a thin black rectangle, width 1),
named by a text inside it, which is its art id slugged ("Closed soft" is `assets/eyes/closed_soft.png`'s). A box named
`todo` is skipped. In a box:

- black lines are ink; their widths are relative (a lid drawn 3x the others stays 3x at any target weight)
- in an eye, the one filled circle is the pupil (pupil and iris in one); the white is the region round its centre,
  closed by the ink and by white lines (never drawn); no circle: an eye drawn shut (`closed_soft`, `closed_hard`:
  no white) or without a pupil (`hollow`: its largest closed region is the white, `WHITE_MIN`)
- in a mouth, filled black shapes are solid ink (the dark inside an open mouth)
- raster images are references

The pull exports these as SVG and also as PDF, whose text gives the box names (the SVG turns text into letter
outlines; `pypdf` in `.venv-voice`), and PNG, to compare. `scripts\ukiyoe_faces.py [--drawing eyes|mouths]` parses them
and writes `runs/ukiyoe/faces/<drawing>_sheet.png`: each feature as drawn, the checks (tapered ends, the pupil's
room), the ukiyo-e and replay line weights (`TARGETS`), and the pupil looking left / right / up / down. It also lists
the `assets/<kind>/` art not drawn yet. Every open line's ends taper (`ends`), meeting another line or not; a closed
loop is drawn at full width. The pupil's centre may go anywhere in the white, and the pupil is masked by the white,
so the lids cover what falls outside it.

The 3D faces shut their eyes two ways (`face.gd`): `closed_soft` for a blink or being worn out, `closed_hard` when
knocked, wincing or hit. For now both use the old `closed.png` art.

The portraits use them (`ukiyoe.py --faces sheet`, the default; `--faces art` the 3D art): each feature drawn into its
own image (`ukiyoe_faces.feature_art`, black ink and white on a clear ground) and laid on the drawing's ovals as the 3D
art was, at one scale per sheet (`ART_SCALE`, the median of drawn / 3D art size over the shared features, so the
portraits keep their sizes and the drawn features keep theirs relative to each other) times `ART_SIZE` (1.0), at line
weight `TARGETS["ukiyoe"]` 1.2 (picked from a grid of weights and sizes; 2.2 clogs a squint). A pose's downward
look (`POSE_FACE`) moves the pupil that share of the way to the white's bottom. A feature not drawn yet falls back to
the 3D art. Not wired in yet: the replays (the 3D faces), gaze beyond the pose's look.

**Noses and brows** (2D only; `ukiyoe.py nose_and_brows`). The `noses` drawing has a box per build and angle
(`Lt` / `Md` / `Hv` times `fr` front, `tq` three-quarter, `tqb` three-quarter from below; a turned nose drawn for a
face turned to the screen's right, mirrored for the other way), the `eyebrows` drawing a brow per build (`light`,
`median`, `heavy`, drawn for the screen-left eye: inner end, the hook, on the right; `brow_art` mirrors it for the
screen-right eye, then each is mirrored for its side). The build is the template's. The nose's angle: `POSE_NOSE`
(thinking and salt: `tqb`, the raised heads; crossed and stargazing: `tqb`, the back views' heads turned over the shoulder), else `tq` when the eyes' midpoint sits more
than `NOSE_TURN` head radii off the head circle's centre, else `fr`. A pose drawing can place the nose outright: a **nose box** in light green (Google's `#b6d7a8`; grouped with the nose traced in it, which is left out), the same shape as the noses sheet's boxes (every nose's box there is the same size). The chosen nose's whole box is laid on it, skinned with the head like the eye and mouth ovals, so the nose sits in it as it sits in its sheet box, whatever the angle. The brows hang from the box alone (its top edge's middle, `BOX_BRIDGE` 0.12 of its height down, about where the sheet's noses start), so changing the nose leaves them where they are. A face turned nearly side on can draw its far eye off the head or behind the nose (the gyoji's `hold_up`): it places the far brow, and anything a feature paints off the figure goes, so the eye shows only where it is on the head (a hint of it by the nose) and the brow stops at the head's outline. With one eye oval and a nose box, the nose is the `tq` one turned away from the eye, with one brow. Each nose on the sheet can have a white shape drawn under its lines: its skin, painted in the face's skin colour (with the paper's grain) after the eyes, so a nose overlapping an eye covers it; the brows go on after. A turned nose also hides the far eye (`hide_far_eye`, worked in the nose art's own frame, so any turn or tilt of the head): wherever the far eye lies on the near side of the nose's profile line (each art row's furthest ink toward the side it faces), it goes; and a far eye that runs into the face's outline past it (the outline nearer than `FAR_EYE_HIDE` 0.7 of the eye's reach that way: crossed and stargazing ~0.54, salt's, which shows, 0.9) is hidden whole, the head turned so far the bridge covers it. It doesn't count toward the nose's bridge or base. A wrestler file's `"nose"` (like `"eyes"` / `"mouth"`) picks a set of their own, boxes named `<set> <angle>` (thin: Tall Hawk, hog: Gilded Throne, boxer: Stone-Headed Prism, one each, none with exotic eyes or mouth), else the build's. Without a box, each nose is fitted on its own: its bridge's top
(the topmost ink; a front nose's two bridge strokes, the middle of their tops) between the eyes at the top of the eyes
(`NOSE_TOP` painted eye half heights over the line between their centres), its bottom `NOSE_BOTTOM` of the way from
that line to the mouth (the drawn mouth oval moved down the face by `MOUTH_DROP` of its distance below the
eyes' line first, the mouths' own placement too), its base (the bottom quarter of its ink, centred across) sheared
`NOSE_SKEW` (0.5) of the way toward over the mouth's centre: the nose runs along the face's own axis, which a turned head (thinking) bends off square to the eyes. Each brow's inner end sits at the bridge's top, `BROW_GAP` of the
eye's painted width out to its side, and runs out `BROW_W` (1.58) of that width, raised `BROW_RAISE` of it; posed by `ukiyoe_faces.brow_look`:
raise, tilt (inner end up: worry; down: a scowl) and arch from the eyes' style (`BROW_EYES`), plus the personality's
(`BROW_PERSONALITY`, with `cock`: one brow raised, the showman's and the philosopher's), plus a little of the
wrestler's own (`BROW_JITTER`, seeded by id). A brow whose body runs further than `BROW_DIP` eye half heights below
its inner end (a worried one) is lifted by the rest, so it never comes down over the eye. The brow's outline is turned
and bent before it is drawn, so the ink stays crisp. Anchor marks in the nose boxes (eye centres, the brows' inner
ends) would override the fit if a nose ever needs it; not needed so far.

## Gyoji

The gyoji (data/gyoji.json) have poses of their own in Drive's `ukiyo-e/gyoji` (the first, `hold_forward`: the gunbai
held out). `scripts\ukiyoe.py --gyoji top|all|ID,.. [--drawing POSE]` draws them into `runs/ukiyoe/gyoji/<pose>/`
(sheet, check image); `top` is today's four most senior (canon today, `sumo/gyoji.py active`), as the banzukes show.
With `--export` they go to `data/ukiyoe/gyoji/<id>.png` and its `meta.json` (the wrestlers' canvas and scale; per gyoji
pose, seat, height, figure box, head and chin) and `<id>_robe.png` (the main robe block, the lines over it cut out),
for the portraits and the crowd sheet's corners. Without `--drawing` the export puts each in their seat's pose
(`GYOJI_SEAT_POSES`, `hold_forward` where a pose isn't drawn yet), and records which way it faces (`faces`).

In Godot `UkiyoePortrait.setup("gyoji:" + id)` is a gyoji's portrait (`res://ukiyoe_lab.tscn -- --gyoji[=ID,..]`):
their name and kanji seal, a sky in their robe's hue, no symbol, and **the robe pattern of the rank they hold today**,
as the replay viewer dresses them (`gyoji_dress.gd look()`: motif, colours, cell and stroke in metres, per-gyoji
seed). `ukiyoe_figure.gdshader` lays it flat on the robe mask, in print px at `px_per_cm` (so the cells are their
size on the 3D robe), coloured head to toe over the figure, the colours mixed toward the paper as the robe's are, and deepened by the
look pass's gradient as the robe block under it (`look_down`, the same `look_grad` globals); it doesn't follow the
folds. The shapes are `robe_pattern_sdf.gdshaderinc`, shared with the 3D robe
(`robe_pattern.gdshaderinc`).

A gyoji drawing is read as a wrestler's, but:

- **No bones.** Every gyoji is drawn as the drawing is, normalised to `GYOJI_CM` (168 cm) times the pose's
  `GYOJI_STAND` share, with no body fitting (`Rigid`). The head, for the face fit, is found from the eye and mouth
  ovals (`face_axis`: head_circle's rays cast from between the eyes).
- **Seeds**: cyan the robe (their `robe`), blue (#4a86e8, any blue) the robe's secondary shade, orange skin, red the
  gunbai (their `gunbai`), black hair (an eboshi, if one is traced). The secondary shade is the viewer's pattern
  colour at the head (`gyoji.robe_shades`, the twin of `gyoji_dress.gd look()`'s `pat_top`, via `sumo/okhsl.py`, a
  port of Godot's OK HSL).
- **A region with no seed is robe**, not skin; but an unseeded pocket under `POCKET_CM2` (12 cm²: a toe, a
  fingertip, a sliver by the ear) takes the material it borders most. A bigger skin region cut off by a line (a foot
  under its ankle line) needs its own orange seed.
- **Face**: their own `eyes` / `mouth`; every gyoji's nose is the `thin` set (`GYOJI_NOSE`).

## Not yet

The topknot; blending neighbouring templates (they share no paths, so for now
the nearest is used); more poses; the portrait's figure layer from more than one pose per wrestler.
