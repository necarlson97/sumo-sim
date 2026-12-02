// A body part's ink outline carried along where it meets other geometry
// (Style.toon with `body`, after outline.gdshader): where the part sinks into or
// presses against the clay, a bale or a prop, the line runs along that seam, as
// thick on screen as the rest of the outline.
//
// Drawn after everything opaque, over the part's hull (inflated, so it covers
// every pixel the line can reach), on pixels no body is nearest at (the stencil:
// body_mark.gdshader marks bodies, so a body's own segments and the other bodies
// are never painted). Each pixel looks at what is actually there, `s` (from the
// depth texture), and the plane of that surface: of the part, only what stands
// on the seen side of that plane can show, so the pixel is on the line when its
// view ray passes within `width` of that cut-down part (the part's own shape:
// `outline_shape`, Style.outline_shape). The least distance from a ray is taken
// across it, so the line is as thick on screen whether the seam is seen square
// on, at a grazing angle or under a bulge that overhangs it. `s` inside the part
// by more than `width` (or EDGE_PX pixels) is the clay over a sunk part (less is
// the seam itself: a part rests a hair into the clay), and `s` just off the
// part facing as its skin does is something worn on it (wraps): both left alone.
// `s` on the part's surface itself is an edge pixel shared with the clay (MSAA;
// the depth texture holds one depth a pixel): drawn, the stencil keeping the
// body's own samples clear. A wall in front of the body cuts the body away
// entirely (it is behind the wall's plane), so draws nothing.
// A part without a shape (x 0) draws nothing here.
// `outline_shape`: x 1 capsule (y radius, z half its segment, along local y),
// 2 sphere (y radius), 3 box (`outline_box` half extents, `outline_round` the
// edges' radius). `debug` (--outline-debug[=2]): 1 this pass in magenta; 2 every
// pixel its hull covers, by why: magenta drawn, green s inside the part, red s
// out of reach, blue s too far from the seam, cyan s on the part's skin (wraps:
// left alone), yellow no shape. Works for perspective and orthographic cameras.
shader_type spatial;
render_mode unshaded, cull_front, depth_test_disabled, depth_draw_never, shadows_disabled;
// only where nothing is marked: not on a body (body_mark.gdshader, 60), nor on
// face art (face_art.gdshader, 61), nor dust (60)
stencil_mode read, compare_greater, 60;

#include "res://outline_through.gdshaderinc"
