// The kesho-mawashi's apron (kesho_mawashi.gd): toon.gdshader's look, with the
// apron's colours painted by UV. UV.y runs 0 (top edge) .. 1 (hem). From the top
// down: the part above and including the belt (with the stable's icon) and the
// hem band in the mawashi's colour, the middle in the robe colour with the
// shikona in ink, and a fringe
// along the hem. Vertex COLOR.r is 1 on the front face, 0 on the back / edges.
shader_type spatial;
render_mode specular_disabled, cull_disabled;
#define LOOK_GRADIENT
#include "res://look.gdshaderinc"

uniform vec3 belt : source_color = vec3(0.3, 0.3, 0.6);
uniform vec3 robe : source_color = vec3(0.6, 0.3, 0.3);
uniform vec3 ink : source_color = vec3(1.0);
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float belt_end = 0.25;       // UV.y where the belt's lower edge is
uniform float hem_start = 0.86;      // UV.y where the hem band begins
uniform float fringe_start = 0.94;   // UV.y where the fringe begins
uniform float fringe_count = 40.0;   // strands across the hem
uniform sampler2D text : source_color, filter_linear_mipmap, repeat_disable;
uniform vec4 text_rect = vec4(0.1, 0.3, 0.9, 0.8);   // u0, v0, u1, v1 of the text image
uniform sampler2D icon : source_color, filter_linear_mipmap, repeat_disable;   // the stable's (white + alpha)
uniform vec4 icon_rect = vec4(0.0);  // u0, v0, u1, v1 on the top section; zero size: none
uniform vec3 icon_ink : source_color = vec3(1.0);
uniform float softness = 0.10;
uniform float shadow_depth = 0.75;
uniform float grain = 0.03;
uniform float hatch = 0.06;
uniform float rim = 0.12;

varying vec3 obj_pos;
varying float front;

void vertex() {
	obj_pos = VERTEX;
	front = COLOR.r;
}

void fragment() {
	vec2 uv = UV;
	vec3 c = belt;
	if (front > 0.5) {
		float edge = 0.006;
		if (uv.y < belt_end && icon_rect.z > icon_rect.x) {
			vec2 t = (uv - icon_rect.xy) / (icon_rect.zw - icon_rect.xy);
			if (t.x >= 0.0 && t.x <= 1.0 && t.y >= 0.0 && t.y <= 1.0)
				c = mix(c, icon_ink, texture(icon, t).a);
		}
		if (uv.y > belt_end && uv.y < hem_start) {
			c = robe;
			vec2 t = (uv - text_rect.xy) / (text_rect.zw - text_rect.xy);
			if (t.x >= 0.0 && t.x <= 1.0 && t.y >= 0.0 && t.y <= 1.0)
				c = mix(c, ink, texture(text, t).a);
		}
		// thin dark seams where the colours meet, and along the belt's top
		float seam = min(abs(uv.y - belt_end), abs(uv.y - hem_start));
		c = mix(c * 0.72, c, smoothstep(0.0, edge, seam));
		if (uv.y > fringe_start) {
			float s = fract(uv.x * fringe_count);
			float strand = smoothstep(0.0, 0.18, s) * smoothstep(1.0, 0.82, s);
			c *= mix(0.68, 1.06, strand);
		}
	}
	float n = look_noise(obj_pos * 90.0) * 0.6 + look_noise(obj_pos * 14.0) * 0.4;
	c *= 1.0 + grain * (n - 0.5) * 2.0;
	LOOK_GRADIENT_APPLY(c);
	ALBEDO = c;
	ROUGHNESS = 1.0;
	float fres = pow(1.0 - clamp(abs(dot(NORMAL, VIEW)), 0.0, 1.0), 3.0);
	EMISSION = mix(c, vec3(1.0), 0.5) * fres * rim;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s) * (1.0 - hatch * s * look_hatch(FRAGCOORD.xy));
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
