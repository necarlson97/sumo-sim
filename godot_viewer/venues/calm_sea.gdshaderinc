// A calm sea (calm_sea.gd), shared by its two sides: calm_sea.gdshader the
// top (translucent: SEA_TOP), calm_sea_under.gdshader the underside. One big
// plane at the water's height, almost flat
// colour, taking the sun's cast shadows (the platforms', the rafts', the
// crowd's), with thin white lines round every floating body: a contact line
// hugging its waterline and, now and then, a line born there that travels
// out, slows and fades, as if the body's slight bob sent it. Closed form in
// the replay clock (`now`): a line born at tb is at the body's waterline
// offset by how far it has travelled since. Far off the water fades into the
// sky's horizon colour (`far`, as emission, so it meets the sky exactly).
// From below (the camera under the sea, calm_sea.gd's underwater look) the
// underside is Snell's window, toon-style and low detail: straight up, a
// bright disc of sky (two flat bands), a crisp bright ring at the critical
// angle (48.6 degrees off vertical, where the whole horizon is squeezed), and
// past it the water's own dark reflection (total internal reflection), in two
// flat bands. The window is see-through (discarded), so what is above the
// water shows, but for the foam as dark slivers and a band of halftone dots
// growing toward the ring; past the ring the reflection is halftone dots too,
// sparse by the ring and solid only near grazing (`tir_solid`), so a glance
// away from straight up isn't a wall.
// fwidth is only ever taken outside branches (it is garbage along a branch's
// edge).

#include "res://look.gdshaderinc"

uniform vec3 water : source_color = vec3(0.78, 0.84, 0.90);
uniform vec3 water_alt : source_color = vec3(0.76, 0.82, 0.89);    // the big slow patches
uniform vec3 water_down : source_color = vec3(0.70, 0.80, 0.90);   // looking straight down (the water at grazing angles is `water`)
uniform vec2 incidence = vec2(0.15, 0.85);   // how steeply the eye looks down (cos from the surface's normal): water .. water_down
uniform vec3 line_color : source_color = vec3(0.95, 0.97, 0.99);
uniform vec3 foam_color : source_color = vec3(0.90, 0.94, 0.97);   // the top foam net
uniform vec3 line2_color : source_color = vec3(0.84, 0.90, 0.95);   // the second, larger foam net
uniform vec3 tint_near = vec3(0.97, 1.0, 0.99);      // the water's colour times this near the camera ...
uniform vec3 tint_far = vec3(1.0, 0.99, 1.0);        // ... and this far off (calm_sea.gd: a small hue turn each way)
uniform vec2 tint_dist = vec2(3.0, 70.0);    // m: near .. far
uniform vec3 far : source_color = vec3(0.90, 0.92, 0.95);
uniform vec3 shade : source_color = vec3(0.70, 0.72, 0.86);
uniform float now = 0.0;

// floating bodies: a = (centre x, centre z, half x, half z), b = (yaw, corner
// radius, phase s, strength), c = (in s, out s: when it floats, so lines are
// born only then; contact line on 1/off 0, width scale: a far body's lines are
// wider and carry further before they fade with distance)
uniform vec4 body_a[32];
uniform vec4 body_b[32];
uniform vec4 body_c[32];
uniform int body_n = 0;

uniform float period = 6.0;       // s between lines born at a body
uniform float travel = 2.4;       // m a line travels before it stops (it slows as it goes)
uniform float slow = 5.0;         // s: how fast it slows (exponential)
uniform float life = 15.0;        // s a line lasts, fading
uniform float line_w = 0.035;     // m, half the width of a fresh line
uniform float line_alpha = 0.55;
uniform float contact_w = 0.05;   // m: the contact line's half width
uniform float contact_alpha = 0.7;
uniform float wobble = 0.12;      // m the lines wander off the body's offset outline
uniform float wobble_freq = 0.35; // per metre

uniform float patch_scale = 0.12;   // per metre
uniform float patch_drift = 0.008;
uniform float patch_alpha = 0.6;

