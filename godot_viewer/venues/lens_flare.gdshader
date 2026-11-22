// A lens flare (venues/parts/lens_flare.gd; Cyclone Hall): octagonal ghosts,
// the aperture's shape, laid along the line from the sun's spot on the screen
// through the screen's centre (and past it), near-white with faint tints,
// crisp-edged (antialiased over a pixel, never blurred), some filled, some
// rings. Drawn last, over everything, by a quad covering the screen. It shows
// while the sun is on or near the screen and isn't hidden: the depth texture
// at a few spots round the sun's disc says how much of it is open sky
// (reversed Z: the sky is at depth 0), and the ghosts fade with that.
shader_type spatial;
render_mode unshaded, depth_test_disabled, depth_draw_never, cull_disabled, blend_mix, fog_disabled, shadows_disabled;

const int MAX_GHOSTS = 10;

uniform vec3 sun_dir = vec3(0.0, 0.3, -1.0);
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;
uniform vec4 ghosts[MAX_GHOSTS];       // position along sun -> centre (0 the sun, 1 the centre), radius (screen heights), ring width (0 filled), opacity
uniform vec3 tints[MAX_GHOSTS];        // colour each (linear)
uniform int ghost_n = 0;
uniform float strength = 1.0;
uniform float turn = 0.2;              // rad the octagons are turned (the aperture's blades)
uniform float sun_probe = 0.006;       // screen heights round the sun the depth is read at
uniform vec2 edge_fade = vec2(0.95, 1.35);   // ndc: the sun this far off the middle .. gone

varying vec2 ndc;

void vertex() {
	ndc = VERTEX.xy * 2.0;          // (the quad is 1 x 1)
	POSITION = vec4(ndc, 1.0, 1.0);
}

float octagon(vec2 p, float r) {
	float c = cos(turn);
	float s = sin(turn);
	vec2 q = abs(vec2(c * p.x - s * p.y, s * p.x + c * p.y));
	return max(max(q.x, q.y), (q.x + q.y) * 0.70710678) - r;
}

void fragment() {
	vec4 cs = PROJECTION_MATRIX * (VIEW_MATRIX * vec4(normalize(sun_dir), 0.0));
	if (cs.w <= 1e-4 || ghost_n == 0) {
		discard;
	}
	vec2 sun = cs.xy / cs.w;
	float on = 1.0 - smoothstep(edge_fade.x, edge_fade.y, max(abs(sun.x), abs(sun.y)));
	// how much of the sun is open sky
	float aspect = VIEWPORT_SIZE.x / VIEWPORT_SIZE.y;
	float open = 0.0;
	for (int k = 0; k < 9; k++) {
		float a = float(k) * 0.785398;
		vec2 o = k == 8 ? vec2(0.0) : vec2(cos(a) / aspect, sin(a)) * sun_probe * 2.0;
		vec2 uv = (sun + o) * 0.5 + 0.5;
		float d = (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) ? 0.0 : texture(depth_tex, uv).r;
		open += d <= 1e-6 ? 1.0 / 9.0 : 0.0;
	}
	float vis = on * open * strength;
	if (vis <= 0.001) {
		discard;
	}
	vec2 p = vec2(ndc.x * aspect, ndc.y) * 0.5;      // screen heights from the centre
	vec2 s = vec2(sun.x * aspect, sun.y) * 0.5;
	float px = 1.0 / VIEWPORT_SIZE.y;
	vec3 col = vec3(0.0);
	float alpha = 0.0;
	for (int i = 0; i < MAX_GHOSTS; i++) {
		if (i >= ghost_n) {
			break;
		}
		vec4 g = ghosts[i];
		vec2 at = s * (1.0 - g.x);
		float d = octagon(p - at, g.y);
		float cov = clamp(0.5 - d / px, 0.0, 1.0);
		if (g.z > 0.0) {
			cov *= clamp(0.5 + (d + g.z) / px, 0.0, 1.0);
		}
		float a = cov * g.w * vis;
		col = col * (1.0 - a) + tints[i] * a;
		alpha = alpha * (1.0 - a) + a;
	}
	if (alpha <= 0.0005) {
		discard;
	}
	ALBEDO = col / alpha;
	ALPHA = alpha;
}
