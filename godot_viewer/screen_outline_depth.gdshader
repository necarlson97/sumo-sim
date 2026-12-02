// Bodies' outlines in screen space: after the on-body pass, its pixels' depth set to
// the front body's (no colour), so icons between two bodies stay behind the line
// drawn on the one behind: screen_outline_seedline.gdshaderinc (the two-pass, seeded version).
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_always, shadows_disabled, fog_disabled;
// only on samples a body covers (body_mark.gdshader, 60): an edge pixel whose resolved
// buffers read as no body can still hold a body's samples, which the off-body pass
// leaves alone (light specks along a line over an edge)
stencil_mode read, compare_equal, 60;

#define ON_BODY
#define DEPTH_ONLY
#include "res://screen_outline_seedline.gdshaderinc"