// foam cells (a toon sea's): a slowly churning Voronoi net of light lines,
// each cell's point circling its home, the net bent a little by big noise;
// finer noise wiggles the lines and swells, thins and breaks them into
// splotches (the junctions' fillets stay, as blobs), over a second, larger
// net in its own colour
uniform float cell_size = 3.84;      // m across a cell
uniform float cell_w = 0.02;           // m, half a foam line's width
uniform float cell_alpha = 0.6;
uniform float cell_speed = 0.35;     // rad/s each point circles at (times `churn`)
uniform float churn = 0.5;           // how fast the nets change shape (points circling, warps, swells, wiggles): a share of the clock
uniform float cell_round = 0.17;     // in cells: the corners' radius
uniform float cell_warp = 0.35;      // in cells: how far big noise bends the net (features ~3 cells) ...
uniform float cell_warp2 = 0.22;     // ... and a second octave (features about a cell), so no edge stays straight
uniform float edge_bump = 0.05;      // m: noise widening the lines (never thinning them), lumping lines and cells ...
uniform float edge_bump_freq = 1.6;  // ... per m
uniform float splotch_freq = 0.75;   // per m: the noise that swells the lines
uniform vec2 splotch = vec2(0.45, 0.7);   // noise from where a line starts swelling .. is at its widest
uniform float splotch_max = 3.2;     // how many times cell_w (the narrowest) a line swells to
uniform float wiggle = 0.06;         // m the fine noise moves the lines
uniform float wiggle_freq = 1.4;     // per m
uniform float wiggle2 = 0.012;       // m: a finer wobble on the edges ...
uniform float wiggle2_freq = 8.0;    // ... per m (features 5-20 cm)
uniform vec2 drift = vec2(0.3, 0.1);   // m/s the top net moves (calm_sea.gd: a share of the venue's wind)
uniform float cell_far = 160.0;      // m: gone by here (thinner than the pixels they widen and fade, keeping the tone)
// the second, larger net under it (its own points, drift and churn)
uniform float cell2_scale = 1.35;     // its cells, as a share of the first's
uniform float cell2_alpha = 0.9;
uniform float cell2_w = 0.02;
uniform float cell2_round = 0.12;   // its corners' radius, in its cells
// halftone round the top net: dots off a line's edge, biggest by it and
// shrinking to nothing by `dot_reach`; not an even screen but one dot per
// `dot_grid` cell at a random spot and of a random size, both wandering slowly
uniform float dot_grid = 0.41;       // m: a dot's cell
uniform float dot_r = 0.275;         // m: the biggest a dot gets (right by a line)
uniform float dot_reach = 0.35;      // m from a line's edge where they've shrunk to nothing
uniform vec2 dot_size = vec2(0.35, 1.0);   // each dot's own size, a share of dot_r (random, wandering)
uniform float dot_wander = 0.05;     // rad/s: how fast spots and sizes wander
uniform float drift2_share = 0.45;   // the second net moves at this share of `drift` (deeper, slower)

uniform vec2 far_fade = vec2(25.0, 260.0);   // m from the camera: the water gives way to `far`
uniform float line_far = 45.0;      // m: lines gone by here (they'd shimmer)

// the underside (Snell's window)
uniform vec3 under_sky : source_color = vec3(0.96, 0.97, 0.99);    // the window's middle
uniform vec3 under_sky_edge : source_color = vec3(0.86, 0.91, 0.96);
uniform vec3 under_ring : source_color = vec3(1.0, 1.0, 1.0);
uniform vec3 under_tir : source_color = vec3(0.55, 0.68, 0.80);    // reflection just past the ring
uniform vec3 under_far : source_color = vec3(0.42, 0.56, 0.72);    // ... and further out
uniform float critical = 0.6613;     // cos of the critical angle (48.6 degrees)
uniform float window_band = 0.9;     // cos where the window's middle band ends
uniform float ring_w = 0.012;        // in cos: the ring's half width
uniform float tir_band = 0.42;       // cos where the reflection's far band starts
uniform float under_lines = 0.5;     // how dark the foam shows from below
uniform float window_dots = 0.09;    // in cos: inside the ring, a band of halftone dots growing toward it
uniform float dot_px = 7.0;          // the dots' screen cell, px
uniform float tir_solid = 0.12;      // cos: past the ring the reflection's dots grow from nothing to solid here (near grazing)

#ifdef SEA_TOP
// the top is translucent: what is under the water (floats, hulls, the whale,
// a pillar's foot) shows through as a light silhouette, fading with how much
// water the eye looks through (from the depth behind the surface)
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;
uniform vec3 sub_color : source_color = vec3(0.95, 0.98, 1.0);
uniform float sub_depth = 0.9;       // m of water (along the eye's ray) the light falls to 1/e over
uniform float sub_alpha = 0.85;      // how light right under the surface
#endif

varying vec3 wpos;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

