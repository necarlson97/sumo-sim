// Far islands on the horizon (parts/far_islands.gd): a panorama band from the
// seeded world map (scripts/far_islands.py) wrapped on a ring far out. The
// band's texels hold (distance share, lit share, distance to the edge, land coverage); the edge
// and the lit / shade split are cut crisp from the bilinear samples, both
// wobbled by low-detail noise. Colour: two flat greens, pulled into the
// horizon's haze in a few flat steps by distance. Unshaded and out of the
// venue's fog, so the farthest land meets the sea's horizon colour exactly.
// The aura over its outline is a next pass, far_islands_aura.gdshader.
shader_type spatial;
render_mode unshaded, fog_disabled, cull_disabled, shadows_disabled;

uniform sampler2D band : filter_linear, repeat_disable;
uniform vec3 lit_color : source_color = vec3(0.62, 0.74, 0.62);
uniform vec3 shade_color : source_color = vec3(0.50, 0.63, 0.56);
uniform vec3 horizon : source_color = vec3(0.88, 0.90, 0.95);
// haze by distance share: x at 0, y at 1, z flat steps between
uniform vec3 haze = vec3(0.45, 0.92, 4.0);
uniform float haze_curve = 0.6;              // < 1: the haze thickens fast near, slow far
uniform vec2 texel = vec2(0.001, 0.02);      // one band texel in uv
uniform vec2 wobble = vec2(0.6, 0.35);       // edge, split: texels of noise wobble
uniform float wobble_freq = 0.012;           // noise cells a texel along the band

#include "res://venues/far_islands.gdshaderinc"

void fragment() {
	vec2 uv = UV;
	float cells = uv.x / texel.x * wobble_freq;
	vec4 s = texture(band, fi_edge_uv(uv, texel, wobble.x, wobble_freq));
	// the edge: alpha scissor with alpha-to-coverage, so the project's MSAA
	// smooths the cut (a discard would leave it aliased: MSAA only sees triangles)
	ALPHA = s.a;
	ALPHA_SCISSOR_THRESHOLD = 0.5;
	ALPHA_ANTIALIASING_EDGE = 0.5;
	ALPHA_TEXTURE_COORDINATE = uv * vec2(textureSize(band, 0));
	float n2 = fi_vnoise(vec2(cells * 1.7, uv.y / texel.y * 0.05 + 21.0));
	vec4 t = texture(band, uv + vec2(n2 * wobble.y * texel.x * 6.0, 0.0));
	bool lit = t.g > 0.5;
	float k = pow(clamp(s.r, 0.0, 1.0), haze_curve);
	k = floor(k * haze.z + 0.5) / haze.z;      // flat steps, no blur
	float h = mix(haze.x, haze.y, k);
	vec3 c = lit ? lit_color : shade_color;
	ALBEDO = mix(c, horizon, h);
}
