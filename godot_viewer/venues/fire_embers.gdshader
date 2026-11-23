// Embers (venues/parts/fire_pit.gd): little stroked shapes (a circle, a
// rounded square, a rounded triangle, a squiggle; round caps) in the flame
// tip's colour, each born inside the flame's upper part where the flame is
// at that moment (fire.gdshaderinc), hidden until it leaves the flame's edge,
// where it traces itself on (`draw_in`), rising, drifting, wobbling and
// spinning. They don't fade: over the last
// `undraw` share of their life the stroke's start runs along the path after
// its end, un-tracing the shape until nothing is left.
//
// Closed form in the replay clock: ember i is reborn every period with a new
// shape and path (hashed from its cycle), so scrubbing just works.
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled, skip_vertex_transform, depth_draw_opaque;

#include "res://venues/fire.gdshaderinc"

uniform int count = 40;
uniform vec3 color : source_color = vec3(1.0, 0.52, 0.22);
uniform float life = 2.6;           // s, on average
uniform float gap = 0.6;            // s between lives, on average (so they come out unevenly)
uniform float rise_speed = 0.55;    // m/s
uniform float wander = 0.1;         // m/s sideways, at most
uniform float wind_share = 1.0;     // of the wind an ember takes (1: carried as snow is; less: the heat's lift holds it nearer the smoke)
uniform float size = 0.075;         // m across
uniform float stroke = 0.2;         // the line's width, a share of the shape's size
uniform float undraw = 0.4;         // the share of its life spent un-tracing
uniform float spin = 0.7;           // rad/s, at most
uniform float alpha = 0.5;
uniform float min_px = 3.0;         // never smaller on screen
uniform float draw_in = 0.4;        // s to trace itself on once out of the flame
uniform float flame_margin = 1.25;  // the flame's ripple, at its widest (keep near fire_flame's 1 + ripple / 2)
const float EXIT_MAX = 2.0;         // s: an ember still in the flame by then comes out anyway
const int EXIT_STEPS = 40;

varying vec2 local;
varying flat float kind;
varying flat float u0;              // the path's visible part starts here (0 whole .. 1 gone)
varying flat float u1;              // ... and ends here (0 nothing yet .. 1 whole)
varying flat float wpx;

// where an ember is `age` s after its birth at tb
vec3 ember_at(float age, float tb, float s0, float a0, float r0, float up, vec2 wd, float k3, float k4, float L) {
	vec2 off = flame_offset(s0, tb, seed);
	vec3 p = vec3(off.x + cos(a0) * r0, s0 * flame_height * flame_stretch(tb, seed), off.y + sin(a0) * r0);
	p.y += up * age * (1.0 - 0.18 * age / L);
	p.xz += (wd + wind * wind_share) * age + vec2(sin(age * 1.6 + k3 * 9.0), cos(age * 1.2 + k4 * 7.0)) * 0.025 * age;
	return p;
}

// is p inside the flame at time t? (its rippled surface, at its widest)
bool in_flame(vec3 p, float t) {
	float s = p.y / (flame_height * flame_stretch(t, seed));
	float r = flame_radius * flame_profile(s) * flame_margin;
	return length(p.xz - flame_offset(s, t, seed)) < r;
}

