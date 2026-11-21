#[compute]
#version 450
// Ground-hugging smoke (venues/parts/smoke_trails.gd): one step of every
// particle, on the GPU. Each particle lives in a world-space square (`area`),
// wrapping round it (out downwind, back in upwind at a seeded height, its trail
// restarted), and is:
//   carried     toward the flow: the steady wind plus curl noise (the curl of
//               a drifting noise potential, two sizes), a pure function of
//               time, so only the particles carry state
//   held low    sprung toward its own height above the local ground (the floor,
//               the dohyo's mound and any raised boxes: platforms), bobbing a
//               little; never under 1 cm
//   pushed      out of every collider capsule it enters, taking the
//               capsule's velocity, and dragged along in its wake: the
//               wrestlers' parts (every replay frame, uploaded once), plus
//               "live" capsules the host sends each frame (gyoji, spectators)
//   pushed      by each thud's wave as it passes (out, and up by `lift`)
// Every `stride` steps its position goes into the trail (a ring of K rows);
// the row K holds its live position every step. Each sample's w is the
// particle's wrap count, so the ribbon can skip the jump across a wrap. mode 1 starts every particle
// from its seed instead.
//
// Source mode (src.w > 0, a pot: jokoro.gd): every particle is born on a
// disc of sand (`src`: centre x, sand y, centre z, radius) inside a pot, on a
// fixed cycle of `life` s staggered by its seed (so the stream is steady and
// the same however the replay is reached; .w of its first vec4 holds its cycle
// then, its height over the ground re-drawn each cycle). It rises off the sand
// (`rise`), spills out over the lip (`lip` y, `pot` outer radius) and sinks
// down the pot's side (`spill`, `fall`), kept off it, then runs along the
// ground as any other; leaving the square it is born again early.

layout(local_size_x = 64, local_size_y = 1, local_size_z = 1) in;

layout(set = 0, binding = 0, std430) restrict buffer Particles { vec4 p[]; } parts;   // [pos.xyz, home height], [vel.xyz, wraps] per particle
layout(set = 0, binding = 1, rgba32f) uniform restrict writeonly image2D trail;     // (N, K + 1)
layout(set = 0, binding = 2, std430) restrict readonly buffer Caps { vec4 c[]; } caps;    // frames x C x [a.xyz r, b.xyz 0]
layout(set = 0, binding = 3, std430) restrict readonly buffer Params {
	vec4 area;     // centre x, z, half size, floor y
	vec4 mound;    // top half, foot half, height, on (> 0.5)
	vec4 flow;     // wind x, z, curl scale (cells / m), curl strength (m/s)
	vec4 flow2;    // curl speed, relax (s), home max (m), bob (m)
	vec4 counts;   // particles N, capsules per frame C, frames F, frame dt
	vec4 counts2;  // thuds, live capsules, trail rows K, seed
	vec4 ring;     // thud ring speed (m/s), width (m), life (s), push (m/s per unit)
	vec4 ring2;    // lift (m/s per unit), force for unit strength (N), wake reach (m), wake drag (1/s)
	vec4 vert;     // spring (1/s^2), damping (1/s), ceiling over home (m), collider pad (m)
	vec4 misc;     // stuck share (a particle slower than this share of the wind is caught: it starts over elsewhere; 0 never), 0, 0, 0
	vec4 src;      // source: centre x, sand y, centre z, sand radius (0: no source, the square's smoke)
	vec4 src2;     // lip y, pot outer radius, rise (m/s), life (s)
	vec4 src3;     // spill (m/s out over the lip), fall (m/s down the side), 0, 0
	vec4 boxes[16]; // raised ground (platforms, block.gd raised_ground()): per box min x, min z, max x, max z; top y, 0, 0, 0 (misc.y of them)
} prm;
layout(set = 0, binding = 4, std430) restrict readonly buffer Thuds { vec4 t[]; } thuds;  // t, x, z, smack (N)
layout(set = 0, binding = 5, std430) restrict readonly buffer Live { vec4 c[]; } live;    // [a.xyz r, b.xyz 0] now, then the same a step ago

