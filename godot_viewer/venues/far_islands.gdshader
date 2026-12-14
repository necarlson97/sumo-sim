// Far islands on the horizon (parts/far_islands.gd): a panorama band from the
// seeded world map (scripts/far_islands.py) wrapped on a ring far out. The
// band's texels hold (distance share, lit share, distance to the edge, land coverage); the edge
// and the lit / shade split are cut crisp from the bilinear samples, both
// wobbled by low-detail noise. Colour: two flat greens, pulled into the
// horizon's haze in a few flat steps by distance. Unshaded and out of the
// venue's fog, so the farthest land meets the sea's horizon colour exactly.
// The aura over its outline is a next pass, far_islands_aura.gdshader.
// Over a sea of cloud (`cloud_on`, the summit scan: Cyclone Hall) each pixel
// knows its height over the cloud (its distance from the band, its elevation
// from where it sits on the ring, the cloud's dip at that distance): the land
// turns green toward its foot in flat steps (`foot_*`, grass lower down) and is
// cut away under a puffy line just over the cloud (`cover`), where the sky's
// cloud sea shows through, so the foot is tucked into the cloud.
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
uniform bool cloud_on = false;
uniform vec2 tan_el = vec2(0.0, -0.1);       // tan of the elevation at the band's top (uv.y 0) and bottom (1)
uniform float reach_m = 260000.0;            // m at distance share 1
uniform float cloud_drop = 2000.0;           // m from the eye down to the cloud's top
uniform float earth_r = 7.45e6;
uniform vec3 foot_lit : source_color = vec3(0.7, 0.82, 0.66);
uniform vec3 foot_shade : source_color = vec3(0.6, 0.72, 0.6);
uniform vec3 foot_height = vec3(500.0, 1000.0, 3.0);  // m over the cloud: all green .. none; flat steps
uniform vec3 cover = vec3(140.0, 260.0, 0.05);       // m over the cloud cut away, and as much again in puffs; puffs a texel

#include "res://venues/far_islands.gdshaderinc"

void fragment() {
	vec2 uv = UV;
	float cells = uv.x / texel.x * wobble_freq;
	vec4 s = texture(band, fi_edge_uv(uv, texel, wobble.x, wobble_freq));
	// the edge: a plain alpha scissor, the aura pass softening the cut. Not
	// alpha-to-coverage (ALPHA_ANTIALIASING_EDGE + ALPHA_TEXTURE_COORDINATE): Godot
	// scales its alpha by the band's mip level, and with ~1 texel a pixel that
	// flipped partway across the screen, leaving the land beyond a fixed angle
	// off-axis half covered (a hard slanted line in the land, the sky showing
	// through; snip 20261214_121218).
	ALPHA = s.a;
	ALPHA_SCISSOR_THRESHOLD = 0.5;
	float n2 = fi_vnoise(vec2(cells * 1.7, uv.y / texel.y * 0.05 + 21.0));
	vec4 t = texture(band, uv + vec2(n2 * wobble.y * texel.x * 6.0, 0.0));
	bool lit = t.g > 0.5;
	float k = pow(clamp(s.r, 0.0, 1.0), haze_curve);
	k = floor(k * haze.z + 0.5) / haze.z;      // flat steps, no blur
	float h = mix(haze.x, haze.y, k);
	vec3 c = lit ? lit_color : shade_color;
	if (cloud_on) {
		float d = max(s.r * reach_m, 1.0);
		float te = mix(tan_el.x, tan_el.y, uv.y);
		float above = d * te + cloud_drop + d * d / (2.0 * earth_r);     // m over the cloud there
		float g = 1.0 - clamp((above - foot_height.x) / max(foot_height.y - foot_height.x, 1.0), 0.0, 1.0);
		g = ceil(g * foot_height.z) / foot_height.z;
		c = mix(c, lit ? foot_lit : foot_shade, g);
		float puff = abs(fi_vnoise(vec2(uv.x / texel.x * cover.z, 5.3))) + 0.5 * abs(fi_vnoise(vec2(uv.x / texel.x * cover.z * 2.7, 8.1)));
		if (above < cover.x + cover.y * puff) {
			ALPHA = 0.0;
		}
	}
	ALBEDO = mix(c, horizon, h);
}
