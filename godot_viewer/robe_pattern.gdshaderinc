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

#include "res://robe_pattern_sdf.gdshaderinc"

uniform float robe_r = 0.05;        // m, the capsule's radius
uniform float robe_c = 0.0;         // m, the torso capsule's half straight length
uniform float robe_u0 = 0.0;        // rad: the limb's outer side, from its +X toward +Z
uniform int robe_map = 0;           // 0 limb (round Y), 1 torso (round its outline, X up)
uniform vec2 robe_shift = vec2(0.0);  // m added to the surface point (the torso capsules' rest heights, so their patterns line up)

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