vec2 hash2(vec2 p) {
	p = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)));
	return fract(sin(p) * 43758.5453);
}

vec2 cell_point(vec2 g, float t, vec2 sd) {
	vec2 o = hash2(g + sd);      // (sd: which net, the second hashes other points)
	return 0.5 + 0.38 * sin(t * cell_speed * (0.7 + 0.6 * o.yx) + 6.2831 * o);
}

// signed distance (in cells) to the edge of this cell's shape at x: the
// Voronoi cell with its corners rounded (radius cell_round), so each cell is
// a rounded blob; negative in the fillets at the junctions, which the foam
// fills, so the lines thicken into the junctions as a toon sea's do
float cell_edge(vec2 x, float t, vec2 sd, float rnd) {
	vec2 n = floor(x);
	vec2 f = fract(x);
	vec2 mg = vec2(0.0);
	vec2 mr = vec2(0.0);
	float md = 8.0;
	for (int j = -1; j <= 1; j++)
	for (int i = -1; i <= 1; i++) {
		vec2 g = vec2(float(i), float(j));
		vec2 r = g + cell_point(n + g, t, sd) - f;
		float d = dot(r, r);
		if (d < md) { md = d; mr = r; mg = g; }
	}
	float e1 = 8.0;
	float e2 = 8.0;
	for (int j = -2; j <= 2; j++)
	for (int i = -2; i <= 2; i++) {
		vec2 g = mg + vec2(float(i), float(j));
		vec2 r = g + cell_point(n + g, t, sd) - f;
		if (dot(mr - r, mr - r) > 1e-5) {
			float e = dot(0.5 * (mr + r), normalize(r - mr));
			if (e < e1) { e2 = e1; e1 = e; } else if (e < e2) { e2 = e; }
		}
	}
	return rnd - length(max(vec2(rnd) - vec2(e1, e2), 0.0));
}

// one foam net's coverage at p (m): lines `w` wide along the rounded cells'
// edges, the junctions' fillets filled
// one foam net at p (m): (signed distance to its cells' rounded edges, the
// line's half width there); every bit of noise only moves or widens a line
vec2 foam_field(vec2 p, float size, float w, float rnd, float t, float salt, vec2 sd) {
	// fine wiggle, in metres
	p += wiggle * (vec2(look_noise(vec3(p * wiggle_freq, salt + 70.0 + t * 0.1)), look_noise(vec3(p * wiggle_freq, salt + 90.0 + t * 0.1))) - 0.5) * 2.0;
	p += wiggle2 * (vec2(look_noise(vec3(p * wiggle2_freq, salt + 110.0 + t * 0.2)), look_noise(vec3(p * wiggle2_freq, salt + 130.0 + t * 0.2))) - 0.5) * 2.0;
	// splotches: the line's width swells along it (never under w)
	float sn = look_noise(vec3(p * splotch_freq, salt + 40.0 + t * 0.06));
	w *= mix(1.0, splotch_max, smoothstep(splotch.x, splotch.y, sn));
	vec2 cp = p / size;
	cp += cell_warp * (vec2(look_noise(vec3(cp * 0.35, salt + t * 0.02)), look_noise(vec3(cp * 0.35, salt + 16.0 + t * 0.02))) - 0.5) * 2.0;
	cp += cell_warp2 * (vec2(look_noise(vec3(cp * 1.2, salt + 5.0 + t * 0.05)), look_noise(vec3(cp * 1.2, salt + 9.0 + t * 0.05))) - 0.5) * 2.0;
	rnd *= mix(0.4, 2.2, look_noise(vec3(cp * 0.6, salt + 170.0)));      // some cells round blobs, some sharper
	float e = cell_edge(cp, t, sd, rnd) * size;
	e -= edge_bump * look_noise(vec3(p * edge_bump_freq, salt + 150.0 + t * 0.08));     // lumps: only ever wider
	return vec2(e, w);
}

// one foam net's coverage at p (m): lines along the rounded cells' edges, the
// junctions' fillets filled
float foam(vec2 p, float size, float w, float rnd, float t, float px, float salt, vec2 sd, out float gap) {
	vec2 f = foam_field(p, size, w, rnd, t, salt, sd);
	gap = f.x - f.y;                       // from the line's edge (> 0: out in the water)
	float e = f.x;
	w = f.y;
	float ep = max(fwidth(e), 1e-5);       // a pixel across the line here, m (its own slope: crisp at a glance too)
	float we = max(w, ep * 0.75);         // never thinner than the pixels (no shimmer) ...
	float faint = mix(w / we, 1.0, 1.0 - smoothstep(-ep, ep, e));     // ... but as faint as they'd be (the fillets are whole)
	return (1.0 - smoothstep(we - ep * 0.5, we + ep * 0.5, e)) * faint;     // (a crisp edge)
}

