// Old stone in the toon look (venues/forest_kit.gd stone_mat(): Sunstone Hall's
// tiers, walls, paving, ruins and tōrō). Flat colour with the soft lit / shaded
// split (look.gdshaderinc, as toon.gdshader); with `cobble` > 0 a world-space 3D
// Voronoi of stones `cobble` m across (squashed by `cobble_squash`, so they lie
// wider than tall) cut by crisp, even joints in `joint_color`, each stone a touch
// lighter or darker (`vary`). Moss (moss.gdshaderinc) covers what faces up and
// creeps up from the floor in crisp-edged patches, two flat tones (the plush
// middle of a patch `moss_light`), and settles in the joints first.
shader_type spatial;
render_mode specular_disabled;
#include "res://look.gdshaderinc"
#include "res://venues/moss.gdshaderinc"

uniform vec3 albedo : source_color = vec3(0.85, 0.84, 0.8);
uniform vec3 joint_color : source_color = vec3(0.7, 0.7, 0.66);
uniform vec3 moss : source_color = vec3(0.6, 0.72, 0.45);
uniform vec3 moss_light : source_color = vec3(0.68, 0.8, 0.52);
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;
uniform float shadow_depth = 0.75;
uniform float cobble = 0.0;           // m across a cobble (0: one smooth stone)
uniform vec3 cobble_squash = vec3(1.0, 1.6, 1.0);   // the cells are this much shorter along each axis
uniform float joint_w = 0.018;        // m: a joint's width
uniform float vary = 0.035;           // each stone's lightness, give or take
uniform float moss_joint = 0.35;      // added to the moss score in the joints
uniform float moss_paint = 1.0;      // how much of the painted moss shows (moss.gd's carpets turn it off under them)
uniform float plush = 0.22;           // score past 1 where the patch's lighter middle starts
uniform float grain = 0.035;
uniform bool color_vary = false;      // COLOR.r (0..1) shifts the lightness by `vary` (a mesh of many stones: paving.gd)

varying vec3 wpos;
varying vec3 wnor;
varying float own;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	wnor = normalize(mat3(MODEL_MATRIX) * NORMAL);
	own = color_vary ? (COLOR.r - 0.5) * 2.0 * vary : 0.0;
}

vec3 cell_point(vec3 c) {
	return vec3(look_hash(c), look_hash(c + vec3(19.1, 7.3, 3.7)), look_hash(c + vec3(5.9, 31.7, 13.3))) * 0.8 + 0.1;
}

// distance (cell units) to the nearest border between cells, and the cell's id
vec2 voronoi_edge(vec3 x) {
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
	md = 8.0;
	for (int k = -2; k <= 2; k++)
	for (int j = -2; j <= 2; j++)
	for (int i = -2; i <= 2; i++) {
		vec3 g = mg + vec3(float(i), float(j), float(k));
		vec3 r = g + cell_point(n + g) - f;
		if (dot(mr - r, mr - r) > 1e-5) {
			md = min(md, dot(0.5 * (mr + r), normalize(r - mr)));
		}
	}
	return vec2(md, look_hash(n + mg + vec3(3.1)));
}

void fragment() {
	vec3 c = albedo * (1.0 + own);
	float joint = 0.0;
	if (cobble > 0.0) {
		vec3 q = wpos * cobble_squash / cobble;
		vec2 e = voronoi_edge(q);
		float d = e.x * cobble / max(cobble_squash.y, 1.0);     // ~ m to the joint
		float aa = max(fwidth(d), 1e-4);
		joint = 1.0 - smoothstep(joint_w * 0.5 - aa, joint_w * 0.5 + aa, d);
		c = albedo * (1.0 + vary * (e.y - 0.5) * 2.0);
		c = mix(c, joint_color, joint);
	}
	float s = moss_score(wpos, wnor, joint * moss_joint);
	float aa = max(fwidth(s), 1e-4);
	vec3 mc = mix(moss, moss_light, smoothstep(1.0 + plush - aa, 1.0 + plush + aa, s));
	c = mix(c, mc, smoothstep(1.0 - aa, 1.0 + aa, s) * moss_paint);
	float n = look_noise(wpos * 60.0) * 0.6 + look_noise(wpos * 9.0) * 0.4;
	ALBEDO = c * (1.0 + grain * (n - 0.5) * 2.0);
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
