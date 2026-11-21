// Art laid on a wrestler's skin (the belly button): its texture tinted by
// `albedo`, lit with toon.gdshader's light so it shades and takes cast shadows
// in step with the skin beneath it.
shader_type spatial;
render_mode specular_disabled, cull_disabled, shadows_disabled;
#include "res://look.gdshaderinc"
#include "res://skin.gdshaderinc"   // rides the skin beneath it

uniform sampler2D art : source_color, filter_linear_mipmap_anisotropic;
uniform vec3 albedo : source_color = vec3(0.8);
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float softness = 0.10;        // keep these three in step with toon.gdshader
uniform float shadow_depth = 0.75;
uniform float hatch = 0.06;
instance uniform float hatch_px = 1.0;   // render pixels per screen pixel (portraits render supersampled)

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
}

void fragment() {
	vec4 t = texture(art, UV);
	ALBEDO = t.rgb * albedo;
	ALPHA = t.a;
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s) * (1.0 - hatch * s * look_hatch(FRAGCOORD.xy / hatch_px));
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
