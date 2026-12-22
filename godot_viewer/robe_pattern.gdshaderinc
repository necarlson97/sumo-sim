// The gyoji's robe patterns (gyoji_dress.gd sets these on each robe part's own toon
// material; every other toon material keeps robe_pattern 0 and pays one branch).
// Corporate-Memphis takes on the bold patterns of real gyoji robes, crisp shapes,
// ordered by boldness (gyoji_dress.gd PATTERNS):
//   0 solid, 1 small sparse dots, 2 rounded triangles, 3 chevrons, 4 squiggles,
//   5 large polka dots, 6 seigaiha (fanned waves), 7 ichimatsu (rounded checks),
//   8 confetti (dots, triangles and squiggles in two colours).
// Every line (chevrons, squiggles, seigaiha's arcs, confetti's squiggles) is one
// weight, robe_stroke metres, all over the body. The low-detail wobble bends the
// shapes (it moves the surface point) rather than pushing their edges, so it never
// thins or thickens a line. Edges are one pixel wide, measured from the surface
// coordinates' own screen derivatives (the distance field jumps at cell borders,
// so its fwidth would draw them).
// Shapes are laid on the part's surface in metres, as a garment is cut (the
// geometry is untouched; only how the pattern is projected onto it):
//   * sleeves and trouser legs (robe_map 0): each limb capsule along its Y, the
//     pattern round it by arc length from its outer side (robe_u0 turns that
//     to the part's +X; the gyoji's placement points +X along the elbow's or knee's
//     bending axis, so the upper and lower segment agree), its one join on the
//     limb's inner side; down it by the distance from the shoulder or hip
//     (robe_shift.y: minus the segment's start), so the pattern runs on across the
//     elbow and knee;
//   * the torso (robe_map 1): its capsules lie side to side (Y the wearer's left, X
//     up, Z back), the pattern by arc length round each one's horizontal outline (a
//     stadium: robe_c half its straight part, robe_r its radius) from the front
//     centre, its one join at the back centre, the front of every band at the same
//     place; up it by height (robe_shift.y: the capsule's height in the chest).
// The shoulders and hips are the only other joins, as on a real robe.
// The pattern's colour runs from robe_pat_top at the figure's head to robe_pat_bottom
// at its feet (look_span, look.gd figure()).
// Needs look.gdshaderinc (with LOOK_GRADIENT) included first.

uniform int robe_pattern = 0;
uniform vec3 robe_pat_top : source_color = vec3(1.0);
uniform vec3 robe_pat_bottom : source_color = vec3(1.0);
uniform vec3 robe_pat_alt : source_color = vec3(1.0);    // confetti's squiggles (its triangles halfway)
uniform float robe_cell = 0.1;      // m, a cell's side (limbs: near it, a whole number round)
uniform float robe_stroke = 0.02;   // m, every line's width
uniform float robe_r = 0.05;        // m, the capsule's radius
uniform float robe_c = 0.0;         // m, the torso capsule's half straight length
uniform float robe_u0 = 0.0;        // rad: the limb's outer side, from its +X toward +Z
uniform int robe_map = 0;           // 0 limb (round Y), 1 torso (round its outline, X up)
uniform float robe_seed = 0.0;      // per gyoji, so two of the same motif differ
uniform float robe_wobble = 0.06;   // of a cell: how far low-detail noise bends the shapes
uniform vec2 robe_shift = vec2(0.0);  // m added to the surface point (the torso capsules' rest heights, so their patterns line up)

float robe_hash(vec2 p) {
	p = fract(p * vec2(123.34, 456.21) + robe_seed * 0.6180339);
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}

vec2 robe_hash2(vec2 p) {
	return vec2(robe_hash(p), robe_hash(p + 17.17));
}

mat2 robe_rot(float a) {
	return mat2(vec2(cos(a), sin(a)), vec2(-sin(a), cos(a)));
}

