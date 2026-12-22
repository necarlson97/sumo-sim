// The gyoji's robe patterns' shapes and colours (robe_pattern.gdshaderinc lays them on the 3D robe's
// garment coordinates; ukiyoe_figure.gdshader flat on the ukiyo-e portrait's robe). Patterns by boldness
// (gyoji_dress.gd PATTERNS): 0 solid, 1 small sparse dots, 2 rounded triangles, 3 chevrons, 4 squiggles,
// 5 large polka dots, 6 seigaiha, 7 ichimatsu, 8 confetti. robe_sdf works in cell units.

uniform int robe_pattern = 0;
uniform vec3 robe_pat_top : source_color = vec3(1.0);
uniform vec3 robe_pat_bottom : source_color = vec3(1.0);
uniform vec3 robe_pat_alt : source_color = vec3(1.0);    // confetti's squiggles (its triangles halfway)
uniform float robe_cell = 0.1;      // m, a cell's side (limbs: near it, a whole number round)
uniform float robe_stroke = 0.02;   // m, every line's width
uniform float robe_seed = 0.0;      // per gyoji, so two of the same motif differ
uniform float robe_wobble = 0.06;   // of a cell: how far low-detail noise bends the shapes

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
