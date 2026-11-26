// The ground under the grass (venues/parts/grass.gd): a flat sheet just over the
// floor in the blades' root colour, so the gaps in the carpet read as depth
// rather than the pale floor. It is cut away wherever something stands on the
// ground (the part's mask, read with linear filtering so its edge follows the
// cross-sections smoothly), inside `bare` (the square kept clear round the
// mound) and past `outer` (or outside `rect`, a patch's). Shaded as the blades are.
shader_type spatial;
render_mode specular_disabled;
#include "res://look.gdshaderinc"

uniform sampler2D mask : filter_linear, repeat_disable;
uniform vec3 color : source_color = vec3(0.45, 0.5, 0.38);
uniform vec3 shade : source_color = vec3(0.74, 0.72, 0.86);
uniform float outer = 22.0;
uniform float inner = 0.0;          // grass.gd `inner`: no sheet inside it
uniform float sheet_outer = 0.0;    // grass.gd `sheet_outer`: the sheet runs on to here (unmasked past `outer`)
uniform float bare = 4.05;
uniform float grain = 0.03;
uniform vec4 rect = vec4(0.0);    // a patch (grass.gd `rect`): min x, min z, max x, max z; zero: none

varying vec3 lpos;
varying vec3 wpos;

void vertex() {
	lpos = VERTEX;
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec2 p = lpos.xz;
	float r = length(p);
	if (r > max(outer, sheet_outer) || r < inner || max(abs(p.x), abs(p.y)) < bare) {
		discard;
	}
	if (rect.z > rect.x && (p.x < rect.x || p.x > rect.z || p.y < rect.y || p.y > rect.w)) {
		discard;
	}
	float m = max(abs(p.x), abs(p.y)) < outer ? texture(mask, (p + outer) / (2.0 * outer)).r : 0.0;
	if (m > 0.5 / 255.0) {
		discard;
	}
	float n = look_noise(wpos * 9.0) * 0.6 + look_noise(wpos * 1.7) * 0.4;
	ALBEDO = color * (1.0 + grain * (n - 0.5) * 2.0);
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, 0.1, 0.75);
	vec3 k = mix(vec3(1.0), shade, s);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
