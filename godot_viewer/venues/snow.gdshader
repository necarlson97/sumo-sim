// Snow (venues/parts/summit.gd, pagoda.gd's caps; Cyclone Hall): flat two-tone
// toon in a bluish white, shade a cooler blue, with wind-laid drifts as faint
// flat bands and crisp glitter. Glitter: grains on a world-space grid, each a
// facet turned its own way; a grain glints when the half-way vector between
// the sun (`sun_dir`) and the eye lines up with its facet (`glint_cone`), so as
// the camera moves, different grains flash on and off; a still camera sees a
// still pattern. Facets turn every which way (`glint_tilt`), so glints show
// all over the snow, not only toward the sun. A glint is a small crisp dot in
// one of four colours (`glint_a`..`glint_d`; white for now), some of them a
// little four-pointed star. The grid's
// cell is picked per pixel from sizes a factor 4 apart, so glints stay a pixel
// or two across at every distance. Only lit snow glints (light() takes the
// colour back out in shadow). On steep faces (`rock_slope`) rock shows through;
// below `cloud_y` (a wobbly crisp line) the surface is cut away: the summit
// sinks into the sky's sea of cloud (summit_sky.gdshader) behind it.
shader_type spatial;
render_mode specular_disabled, cull_back;
#include "res://look.gdshaderinc"

uniform vec3 snow : source_color = vec3(0.95, 0.97, 1.0);
uniform vec3 snow_shade : source_color = vec3(0.80, 0.86, 0.95);
uniform vec3 rock : source_color = vec3(0.7, 0.72, 0.75);
uniform vec3 rock_shade : source_color = vec3(0.6, 0.62, 0.68);
uniform float softness = 0.06;
uniform float shadow_depth = 0.9;
// glitter
uniform float glint = 1.0;                // 0: none
uniform vec3 sun_dir = vec3(0.0, 0.5, -0.8);
uniform vec3 glint_a : source_color = vec3(0.75, 0.9, 1.0);
uniform vec3 glint_b : source_color = vec3(1.0, 0.8, 0.9);
uniform vec3 glint_c : source_color = vec3(0.8, 1.0, 0.85);
uniform vec3 glint_d : source_color = vec3(1.0, 0.95, 0.75);
uniform float glint_share = 0.5;          // of cells that hold a grain
uniform float glint_cone = 0.975;         // cos of how far a facet may be off the half vector
uniform float glint_tilt = 2.5;           // how far facets turn from the surface's normal
uniform float glint_cell_px = 9.0;        // a cell about this many pixels across
uniform float glint_r = 0.13;             // grain radius, a share of the cell
uniform float glint_star = 0.35;          // share of glints drawn as a four-pointed star
uniform float glint_far = 70.0;           // m: gone by here
// drifts
uniform float drift = 0.025;              // light / dark step of the wind bands
uniform vec2 drift_dir = vec2(0.96, 0.28);
uniform float drift_scale = 0.35;         // per metre along the wind
// rock
uniform float rock_slope = 0.55;          // normal.y below which rock shows
uniform float rock_noise = 0.25;
// cloud cut
uniform float cloud_y = -1e9;
uniform float cloud_wobble = 40.0;        // m
uniform float cloud_cell = 220.0;         // m

varying vec3 wpos;
varying vec3 wnorm;
varying float rockv;                      // 1 rock, 0 snow
varying float glintv;                     // how much of the pixel is a lit glint

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	wnorm = normalize(mat3(MODEL_MATRIX) * NORMAL);
}

