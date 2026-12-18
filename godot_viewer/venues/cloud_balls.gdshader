// A field of metaballs (venues/parts/cloud_layer.gd; Cyclone Hall's cloud,
// first pass): one ball per `spacing` m grid cell, `ball_d` across, each
// wavering up to `waver` m round its origin, the whole field drifting at
// `drift` (m/s, the wind), merged by a smooth minimum (`blend` m). Sphere
// traced inside the slab box the part draws (its back faces, so it works
// from inside too), writing depth, so it covers what goes down into it.
// Sizes vary by `size_var`. Flat two-tone light as the clay dust's (a hard
// step on n.sun, `shade_at`): `lit` / `shade`. The slab's floor is the balls'
// origins' level: a ray reaching it counts as a hit (the field is solid there),
// which bounds the march at grazing angles far out, so the field can reach past
// the far peaks' band (far_islands.gd, 3.6 km) and the same balls cover their
// feet. Unshaded; the venue's fog still hazes it. Closed form in `now`.
// Drawn in the transparent pass at full opacity (ALPHA 1, depth_draw_always,
// cloud_layer.gd puts it first there), so the march runs once a frame: as an
// opaque it also ran in the depth prepass, and where the two runs' hit depths
// differed by a hair (a build of either pass rounding differently) the colour
// pass lost the depth test pixel by pixel: the clouds' static (2026-12-18).
shader_type spatial;
render_mode unshaded, cull_front, depth_draw_always, shadows_disabled;

uniform float now = 0.0;
uniform vec3 box_min = vec3(-600.0, -40.0, -600.0);    // world
uniform vec3 box_max = vec3(600.0, -5.0, 600.0);
uniform float centre_y = -20.0;          // world y of the balls' origins
uniform float spacing = 16.0;
uniform float ball_d = 20.0;
uniform float size_var = 0.35;           // radius +- this share, per ball
uniform float waver = 5.0;
uniform float waver_rate = 0.12;         // rad/s, about
uniform vec2 drift = vec2(0.0);
uniform float blend = 4.0;
uniform vec3 sun_dir = vec3(0.4, 0.8, 0.3);   // toward the light, world
uniform float shade_at = 0.15;                // n.l below which it's in shade
uniform vec3 lit : source_color = vec3(1.0, 0.62, 0.6);
uniform vec3 shade : source_color = vec3(0.78, 0.5, 0.6);
const int STEPS = 200;

varying vec3 wpos;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

float h21(vec2 p) {
	p = fract(p * vec2(0.1031, 0.1030));
	p += dot(p, p.yx + 33.33);
	return fract((p.x + p.y) * p.x);
}

float field(vec3 p) {
	vec2 q = p.xz - drift * now;
	vec2 base = floor(q / spacing);
	float d = 1e3;
	for (int i = -1; i <= 1; i++) {
		for (int j = -1; j <= 1; j++) {
			vec2 c = base + vec2(float(i), float(j));
			float a = h21(c);
			float b = h21(c + 17.3);
			float e = h21(c + 41.7);
			vec2 o = (c + 0.5 + (vec2(a, b) - 0.5) * 0.3) * spacing;
			float r = ball_d * 0.5 * (1.0 + size_var * (h21(c + 63.1) * 2.0 - 1.0));
			float w = waver_rate * (0.6 + 0.8 * e);
			vec3 wav = waver * vec3(sin(now * w + a * 6.28), 0.6 * sin(now * w * 1.3 + e * 6.28), cos(now * w * 0.8 + b * 6.28));
			vec3 at = vec3(o.x, centre_y, o.y) + wav;
			float dk = length(vec3(q.x, p.y, q.y) - at) - r;
			float hh = clamp(0.5 + 0.5 * (dk - d) / blend, 0.0, 1.0);
			d = mix(dk, d, hh) - blend * hh * (1.0 - hh);
		}
	}
	return d;
}

void fragment() {
	vec3 cam = (INV_VIEW_MATRIX * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
	vec3 d = normalize(wpos - cam);
	// the ray through the slab box
	vec3 inv = 1.0 / d;
	vec3 t0 = (box_min - cam) * inv;
	vec3 t1 = (box_max - cam) * inv;
	vec3 tn = min(t0, t1);
	vec3 tf = max(t0, t1);
	float tin = max(max(max(tn.x, tn.y), tn.z), 0.0);
	float tout = min(min(tf.x, tf.y), tf.z);
	// the floor (the origins' level) is solid: where the ray reaches it
	float t_floor = d.y < 0.0 ? (centre_y - cam.y) / d.y : 1e9;
	tout = min(tout, t_floor);
	float t = tin;
	bool hit = false;
	for (int k = 0; k < STEPS; k++) {
		if (t >= tout) {
			break;
		}
		float s = field(cam + d * t);
		if (s < 0.002 * t + 0.01) {
			hit = true;
			break;
		}
		t += max(s, 0.003 * t + 0.02);
	}
	vec3 n = vec3(0.0, 1.0, 0.0);
	if (!hit) {
		if (t_floor > tout + 1e-3 || t_floor > 1e8) {
			discard;
		}
		t = t_floor;
	}
	vec3 p = cam + d * t;
	if (hit) {
		float e = 0.05 + 0.001 * t;
		n = normalize(vec3(
			field(p + vec3(e, 0, 0)) - field(p - vec3(e, 0, 0)),
			field(p + vec3(0, e, 0)) - field(p - vec3(0, e, 0)),
			field(p + vec3(0, 0, e)) - field(p - vec3(0, 0, e))));
	}
	vec4 clip = PROJECTION_MATRIX * VIEW_MATRIX * vec4(p, 1.0);
	DEPTH = clip.z / clip.w;
	ALBEDO = mix(shade, lit, step(shade_at, dot(n, normalize(sun_dir))));
	ALPHA = 1.0;
}
