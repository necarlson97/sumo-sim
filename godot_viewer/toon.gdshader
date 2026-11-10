// Wrestler bodies: flat colour with a soft lit / shaded split, shadows tinted a
// light cool lilac instead of darkened, fine paper grain stuck to the surface,
// faint hatching in the shade and a pale rim that lifts the silhouette.
shader_type spatial;
render_mode specular_disabled;
#include "res://look.gdshaderinc"

uniform vec3 albedo : source_color = vec3(0.8);
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;
uniform float shadow_depth = 0.75;
uniform float grain = 0.03;
uniform float hatch = 0.06;
instance uniform float hatch_px = 1.0;   // render pixels per screen pixel (portraits render supersampled)
uniform float rim = 0.12;

varying vec3 obj_pos;

void vertex() {
	obj_pos = VERTEX;
}

void fragment() {
	float n = look_noise(obj_pos * 90.0) * 0.6 + look_noise(obj_pos * 14.0) * 0.4;
	vec3 c = albedo * (1.0 + grain * (n - 0.5) * 2.0);
	ALBEDO = c;
	ROUGHNESS = 1.0;
	float fres = pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 3.0);
	EMISSION = mix(c, vec3(1.0), 0.5) * fres * rim;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s) * (1.0 - hatch * s * look_hatch(FRAGCOORD.xy / hatch_px));
	DIFFUSE_LIGHT += LIGHT_COLOR / PI * k;
}
