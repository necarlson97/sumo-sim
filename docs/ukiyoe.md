# Ukiyo-e portraits (spike, 2026-12-15)

A wrestler portrait in the style of a sumo woodblock print, built entirely in 2D: one line drawing per
pose, traced over a reference print, fitted to each wrestler's body. `scripts/ukiyoe.py` (docstring has
the flags) does it all in Python for now; the outputs are PNGs in `runs/ukiyoe/<drawing>/`.

## Drawings

Google Drawings in the Drive folder `sumo-sim/ukiyo-e` (shared with the voiceover service account;
`--pull` exports them as SVG into `runs/ukiyoe/src/`, through `.venv-voice`, which has the Drive client).
What the pipeline reads from a drawing:

| drawn | means |
|---|---|
| black line, width W | ink, weight W x `INK_W`; free ends taper, ends that meet a line keep full width |
| red polyline (5) | bone chains, vertices = joints: spine pelvis -> chest -> neck -> head; arms shoulder -> elbow -> wrist -> knuckles; legs hip -> knee -> ankle -> toe. Told apart by position; either direction |
| blue line | a fill boundary, never printed (close a gap, or split two colours with no ink between) |
| small filled circle (< 25 units) | a region seed. A preset colour is a material: cyan mawashi, black hair, white background, magenta or orange skin (printed in the wrestler's skin). Any other colour is a region printed in that very colour (light grey #efefef: salt) |
| anything else | ignored (the reference image) |

Unseeded enclosed areas print as skin (or as the mawashi / hair a bridge cut them off from); anything
reaching the page edge is background. Ends within `SNAP` (3 units) of another line are moved onto it, and
stay on that spot of it on every body.

## What it does

1. **Skinning.** Every ink point, boundary point and seed gets weights over the 15 bone segments by its
   distance in units of each segment's own half width (measured off the ink by rays square to the bone)
   inside that flesh, and from its surface in units of at most `REACH` (15) outside it, so a fat bone's
   pull doesn't carry far (the thumb by the hip goes with the hand). Past a joint the flesh thins to the
   next bone's over that bone's half width (collarbones just over the neck joint go with the chest, ears
   with the head).
2. **Fitting a body.** Lengths scale with height (the drawing is the roster median, 183.5 cm / 155.6 kg),
   about the ground under the spine. Widths across each bone scale by body.py's `BUILD_LEAN` /
   `BUILD_MASSIVE` girth for that segment against the median build; the shoulders and hips spread by its
   `shoulder_spacing` / `hip_spacing`, the arms and legs moving out rigidly with them.
3. **Ink.** Each line a polygon: tapered at free ends, a slow brush swell along it, supersampled.
4. **Colour blocks.** Each free end is bridged to the nearest line within 2 x `CLOSE` (8 units; a paint
   program's "close gaps"), and the ink, bridges and blue lines are flood-filled from the page edge and the
   seeds, then grown in under the lines. The lines are never fattened, so thin pockets (ear, toes) fill
   whole. Each block is printed a little off register on grained paper, trapped (also kept where it was),
   so the offset leaves no paper slivers.
   Colours: the wrestler's Memphis skin (as their card) toward the paper, the mawashi its complement.

`check.png` shows the drawing's fills (faint), the bones with their half widths, each point coloured by its
dominant bone, the line ends (green snapped, blue joined, red free) and the bridges in magenta. A wrong
bridge: move that line's end, or draw a blue boundary.
Seeds of two materials in one region mean a gap leaks: the run prints both seeds and the narrowest point
on the path between them, which `check.png` rings in orange.

`--pull` downloads through each drawing's export link: Drive's export API refuses anything over 10 MB, which
an embedded reference print easily is.

## Not yet

Seeds and boundary lines in the drawing (the first test passes the mawashi seeds on the command line); the
face (eyes, brows, mouth, topknot); lean / heavy templates (same paths, points moved) for folds that come
and go with weight; more poses; the print look beyond flat blocks (bokashi bands, key-block texture via
`banzuke_print.gdshader`); a Godot side and a woodblock banzuke.
