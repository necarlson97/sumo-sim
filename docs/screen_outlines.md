# Bodies' outlines in screen space (tried, dropped)

On 2026-12-01 the replay viewer briefly drew the bodies' ink outlines in screen space
instead of with inverted hulls, then went back to the hulls: every fix to the screen
lines turned up another edge case (aliasing, light rims against icons, wedges, bumps),
where the hulls get edges right from the rasteriser for free. The work is in git:
`git show 48df64c` is its last state (seeded lines, soft edges, grip glow on own
colour slots), reverted in the commit after it. Restore from there if trying again.

The idea: hulls misbehave where bodies meet other geometry or each other (they need
`outline_through.gdshader` and `outline_late.gdshader` to carry the line on), and their
width and ends can't be shaped; screen-space lines are one place to decide all that.

## How it worked

- **Ids:** `toon.gdshader` writes each body pixel's id into the normal-roughness
  buffer's roughness, `127 - 8 * bucket - 2 * slot` in 1/127ths. Bucket 0 is not a body,
  1 a mute part (the sagari), and 2 + wrestler an outlined body. The slot (0..3) picks one
  of that wrestler's line colours (`Style.screen_tag`, the hull's `line_color`).
- **Compute passes** (`screen_outline_fx.gd`, a CompositorEffect after the opaque pass):
  1. `screen_outline_seeds.comp`: every outlined body pixel beside something behind
     it (no body, another body, or itself a depth gap further away) is a seed. Each
     seed carries its edge point, its way out, how sure the edge is, the line's width,
     its depth and its colour index.
  2. `screen_outline_smooth.comp`: drops seeds lying inside another, then fits each
     seed's point to its neighbours' edge line and averages the strength along the edge.
  3. `screen_outline_jfa.comp`: two jump floods. One by plain distance, the other
     front body first.
- **Draw passes** (`screen_outline.gdshader`, `_body`, `_depth` over
  `screen_outline_seedline.gdshaderinc`, priorities 7 / 8 / 9):
  1. Off the bodies, stencilled off every body sample.
  2. On the bodies, behind a depth mask.
  3. Then the line's depth.

  Each pixel picks among both fields' seeds round it. Ink is the line's width
  times the seed's strength less the distance to its edge point, so ends are round and
  dying folds taper. `--outline-soft=PX` (2) fades both edges; the inner one blurs into
  the outlined body's colour.

## What we learned

The first prototype (`--outlines=screen`, removed) searched outward from every pixel
for an edge and judged it alone. Lessons from it, and from getting the seeded version
right, that apply to any change here:

- **Decide once per edge, not per pixel.** Each pixel judging the edge alone made line
  ends dither, junctions speckle and widths waver. Seeds with a shared, smoothed edge
  line and a flood that hands every pixel one answer fixed all three at once.
- **Edge pixels lie.** With MSAA the resolved depth, ids and colour at an edge pixel are
  blends of both sides. Read depth, colour slot and body colour a pixel inside the edge.
- **Seeds must be one row.** Grazing curves (a head's rim) make the pixels just inside
  a silhouette look like folds too. Drop a seed that has an equally sure one straight
  outward. Average only along the edge line, not across it.
- **A flood is right only for a distance.** Priority rules (front body first) inside
  the jump flood lost pixels their nearest seed, and the line's side wavered. Run a plain
  flood and a priority flood, and choose between their seeds in the draw pass.
- **Start the flood wider than any line** (64 px, plus extra 2, 1 passes), or wide
  close-up lines get wedges bitten out of their outer edge.
- **Fades after the choice.** Any fade that is part of choosing a seed is undone by
  the seed that fades least.
- **Fading ink must reveal the right colour.** Ink faded over the background shows the
  background: a light strip between line and body. Mix toward the body's own colour.
- **Same-priority transparent passes sort unstably.** Three passes on one quad at one
  priority swapped order between frames (flicker). Give each its own priority.
- **Snips make this tractable.** `scripts\snip_check.py DIR --outlines=hull` and
  `--outline-debug=8 / 19 / 21` (ink, seeds, the chosen seed's numbers) found every bug
  above; reading pixel values beats eyeballing downscaled crops.

Cost: ~5.4 ms GPU at 1280x720 against the hulls' 3.3 ms (`--gpu-bench=S`, kept).

What was still wrong when it was dropped: aliasing and light rims where a line met
another surface at a slant or an icon (snip 20261201_205017), and a contact line where
skin sits on a tucked mawashi that the hull doesn't draw. Lessons that carry over to the
hulls: snips plus `snip_check.py` and pixel dumps are the way to chase these; transparent
passes at one priority sort unstably.
