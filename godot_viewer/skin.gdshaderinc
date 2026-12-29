// Skin that moves without the physics knowing (skin.gd): dents and rings where
// blows land, the pull toward a gripping hand (and its snap back), soft parts
// jiggling, and the belly and chest squashed flat where another body presses in. Included by everything drawn on a wrestler's skin (toon, its outline,
// toon_mark, wraps), which all get the same uniforms per body part, so the marks,
// hair and bandages ride the skin beneath them. Everything is in world space.
//
// Each source i:
//   skin_a  xyz where its distance is counted from: the source itself on its own
//           part, else the last joint on the way to this part; w the path length
//           (m) already travelled to get there
//   skin_b  xyz the dent at its middle (m, world), w the dent's radius (m)
//   skin_c  x ring amplitude (m, along the surface normal), y wavenumber (rad/m),
//           z phase (rad: the front is where y * r = z), w ring decay length (m)
//   skin_d  x how much is left past this part's joint (1 on its own part), y over
//           how far (m) it fades to that
// Keep MAX in step with skin.gd.

uniform int skin_count = 0;
uniform vec4 skin_a[8];
uniform vec4 skin_b[8];
uniform vec4 skin_c[8];
uniform vec4 skin_d[8];
// Jiggle (soft parts): the soft mass's lag behind the bone, weighted over the part.
uniform vec4 jiggle = vec4(0.0);      // xyz offset (m, world), w mode: 0 none, 1 limb, 2 torso
uniform vec4 jiggle_c = vec4(0.0);    // xyz the soft geom's centre, w its half length along its axis
uniform vec4 jiggle_ax = vec4(0.0, 1.0, 0.0, 0.0);   // xyz the geom's axis
uniform vec4 jiggle_f = vec4(1.0, 0.0, 0.0, 0.0);    // xyz the body's front (torso)
// Squash (soft parts: belly, chest): where another body presses in, the skin goes flat against it.
//   squash_a  xyz a point, w kind: 1 a plane (another soft part: the interface the two share), 2 a capsule
//             (a firm part: the skin takes its shape)
//   squash_b  plane: xyz its normal, out of this part; capsule: xyz the segment's other end, w its radius
//   squash_c  x the bulge's band (m): skin this close outside the press swells out, y by at most this much (m)
uniform int squash_count = 0;
uniform vec4 squash_a[4];
uniform vec4 squash_b[4];
uniform vec4 squash_c[4];

// Dents, rings and pulls at world point p with surface normal n.
vec3 skin_sources(vec3 p, vec3 n) {
	vec3 o = vec3(0.0);
	for (int i = 0; i < skin_count; i++) {
		float rj = distance(p, skin_a[i].xyz);
		float r = rj + skin_a[i].w;
		float k = mix(1.0, skin_d[i].x, smoothstep(0.0, skin_d[i].y, rj));
		float R = skin_b[i].w;
		if (r < R) {
			float q = 1.0 - r * r / (R * R);
			o += skin_b[i].xyz * (q * q * k);
		}
		if (skin_c[i].x != 0.0) {
			float s = skin_c[i].y * r - skin_c[i].z;           // > 0 ahead of the front
			float front = 1.0 - smoothstep(-3.14159, 0.0, s);   // the leading half-wave ramps in
			o += n * (skin_c[i].x * sin(s) * front * exp(-r / skin_c[i].w) * k);
		}
	}
	return o;
}

// The jiggle at world point p.
vec3 skin_jiggle(vec3 p) {
	vec3 o = vec3(0.0);
	if (jiggle.w > 0.5) {
		vec3 v = p - jiggle_c.xyz;
		float along = dot(v, jiggle_ax.xyz) / max(jiggle_c.w, 1e-3);
		float wgt;
		if (jiggle.w < 1.5) {
			wgt = clamp(1.0 - along * along, 0.0, 1.0);        // limb: still at both joints
		} else {
			vec3 across = v - jiggle_ax.xyz * dot(v, jiggle_ax.xyz);
			float fr = dot(across, jiggle_f.xyz) / max(length(across), 1e-4);
			wgt = smoothstep(-0.3, 0.9, fr) * (1.0 - smoothstep(0.5, 1.1, abs(along)));   // torso: front moves, back and flanks hold
		}
		o += jiggle.xyz * wgt;
	}
	return o;
}

// Signed distance (m) from p to press i's surface: < 0 inside it.
float squash_dist(int i, vec3 p) {
	if (squash_a[i].w < 1.5) {
		return -dot(p - squash_a[i].xyz, squash_b[i].xyz);     // past the interface is inside
	}
	vec3 a = squash_a[i].xyz;
	vec3 ab = squash_b[i].xyz - a;
	vec3 q = a + ab * clamp(dot(p - a, ab) / max(dot(ab, ab), 1e-8), 0.0, 1.0);
	return length(p - q) - squash_b[i].w;
}

