// Incense smoke (venues/parts/jokoro.gd): a thin thread rising off each stick's
// tip, the "anime cigarette" look: crisp-edged, flat, translucent, waving,
// parting into strands that rejoin round holes, breaking up as it fades.
// One MultiMesh of quads, an instance per tip (its transform's origin), each
// turned about the vertical to face the camera; the thread is drawn in that
// plane by distance (x across, y up from the tip, metres).
//
// Closed form in the replay clock `now`, as real smoke behaves:
//   laminar      straight for `laminar` m off the tip, then the waves grow
//                (turbulence sets in) with height
//   rising       the waves are functions of y - rise * now, so every kink
//                rides up with the smoke, slowly changing as it goes
//   strands      three strands share a centreline and part by `spread` with
//                sines of their own: where they part they leave holes, where
//                the parting sine crosses zero they rejoin (the knots)
//   width        a hair at the tip (`thin`.x), widening upward (`thin`.y)
//   eroded       noise riding up with it eats into the band more the higher
//                it is (`erode`), into holes and scraps: the dissolve
//   alpha        a sharp ramp in off the ember, a long fade at the top
//   wind / thuds the plume leans downwind (`lean`); a hard thud whips it
//                sideways in a damped swing (`startle`), bigger higher up
//   source trail (`src_dt` > 0: a pavilion's fire) the source moves (a flame's
//                tip); `src_trail` is where it was (m, world x / z off the
//                instance) at ages 0, src_dt, 2 src_dt, ...: each height of the
//                thread takes the offset from when that bit of smoke left the
//                tip (its age: height / rise), so a sway climbs the column
//   twist        (`twist` > 0, Cyclone Hall's twisters) the `strands` wind
//                round each other instead of parting: a helix `twist` across,
//                climbing `twist_pitch` a turn, spinning `twist_spin` turns a
//                second, on the same waving centreline (the wobble)
shader_type spatial;
render_mode unshaded, skip_vertex_transform, cull_disabled, depth_draw_never, shadows_disabled, blend_mix;
#include "res://look.gdshaderinc"

const int MAX_THUDS = 8;        // keep in step with jokoro.gd

uniform float now = 0.0;
uniform vec4 thuds[MAX_THUDS];  // t, strength 0..1
uniform int thud_n = 0;
uniform vec3 color : source_color = vec3(0.97, 0.95, 0.99);
uniform float smoke_alpha = 0.6;
uniform float smoke_height = 1.5;
uniform float rise = 0.22;
uniform float laminar = 0.1;
uniform float wave = 0.05;
uniform float spread = 0.05;
uniform vec2 thin = vec2(0.0025, 0.016);
uniform float erode = 0.7;
uniform vec2 lean = vec2(0.06, 0.02);
uniform float startle = 0.06;
uniform float quad_w = 0.7;
uniform float scale = 1.0;        // the whole thread's size: lengths below are before it
uniform float min_px = 1.2;       // never thinner than this on screen
uniform float base_fade = 0.03;   // m off the ember it takes to come in
uniform vec2 src_trail[16];
uniform float src_dt = 0.0;       // s between the trail's samples (0: a still source)
uniform int strands = 3;          // 1..3
uniform float twist = 0.0;        // the strands' helix radius (0: they part and rejoin instead)
uniform float twist_pitch = 0.5;  // a turn's climb
uniform float twist_spin = 0.3;   // turns a second
uniform float twist_grow = 1.0;   // how much wider the helix is at the top than at the base

varying vec2 local;
varying flat float seed;
varying flat float lean_x;
varying flat vec2 right_xz;

vec4 hash4(float n) {
	return fract(sin(vec4(n, n + 1.7, n + 3.1, n + 5.3) * vec4(12.9898, 78.233, 37.719, 91.17)) * 43758.5453);
}

