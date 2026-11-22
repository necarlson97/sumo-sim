// Drifting ash (venues/parts/drifting_ash.gd): `count` flat flakes falling
// slowly from a disc `top` m above the part's origin, one quad each.
//
// A flake's path is a pure function of time (flake_at), so nothing is
// simulated: `now` is the only thing that changes. Its height is a sawtooth
// (a fall from `top` to the floor at its own speed, then again), each fall
// from a new spot on the source disc (hashed from the fall's count), spreading
// out as it falls (`spread`), carried by `wind`, swaying side to side and
// tumbling with the sway (the quad's width turns with the flip, the two faces
// two tones). It grows in as it appears, and shrinks away as it reaches the
// ground under it (ground_y: the mound, the floor, a bowl's tiers), so it
// lands on the clay and the stands. Thuds (`thuds`: t, x, z, strength in the
// part's frame) puff the low flakes near them up and out. Flakes inside a
// spotlight's cone (`beam_at` / `beam_dir`, light_truss.gd beams()) light up
// in its colour, crisply at its edge, so the beams show through the ash.
shader_type spatial;
render_mode unshaded, skip_vertex_transform, cull_disabled, depth_draw_never, shadows_disabled, blend_mix;

const int MAX_THUDS = 8;        // keep in step with drifting_ash.gd
const int MAX_BEAMS = 8;        // ... and this

uniform float now = 0.0;
uniform float seed = 0.0;
uniform int count = 1000;
uniform float top = 16.0;
uniform float source = 5.0;
uniform float spread = 1.6;
uniform float fall = 0.3;
uniform vec2 wind = vec2(0.05, 0.02);
uniform float upwind = 0.0;            // share of a fall's drift each starts upwind (0.5: the cloud centred on the node; snow in a high wind)
uniform float corner = 0.45;           // a flake's corner rounding, a share of its smaller half side (1: round)
uniform float sway = 0.35;
uniform float sway_period = 4.5;
uniform float size = 0.035;
uniform float min_px = 1.4;
uniform vec3 color : source_color = vec3(0.9);
uniform vec3 shade : source_color = vec3(0.75);
uniform vec4 thuds[MAX_THUDS];
uniform int thud_n = 0;
uniform float puff = 0.9;
uniform float puff_radius = 3.0;
uniform float puff_time = 2.5;
// out of the way: flakes near the camera fade out unless they're out at the
// screen's edge (so they never block the bout, but still frame it)
uniform vec2 near_fade = vec2(1.5, 4.0);       // m from the camera: gone .. whole
uniform vec2 clear_middle = vec2(0.55, 0.85);  // screen radius (0 middle, 1 the edge's middle): faded .. kept
// spotlights' cones, in the part's frame: apex + cos(half angle), axis + length
uniform vec4 beam_at[MAX_BEAMS];
uniform vec4 beam_dir[MAX_BEAMS];
uniform int beam_n = 0;
uniform vec3 beam_color : source_color = vec3(1.0, 0.97, 0.9);
uniform float beam_lit = 0.9;                   // how far a lit flake turns to the light's colour (its shaded face half that)
// the ground under the flakes, in the part's frame (its origin on the floor)
uniform vec3 mound = vec3(3.35, 4.0, 0.5);      // clay top half, foot half, height
uniform vec3 tiers = vec3(7.0, 1.1, 0.467);     // apothem where the stands start (0: none), their first height, rise per m

varying vec2 local;
varying flat vec3 box;          // half width, half height, corner radius
varying flat float face;        // 1 lit, 0 shade
varying flat float keep;        // 1 drawn, 0 faded out of the way
varying flat float lit;         // 1 in a spotlight's beam

vec4 hash4(float n) {
	return fract(sin(vec4(n, n + 1.7, n + 3.1, n + 5.3) * vec4(12.9898, 78.233, 37.719, 91.17)) * 43758.5453);
}

float ground_y(vec2 p) {
	float m = max(abs(p.x), abs(p.y));
	float y = mound.z * (1.0 - clamp((m - mound.x) / max(mound.y - mound.x, 1e-3), 0.0, 1.0));
	if (tiers.x > 0.0) {
		float r = length(p);
		if (r > tiers.x) {
			y = max(y, tiers.y + (r - tiers.x) * tiers.z);
		}
	}
	return y;
}

