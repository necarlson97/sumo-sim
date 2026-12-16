// The ukiyo-e portrait's woodblock print (ukiyoe_portrait.gd), shared by its background (ukiyoe_bg.gdshader)
// and its figure (ukiyoe_figure.gdshader) so the two print as one sheet: the same paper, the same baren.
// Include after look.gdshaderinc. Positions `p` are the print's own pixels (UV * print_px); `u` is the
// print's scale (its short side over 1122, the size the look was tuned at); `s` the portrait's seed.
//
// Inks are laid multiplicatively in linear light, as they stack on paper: a layer of ink lets through
// `transmit` = ink / paper of the light, so `cov` layers of it leave paper * transmit^cov. The baren's
// rubbing makes `cov` uneven: curly worms where it lifted the ink (paper showing) or pooled it, and a faint
// weave from the pad's cloth.

uniform float print_worms = 0.28;       // how much the baren's worms lift the ink
uniform float print_worms_dark = 0.18;  // and how much ink pools along the others
uniform float print_weave = 0.17;       // the faint grid in the ink
uniform float print_paper_grain = 0.12; // the worms darkening bare paper
uniform float print_u = 0.0;            // the print's scale `u` given outright (a page of many pictures,
                                        // ukiyoe_crowd.gd, keeps one grain over all); 0: from its size

// the print's scale: px per px at 1122 (print_u, else its short side over 1122)
float up_u(vec2 size) {
	return print_u > 0.0 ? print_u : min(size.x, size.y) / 1122.0;
}

vec3 up_lin(vec3 c) {
	return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

vec3 up_srgb(vec3 c) {
	c = clamp(c, 0.0, 1.0);
	return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(vec3(0.0031308), c));
}

float up_hash(vec2 p) {
	vec3 q = fract(vec3(p.xyx) * 0.1031);
	q += dot(q, q.yzx + 33.33);
	return fract((q.x + q.y) * q.z);
}

// smooth 2D value noise in 0..1, features about `cell` px across; `s` picks a field (cheaper than
// look_noise's 3D: four hashes, not eight)
float up_noise(vec2 p, float cell, float s) {
	vec2 x = p / cell + vec2(s * 17.13, s * 31.71);
	vec2 i = floor(x);
	vec2 f = x - i;
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(up_hash(i), up_hash(i + vec2(1.0, 0.0)), f.x),
	           mix(up_hash(i + vec2(0.0, 1.0)), up_hash(i + vec2(1.0, 1.0)), f.x), f.y);
}

// broad soft noise (0..1) without value noise's square cells: three octaves, each on a turned grid
float up_soft(vec2 p, float cell, float s) {
	mat2 r1 = mat2(vec2(0.825, 0.565), vec2(-0.565, 0.825));
	mat2 r2 = mat2(vec2(0.362, -0.932), vec2(0.932, 0.362));
	return up_noise(r1 * p, cell, s) * 0.5 + up_noise(r2 * p, cell * 0.53, s + 0.37) * 0.3
		+ up_noise(p, cell * 0.29, s + 0.71) * 0.2;
}

// noise along one axis (-1..1), for edges that wander
float up_noise1(float x, float cell, float s) {
	float xs = x / cell + s * 23.7;
	float i = floor(xs);
	float f = xs - i;
	f = f * f * (3.0 - 2.0 * f);
	return mix(up_hash(vec2(i, s)), up_hash(vec2(i + 1.0, s)), f) * 2.0 - 1.0;
}

// contour lines of smooth noise, `width` px wide everywhere (distance to the contour is about
// |sin(k n)| / (k |grad n|)), so flat spots don't fill in as blobs
float up_curls(vec2 p, float cell, float k, float width, float s) {
	// up_noise and its gradient (per px) from the same four hashes
	vec2 x = p / cell + vec2(s * 17.13, s * 31.71);
	vec2 i = floor(x);
	vec2 f = x - i;
	vec2 w = f * f * (3.0 - 2.0 * f);
	vec2 dw = 6.0 * f * (1.0 - f) / cell;
	float ha = up_hash(i), hb = up_hash(i + vec2(1.0, 0.0));
	float hc = up_hash(i + vec2(0.0, 1.0)), hd = up_hash(i + vec2(1.0, 1.0));
	float e = ha - hb - hc + hd;
	float n = ha + (hb - ha) * w.x + (hc - ha) * w.y + e * w.x * w.y;
	vec2 g = dw * vec2(hb - ha + e * w.y, hc - ha + e * w.x);
	float dist = abs(sin(n * k)) / (k * length(g) + 1e-6);
	return clamp(1.0 - dist / width, 0.0, 1.0);
}

// the baren's grain: a dense field of tiny curly worms, -1 (paper showing through) .. +1 (ink pooled)
float up_squiggles(vec2 p, float u, float s) {
	return up_curls(p, 5.0 * u, 20.0, 0.8 * u, s + 1.37) * 0.8 - up_curls(p, 5.0 * u, 20.0, 0.9 * u, s + 2.71);
}

// the ink's coverage left by the baren (passes 1 where ink pooled): the worms and the weave
float up_baren(vec2 p, float u, float s) {
	float sq = up_squiggles(p, u, s);
	float per = 11.25 * u;
	float weave = (0.5 + 0.5 * sin(p.x * TAU / per)) * (0.6 + 0.4 * sin(p.y * TAU / per));
	float patchy = up_noise(p, 30.0 * u, s + 5.3);         // the rubbing was uneven
	float k = sq < 0.0 ? print_worms * (0.6 + 0.8 * patchy) : print_worms_dark;
	return clamp(1.0 + k * sq - print_weave * weave, 0.0, 1.5);
}

// bare paper (linear): its fibre, and the worms' faint marks on it
vec3 up_paper(vec2 p, float u, float s, vec3 paper_lin) {
	float fbm = (up_noise(p, 3.0 * u, s + 8.1) + 0.5 * up_noise(p, 1.5 * u, s + 9.4)) / 1.5;
	float speck = up_hash(floor(p) + s * 7.7);
	float worms = clamp(up_squiggles(p, u, s + 21.0), 0.0, 1.0);
	return paper_lin * (1.0 + 0.035 * (fbm - 0.5) + 0.02 * (speck - 0.5) - print_paper_grain * worms);
}

// what a layer of ink of colour `ink_lin` lets through on paper `paper_lin`
vec3 up_transmit(vec3 ink_lin, vec3 paper_lin) {
	return clamp(ink_lin / max(paper_lin, vec3(1e-4)), vec3(0.005), vec3(1.0));
}
