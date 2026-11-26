// A near-white pebbled bed (aquarium.gd's tank floor; any flat-ish ground):
// flat colour with the soft lit / shaded split (look.gdshaderinc, as
// toon.gdshader), strewn with small round pebbles in world space (xz), each a
// crisp-edged disc a little lighter or darker than the ground, over a finer
// scatter of grains: the dohyo clay's range of shades, but pale and all dots.
// No blur: a pixel's antialiasing on each edge.
shader_type spatial;
render_mode specular_disabled;
#include "res://look.gdshaderinc"

uniform vec3 albedo : source_color = vec3(0.92, 0.9, 0.9);
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;
uniform float shadow_depth = 0.75;
uniform float cell = 0.055;           // m: one pebble at most per cell
uniform vec2 size = vec2(0.22, 0.4);  // a pebble's radius, smallest and largest, as a share of its cell
uniform float density = 0.75;         // share of cells with a pebble
uniform float contrast = 0.075;       // a pebble's lightness step, either way
uniform float fine_cell = 0.02;
uniform float fine_density = 0.5;
uniform float fine_contrast = 0.04;

varying vec3 wpos;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

vec3 hash3(vec2 p) {
	vec3 q = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
	q += dot(q, q.yxz + 33.33);
	return fract((q.xxy + q.yzz) * q.zyx);
}

// Coverage (0..1) of the nearest-on-top disc round p, and that disc's tone (-1..1).
float dots(vec2 p, float c, vec2 sz, float dens, out float tone) {
	vec2 g = p / c;
	vec2 i = floor(g);
	float aa = max(fwidth(g.x), fwidth(g.y)) * 0.75;
	float best = 0.0;
	tone = 0.0;
	for (int y = -1; y <= 1; y++) {
		for (int x = -1; x <= 1; x++) {
			vec2 k = i + vec2(float(x), float(y));
			vec3 r = hash3(k);
			if (r.z > dens) {
				continue;
			}
			vec2 ctr = k + 0.5 + (r.xy - 0.5) * 0.45;
			float rad = mix(sz.x, sz.y, fract(r.z * 17.13));
			float cover = 1.0 - smoothstep(-aa, aa, length(g - ctr) - rad);
			if (cover > best) {
				best = cover;
				tone = fract(r.x * 13.7 + r.y * 7.31) * 2.0 - 1.0;
			}
		}
	}
	return best;
}

void fragment() {
	float t1;
	float c1 = dots(wpos.xz, cell, size, density, t1);
	float t0;
	float c0 = dots(wpos.xz + vec2(3.7, 1.9), fine_cell, vec2(0.18, 0.3), fine_density, t0);
	float k = 1.0 + fine_contrast * t0 * c0;
	k = mix(k, 1.0 + contrast * t1, c1);
	ALBEDO = albedo * k;
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