void vertex() {
	float i = float(INSTANCE_ID);
	vec4 h1 = hash4(i * 7.31 + seed);
	vec4 h2 = hash4(i * 3.17 + seed + 40.0);
	float H = top + 0.5;
	float v = fall * (0.7 + 0.6 * h1.x);
	float u = v * now / H + h1.y;
	float cyc = floor(u);
	float f = u - cyc;                       // share of the fall done
	float tau = f * H / v;                   // s since this fall began
	vec4 h3 = hash4(i * 5.03 + cyc * 11.7 + seed + 90.0);
	// where this fall began, and how it spreads, drifts and sways
	float r0 = source * sqrt(h3.x);
	float a0 = h3.y * TAU;
	vec2 xz = vec2(cos(a0), sin(a0)) * r0 * (1.0 + (spread - 1.0) * f) + wind * (tau - upwind * H / v);
	float per = sway_period * (0.7 + 0.6 * h1.z);
	float ph = TAU * tau / per + h3.z * TAU;
	float sa = h3.w * TAU;
	vec2 sdir = vec2(cos(sa), sin(sa));
	xz += sdir * sway * (0.6 + 0.4 * h1.w) * sin(ph) + vec2(-sdir.y, sdir.x) * sway * 0.3 * sin(0.53 * ph + h2.x * TAU);
	float y = top - f * H;
	y += 0.06 * cos(2.0 * ph);               // a leaf's dip at each end of its swing
	// puffs from thuds: the low flakes near one, up and out
	vec3 off = vec3(0.0);
	for (int k = 0; k < thud_n; k++) {
		float age = now - thuds[k].x;
		if (age < 0.0) {
			continue;
		}
		vec2 d = xz - thuds[k].yz;
		float dist = length(d);
		float reach = max(1.0 - dist / puff_radius, 0.0);
		float low = clamp(1.0 - (y - ground_y(xz)) / 2.0, 0.0, 1.0);
		float s = thuds[k].w * reach * reach * low * (0.6 + 0.8 * h2.y);
		float env = (1.0 - exp(-age / 0.12)) * exp(-age / puff_time);
		vec2 out_d = dist > 1e-3 ? d / dist : vec2(1.0, 0.0);
		off += puff * s * env * vec3(out_d.x * 0.6, 1.0, out_d.y * 0.6);
	}
	vec3 p = vec3(xz.x, y, xz.y) + off;
	lit = 0.0;
	for (int k = 0; k < beam_n; k++) {
		vec3 d = p - beam_at[k].xyz;
		float a = dot(d, beam_dir[k].xyz);
		if (a > 0.0 && a < beam_dir[k].w) {
			if (a > beam_at[k].w * length(d)) {
				lit = 1.0;
			}
		}
	}
	// grow in at the top, shrink away on landing
	float above = p.y - ground_y(p.xz);
	float scale = clamp((top - p.y) / 0.4, 0.0, 1.0) * clamp(above / 0.12, 0.0, 1.0);
	// tumble: the flip turns with the sway, the flake spins slowly in its plane
	float flip = ph + h2.z * 3.0;
	float spin = h2.w * TAU + (0.4 + 0.5 * h1.x) * tau * (h2.x < 0.5 ? -1.0 : 1.0);
	face = cos(flip) > 0.0 ? 1.0 : 0.0;
	vec3 A = (MODELVIEW_MATRIX * vec4(p, 1.0)).xyz;
	float px = 2.0 * max(-A.z, 0.01) / (PROJECTION_MATRIX[1][1] * VIEWPORT_SIZE.y);
	float w = max(size * (0.7 + 0.6 * h2.y), min_px * px) * scale;
	float hw = w * 0.5 * max(abs(cos(flip)), 0.25);
	float hh = w * 0.5 * (0.55 + 0.35 * h2.x);
	box = vec3(hw, hh, min(hw, hh) * corner);
	float pad = 1.5 * px;
	local = VERTEX.xy * 2.0 * vec2(hw + pad, hh + pad);
	vec2 rot = vec2(cos(spin), sin(spin));
	vec2 q = vec2(local.x * rot.x - local.y * rot.y, local.x * rot.y + local.y * rot.x);
	vec4 clip = PROJECTION_MATRIX * vec4(A, 1.0);
	vec2 ndc = clip.xy / max(clip.w, 1e-4);
	float near = 1.0 - smoothstep(near_fade.x, near_fade.y, -A.z);
	float middle = 1.0 - smoothstep(clear_middle.x, clear_middle.y, length(ndc));
	keep = 1.0 - near * middle;
	VERTEX = w > 0.0 && keep > 0.01 ? vec3(A.xy + q, A.z) : vec3(0.0, 0.0, 10.0);
}

void fragment() {
	vec2 q = abs(local) - (box.xy - box.z);
	float sd = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - box.z;
	float aa = max(fwidth(sd), 1e-5);
	float cov = 1.0 - smoothstep(-0.5 * aa, 0.5 * aa, sd);
	if (cov <= 0.002) {
		discard;
	}
	ALBEDO = face > 0.5 ? mix(color, beam_color, lit * beam_lit) : mix(shade, beam_color, lit * beam_lit * 0.5);
	ALPHA = cov * keep;
}