// one grid level of grains at p (cell c, pixel px m): x cover, y colour pick
// (0..1), z whether it lines up with the half vector hv
vec3 grains(vec2 p, float c, float px, float sd, vec3 hv) {
	vec2 g = p / c;
	vec2 id = floor(g);
	vec2 f = fract(g) - 0.5;
	float a = look_hash(vec3(id, sd));
	float b = look_hash(vec3(id, sd + 7.7));
	float e = look_hash(vec3(id.yx, sd + 2.3));
	float k = look_hash(vec3(id.yx, sd + 5.1));
	vec2 at = (vec2(b, e) - 0.5) * (1.0 - 4.0 * glint_r);
	vec2 q = (f - at) * c;
	float r = max(glint_r * c * (0.6 + 0.6 * k), px * 0.8);
	float d = length(q);
	if (k > 1.0 - glint_star) {
		// a little star: two thin crossed diamonds, twice as long
		vec2 aq = abs(q);
		float arm = min(aq.x + aq.y * 5.0, aq.y + aq.x * 5.0) / 2.2;
		d = min(d * 1.4, arm);
	}
	float cov = clamp((r - d) / px + 0.5, 0.0, 1.0) * step(a, glint_share);
	vec3 n = normalize(vec3((b - 0.5) * 2.0 * glint_tilt, 1.0, (k - 0.5) * 2.0 * glint_tilt) + vec3(sin(a * 40.0), 0.0, cos(a * 40.0)) * glint_tilt * 0.5);
	float on = step(glint_cone, dot(n, hv));
	return vec3(cov, fract(a * 13.7), on);
}

void fragment() {
	// cut where the cloud is
	float wob = (look_noise(vec3(wpos.xz / cloud_cell, 1.0)) - 0.5) * 2.0 * cloud_wobble;
	if (wpos.y < cloud_y + wob) {
		discard;
	}
	float up = wnorm.y;
	float rn = look_noise(vec3(wpos * 0.08)) * 0.7 + look_noise(vec3(wpos * 0.31 + 5.0)) * 0.3;
	float is_rock = step(up + (rn - 0.5) * 2.0 * rock_noise, rock_slope);
	// wind bands across the snow
	vec3 cam = (INV_VIEW_MATRIX * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
	float along = dot(wpos.xz, normalize(drift_dir)) * drift_scale;
	float across = dot(wpos.xz, vec2(-drift_dir.y, drift_dir.x)) * 0.15;
	float band = look_noise(vec3(along, across, 7.0));
	float fw = max(fwidth(band), 1e-4);
	float bands = smoothstep(0.62 - fw, 0.62 + fw, band) - smoothstep(0.32 + fw, 0.32 - fw, band) * 0.6;
	float dist = length(wpos - cam);
	float far_k = clamp(1.0 - dist / 80.0, 0.0, 1.0);
	vec3 c = snow * (1.0 + drift * bands * far_k);
	c = mix(c, rock, is_rock);
	rockv = is_rock;
	// glitter: the grid level whose cell is about glint_cell_px pixels
	float px = max(length(fwidth(wpos)), 1e-5);
	float lv = log2(max(px * glint_cell_px / 0.012, 1.0)) * 0.5;      // cells 1.2 cm, x4 a level
	float l0 = floor(lv + 0.5);
	vec2 p = wpos.xz + vec2(0.0, wpos.y);
	vec3 hv = normalize(normalize(sun_dir) + normalize(cam - wpos));
	vec3 g = grains(p, 0.012 * pow(4.0, l0), px, l0 * 13.0, hv);
	float keep = glint * (1.0 - smoothstep(glint_far * 0.6, glint_far, dist)) * (1.0 - is_rock) * step(0.5, up);
	glintv = g.x * g.z * keep;
	vec3 tint = g.y < 0.25 ? glint_a : (g.y < 0.5 ? glint_b : (g.y < 0.75 ? glint_c : glint_d));
	ALBEDO = mix(c, tint, glintv);
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 shade_col = mix(snow_shade / max(snow, vec3(1e-3)), rock_shade / max(rock, vec3(1e-3)), rockv);
	// a glint only in sunlight: in shade it goes back to the snow's own shade
	shade_col = mix(shade_col, snow_shade / max(ALBEDO, vec3(1e-3)), glintv * (LIGHT_IS_DIRECTIONAL ? 1.0 : 0.0));
	vec3 lit = LIGHT_COLOR / PI * mix(vec3(1.0), shade_col, s);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * lit, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
