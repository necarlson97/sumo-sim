// Lamp moths (venues/parts/lamp_moths.gd): little cream spheres flitting round
// lights, each leaving a dotted trail. One MultiMesh of quads: instance
// moth * (dashes + 1) + j is moth `moth`'s sphere (j = 0) or its (j-1)th dash.
//
// A moth's path is a pure function of time (moth_at), so nothing is simulated:
// the replay clock `now` is the only thing that changes, scrubbing and slowmo
// just work, and the trail is the path sampled at earlier times. Dash k
// starts at a time on a fixed grid (`dash_every`), so dashes stay where they
// were laid while new ones appear at the head; each runs straight for
// `dash_duty` of its slot. Trails thin out over their last `tail_share`.
//
// Round a light (`lights`, in the part's frame; xyz, w unused), a moth:
//   - goes round at an angular speed of `speed` / radius, wobbled by two slow
//     sines (it hesitates, sometimes turns back),
//   - in a radius that breathes and an orbit plane that tilts and bobs,
//   - darting in at the light now and then (`dart_every`),
//   - fluttering a little (`flutter`),
//   - kept off the wall behind the light: squashed (`squash`) and held `back`
//     m behind it at most, "behind" being away from the part's origin,
//   - startled by thuds (`thuds`: t, strength 0..1): thrown out by `startle`
//     m and spun on by `startle_spin` rad, settling over `startle_time` s.
// Drawn as camera-facing quads in view space, the shapes cut by SDF (a disc
// shaded two-tone with its lit side toward the light; rounded-rect dashes),
// never under `min_px` pixels wide.
shader_type spatial;
render_mode unshaded, skip_vertex_transform, cull_disabled, depth_draw_never, shadows_disabled, blend_mix;

const int MAX_LIGHTS = 16;      // keep in step with lamp_moths.gd
const int MAX_THUDS = 8;

uniform float now = 0.0;
uniform float seed = 0.0;
uniform vec4 lights[MAX_LIGHTS];
uniform int light_n = 1;
uniform int per_light = 3;
uniform vec4 thuds[MAX_THUDS];
uniform int thud_n = 0;

uniform float radius = 0.4;
uniform float height = 0.15;
uniform float speed = 0.3;
uniform float squash = 0.7;
uniform float back = 0.2;
uniform float dart_every = 7.0;
uniform float flutter = 0.01;
uniform float startle = 0.25;
uniform float startle_spin = 2.0;
uniform float startle_time = 1.2;

uniform float size = 0.04;
uniform float trail_width = 0.02;
uniform int dashes = 14;
uniform float dash_every = 0.12;
uniform float dash_duty = 0.5;
uniform float dash_round = 0.5;
uniform float tail_share = 0.4;
uniform float min_px = 1.5;
uniform vec3 color : source_color = vec3(0.98, 0.94, 0.82);
uniform vec3 shade : source_color = vec3(0.86, 0.80, 0.74);
uniform vec3 trail_color : source_color = vec3(0.98, 0.94, 0.82);
uniform float trail_alpha = 0.75;
uniform float shade_at = 0.15;

varying vec2 local;             // the fragment, metres from the shape's middle (along, across)
varying flat vec3 box;          // half length, half width, corner radius
varying flat float kind;        // 0 sphere, 1 dash
varying flat vec3 to_light;     // view space

vec4 hash4(float n) {
	return fract(sin(vec4(n, n + 1.7, n + 3.1, n + 5.3) * vec4(12.9898, 78.233, 37.719, 91.17)) * 43758.5453);
}