float robe_tri(vec2 p, float r, float round_r) {     // rounded equilateral triangle, inradius r
	r -= round_r;
	const float k = 1.7320508;
	p.x = abs(p.x) - r * k;
	p.y = p.y + r;
	if (p.x + k * p.y > 0.0) {
		p = vec2(p.x - k * p.y, -k * p.x - p.y) / 2.0;
	}
	p.x -= clamp(p.x, -2.0 * r * k, 0.0);
	return -length(p) * sign(p.y) - round_r;
}

// A sine stroke of half width `hw`, round ends: the distance to the curve itself
// (nearest of a few points along it), so its width holds round the bends.
float robe_squiggle(vec2 p, float len, float amp, float waves, float hw) {
	float k = 6.2831853 * waves / len;
	float best = 1e3;
	float x0 = clamp(p.x, -len * 0.5, len * 0.5);
	for (int i = -10; i <= 10; i++) {     // (0.02 cell apart: under 3 mm off on the widest cell)
		float x = clamp(x0 + float(i) * 0.02, -len * 0.5, len * 0.5);
		best = min(best, length(p - vec2(x, amp * sin(k * x))));
	}
	return best - hw;
}

float robe_rbox(vec2 p, float h, float r) {
	vec2 q = abs(p) - vec2(h - r);
	return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

// One of the shapes confetti scatters, in cell units round the cell's centre; `hw`
// the line's half width (cell units).
float robe_shape(int kind, vec2 q, vec2 h, float hw) {
	float ang = h.x * 6.2831853;
	if (kind == 0) {
		return length(q) - 0.17;
	} else if (kind == 1) {
		return robe_tri(robe_rot(ang) * q, 0.16, 0.05);
	}
	return robe_squiggle(robe_rot(ang) * q, 0.66, 0.12, 1.0, hw);
}

// Signed distance (cell units, < 0 inside) to the pattern at surface point `uv` (cell
// units), `n` cells round (0: not wrapped), lines `hw` half wide (cell units);
// `which` says, for confetti, the colour (0 / 1).
float robe_sdf(vec2 uv, float n, float hw, out float which) {
	which = 0.0;
	int pat = robe_pattern;
	if (pat == 3) {       // chevrons: zigzag lines a cell apart, rounded at the turns
		float x = fract(uv.x) - 0.5;
		float k = 0.8;                                 // the zigzag's slope
		float f = k * sqrt(x * x + 0.006);
		float df = k * x / sqrt(x * x + 0.006);
		float dy = abs(fract(uv.y + f) - 0.5);
		return dy / sqrt(1.0 + df * df) - hw;
	}
	if (pat == 5) {       // large polka dots, rows offset by half a cell
		vec2 g = uv;
		g.x += mod(floor(g.y), 2.0) * 0.5;
		return length(fract(g) - 0.5) - 0.27;
	}
	if (pat == 6) {       // seigaiha: fans of radius R, lower rows over upper, two arcs and a dot
		float R = 0.5;
		float edge = R + hw;                           // a fan covers its outer arc's whole width
		float best = 1e3;
		float dist = 1e3;
		float j0 = floor(uv.y / R);
		for (float dj = -2.0; dj <= 3.0; dj += 1.0) {
			float j = j0 + dj;
			float off = mod(j, 2.0) * R;
			float i = floor((uv.x - off) / (2.0 * R) + 0.5);
			for (float di = -1.0; di <= 1.0; di += 1.0) {
				vec2 c = vec2((i + di) * 2.0 * R + off, j * R);
				float d = length(uv - c);
				if (d < edge && c.y < best) {
					best = c.y;
					dist = d;
				}
			}
		}
		float arcs = min(abs(dist - R), abs(dist - R * 0.52)) - hw;
		return min(arcs, dist - max(hw * 1.4, R * 0.12));
	}
	if (pat == 7) {       // ichimatsu: every other cell a rounded square
		vec2 c = floor(uv);
		float d = robe_rbox(fract(uv) - 0.5, 0.4, 0.13);
		return mod(c.x + c.y, 2.0) < 0.5 ? d : max(d, 0.3);
	}
	// the scattered motifs: one shape a cell, rows offset by half a cell (an even
	// spread), nudged a little and turned at random
	vec2 g = uv;
	g.x += mod(floor(g.y), 2.0) * 0.5;
	vec2 c = floor(g);
	vec2 h = robe_hash2(c);
	vec2 q = fract(g) - 0.5 - (h - 0.5) * 0.08;
	if (pat == 1) {
		return length(q) - 0.17;
	}
	if (pat == 2) {
		return robe_tri(robe_rot(h.x * 6.2831853) * q, 0.18, 0.06);
	}
	if (pat == 4) {
		return robe_squiggle(robe_rot(h.x * 3.1415927) * q, 0.7, 0.13, 1.0, hw);
	}
	// 8 confetti: a dot, a triangle or a squiggle, each its own close shade
	int kind = int(floor(robe_hash(c + 11.3) * 3.0));
	which = float(kind) * 0.5;
	return robe_shape(kind, q, h, hw);
}


// `base` with the robe pattern laid over it at mesh point `p` (normal `nrm`, both in the
// mesh's frame), world height `wy`.
vec3 robe_pattern_at(vec3 base, vec3 p, vec3 nrm, float wy) {
	if (robe_pattern <= 0) {
		return base;
	}
	// (u, v) in metres round and up the garment; `u_alt` the same u with its join
	// moved to the other side, whose derivatives stand in at the join
	float u, u_alt, v;
	if (robe_map == 0) {
		float ang = atan(p.z, p.x) - robe_u0;
		ang = mod(ang + 3.1415927, 6.2831853) - 3.1415927;          // 0 on the outer side, the join at +-pi
		u = ang * robe_r;
		u_alt = (mod(ang, 6.2831853) - 3.1415927) * robe_r;         // the join on the outer side instead
		v = robe_shift.y - p.y;
	} else {
		float c = robe_c;
		float r = robe_r;
		float half_p = 2.0 * c + 3.1415927 * r;     // half the outline: front centre to back centre
		float s;
		if (p.y > c) {
			s = c + r * atan(p.y - c, -p.z);          // left end, front (0) to back (pi)
		} else if (p.y < -c) {
			s = -c - r * atan(-p.y - c, -p.z);        // right end
		} else if (p.z <= 0.0) {
			s = p.y;                                  // front
		} else {
			s = p.y >= 0.0 ? 2.0 * c + 3.1415927 * r - p.y : -(2.0 * c + 3.1415927 * r) - p.y;     // back, meeting at its centre
		}
		u = s;
		u_alt = mod(s, 2.0 * half_p) - half_p;
		v = p.x + robe_shift.y;
	}
	vec2 g1 = vec2(dFdx(u), dFdy(u));
	vec2 g2 = vec2(dFdx(u_alt), dFdy(u_alt));
	vec2 gu = dot(g1, g1) < dot(g2, g2) ? g1 : g2;
	float cell = robe_cell;
	vec2 uv = vec2(u, v) / cell;
	vec2 gx = vec2(gu.x, dFdx(v)) / cell;
	vec2 gy = vec2(gu.y, dFdy(v)) / cell;
	float n = 0.0;
	vec3 w = vec3(u, v, 0.0) / robe_cell * 0.7 + robe_seed;     // (in garment coordinates, so it agrees across joins)
	uv += (vec2(look_noise(w), look_noise(w + 31.7)) - 0.5) * 2.0 * robe_wobble;
	float px = max(max(length(gx), length(gy)), 1e-5);
	float which;
	float d = robe_sdf(uv, n, 0.5 * robe_stroke / cell, which);
	float cover = clamp(0.5 - d / px, 0.0, 1.0);
	float t = 0.5;
	if (look_span.x > look_span.y) {
		t = clamp((look_span.x - wy) / (look_span.x - look_span.y), 0.0, 1.0);
	}
	vec3 col = mix(robe_pat_top, robe_pat_bottom, t);
	col += (robe_pat_alt - robe_pat_top) * which;     // (confetti's shades, keeping the drift)
	return mix(base, col, cover);
}
