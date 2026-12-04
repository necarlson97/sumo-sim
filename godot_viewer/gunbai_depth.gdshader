// The gunbai's depth (gunbai.gdshader has why): written where the art is at least half
// solid, no colour.
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled, depth_draw_always;
#include "res://gunbai.gdshaderinc"

void fragment() {
	vec3 col;
	float a;
	icon_fragment(UV, col, a);
	if (a < 0.5) {
		discard;
	}
	ALBEDO = col;
	ALPHA = 0.0;
	DEPTH = gunbai_depth(UV, VERTEX, PROJECTION_MATRIX);
}
