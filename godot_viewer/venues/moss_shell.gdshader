// Moss carpets (venues/parts/moss.gd): one layer of a stack of shells over a
// mossy stone mesh, each pushed out along the mesh's averaged normals by
// `lift` + `thick` * `layer`, so the stack follows the stone's surface, bending
// down over its edges, an even `thick` deep. A 3D Voronoi (`cell` m, world
// space) decides where it is: a whole cell is moss or not, from noise at the
// cell's own point (`scale` 1/m, plus `amount`, plus `creep_bonus` near the
// floor, past `threshold`), so neighbouring mossy cells join into one carpet
// and every edge is a straight line where a cell's plane meets the surface.
// Every layer discards outside the moss; the top layer is `top_color` with an
// ink line `line_w` m wide along the carpet's outer edge only (borders with a
// cell that isn't moss), the lower layers `side_color`: seen edge on, they are
// the carpet's side. Toon two-tone light, as toon.gdshader.
shader_type spatial;
render_mode specular_disabled;
#include "res://look.gdshaderinc"

uniform float layer = 1.0;
uniform float thick = 0.03;
uniform float lift = 0.004;
uniform float cell = 0.3;
uniform float scale = 1.4;
uniform float amount = 0.4;
uniform float threshold = 1.2;
uniform float creep = 0.3;
uniform float creep_bonus = 0.3;
uniform float floor_y = -0.5;
uniform vec3 top_color : source_color = vec3(0.7, 0.8, 0.5);
uniform vec3 side_color : source_color = vec3(0.6, 0.7, 0.45);
uniform vec3 line_color : source_color = vec3(0.3, 0.32, 0.3);
uniform float line_w = 0.012;
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;
uniform float shadow_depth = 0.75;

varying vec3 wpos;

void vertex() {
	VERTEX += NORMAL * (lift + thick * layer);
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

vec3 cell_point(vec3 c) {
	return vec3(look_hash(c), look_hash(c + vec3(19.1, 7.3, 3.7)), look_hash(c + vec3(5.9, 31.7, 13.3))) * 0.8 + 0.1;
}

bool mossy(vec3 world) {
	vec3 q = world * scale;
	float nz = look_noise(q) * 0.65 + look_noise(q * 2.7 + vec3(11.0)) * 0.35;
	float near_floor = 1.0 - smoothstep(0.0, creep, world.y - floor_y);
	return nz + amount + creep_bonus * near_floor > threshold;
}

void fragment() {
	vec3 x = wpos / cell;
	vec3 n = floor(x);
	vec3 f = x - n;
	vec3 mg, mr;
	float md = 8.0;
	for (int k = -1; k <= 1; k++)
	for (int j = -1; j <= 1; j++)
	for (int i = -1; i <= 1; i++) {
		vec3 g = vec3(float(i), float(j), float(k));
		vec3 r = g + cell_point(n + g) - f;
		float d = dot(r, r);
		if (d < md) { md = d; mr = r; mg = g; }
	}
	if (!mossy((n + mg + cell_point(n + mg)) * cell)) {
		discard;
	}
	vec3 c = side_color;
	if (layer >= 0.999) {
		c = top_color;
	}
	if (layer >= 0.999 && line_w > 0.0) {
		// distance to the nearest border with a cell that isn't moss
		float edge = 8.0;
		for (int k = -2; k <= 2; k++)
		for (int j = -2; j <= 2; j++)
		for (int i = -2; i <= 2; i++) {
			vec3 g = mg + vec3(float(i), float(j), float(k));
			vec3 r = g + cell_point(n + g) - f;
			if (dot(mr - r, mr - r) > 1e-5 && !mossy((n + g + cell_point(n + g)) * cell)) {
				edge = min(edge, dot(0.5 * (mr + r), normalize(r - mr)));
			}
		}
		float dm = edge * cell;
		float aa = max(fwidth(dm), 1e-4);
		c = mix(line_color, top_color, smoothstep(line_w - aa, line_w + aa, dm));
	}
	ALBEDO = c;
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
