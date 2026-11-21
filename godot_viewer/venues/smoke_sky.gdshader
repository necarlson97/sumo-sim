// A smoky sky for an indoor venue (venues/parts/smoke_sky.gd): swirling clouds
// of smoke in three flat, close greys, seen past the walls and through the
// doors. A balatro-style paint swirl: the view direction (3D, so the sphere
// has no seam) twisted about the vertical, then pushed round by `octaves`
// rounds of sine warping, each finer and weaker; two such layers at different
// sizes mixed, the result cut at `split` into three shades with a crisp,
// antialiased edge, and faded into the fog's colour toward the horizon (`fade`)
// so it meets the floor without a line. `now` (the replay clock) turns it, so scrubbing just works.
shader_type sky;

uniform float now = 0.0;
uniform float seed = 0.0;
uniform float swirl_scale = 2.2;          // swirl size: pattern units per unit of view direction
uniform float warp = 0.9;           // how far each round pushes it
uniform int octaves = 5;
uniform float speed = 0.04;         // how fast the warps drift
uniform float twist = 1.4;          // rad of twist about the vertical from horizon to zenith
uniform float spin = 0.01;          // rad/s it turns about the vertical
uniform float layer_mix = 0.35;     // share of the second, finer layer
uniform vec2 split = vec2(0.42, 0.66);   // where the light, mid and dark shades meet
uniform vec3 light : source_color = vec3(0.90);
uniform vec3 mid : source_color = vec3(0.87);
uniform vec3 dark : source_color = vec3(0.84);
uniform vec3 horizon : source_color = vec3(0.9);    // the fog's colour, which the smoke fades into toward the floor
uniform vec2 fade = vec2(0.0, 0.15);     // sin of the elevations it fades over: all fog at .x, all smoke at .y

float swirl(vec3 p, float t) {
	for (int i = 0; i < octaves; i++) {
		float f = float(i) + 1.0;
		p += warp / f * vec3(
			sin(p.y * f * 0.9 + t * 1.1 + f * 1.7),
			sin(p.z * f * 0.8 - t * 0.9 + f * 2.3),
			sin(p.x * f * 1.0 + t * 0.7 + f * 0.4));
	}
	return 0.5 + 0.5 * sin(p.x * 0.8 + p.y * 1.1 - p.z * 0.9);
}

void sky() {
	vec3 d = EYEDIR;
	float up = smoothstep(fade.x, fade.y, d.y);
	float a = twist * d.y + spin * now;
	float c = cos(a), s = sin(a);
	d.xz = mat2(vec2(c, s), vec2(-s, c)) * d.xz;
	float t = now * speed;
	float v = mix(swirl(d * swirl_scale + seed, t), swirl(d.zxy * swirl_scale * 2.1 + seed + 7.0, t * 1.3 + 5.0), layer_mix);
	float w = max(fwidth(v), 1e-4);
	float k1 = smoothstep(split.x - 0.5 * w, split.x + 0.5 * w, v);
	float k2 = smoothstep(split.y - 0.5 * w, split.y + 0.5 * w, v);
	COLOR = AT_CUBEMAP_PASS ? mid : mix(horizon, mix(mix(light, mid, k1), dark, k2), up);
}