// the halftone dots at p, `gap` m out from the net's edge: the dot of p's
// cell (a random spot that wanders round its home, a random size that drifts),
// sized by the pixel's own gap, so dots swell into the line and shrink away
float foam_dots(vec2 p, float gap, float t) {
	vec2 g0 = floor(p / dot_grid);
	float fall = 1.0 - smoothstep(0.0, dot_reach, gap);
	int reach = int(ceil(dot_r / dot_grid + 0.5));      // neighbours whose dot can reach here
	float best = 1e9;
	for (int j = -reach; j <= reach; j++)
	for (int i = -reach; i <= reach; i++) {
		vec2 g = g0 + vec2(float(i), float(j));
		vec2 h = hash2(g + vec2(71.0, 3.0));
		vec2 h2 = hash2(g + vec2(9.0, 47.0));
		float s = mix(dot_size.x, dot_size.y, 0.5 + 0.5 * sin(t * dot_wander * (0.6 + 0.8 * h2.x) + 6.2831 * h2.y));
		float a = t * dot_wander * (0.7 + 0.6 * h.y) * (h2.x < 0.5 ? 1.0 : -1.0) + 6.2831 * h.x;
		vec2 c = (g + 0.25 + 0.5 * h) * dot_grid + vec2(cos(a), sin(a)) * dot_grid * 0.2;
		best = min(best, length(p - c) - dot_r * s * fall);
	}
	float aa = max(fwidth(best), 1e-5);
	return (1.0 - smoothstep(-aa * 0.5, aa * 0.5, best)) * step(1e-4, fall);
}