layout(push_constant, std430) uniform Push {
	float t;        // the step's time (s)
	float dt;
	int mode;       // 0 step, 1 start
	int slot;       // trail row to write this step (-1: none)
} pc;

// ---------------------------------------------------------------- noise
// (look.gdshaderinc's value noise)
float hash3(vec3 p) {
	p = fract(p * 0.1031);
	p += dot(p, p.zyx + 31.32);
	return fract((p.x + p.y) * p.z);
}

float noise3(vec3 p) {
	vec3 i = floor(p);
	vec3 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(mix(hash3(i), hash3(i + vec3(1, 0, 0)), f.x),
	               mix(hash3(i + vec3(0, 1, 0)), hash3(i + vec3(1, 1, 0)), f.x), f.y),
	           mix(mix(hash3(i + vec3(0, 0, 1)), hash3(i + vec3(1, 0, 1)), f.x),
	               mix(hash3(i + vec3(0, 1, 1)), hash3(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}

// the curl of the noise potential at p (its own cells): a swirling flow with
// no sources or sinks, so the smoke turns in eddies instead of bunching up
vec2 curl(vec2 p, float t) {
	const float e = 0.07;
	float n1 = noise3(vec3(p + vec2(0.0, e), t));
	float n2 = noise3(vec3(p - vec2(0.0, e), t));
	float n3 = noise3(vec3(p + vec2(e, 0.0), t));
	float n4 = noise3(vec3(p - vec2(e, 0.0), t));
	return vec2(n1 - n2, n4 - n3) / (2.0 * e);
}

float rand(float seed, float k) {
	return hash3(vec3(seed * 0.7311, k * 1.913, prm.counts2.w + 17.0));
}

// ---------------------------------------------------------------- ground

float ground(vec2 xz) {
	float g = prm.area.w;
	if (prm.mound.w > 0.5) {
		vec2 q = abs(xz - prm.area.xy);
		float m = max(q.x, q.y);
		g += prm.mound.z * (1.0 - clamp((m - prm.mound.x) / (prm.mound.y - prm.mound.x), 0.0, 1.0));
	}
	int nb = int(prm.misc.y);
	for (int b = 0; b < nb; b++) {
		vec4 r = prm.boxes[b * 2];
		if (xz.x > r.x && xz.x < r.z && xz.y > r.y && xz.y < r.w) {
			g = max(g, prm.boxes[b * 2 + 1].x);
		}
	}
	return g;
}

// ------------------------------------------------------------- colliders

vec3 closest(vec3 a, vec3 b, vec3 p) {
	vec3 ab = b - a;
	float l = dot(ab, ab);
	float k = l > 1e-9 ? clamp(dot(p - a, ab) / l, 0.0, 1.0) : 0.0;
	return a + ab * k;
}

// a capsule of the wrestlers' at time t: [a, b, r]
void cap_at(int i, float t, out vec3 a, out vec3 b, out float r) {
	int C = int(prm.counts.y);
	int F = int(prm.counts.z);
	float f = clamp(t / prm.counts.w, 0.0, float(F - 1));
	int f0 = int(floor(f));
	int f1 = min(f0 + 1, F - 1);
	float k = f - float(f0);
	vec4 a0 = caps.c[(f0 * C + i) * 2];
	vec4 b0 = caps.c[(f0 * C + i) * 2 + 1];
	vec4 a1 = caps.c[(f1 * C + i) * 2];
	vec4 b1 = caps.c[(f1 * C + i) * 2 + 1];
	a = mix(a0.xyz, a1.xyz, k);
	b = mix(b0.xyz, b1.xyz, k);
	r = a0.w;
}

// push p out of a capsule (now a, b; a step ago pa, pb) and drag v with it
void collide(inout vec3 p, inout vec3 v, vec3 a, vec3 b, vec3 pa, vec3 pb, float r, float dt) {
	float pad = prm.vert.w;
	float reach = prm.ring2.z;
	vec3 c = closest(a, b, p);
	vec3 d = p - c;
	float dist = length(d);
	if (dist > r + pad + reach) {
		return;
	}
	// the capsule's velocity at that point (from where it was a step ago)
	vec3 ab = b - a;
	float l = dot(ab, ab);
	float k = l > 1e-9 ? clamp(dot(c - a, ab) / l, 0.0, 1.0) : 0.0;
	vec3 cv = (c - mix(pa, pb, k)) / max(dt, 1e-4);
	vec3 n = dist > 1e-5 ? d / dist : vec3(0.0, 1.0, 0.0);
	if (dist < r + pad) {
		p = c + n * (r + pad);
		float into = dot(v - cv, n);
		v = v - n * min(into, 0.0);
		v = mix(v, cv, 0.6);
	} else {
		float w = 1.0 - (dist - r - pad) / reach;
		v += (cv - v) * min(1.0, prm.ring2.w * w * dt);
	}
}

// ------------------------------------------------------------------ main

float home_for(float seed, float k) {
	return 0.01 + (prm.flow2.z - 0.01) * pow(rand(seed, 10.0 + k), 1.6);
}

// a source particle's cycle at time t
float cycle_at(float seed, float t) {
	float L = max(prm.src2.w, 0.1);
	return floor((t + rand(seed, 5.0) * L) / L);
}

// born on the sand
vec3 born(float seed, float cyc) {
	float a = 6.2831853 * rand(seed, 20.0 + cyc);
	float r = prm.src.w * 0.92 * sqrt(rand(seed, 30.0 + cyc));
	return vec3(prm.src.x + r * cos(a), prm.src.y - 0.01, prm.src.z + r * sin(a));
}

void start(uint i, float seed) {
	if (prm.src.w > 0.0) {
		float cyc = cycle_at(seed, pc.t);
		vec3 b = born(seed, cyc);
		parts.p[i * 2] = vec4(b, cyc);
		parts.p[i * 2 + 1] = vec4(0.0, prm.src2.z, 0.0, 0.0);
		int K0 = int(prm.counts2.z);
		for (int k = 0; k <= K0; k++) {
			imageStore(trail, ivec2(int(i), k), vec4(b, 0.0));
		}
		return;
	}
	float h = prm.area.z;
	vec2 xz = prm.area.xy + (vec2(rand(seed, 1.0), rand(seed, 2.0)) * 2.0 - 1.0) * h;
	float home = 0.01 + (prm.flow2.z - 0.01) * pow(rand(seed, 3.0), 1.6);
	vec3 pos = vec3(xz.x, ground(xz) + home, xz.y);
	parts.p[i * 2] = vec4(pos, home);
	parts.p[i * 2 + 1] = vec4(prm.flow.x, 0.0, prm.flow.y, 0.0);
	int K = int(prm.counts2.z);
	for (int k = 0; k <= K; k++) {
		imageStore(trail, ivec2(int(i), k), vec4(pos, 0.0));
	}
}

void main() {
	uint i = gl_GlobalInvocationID.x;
	int N = int(prm.counts.x);
	if (i >= uint(N)) {
		return;
	}
	float seed = float(i) + 0.5;
	if (pc.mode == 1) {
		start(i, seed);
		return;
	}
	vec4 s0 = parts.p[i * 2];
	vec4 s1 = parts.p[i * 2 + 1];
	vec3 p = s0.xyz;
	float home = s0.w;
	vec3 v = s1.xyz;
	float wraps = s1.w;
	float t = pc.t;
	float dt = pc.dt;
	bool src = prm.src.w > 0.0;
	float cyc = 0.0;
	if (src) {
		// (.w holds the cycle; born again when it turns over)
		cyc = home;
		float now_c = cycle_at(seed, t);
		if (now_c != cyc) {
			cyc = now_c;
			p = born(seed, cyc);
			v = vec3(0.0, prm.src2.z, 0.0);
			wraps += 1.0;
		}
		home = home_for(seed, cyc);
	}

	// the flow: wind, and the swirls drifting with it
	vec2 wind = prm.flow.xy;
	vec2 q = (p.xz - wind * t) * prm.flow.z;
	vec2 u = wind + (curl(q, t * prm.flow2.x) + 0.5 * curl(q * 2.3 + 7.0, t * prm.flow2.x * 1.7 + 3.0)) * prm.flow.w / 3.0;
	float relax = 1.0 - exp(-dt / max(prm.flow2.y, 1e-3));
	float g = ground(p.xz);
	// a source's: in the pot rising, over the lip and down the side, else on the ground
	bool aloft = false;
	vec2 rel_s = vec2(0.0);
	float r_s = 0.0;
	vec2 out_s = vec2(1.0, 0.0);
	if (src) {
		rel_s = p.xz - prm.src.xz;
		r_s = length(rel_s);
		out_s = r_s > 1e-4 ? rel_s / r_s : vec2(cos(seed), sin(seed));
		float k = min(1.0, dt * 4.0);
		if (r_s < prm.src.w && p.y < prm.src2.x + 0.04) {
			// rising off the sand, drifting out a little toward the lip
			aloft = true;
			vec3 want_v = vec3(out_s.x, 0.0, out_s.y) * prm.src3.x * 0.5 * (r_s / prm.src.w);
			want_v.y = prm.src2.z;
			v += (want_v - v) * k;
		} else if (p.y > g + home + 0.08) {
			// over the lip: out across the rim; past it, straight down the side
			aloft = true;
			float on_rim = 1.0 - smoothstep(prm.src2.y - 0.02, prm.src2.y + 0.06, r_s);
			vec2 want_h = out_s * prm.src3.x * (0.1 + 0.9 * on_rim) + u * 0.1;
			v.xz += (want_h - v.xz) * k;
			v.y += (-prm.src3.y - v.y) * k;
		}
	}
	if (!aloft) {
		v.xz += (u - v.xz) * relax;
		// height: sprung toward home over the ground, with a slow bob
		float bob = prm.flow2.w * (noise3(vec3(p.xz * 0.8, t * 0.35 + seed * 0.01)) * 2.0 - 1.0);
		float want = g + max(home + bob, 0.01);
		v.y += ((want - p.y) * prm.vert.x - v.y * prm.vert.y) * dt;
	}

	// thud waves: each pushes a particle out (and up, by `lift`) once, as its
	// front passes: the share of the front (a ramp `width` wide) that crossed
	// the particle during this step, so the whole push arrives however fast
	// the wave runs (it may cross a metre a step)
	int nt = int(prm.counts2.x);
	for (int k = 0; k < nt; k++) {
		vec4 th = thuds.t[k];
		float age = t - th.x;
		if (age < 0.0 || age > 4.0 * prm.ring.z + dt) {
			continue;
		}
		vec2 d = p.xz - th.yz;
		float dist = length(d);
		float hw = 0.5 * prm.ring.y;
		float crossed = smoothstep(-hw, hw, prm.ring.x * age - dist) - smoothstep(-hw, hw, prm.ring.x * max(age - dt, 0.0) - dist);
		if (crossed <= 0.0) {
			continue;
		}
		float k2 = crossed * exp(-dist / max(prm.ring.x, 0.1) / prm.ring.z) * th.w / prm.ring2.y;
		vec2 out_dir = dist > 1e-4 ? d / dist : vec2(1.0, 0.0);
		v.xz += out_dir * prm.ring.w * k2;
		v.y += prm.ring2.x * k2;
	}

	// colliders: the wrestlers' parts, then the live ones
	int C = int(prm.counts.y);
	for (int c = 0; c < C; c++) {
		vec3 a, b, pa, pb;
		float r;
		cap_at(c, t, a, b, r);
		cap_at(c, t - dt, pa, pb, r);
		if (r > 0.0) {
			collide(p, v, a, b, pa, pb, r, dt);
		}
	}
	int nl = int(prm.counts2.y);
	for (int c = 0; c < nl; c++) {
		vec4 a = live.c[c * 2];
		vec4 b = live.c[c * 2 + 1];
		vec4 pa = live.c[(nl + c) * 2];
		vec4 pb = live.c[(nl + c) * 2 + 1];
		collide(p, v, a.xyz, b.xyz, pa.xyz, pb.xyz, a.w, dt);
	}

	p += v * dt;
	// a source's pot: kept outside its side, under the lip
	if (src) {
		vec2 rs = p.xz - prm.src.xz;
		float rr = length(rs);
		if (rr > prm.src.w && rr < prm.src2.y + 0.02 && p.y < prm.src2.x + 0.03) {
			if (p.y > prm.src2.x - 0.15) {
				// on the rim: slides over it
				p.y = prm.src2.x + 0.03;
				v.y = max(v.y, 0.0);
			} else {
				// against the side: kept out
				vec2 o = rr > 1e-4 ? rs / rr : out_s;
				p.xz = prm.src.xz + o * (prm.src2.y + 0.02);
				v.xz = v.xz - o * min(dot(v.xz, o), 0.0);
			}
		}
	}
	// the ground, and a ceiling over home
	g = ground(p.xz);
	if (p.y < g + 0.01) {
		p.y = g + 0.01;
		v.y = max(v.y, 0.0);
	}
	float ceiling = g + home + prm.vert.z;
	if (!aloft && p.y > ceiling) {
		p.y = ceiling;
		v.y = min(v.y, 0.0);
	}

	// wrap round the square: back in on the far side at a new height; its
	// trail goes on in the same ring, each sample marked with the wrap count,
	// so the ribbon skips the jump and the old trail ages out where it was
	vec2 rel = p.xz - prm.area.xy;
	float h = prm.area.z;
	// caught (behind a collider, in a wake): starts over at a seeded spot in
	// the square, its old trail ageing out where it was, as a wrap's does
	if (src && (abs(rel.x) > h || abs(rel.y) > h)) {
		// out of the square: born again early (its trail ages out where it was)
		wraps += 1.0;
		p = born(seed, cyc + 0.5);
		v = vec3(0.0, prm.src2.z, 0.0);
		rel = p.xz - prm.area.xy;
	}
	if (!src && prm.misc.x > 0.0 && length(v.xz) < prm.misc.x * length(wind)) {
		wraps += 1.0;
		home = 0.01 + (prm.flow2.z - 0.01) * pow(rand(seed, 10.0 + wraps), 1.6);
		vec2 xz = prm.area.xy + (vec2(rand(seed, 40.0 + wraps), rand(seed, 70.0 + wraps)) * 2.0 - 1.0) * h;
		p = vec3(xz.x, ground(xz) + home, xz.y);
		v = vec3(wind.x, 0.0, wind.y);
		rel = p.xz - prm.area.xy;
	}
	if (abs(rel.x) > h || abs(rel.y) > h) {
		rel = mod(rel + h, 2.0 * h) - h;
		wraps += 1.0;
		home = 0.01 + (prm.flow2.z - 0.01) * pow(rand(seed, 10.0 + wraps), 1.6);
		vec2 xz = prm.area.xy + rel;
		p = vec3(xz.x, ground(xz) + home, xz.y);
		v = vec3(wind.x, 0.0, wind.y);
	}
	parts.p[i * 2] = vec4(p, src ? cyc : home);
	parts.p[i * 2 + 1] = vec4(v, wraps);
	int K = int(prm.counts2.z);
	imageStore(trail, ivec2(int(i), K), vec4(p, wraps));
	if (pc.slot >= 0) {
		imageStore(trail, ivec2(int(i), pc.slot), vec4(p, wraps));
	}
}
