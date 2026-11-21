// The far islands' aura (parts/far_islands.gd, the land material's next pass):
// a near-white cream glow over the sky that follows the islands' outline and
// fades quickly into the sky, so they stand off it. The band's blue channel is
// each texel's distance to the land's edge (scripts/far_islands.py, a share of
// `aura_texels`); the edge carries the land's same wobble. Transparent, over
// the sky only: it fades out over land coverage so it meets the cut edge.
shader_type spatial;
render_mode unshaded, fog_disabled, cull_disabled, shadows_disabled, depth_draw_never, blend_mix;
#include "res://venues/far_islands.gdshaderinc"

uniform sampler2D band : filter_linear, repeat_disable;
uniform vec3 aura_color : source_color = vec3(0.99, 0.97, 0.90);
uniform float strength = 0.7;          // opacity at the edge
uniform float reach = 0.5;             // share of the band's aura channel where it is gone
uniform float falloff = 2.0;           // > 1: fades fast off the edge
uniform float steps = 0.0;             // > 0: that many flat bands instead of a smooth fade
uniform vec2 texel = vec2(0.001, 0.02);
uniform vec2 wobble = vec2(0.6, 0.35);
uniform float wobble_freq = 0.012;

void fragment() {
	vec4 s = texture(band, fi_edge_uv(UV, texel, wobble.x, wobble_freq));
	float d = clamp(s.b / reach, 0.0, 1.0);
	float a = pow(1.0 - d, falloff);
	if (steps > 0.0) {
		a = ceil(a * steps - 0.001) / steps;
	}
	ALBEDO = aura_color;
	ALPHA = strength * a * clamp(1.0 - s.a, 0.0, 1.0);
}
