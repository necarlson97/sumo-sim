// A part's hull in the owner view (ink_view.gd): its front faces, so where two parts'
// hulls overlap the part in front owns the pixel, writing its palette slot's code (R
// (index + 1) / 32, G 1). The ink view decides where there is line (hull back faces,
// bodies hiding them); ink_open.comp takes each line pixel's colour from here, so where
// two lines meet the front part's line carries on over the other's instead of the two
// back faces' crossing (wedges of one colour inside the other).
shader_type spatial;
render_mode unshaded, cull_back, shadows_disabled, fog_disabled;

#include "res://skin.gdshaderinc"

uniform float width = 0.010;
instance uniform float index : instance_index(15) = 0.0;     // per dup (ink_view.gd): its palette slot

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);     // riding the skin as the drawn body does (skin.gd)
	VERTEX += NORMAL * width;
}

void fragment() {
	ALBEDO = vec3((index + 1.0) / 32.0, 1.0, 0.0);
}
