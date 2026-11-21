// toon.gdshader's look for the crowd's MultiMeshes (crowd.gdshaderinc poses
// each instance; its colours come per instance): flat colour, a soft lit /
// shaded split with cool lilac shade, paper grain stuck to the surface, faint
// hatching in the shade and a pale rim. `part`: 0 the skin surface, 1 the robe.
shader_type spatial;
render_mode specular_disabled;
#include "res://look.gdshaderinc"
#include "res://crowd.gdshaderinc"

uniform int part = 1;
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;
uniform float shadow_depth = 0.75;
uniform float grain = 0.03;
uniform float hatch = 0.06;
uniform float rim = 0.12;

varying vec3 obj_pos;
varying vec3 tint;

void vertex() {
	obj_pos = VERTEX;
	crowd_pose(VERTEX, NORMAL, INSTANCE_CUSTOM, UV2, INSTANCE_ID);
	tint = crowd_unpack(part == 0 ? INSTANCE_CUSTOM.w : INSTANCE_CUSTOM.z);
	if (crowd_hidden(MODEL_MATRIX[3].xyz)) {
		VERTEX = vec3(0.0);
	}
}

void fragment() {
	vec3 base = pow(tint, vec3(2.2));     // packed as sRGB; source_color uniforms arrive linear
	float n = look_noise(obj_pos * 90.0) * 0.6 + look_noise(obj_pos * 14.0) * 0.4;
	vec3 c = base * (1.0 + grain * (n - 0.5) * 2.0);
	ALBEDO = c;
	ROUGHNESS = 1.0;
	float fres = pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 3.0);
	EMISSION = mix(c, vec3(1.0), 0.5) * fres * rim;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s) * (1.0 - hatch * s * look_hatch(FRAGCOORD.xy));
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
