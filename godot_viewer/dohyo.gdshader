// The dohyo and the floor around it. Light gray clay with soft blotches and fine
// speckle; a band of brushed sand (janome) just outside the bales; the two white
// starting lines (shikiri-sen). The floor mode fades out into the background.
shader_type spatial;
render_mode specular_disabled, cull_disabled, depth_draw_always;
#include "res://look.gdshaderinc"

uniform vec3 clay : source_color = vec3(0.80, 0.79, 0.77);
uniform vec3 clay_dark : source_color = vec3(0.73, 0.72, 0.71);
uniform vec3 sand : source_color = vec3(0.87, 0.85, 0.81);
uniform vec3 line_color : source_color = vec3(0.98, 0.97, 0.95);
uniform vec3 shade : source_color = vec3(0.70, 0.68, 0.84);
uniform vec3 fade_to : source_color = vec3(0.95, 0.93, 0.90);
uniform float ring_radius = 2.275;
uniform float bale = 0.08;
uniform float line_x = 0.85;
uniform bool is_floor = false;
uniform vec2 fade = vec2(7.0, 16.0);

// crisp clay detail between the big blotches and the speckle (all flat steps
// with noisy edges, no blur): tamped patches, grit, and a few pebbles
uniform float patch_scale = 3.2;     // per metre; patches ~20 cm
uniform float patch_contrast = 0.045;
uniform float grit_cell = 0.018;     // m; one grain at most per cell
uniform float grit_density = 0.45;
uniform float grit_contrast = 0.07;
uniform float pebble_cell = 0.07;
uniform float pebble_density = 0.12;
uniform float pebble_contrast = 0.09;

// floor only: clay spilled round the mound's foot (see fragment)
uniform vec3 mound_clay : source_color = vec3(0.80, 0.79, 0.77);
uniform vec3 mound_clay_dark : source_color = vec3(0.73, 0.72, 0.71);
uniform float base_half = 4.0;       // the mound's foot, half its side (m)
uniform float spill_width = 0.16;    // m past the foot the skirt's lobes reach
uniform float spill_scale = 2.2;     // per metre; lobes ~40 cm apart
uniform float spill_reach = 0.6;     // m past the foot the last clods lie
uniform float clod_cell = 0.06;
uniform float clod_density = 0.5;

varying vec3 wpos;

// distance outside the mound's square foot, corners rounded
float spill_dist(vec2 p) {
	vec2 q = abs(p) - vec2(base_half);
	return length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0);
}

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

// 1 above `edge`, 0 below, antialiased over one pixel
float aa_step(float edge, float x) {
	float w = max(fwidth(x), 1e-5);
	return smoothstep(edge - w, edge + w, x);
}

// Hard-edged grains on a grid: at most one per cell, a slightly squashed disc
// kept inside its cell. Returns coverage (0..1); `tone` is -1 (dark) or +1
// (light) for the grain. Fades to 0 once cells shrink under ~2 pixels.
float grains(vec2 p, float cell, float density, float seed, out float tone) {
	vec2 g = p / cell;
	vec2 id = floor(g);
	vec2 f = fract(g) - 0.5;
	float h0 = look_hash(vec3(id, seed));
	float h1 = look_hash(vec3(id, seed + 17.3));
	float h2 = look_hash(vec3(id.yx, seed + 5.9));
	float h3 = look_hash(vec3(id.yx, seed + 41.1));
	float rad = mix(0.14, 0.32, h1 * h1);
	vec2 c = (vec2(h2, h3) - 0.5) * (1.0 - 2.0 * rad);
	float a = h2 * 6.2832;
	vec2 d = mat2(vec2(cos(a), sin(a)), vec2(-sin(a), cos(a))) * (f - c);
	d.y *= mix(1.0, 1.6, h3);
	// a wobbly rim, so they read as bits of stone, not dots
	float rim = rad * (1.0 + 0.25 * (look_noise(vec3(g * 3.0, seed)) - 0.5));
	float m = 1.0 - aa_step(rim, length(d));
	tone = h1 > 0.7 ? 1.0 : -1.0;
	float px = length(fwidth(g));
	return m * step(h0, density) * clamp(2.0 - 3.0 * px, 0.0, 1.0);
}

