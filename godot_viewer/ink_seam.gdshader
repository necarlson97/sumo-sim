// The seam lines in the ink view (ink_view.gd): outline_through.gdshader's test, where a
// body meets the dohyo (drawn there as a depth-only occluder, ink_occluder.gdshader),
// writing the ink code (ink_hull.gdshader's) so the seams are opened and blurred with the
// rest of the ink. The bodies' occluders mark the stencil (ink_body.gdshader), so no
// seam paints over a body.
shader_type spatial;
render_mode unshaded, cull_front, depth_test_disabled, depth_draw_always, shadows_disabled, fog_disabled;
stencil_mode read, compare_greater, 60;

#define INK_CODE
#include "res://outline_through.gdshaderinc"
