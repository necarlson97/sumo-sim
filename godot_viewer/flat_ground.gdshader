// The flat floor of the early stages (flat_ground.gd): the same pale floor as
// round the dohyo, fading out into the background, with the dohyo's markings
// painted in white: the two starting lines (shikiri-sen, as in dohyo.gdshader)
// and dotted lines along the middle of the ring of bales and of the square of
// bales at the top's edge, each dot as wide as the starting lines.
shader_type spatial;
render_mode specular_disabled, cull_disabled, depth_draw_always, depth_prepass_alpha;   // (in the depth texture: outline_through.gdshader)
#include "res://look.gdshaderinc"

uniform vec3 clay : source_color = vec3(0.84, 0.81, 0.87);
uniform vec3 clay_dark : source_color = vec3(0.81, 0.78, 0.85);
uniform vec3 line_color : source_color = vec3(0.98, 0.97, 0.95);
uniform vec3 shade : source_color = vec3(0.70, 0.68, 0.84);
uniform vec3 fade_to : source_color = vec3(0.95, 0.93, 0.90);
uniform float ring_radius = 2.275;   // inner edge of the ring of bales
uniform float bale = 0.08;           // bale radius: the dots run along the bales' middle
uniform float edge = 3.1;            // half-width of the square of edge bales
uniform float line_x = 0.85;
uniform float line_half = 0.035;     // half the width of every line (the dots' radius)
uniform float dot_gap = 0.2;         // m between dot centres, roughly
uniform vec2 fade = vec2(7.0, 16.0);

varying vec3 wpos;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

// 1 within line_half of a line's middle (`d` metres away), antialiased
float ink(float d, float aa) {
	return 1.0 - smoothstep(line_half - aa, line_half + aa, d);
}

void fragment() {
	vec2 p = wpos.xz;
	float r = length(p);
	float aa = max(length(fwidth(p)), 1e-4);
	float blot = look_noise(vec3(p * 1.1, 0.5));
	// fine speckle, faded out where it would shimmer (far away / grazing)
	float speck = mix(0.5, look_noise(vec3(p * 70.0, 2.0)), clamp(1.5 - length(fwidth(p * 70.0)), 0.0, 1.0));
	vec3 c = mix(clay, clay_dark, smoothstep(0.35, 0.8, blot) * 0.6);
	c *= 0.965 + 0.07 * speck;

	vec2 q = abs(p);
	// shikiri-sen: two short white lines across the middle
	float line = (1.0 - smoothstep(0.03, 0.04, abs(q.x - line_x))) * (1.0 - smoothstep(0.42, 0.45, q.y));
	// the ring: a whole number of dots round the circle
	float rc = ring_radius + bale;
	float step_a = TAU / max(round(TAU * rc / dot_gap), 8.0);
	float a = round(atan(p.y, p.x) / step_a) * step_a;
	line = max(line, ink(length(p - rc * vec2(cos(a), sin(a))), aa));
	// the square: dots evenly along each side, one on each corner
	float s = edge / max(round(edge / dot_gap), 1.0);
	float d1 = length(vec2(q.x - edge, q.y - clamp(round(q.y / s) * s, 0.0, edge)));
	float d2 = length(vec2(q.y - edge, q.x - clamp(round(q.x / s) * s, 0.0, edge)));
	line = max(line, ink(min(d1, d2), aa));
	c = mix(c, line_color, line * (0.85 + 0.15 * speck));

	// far off, fade out to show the sky itself, so the floor's edge meets
	// the background exactly from any angle
	float f = smoothstep(fade.x, fade.y, r);
	ALBEDO = c;
	ALPHA = 1.0 - f;
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, 0.2, 0.9);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * mix(vec3(1.0), shade, s), LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