float sd_round_rect(vec2 p, vec2 h, float r) {
	vec2 q = abs(p) - h + vec2(r);
	return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

void fragment() {
	vec2 p = wpos.xz;
	float px = max(length(fwidth(p)), 1e-4);      // a pixel's size here, m (outside every branch)
	float dist = length(wpos - CAMERA_POSITION_WORLD);
	float vy = normalize(wpos - CAMERA_POSITION_WORLD).y;      // > 0: looking up at the underside
	float vw = max(fwidth(vy), 1e-5);

	// big, slow, low-contrast patches with a crisp, wobbly edge
	float n = look_noise(vec3(p * patch_scale + vec2(now * patch_drift, now * patch_drift * 0.4), 3.0)) * 0.7
		+ look_noise(vec3(p * patch_scale * 2.9, 11.0 + now * 0.01)) * 0.3;
	float pw = max(fwidth(n), 1e-5);
	vec3 col = mix(water, water_alt, smoothstep(0.55 - pw, 0.55 + pw, n) * patch_alpha);
	// by the angle of incidence: deeper looking down, lighter at a glance
	float ndv = abs(normalize(CAMERA_POSITION_WORLD - wpos).y);
	col = mix(col, col * (water_down / water), smoothstep(incidence.x, incidence.y, ndv));

	// by distance: a subtle hue turn, greener near, bluer far
	col *= mix(tint_near, tint_far, smoothstep(tint_dist.x, tint_dist.y, dist));
#ifdef SEA_TOP
	// what is under the surface, by how much water is in front of it
	float zd = texture(depth_tex, SCREEN_UV).r;
	vec4 bv = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, zd, 1.0);
	float thick = zd <= 1e-6 ? 1e6 : length(bv.xyz / bv.w) - length(VERTEX);
	col = mix(col, sub_color, sub_alpha * exp(-max(thick, 0.0) / sub_depth));
#endif

	// the foam nets: the second, larger one in its own colour, the first over it
	float far_k = 1.0 - smoothstep(cell_far * 0.5, cell_far, dist);
	float gap1;
	float fl = foam(p - drift * now, cell_size, cell_w, cell_round, now * churn, px, 21.0, vec2(0.0), gap1) * far_k;
	float gap2;
	float fl2 = foam(p - drift * drift2_share * now, cell_size * cell2_scale, cell2_w, cell2_round, now * 0.8 * churn + 40.0, px, 63.0, vec2(57.0, 113.0), gap2) * far_k;
	col = mix(col, line2_color, fl2 * cell2_alpha);
	fl = max(fl, foam_dots(p - drift * now, gap1, now) * clamp(dot_r / (px * 1.5) - 0.4, 0.0, 1.0) * far_k);     // (gone before they'd speckle)
	col = mix(col, foam_color, fl);      // the top net in its own colour, a touch lighter than the water
	float foam_u = fl * cell_alpha;      // (what the underside shows of it)
	float lines = 0.0;                   // the bodies' lines, in line_color
	float wob = wobble * (look_noise(vec3(p * wobble_freq, 5.0 + now * 0.03)) - 0.5) * 2.0;
	int nl = int(ceil(life / period));
	for (int i = 0; i < body_n; i++) {
		vec4 a = body_a[i];
		vec4 b = body_b[i];
		vec4 c = body_c[i];
		vec2 q = p - a.xy;
		float cs = cos(b.x), sn = sin(b.x);
		q = vec2(cs * q.x - sn * q.y, sn * q.x + cs * q.y);
		float d = sd_round_rect(q, a.zw, b.y);
		if (d < -0.02 || d > (travel + 1.0) * c.w) continue;
		// the contact line, hugging the hull (only while it floats)
		bool afloat = now >= c.x && now <= c.y;
		if (afloat && c.z > 0.5) {
			float cw = contact_w * (0.8 + 0.4 * look_noise(vec3(p * 3.0, now * 0.4)));
			cw *= c.w;
			float cl = 1.0 - smoothstep(cw - px, cw + px, d);
			cl *= 1.0 - smoothstep(line_far * 0.6 * c.w, line_far * c.w, dist);
			lines = max(lines, contact_alpha * b.w * cl);
		}
		float dw = d + wob * smoothstep(0.0, 0.6, d);
		float k = floor((now - b.z) / period);
		for (int j = 0; j < nl; j++) {
			float tb = (k - float(j)) * period + b.z;
			if (tb < c.x || tb > c.y) continue;
			float age = now - tb;
			if (age < 0.0 || age > life) continue;
			float r = travel * c.w * (1.0 - exp(-age / slow));
			// it grows from a hair as it's born and thins back to nothing (no fade)
			float w = line_w * c.w * smoothstep(0.0, 1.2, age) * (1.0 - smoothstep(life * 0.3, life, age));
			float ln = 1.0 - smoothstep(w - px * 0.5, w + px * 0.5, abs(dw - r));
			ln *= 1.0 - smoothstep(line_far * 0.6 * c.w, line_far * c.w, dist);
			lines = max(lines, ln * line_alpha * b.w);
		}
	}
	// from below: Snell's window, see-through but for the foam and the dots by the ring
	float win = smoothstep(critical - vw, critical + vw, vy);
	vec2 dc = fract(FRAGCOORD.xy / dot_px) - 0.5;
	float dk = clamp(1.0 - (vy - critical) / window_dots, 0.0, 1.0);      // 1 at the ring .. 0 inward
	float dots = step(length(dc), 0.62 * sqrt(dk));
	float foamy = step(0.25, max(lines, foam_u));
	// past the ring (the reflection) a halftone too, sparse by the ring and solid only near grazing
	float kt = clamp((critical - vy) / max(critical - tir_solid, 1e-3), 0.0, 1.0);
	float tdots = step(length(dc), 0.75 * sqrt(kt));
	float keep = vy > critical ? max(foamy, dots) : tdots;     // (past the ring, no foam: just the reflection's dots)
	vec3 under = mix(under_sky_edge, under_tir * 0.9 + under_sky_edge * 0.1, step(0.25, max(lines, foam_u)) * under_lines);
	vec3 tir = mix(under_far, under_tir, smoothstep(tir_band - vw, tir_band + vw, vy));
	under = mix(tir, under, win);
	float ring = 1.0 - smoothstep(ring_w - vw, ring_w + vw, abs(vy - critical));
	under = mix(under, under_ring, ring);
	if (!FRONT_FACING && keep < 0.5 && ring < 0.5) {
		discard;
	}

	col = mix(col, line_color, lines);

	float f = smoothstep(far_fade.x, far_fade.y, dist);
	f = pow(f, 0.6);
	float above = FRONT_FACING ? 1.0 : 0.0;
	ALBEDO = col * (1.0 - f) * above;
#ifdef SEA_TOP
	ALPHA = 1.0;
#endif
	EMISSION = mix(under, far * f, above);
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, 0.2, 0.9);
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * mix(vec3(1.0), shade, s), LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