void vertex() {
	vec3 tip = (MODEL_MATRIX * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
	vec3 cam = INV_VIEW_MATRIX[3].xyz;
	vec3 to_cam = cam - tip;
	to_cam.y = 0.0;
	vec3 right = length(to_cam) > 1e-4 ? normalize(cross(vec3(0.0, 1.0, 0.0), to_cam)) : vec3(1.0, 0.0, 0.0);
	local = vec2(VERTEX.x * quad_w, (VERTEX.y + 0.5) * smoke_height);
	vec3 world = tip + (right * local.x + vec3(0.0, local.y, 0.0)) * scale;
	VERTEX = (VIEW_MATRIX * vec4(world, 1.0)).xyz;
	seed = float(INSTANCE_ID) * 7.13 + 1.0;
	lean_x = dot(vec3(lean.x, 0.0, lean.y), right);
	right_xz = right.xz;
}

// how much the waves have grown at height y (0 while laminar)
float grown(float y) {
	return smoothstep(laminar, laminar + 0.3, y) * (0.35 + y);
}

// the sideways whip of the thuds so far, per m of height
float whip() {
	float w = 0.0;
	for (int k = 0; k < thud_n; k++) {
		float age = now - thuds[k].x;
		if (age >= 0.0) {
			w += thuds[k].y * exp(-age / 1.2) * sin(age * 4.0) ;
		}
	}
	return w;
}

// strand k's centre at height y
float strand(int k, float y, float wh) {
	vec4 h = hash4(seed);
	vec4 g = hash4(seed + 11.0 + float(k) * 3.0);
	float Y = y - rise * now;
	float gr = grown(y);
	float c = wave * gr * (sin(Y * 6.0 + h.x * 6.28 + 0.25 * now) + 0.55 * sin(Y * 11.0 + h.y * 6.28 - 0.4 * now));
	c += lean_x * y * y + startle * wh * y;
	if (src_dt > 0.0) {
		float u = clamp(y / max(rise, 1e-3) / src_dt, 0.0, 14.999);
		int i = int(u);
		vec2 o = mix(src_trail[i], src_trail[i + 1], u - float(i));
		c += dot(o, right_xz) / scale;
	}
	if (twist > 0.0) {
		// wound round each other: a helix seen side on
		float hy = clamp(y / smoke_height, 0.0, 1.0);
		float ph = 6.2831853 * (y / twist_pitch - twist_spin * now) + 6.2831853 * float(k) / float(max(strands, 1)) + h.z * 6.28;
		c += twist * (1.0 + twist_grow * hy) * sin(ph);
		return c;
	}
	// parting and rejoining
	float part = spread * gr * sin(Y * (3.0 + 1.5 * g.x) + g.y * 6.28 + 0.15 * now);
	float side = float(k) - 1.0;
	c += part * (side + 0.4 * (g.z - 0.5));
	// each strand's own small kinks
	c += 0.3 * wave * gr * sin(Y * (16.0 + 5.0 * g.w) + g.x * 6.28 + 0.6 * now) * (k == 1 ? 0.4 : 1.0);
	return c;
}

float smin(float a, float b, float k) {
	float hh = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0);
	return mix(b, a, hh) - k * hh * (1.0 - hh);
}

void fragment() {
	float x = local.x;
	float y = local.y;
	float wh = whip();
	float d = 1e3;
	for (int k = 0; k < 3; k++) {
		if (k >= strands) {
			break;
		}
		float c = strand(k, y, wh);
		float slope = (strand(k, y + 0.01, wh) - strand(k, y - 0.01, wh)) / 0.02;
		float dk = abs(x - c) / sqrt(1.0 + slope * slope);
		d = k == 0 ? dk : smin(d, dk, 0.006);
	}
	float hy = clamp(y / smoke_height, 0.0, 1.0);
	float w = max(mix(thin.x, thin.y, sqrt(hy)), min_px * 0.5 * fwidth(x));
	float sd = d - w;
	// eaten away higher up: noise riding up with the smoke
	float Y = y - rise * now;
	float n = look_noise(vec3(x * 22.0 + seed, Y * 9.0, now * 0.2 + seed));
	sd += erode * smoothstep(0.25, 1.0, hy) * (n - 0.35) * 2.5 * w;
	float aa = max(fwidth(sd), 1e-5);
	float cov = 1.0 - smoothstep(-0.5 * aa, 0.5 * aa, sd);
	float a = cov * smoke_alpha * smoothstep(0.0, base_fade, y) * (1.0 - smoothstep(0.45, 1.0, hy));
	// never cut off by the quad's sides: thin out toward them
	a *= 1.0 - smoothstep(0.75, 1.0, abs(x) / (quad_w * 0.5));
	if (a <= 0.003) {
		discard;
	}
	ALBEDO = color;
	ALPHA = a;
}
