// Bandage wraps over a hurt joint (wraps.gd): off-white cloth lit like the
// skin (toon.gdshader's light), with the edge of each turn drawn as a thin line.
// The bandage runs round the limb in a helix, one band-width higher per turn, so
// with UV.x around the limb and UV.y along it every layer's edge is a line of
// constant fract(UV.y * turns + UV.x).
shader_type spatial;
render_mode specular_disabled;
#define LOOK_GRADIENT
#include "res://look.gdshaderinc"
#include "res://skin.gdshaderinc"   // rides the skin beneath it

uniform vec3 albedo : source_color = vec3(0.95, 0.93, 0.87);
uniform vec3 line : source_color = vec3(0.895, 0.865, 0.79);   // light beige, a shade under the cloth
uniform float turns = 2.0;              // layers across the band (a loose, coarse spiral: thick wraps)
uniform float line_width = 0.07;        // of one layer
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;          // keep these three in step with toon.gdshader
uniform float shadow_depth = 0.75;
uniform float hatch = 0.06;
uniform float grain = 0.05;
instance uniform float hatch_px = 1.0;

varying vec3 obj_pos;

void vertex() {
	obj_pos = VERTEX;
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
}

void fragment() {
	float f = fract(UV.y * turns + UV.x);
	float d = min(f, 1.0 - f);                       // distance to the nearest layer edge
	float aa = max(fwidth(UV.y * turns + UV.x), 1e-4);
	float on_line = 1.0 - smoothstep(line_width - aa, line_width + aa, d);
	float n = look_noise(obj_pos * 140.0) * 0.6 + look_noise(obj_pos * 30.0) * 0.4;
	vec3 c = mix(albedo, line, on_line) * (1.0 + grain * (n - 0.5) * 2.0);
	LOOK_GRADIENT_APPLY(c);
	ALBEDO = c;
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s) * (1.0 - hatch * s * look_hatch(FRAGCOORD.xy / hatch_px));
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