// the moth's offset from its light (part frame) at time t
vec3 moth_at(float i, float t, vec3 inward) {
	vec4 h1 = hash4(i * 7.31 + seed);
	vec4 h2 = hash4(i * 3.17 + seed + 40.0);
	vec4 h3 = hash4(i * 5.03 + seed + 90.0);
	float dir = h1.x < 0.5 ? -1.0 : 1.0;
	float r0 = radius * (0.7 + 0.6 * h1.y);
	float w = speed / r0;
	// angular speed w (1 + 0.55 cos(f1 t) + 0.4 cos(f2 t)): its integral, closed form
	float f1 = 0.31 + 0.3 * h1.z, f2 = 0.83 + 0.5 * h1.w;
	float ph = h2.x * TAU + dir * w * (t + 0.55 / f1 * sin(f1 * t + h2.y * TAU) + 0.4 / f2 * sin(f2 * t + h2.z * TAU));
	// startled by thuds: out, and spun on
	float out_k = 0.0;
	for (int k = 0; k < thud_n; k++) {
		float age = t - thuds[k].x;
		if (age < 0.0) {
			continue;
		}
		float s = thuds[k].y * (0.6 + 0.8 * h3.w);
		out_k += s * (1.0 - exp(-age / 0.08)) * exp(-age / startle_time);
		ph += dir * startle_spin * s * (1.0 - exp(-age / startle_time));
	}
	// a radius that breathes, and darts in at the light now and then
	float g1 = 0.23 + 0.2 * h2.w, g2 = 0.57 + 0.3 * h3.x;
	float r = r0 * (0.8 + 0.2 * sin(g1 * t + h3.y * TAU) + 0.12 * sin(g2 * t + h3.z * TAU));
	float fd = TAU / (dart_every * (0.7 + 0.6 * h3.x));
	r *= 1.0 - 0.7 * pow(max(sin(fd * t + h1.w * TAU), 0.0), 10.0);
	r += startle * out_k;
	// the orbit plane tilts slowly; the moth bobs
	float tilt = 0.45 * sin(0.17 * t + h2.w * TAU);
	float y = height * (0.6 * sin((0.41 + 0.2 * h1.z) * t + h3.w * TAU) + 0.4 * sin((1.13 + 0.3 * h2.y) * t + h1.y * TAU));
	vec3 side = normalize(cross(vec3(0.0, 1.0, 0.0), inward));
	float a = r * cos(ph), b = r * sin(ph);
	vec3 o = side * a + inward * b * squash + vec3(0.0, y + tilt * a, 0.0);
	// flutter
	o += flutter * vec3(sin(5.3 * t + h1.x * 40.0), sin(7.1 * t + h1.y * 40.0), sin(4.3 * t + h1.z * 40.0));
	// off the wall: no further than `back` behind the light (smoothly)
	if (back >= 0.0) {
		float z = dot(o, inward);
		float k = 0.08;
		float zc = 0.5 * (z - back + sqrt((z + back) * (z + back) + k * k)) ;
		o += inward * (zc - z);
	}
	return o;
}

void vertex() {
	int per = dashes + 1;
	int id = INSTANCE_ID;
	int mi = id / per;
	int j = id - mi * per;
	float i = float(mi);
	vec3 L = lights[mi / max(per_light, 1) % max(light_n, 1)].xyz;
	vec3 inward = vec3(-L.x, 0.0, -L.z);
	inward = length(inward) > 1e-3 ? normalize(inward) : vec3(0.0, 0.0, 1.0);
	vec3 a, b;
	float tail = 1.0;
	if (j == 0) {
		a = L + moth_at(i, now, inward);
		b = a;
		kind = 0.0;
	} else {
		float k = float(j - 1);
		float tau = floor(now / dash_every) * dash_every - k * dash_every;
		float te = min(tau + dash_duty * dash_every, now);
		a = L + moth_at(i, tau, inward);
		b = L + moth_at(i, te, inward);
		float span = float(dashes) * dash_every;
		tail = clamp((span - (now - tau)) / max(tail_share * span, 1e-3), 0.0, 1.0);
		kind = 1.0;
	}
	vec3 A = (MODELVIEW_MATRIX * vec4(a, 1.0)).xyz;
	vec3 B = (MODELVIEW_MATRIX * vec4(b, 1.0)).xyz;
	to_light = normalize((MODELVIEW_MATRIX * vec4(L, 1.0)).xyz - A);
	float px = 2.0 * max(-A.z, 0.01) / (PROJECTION_MATRIX[1][1] * VIEWPORT_SIZE.y);
	float w = (kind == 0.0 ? max(size, min_px * px) : max(trail_width, min_px * px)) * tail;
	vec2 dv = B.xy - A.xy;
	float len = length(dv);
	vec2 d = len > 1e-5 ? dv / len : vec2(1.0, 0.0);
	vec2 n = vec2(-d.y, d.x);
	float hx = len * 0.5 + w * 0.5, hy = w * 0.5;
	box = vec3(hx, hy, kind == 0.0 ? hy : hy * dash_round);
	float pad = 1.5 * px;
	local = VERTEX.xy * 2.0 * vec2(hx + pad, hy + pad);
	vec3 mid = 0.5 * (A + B);
	VERTEX = w > 0.0 ? vec3(mid.xy + d * local.x + n * local.y, mid.z) : vec3(0.0, 0.0, 10.0);
}

void fragment() {
	vec2 q = abs(local) - (box.xy - box.z);
	float sd = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - box.z;
	float aa = max(fwidth(sd), 1e-5);
	float cov = 1.0 - smoothstep(-0.5 * aa, 0.5 * aa, sd);
	if (cov <= 0.002) {
		discard;
	}
	if (kind == 0.0) {
		vec2 p = local / max(box.x, 1e-5);
		vec3 nrm = vec3(p, sqrt(max(1.0 - dot(p, p), 0.0)));
		ALBEDO = dot(nrm, to_light) > shade_at ? color : shade;
		ALPHA = cov;
	} else {
		ALBEDO = trail_color;
		ALPHA = cov * trail_alpha;
	}
}
