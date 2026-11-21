// Soft ink outline (inverted hull), drawn as a next pass behind toon.gdshader,
// moved with the skin (skin.gdshaderinc) so it stays wrapped round it. `glow`
// (per mesh, grip_glow.gd) turns it toward `glow_tint`: paper white for a holding
// hand's hold, pulsing toward the held part's negative in morozashi.
// It depth-tests as usual, so a body's own segments (and anything in front) cut
// it; a body's parts add outline_through.gdshader after it, which carries the
// line on through geometry the body sinks into (the clay, bales, props).
shader_type spatial;
render_mode unshaded, cull_front, shadows_disabled;

#include "res://skin.gdshaderinc"

uniform vec3 color : source_color = vec3(0.25, 0.24, 0.32);
uniform float width = 0.010;
instance uniform vec3 glow_tint : source_color = vec3(0.98, 0.97, 0.95);
instance uniform float glow = 0.0;

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
	VERTEX += NORMAL * width;
}

void fragment() {
	ALBEDO = mix(color, glow_tint, glow);
}
