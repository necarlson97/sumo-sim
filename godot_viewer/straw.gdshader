// Tawara: rice-straw bales. Beige, fibres running along the bale, darker seams
// between bales and two rope bindings round each one. In `ring` mode the mesh
// is round the ring's centre, cut into `count` bales (seams `phase` of a bale
// off the +x axis); otherwise a capsule cut every
// `bale_length` along its y axis.
shader_type spatial;
render_mode specular_disabled;
#include "res://look.gdshaderinc"

uniform vec3 straw : source_color = vec3(0.89, 0.81, 0.62);
uniform vec3 straw_dark : source_color = vec3(0.76, 0.66, 0.47);
uniform vec3 shade : source_color = vec3(0.80, 0.76, 0.86);
uniform bool ring = true;
uniform float count = 24.0;
uniform float phase = 0.0;
uniform float bale_length = 0.62;

varying vec3 obj_pos;

uniform float band = 0.6;     // how strong the seam and rope bands are (1: straw_dark * 0.92)

void fragment() {
	float along;
	float u;
	vec2 across;
	if (ring) {
		float a = atan(obj_pos.z, obj_pos.x);
		along = a * 2.4;
		u = fract(a / TAU * count + phase);
		across = vec2(length(obj_pos.xz), obj_pos.y);
	} else {
		along = obj_pos.y;
		u = fract(along / bale_length + 0.5);
		across = obj_pos.xz;
	}
	float fibre = look_noise(vec3(along * 4.0, across * 140.0));
	vec3 c = mix(straw_dark, straw, 0.55 + 0.45 * fibre);
	// seam and rope bands: crisp edges, antialiased over a pixel only
	float ds = min(u, 1.0 - u);       // (continuous across u's wrap, so its derivative is sound)
	float aseam = max(fwidth(ds), 1e-5);
	float seam = 1.0 - smoothstep(0.022 - aseam, 0.022 + aseam, ds);
	float dr = min(abs(u - 0.27), abs(u - 0.73));
	float ar = max(fwidth(dr), 1e-5);
	float rope = 1.0 - smoothstep(0.017 - ar, 0.017 + ar, dr);
	c = mix(c, straw_dark * 0.92, max(seam * 0.7, rope * 0.8) * band);
	ALBEDO = c;
	ROUGHNESS = 1.0;
}

void vertex() {
	obj_pos = VERTEX;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, 0.12, 0.6);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * mix(vec3(1.0), shade, s), LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
