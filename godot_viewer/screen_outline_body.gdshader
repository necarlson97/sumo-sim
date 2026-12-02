// Bodies' outlines in screen space, on the bodies (one in front of another, or of
// itself): screen_outline_seedline.gdshaderinc (the two-pass, seeded version).
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_always, shadows_disabled, fog_disabled;
// only on samples a body covers (body_mark.gdshader, 60): an edge pixel whose resolved
// buffers read as no body can still hold a body's samples, which the off-body pass
// leaves alone (light specks along a line over an edge)
stencil_mode read, compare_equal, 60;

#define ON_BODY
#include "res://screen_outline_seedline.gdshaderinc"
