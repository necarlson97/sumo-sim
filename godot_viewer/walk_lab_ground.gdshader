// The walk lab's floor (walk_lab.gd): the pale clay of the flat stages with a
// metre grid painted on (every fifth line stronger), so walking speed and
// drift read at a glance. The plane follows the camera; the grid stays put in
// the world, and fades out with distance from `centre`.
shader_type spatial;
render_mode specular_disabled, cull_disabled, depth_draw_always, depth_prepass_alpha;   // (in the depth texture: outline_through.gdshader)
#include "res://look.gdshaderinc"

uniform vec3 clay : source_color = vec3(0.84, 0.81, 0.87);
uniform vec3 clay_dark : source_color = vec3(0.81, 0.78, 0.85);
uniform vec3 line_color : source_color = vec3(0.98, 0.97, 0.95);
uniform vec3 shade : source_color = vec3(0.70, 0.68, 0.84);
uniform vec3 fade_to : source_color = vec3(0.95, 0.93, 0.90);
uniform vec2 centre = vec2(0.0);
uniform vec2 fade = vec2(9.0, 26.0);

varying vec3 wpos;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

float grid(vec2 p, float spacing, float half_w) {
	vec2 g = abs(fract(p / spacing + 0.5) - 0.5) * spacing;
	vec2 aa = max(fwidth(p), vec2(1e-4));
	vec2 l = 1.0 - smoothstep(vec2(half_w) - aa, vec2(half_w) + aa, g);
	return max(l.x, l.y);
}

void fragment() {
	vec2 p = wpos.xz;
	float blot = look_noise(vec3(p * 1.1, 0.5));
	float speck = mix(0.5, look_noise(vec3(p * 70.0, 2.0)), clamp(1.5 - length(fwidth(p * 70.0)), 0.0, 1.0));
	vec3 c = mix(clay, clay_dark, smoothstep(0.35, 0.8, blot) * 0.6);
	c *= 0.965 + 0.07 * speck;
	float line = max(0.55 * grid(p, 1.0, 0.012), grid(p, 5.0, 0.03));
	c = mix(c, line_color, line * (0.85 + 0.15 * speck));
	// far off, fade out to show the sky itself, so the floor's edge meets
	// the background exactly from any angle
	float f = smoothstep(fade.x, fade.y, length(p - centre));
	ALBEDO = c;
	ALPHA = 1.0 - f;
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, 0.2, 0.9);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * mix(vec3(1.0), shade, s), LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