void vertex() {
	float i = float(INSTANCE_ID) + seed * 131.0;
	float h1 = fire_hash(i * 3.7);
	float h2 = fire_hash(i * 5.3 + 1.0);
	float L = life * (0.75 + 0.5 * h1);
	// a period long enough for the latest exit, draw-in and un-draw
	float P = L + EXIT_MAX + gap * (0.3 + 1.4 * h2);
	float u = now / P + fire_hash(i * 9.1 + 2.0);
	float cyc = floor(u);
	float age = fract(u) * P;
	float hc = cyc * 17.13 + i * 0.77;
	float k1 = fire_hash(hc + 3.0);
	float k2 = fire_hash(hc + 4.0);
	float k3 = fire_hash(hc + 5.0);
	float k4 = fire_hash(hc + 6.0);
	float k5 = fire_hash(hc + 7.0);
	kind = floor(k1 * 4.0);
	// born inside the flame's upper part, where the flame was then
	float tb = now - age;
	float s0 = mix(0.5, 0.82, k2);
	float a0 = k3 * TAU;
	float r0 = flame_radius * 0.35 * (1.0 - s0) * k4;
	float up = rise_speed * (0.7 + 0.6 * k4);
	vec2 wd = vec2(cos(k5 * TAU), sin(k5 * TAU)) * wander * (0.4 + 0.6 * k2);
	vec3 p = ember_at(age, tb, s0, a0, r0, up, wd, k3, k4, L);
	// when it leaves the flame's edge (its path is closed form: step along it)
	float exit_t = EXIT_MAX;
	for (int k = 0; k <= EXIT_STEPS; k++) {
		float a = EXIT_MAX * float(k) / float(EXIT_STEPS);
		if (a > age) {
			exit_t = a;     // still inside now: (not drawn yet either way)
			break;
		}
		if (!in_flame(ember_at(a, tb, s0, a0, r0, up, wd, k3, k4, L), tb + a)) {
			exit_t = a;
			break;
		}
	}
	// traced on from there, then un-traced
	u1 = clamp((age - exit_t) / draw_in, 0.0, 1.0);
	float und = max(L * (1.0 - undraw), exit_t + draw_in + 0.3);
	u0 = smoothstep(und, und + L * undraw, age);
	bool alive = u1 > 0.001 && u0 < 0.999;
	vec3 A = (MODELVIEW_MATRIX * vec4(p, 1.0)).xyz;
	float px = 2.0 * max(-A.z, 0.01) / (PROJECTION_MATRIX[1][1] * VIEWPORT_SIZE.y);
	float w = max(size * (0.75 + 0.5 * k5), min_px * px);
	wpx = 2.0 * px / w;             // a pixel, in local units
	float ang = k1 * TAU + spin * (k2 * 2.0 - 1.0) * age;
	local = VERTEX.xy * 2.0;
	vec2 c = VERTEX.xy * w;
	vec2 rc = vec2(c.x * cos(ang) - c.y * sin(ang), c.x * sin(ang) + c.y * cos(ang));
	VERTEX = alive ? vec3(A.xy + rc, A.z) : vec3(0.0, 0.0, 10.0);
}

// ---- the four paths: each gives (distance to the path, where along it 0..1)

float sd_square(vec2 p) {
	vec2 q = abs(p) - vec2(0.62 - 0.2);
	return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - 0.2;
}

float sd_triangle(vec2 p) {
	p.y += 0.12;
	float r = 0.5;
	const float k = sqrt(3.0);
	p.x = abs(p.x) - r;
	p.y = p.y + r / k;
	if (p.x + k * p.y > 0.0) {
		p = vec2(p.x - k * p.y, -k * p.x - p.y) / 2.0;
	}
	p.x -= clamp(p.x, -2.0 * r, 0.0);
	return -length(p) * sign(p.y) - 0.14;
}

float closed_sd(vec2 p, float k) {
	return k < 0.5 ? length(p) - 0.6 : (k < 1.5 ? sd_square(p) : sd_triangle(p));
}

// a closed path's point at u (by angle: the ray from the middle meets it)
vec2 closed_at(float u, float k) {
	vec2 d = vec2(cos(u * TAU), sin(u * TAU));
	float t = 0.55;
	for (int j = 0; j < 5; j++) {
		t -= closed_sd(d * t, k);
	}
	return d * t;
}

const float SQ_X = 0.7;
const float SQ_A = 0.2;
const float SQ_K = 3.0 * PI / (2.0 * SQ_X);

vec2 squiggle_at(float u) {
	float x = mix(-SQ_X, SQ_X, u);
	return vec2(x, SQ_A * sin(SQ_K * x));
}

void fragment() {
	vec2 p = local;
	float hw = stroke * 0.5;        // half the line width, local units (the shape ~1.2 across)
	float d;
	vec2 P0;
	vec2 P1;
	if (kind < 2.5) {
		float sdv = closed_sd(p, kind);
		float u = fract(atan(p.y, p.x) / TAU);
		d = (u >= u0 && u <= u1) ? abs(sdv) - hw : 1e3;
		P0 = closed_at(u0, kind);
		P1 = closed_at(u1, kind);
	} else {
		float x = clamp(p.x, -SQ_X, SQ_X);
		float u = (x + SQ_X) / (2.0 * SQ_X);
		float slope = SQ_A * SQ_K * cos(SQ_K * x);
		float dy = abs(p.y - SQ_A * sin(SQ_K * x)) / sqrt(1.0 + slope * slope);
		d = (u >= u0 && u <= u1 && abs(p.x) <= SQ_X) ? dy - hw : 1e3;
		P0 = squiggle_at(u0);
		P1 = squiggle_at(u1);
	}
	// round caps at both ends
	d = min(d, length(p - P0) - hw);
	d = min(d, length(p - P1) - hw);
	float aa = max(wpx, 1e-4);
	float cov = 1.0 - smoothstep(-aa, aa, d);
	if (cov < 0.5) {
		discard;
	}
	ALBEDO = color;
	ALPHA = alpha;
}
