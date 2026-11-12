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

varying vec3 wpos;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec2 p = wpos.xz;
	float r = length(p);
	float blot = look_noise(vec3(p * 1.1, 0.5));
	// fine speckle, faded out where it would shimmer (far away / grazing)
	float speck = mix(0.5, look_noise(vec3(p * 70.0, 2.0)), clamp(1.5 - length(fwidth(p * 70.0)), 0.0, 1.0));
	float f = 0.0;
	vec3 c = mix(clay, clay_dark, smoothstep(0.35, 0.8, blot) * 0.6);
	c *= 0.965 + 0.07 * speck;
	if (is_floor) {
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
	DIFFUSE_LIGHT += LIGHT_COLOR / PI * mix(vec3(1.0), shade, s);
}