// p moved out of press i if inside it: a soft-vs-soft interface straight back to its plane; a firm part
// along -n, the skin's inward normal, to where that ray leaves the capsule (bisected: a capsule is convex,
// so the ray leaves it once). Not to the capsule's nearest surface: once an arm is sunk past its own
// middle that is its outer side, and the skin wrapped over the arm from outside, swelling the flank by
// the arm's thickness.
vec3 squash_out(int i, vec3 p, vec3 n) {
	if (squash_a[i].w < 1.5) {
		vec3 nn = squash_b[i].xyz;
		float h = dot(p - squash_a[i].xyz, nn);
		return h > 0.0 ? p - nn * h : p;
	}
	if (squash_dist(i, p) >= 0.0) {
		return p;
	}
	float lo = 0.0;
	float hi = 2.0 * squash_b[i].w + length(squash_b[i].xyz - squash_a[i].xyz);
	for (int k = 0; k < 10; k++) {
		float t = 0.5 * (lo + hi);
		if (squash_dist(i, p - n * t) < 0.0) {
			lo = t;
		} else {
			hi = t;
		}
	}
	return p - n * hi;
}

// Point p (already dented and jiggled; n its normal before) pressed out of whatever presses into the part,
// the skin just outside swelling a little (the flesh pushed aside). All the presses are one shape, their
// union (the nearest press's distance), with one swell round it: an arm's upper arm and forearm, two
// presses meeting at the elbow, swell once, not twice where their bands overlap. The swell's band and
// height are blended over the presses near p (weights falling to 0 at each one's band edge), so it
// doesn't step where the nearest press changes.
vec3 skin_squash(vec3 p, vec3 n) {
	if (squash_count == 0) {
		return p;
	}
	float d = 1e9;
	float wsum = 0.0;
	float band = 0.0;
	float amp = 0.0;
	for (int i = 0; i < squash_count; i++) {
		float di = squash_dist(i, p);
		d = min(d, di);
		float w = 1.0 - clamp(di / squash_c[i].x, 0.0, 1.0);
		w *= w;
		wsum += w;
		band += w * squash_c[i].x;
		amp += w * squash_c[i].y;
	}
	if (d > 0.0 && wsum > 1e-6) {
		band /= wsum;
		amp /= wsum;
		if (d < band) {
			p += n * (amp * sin(3.14159 * d / band));
		}
	}
	for (int k = 0; k < 2; k++) {               // twice: out of one press can be into another (the elbow)
		for (int i = 0; i < squash_count; i++) {
			p = squash_out(i, p, n);
		}
	}
	return p;
}

vec3 skin_offset(vec3 p, vec3 n) {
	return skin_squash(p + skin_sources(p, n) + skin_jiggle(p), n) - p;
}

// Move VERTEX (and bend NORMAL with it) in the mesh's own frame. Returns how
// far (m) the skin moved out along its normal (< 0 pressed in), for shading.
float skin_displace(inout vec3 vertex, inout vec3 normal, mat4 model) {
	if (skin_count == 0 && jiggle.w < 0.5 && squash_count == 0) {
		return 0.0;
	}
	mat3 B = mat3(model);
	mat3 Bi = inverse(B);
	vec3 p = (model * vec4(vertex, 1.0)).xyz;
	vec3 n = normalize(normal * Bi);                           // normals: inverse transpose
	vec3 t1 = normalize(cross(n, abs(n.y) < 0.95 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0)));
	vec3 t2 = cross(n, t1);
	const float SKIN_EPS = 0.004;
	vec3 dent = skin_sources(p, n);
	vec3 p0 = skin_squash(p + dent + skin_jiggle(p), n);
	vec3 p1 = p + SKIN_EPS * t1 + skin_offset(p + SKIN_EPS * t1, n);
	vec3 p2 = p + SKIN_EPS * t2 + skin_offset(p + SKIN_EPS * t2, n);
	vec3 nn = normalize(cross(p1 - p0, p2 - p0));
	if (dot(nn, n) < 0.0) {
		nn = -nn;
	}
	vertex += Bi * (p0 - p);
	normal = normalize(nn * B);
	return dot(dent, n);
}

// Toon shading hides shallow dents: shade pressed-in skin toward `shade_col`,
// lift pulled-out skin a touch.
vec3 skin_tint(vec3 base, vec3 shade_col, float press) {
	return mix(base, base * shade_col, smoothstep(0.0, 0.02, -press) * 0.85) * (1.0 + 0.12 * smoothstep(0.0, 0.03, press));
}
