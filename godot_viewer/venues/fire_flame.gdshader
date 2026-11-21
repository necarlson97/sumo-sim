// The flame (venues/parts/fire_pit.gd): a unit teardrop lathe (height 1,
// widest radius 1) scaled to flame_height / flame_radius, its tip swaying and
// flickering (fire.gdshaderinc), its surface rippled by noise rising up it, so
// tongues lick upward. Unshaded: a gradient from white-hot at the base to the
// orange tip (the embers' colour), its edges leaning cooler, the tip
// see-through (`tip_alpha`).
shader_type spatial;
render_mode unshaded, cull_back, shadows_disabled, depth_draw_always;

#include "res://venues/fire.gdshaderinc"

uniform vec3 hot : source_color = vec3(1.0, 0.97, 0.88);
uniform vec3 mid : source_color = vec3(1.0, 0.82, 0.42);
uniform vec3 tip : source_color = vec3(1.0, 0.52, 0.22);
uniform vec2 mid_at = vec2(0.12, 0.42);     // height shares: hot .. mid
uniform vec2 tip_at = vec2(0.45, 0.78);     // mid .. tip
uniform float ripple = 0.55;                // how deep the rising tongues bite
uniform float rise = 2.6;                   // how fast they rise (noise units/s)
uniform float edge_cool = 0.45;             // the silhouette's lean to the tip colour
uniform float tip_alpha = 0.5;              // the tip is see-through (from mid_at.y up to it)

varying float share;

void vertex() {
	float s = clamp(VERTEX.y, 0.0, 1.0);
	share = s;
	vec2 dir = length(VERTEX.xz) > 1e-4 ? normalize(VERTEX.xz) : vec2(1.0, 0.0);
	float n = fire_noise(vec3(dir * 2.2 + seed, s * 3.6 - now * rise + seed * 3.0));
	float r = length(VERTEX.xz) * (1.0 + ripple * (n - 0.5) * 2.0 * smoothstep(0.1, 0.7, s));
	float h = flame_height * flame_stretch(now, seed);
	VERTEX = vec3(dir.x * r * flame_radius, s * h, dir.y * r * flame_radius);
	VERTEX.xz += flame_offset(s, now, seed);
}

void fragment() {
	vec3 c = mix(hot, mid, smoothstep(mid_at.x, mid_at.y, share));
	c = mix(c, tip, smoothstep(tip_at.x, tip_at.y, share));
	float fres = 1.0 - abs(dot(normalize(NORMAL), normalize(VIEW)));
	c = mix(c, tip, edge_cool * smoothstep(0.35, 0.95, fres) * smoothstep(0.05, 0.4, share));
	ALBEDO = c;
	ALPHA = mix(1.0, tip_alpha, smoothstep(mid_at.y, tip_at.y, share));
}