void fragment() {
	vec2 p = wpos.xz;
	float r = length(p);
	float blot = look_noise(vec3(p * 1.1, 0.5));
	// fine speckle, faded out where it would shimmer (far away / grazing)
	float speck = mix(0.5, look_noise(vec3(p * 70.0, 2.0)), clamp(1.5 - length(fwidth(p * 70.0)), 0.0, 1.0));
	float f = 0.0;
	float tone_mix = smoothstep(0.35, 0.8, blot) * 0.6;
	// the detail every clay shares, as one multiplier on the base colour
	// tamped patches: two octaves cut into flat light / dark steps
	float mott = look_noise(vec3(p * patch_scale, 1.3)) * 0.65 + look_noise(vec3(p * patch_scale * 3.1, 3.7)) * 0.35;
	float detail = 1.0 + patch_contrast * (aa_step(0.62, mott) - aa_step(mott, 0.36) * 0.8);
	detail *= 0.965 + 0.07 * speck;
	float tone;
	float grit = grains(p, grit_cell, grit_density, 11.0, tone);
	detail *= 1.0 + grit * grit_contrast * (tone > 0.0 ? 0.6 : -1.0);
	float peb = grains(p, pebble_cell, pebble_density, 29.0, tone);
	detail *= 1.0 + peb * pebble_contrast * (tone > 0.0 ? 0.5 : -1.0);
	vec3 c = mix(clay, clay_dark, tone_mix) * detail;
	if (is_floor) {
		// clay spilled off the mound: a skirt round its foot with a blotchy
		// crisp edge, and loose clods scattered past it, in the mound's colours
		float d = spill_dist(p);
		if (d < spill_reach) {
			float lobes = look_noise(vec3(p * spill_scale, 7.0)) * 0.75 + look_noise(vec3(p * spill_scale * 2.7, 9.0)) * 0.25;
			float skirt = 1.0 - aa_step(spill_width * (lobes * 1.6 - 0.35), d);
			float clods = 0.0;
			for (int k = 0; k < 2; k++) {
				float cell = k == 0 ? clod_cell : clod_cell * 2.2;
				float dc = spill_dist((floor(p / cell) + 0.5) * cell);   // same for the whole clod
				float dens = clod_density * (k == 0 ? 1.0 : 0.5) * (1.0 - smoothstep(0.0, spill_reach, dc));
				clods = max(clods, grains(p, cell, dens, 53.0 + float(k) * 19.0, tone));
			}
			// matches the mound's own radial gradient where it ends (0.96)
			vec3 spill = mix(mound_clay, mound_clay_dark, tone_mix) * detail * 0.96;
			c = mix(c, spill, max(skirt, clods));
		}
		// far off, fade out to show the sky itself, so the floor's edge meets
		// the background exactly from any angle
		f = smoothstep(fade.x, fade.y, r);
	} else {
		// janome: smoother, lighter sand outside the bales
		float j0 = ring_radius + 2.0 * bale;
		float janome = smoothstep(j0, j0 + 0.03, r) * (1.0 - smoothstep(j0 + 0.30, j0 + 0.36, r));
		c = mix(c, sand * (0.985 + 0.03 * speck), janome * 0.85);
		// shikiri-sen: two short white lines across the middle
		vec2 q = abs(p);
		float line = (1.0 - smoothstep(0.03, 0.04, abs(q.x - line_x))) * (1.0 - smoothstep(0.42, 0.45, q.y));
		c = mix(c, line_color, line * (0.85 + 0.15 * speck));
		// soft radial gradient, lighter in the middle
		c *= mix(1.03, 0.96, smoothstep(0.0, ring_radius + 1.2, r));
	}
	ALBEDO = c;
	ALPHA = 1.0 - f;
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, 0.2, 0.9);
	DIFFUSE_LIGHT += look_reach(ATTENUATION, LIGHT_IS_DIRECTIONAL) * LIGHT_COLOR / PI * mix(vec3(1.0), shade, s);
}
