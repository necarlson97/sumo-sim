// Soft ink outline (inverted hull), drawn as a next pass behind toon.gdshader,
// moved with the skin (skin.gdshaderinc) so it stays wrapped round it. `glow`
// (per mesh, grip_glow.gd) turns it toward `glow_tint`: paper white for a holding
// hand's hold, pulsing toward the held part's negative in morozashi.
shader_type spatial;
render_mode unshaded, cull_front, shadows_disabled;

#include "res://skin.gdshaderinc"

uniform vec3 color : source_color = vec3(0.25, 0.24, 0.32);
uniform float width = 0.007;
instance uniform vec3 glow_tint : source_color = vec3(0.98, 0.97, 0.95);
instance uniform float glow = 0.0;

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
	VERTEX += NORMAL * width;
}

void fragment() {
	ALBEDO = mix(color, glow_tint, glow);
}
