// Bodies' outlines in screen space, off the bodies: screen_outline_seedline.gdshaderinc (the two-pass, seeded version).
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_always, shadows_disabled, fog_disabled;
// not on any sample a body covers (body_mark.gdshader, 60; face art leaves its mark
// alone in this mode, face.gd _art, so the line covers art reaching past a head's
// edge and stays off the art on it); everything else takes ink
stencil_mode read, compare_not_equal, 60;

#include "res://screen_outline_seedline.gdshaderinc"
