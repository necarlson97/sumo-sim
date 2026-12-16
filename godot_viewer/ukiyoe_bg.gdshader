// The ukiyo-e portrait's background (ukiyoe_portrait.gd; placed by ukiyoe_bg.gd), printed as a woodblock:
//
//   paper   warm, with fibre (ukiyoe_print.gdshaderinc); the clouds are paper left bare
//   sky     one block printed with a bokashi: ink dense at the top, wiped to nothing at sky_fade of the
//           height, its wipe wandering a little across; the ink in the stable's hue
//   clouds  kumo: tiers of long lenses stacked and offset, smooth-unioned so the sky reaches in between
//           tiers as tongues with round tips, their edges cut ragged; drifting with the wind (cloud_shift)
//           and each lens meandering a little (t)
//   ground  2-3 dry-brush strokes along the bottom: humped tops, dry slivers flicking out at the ends, the
//           odd paper streak, a horizontal fibre
//   print   each block stops short of the paper's edge by a rough margin, the odd chip out of it; the
//           baren's worms and weave in the ink
//
// After scripts/ukiyoe_bg.py (git history), which made the same as stills.
shader_type canvas_item;
#include "res://look.gdshaderinc"
#include "res://ukiyoe_print.gdshaderinc"

const int MAX_LENS = 48;
const int MAX_SLIVER = 18;

uniform vec2 print_px = vec2(1080.0, 1440.0);
uniform float seed = 0.0;
uniform float t = 0.0;                  // seconds, for the lenses' meander (the drift is cloud_shift)
uniform vec3 paper : source_color = vec3(0.886, 0.761, 0.592);
uniform vec3 sky_transmit = vec3(0.3);  // a full layer of the sky's ink (linear, up_transmit)
uniform vec3 ground_transmit = vec3(0.5);
uniform float sky_fade = 0.83;          // share of the height where the bokashi has wiped to nothing
uniform float sky_curve = 1.7;          // the bokashi: ink 1 - y^curve, holding, then wiping
uniform float margin = 0.013;           // share of the short side: bare paper round every block
uniform float edge_rough = 0.0045;      // share of the short side: how far a block's edge wanders
uniform float edge_rag = 3.0;           // px at 1122: the fine ragged fibre of its edge
uniform float cloud_rag = 5.0;          // px at 1122: the scale of a cloud's cut edge
uniform float cloud_rag_k = 0.8;        // how far it moves in and out, in cloud_rag
uniform float meander = 1.0;            // the lenses' wandering, a share of what's planned
uniform vec4 sky_rect = vec4(0.0);      // the sky block's rect (px; zero: the whole print), its margin inside it
uniform vec4 sky_pigment = vec4(0.0);   // a > 0: the sky printed as this opaque pigment (as the figures' colours),
                                        // not a see-through ink (a pale blue or green can't print over warm paper)

// clouds: lens_c (centre x, centre y, half length, half height), lens_p (tip sharpness, cloud, phase, -)
uniform int lens_n = 0;
uniform vec4 lens_c[48];
uniform vec4 lens_p[48];
uniform vec4 cloud_shift = vec4(0.0);   // each cloud's drift (px)
uniform vec4 cloud_k = vec4(12.0);      // each cloud's smoothing (px): the round tips between tiers
uniform vec4 cloud_y0 = vec4(0.0);      // each cloud's band (px, meander and smoothing included): outside
uniform vec4 cloud_y1 = vec4(0.0);      // it, its lenses aren't looked at
// ground: strokes (a, b, thickness, peak share), slivers (x0, y, x1, half width), streaks (x, y, length, -)
uniform int stroke_n = 0;
uniform vec4 strokes[3];
uniform int sliver_n = 0;
uniform vec4 slivers[18];
uniform int streak_n = 0;
uniform vec4 streaks[2];

float lens_sdf(vec2 p, vec2 c, float a, float b, float tip) {
	float q = pow(abs(p.x - c.x) / a, tip) + pow((p.y - c.y) / b, 2.0);
	return (sqrt(q) - 1.0) * b;
}

float smin(float a, float b, float k) {
	float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0);
	return mix(b, a, h) - k * h * (1.0 - h);
}

float capsule_sdf(vec2 p, vec2 a, vec2 b, float r) {
	vec2 d = b - a;
	float h = clamp(dot(p - a, d) / max(dot(d, d), 1e-9), 0.0, 1.0);
	return length(p - a - h * d) - r;
}

float cone_sdf(vec2 p, vec2 a, vec2 b, float ra, float rb) {
	vec2 d = b - a;
	float h = clamp(dot(p - a, d) / max(dot(d, d), 1e-9), 0.0, 1.0);
	return length(p - a - h * d) - mix(ra, rb, h);
}

// 1 inside the printed area, a rough margin of bare paper round it (antialiased)
float block_edge(vec2 p, vec2 size, float u, float s) {
	float sh = min(size.x, size.y);
	float m = margin * sh;
	float r = edge_rough * sh;
	// far from every edge (past the furthest the edge can wander, chips included): inside
	float reach = m + 2.5 * r + edge_rag * u + 2.0;
	if (min(min(p.x, size.x - p.x), min(p.y, size.y - p.y)) > reach) {
		return 1.0;
	}
	float inside = 1.0;
	for (int side = 0; side < 4; side++) {
		float along = side < 2 ? p.x : p.y;
		float v = side == 0 ? p.y : side == 1 ? size.y - 1.0 - p.y : side == 2 ? p.x : size.x - 1.0 - p.x;
		float ss = s + float(side) * 17.3;
		float wob = m + r * (0.45 * up_noise1(along, 140.0 * u, ss) + 0.35 * up_noise1(along, 28.0 * u, ss + 1.1))
			+ edge_rag * u * (0.6 * up_noise1(along, 5.0 * u, ss + 2.2) + 0.4 * up_noise1(along, 2.0 * u, ss + 3.3));
		// the odd chip out of the edge: a small rounded bite
		float half_w = max(3.0 * u, 2.0);
		float cell = floor(along / (half_w * 2.0));
		float h = up_hash(vec2(cell, ss * 4.4));
		float off = (along / (half_w * 2.0) - cell - 0.5) * 2.0;
		float chip = h < 0.012 ? sqrt(clamp(1.0 - off * off, 0.0, 1.0)) * mix(0.5, 1.2, h / 0.012) : 0.0;
		wob += chip * r;
		inside *= clamp(v - wob + 0.5, 0.0, 1.0);
	}
	return inside;
}

float clouds(vec2 p, float u) {
	float d[4] = float[4](1e5, 1e5, 1e5, 1e5);
	bvec4 near = bvec4(p.y > cloud_y0.x && p.y < cloud_y1.x, p.y > cloud_y0.y && p.y < cloud_y1.y,
		p.y > cloud_y0.z && p.y < cloud_y1.z, p.y > cloud_y0.w && p.y < cloud_y1.w);
	if (!any(near)) {
		return 0.0;
	}
	for (int i = 0; i < MAX_LENS; i++) {
		if (i >= lens_n) {
			break;
		}
		vec4 c = lens_c[i];
		vec4 q = lens_p[i];
		int k = int(q.y);
		if (!near[k]) {
			continue;
		}
		float ph = q.z;
		vec2 centre = vec2(c.x + cloud_shift[k], c.y + meander * c.w * 0.10 * sin(t * 0.225 + ph));
		float a = c.z * (1.0 + meander * 0.05 * sin(t * 0.175 + ph * 1.7));
		float di = lens_sdf(p, centre, a, c.w, q.x);
		d[k] = d[k] > 9e4 ? di : smin(d[k], di, cloud_k[k]);
	}
	// 3D noise here (2D value noise leaves axis-aligned steps in a hard cut); only inside the cloud bands
	float rag = (0.6 * look_noise(vec3(p / (30.0 * u), seed + 31.0)) + 0.3 * look_noise(vec3(p / (6.0 * u), seed + 32.0))
		+ 0.1 * look_noise(vec3(p / (2.0 * u), seed + 33.0))) - 0.5;
	float m = 0.0;
	for (int k = 0; k < 4; k++) {
		m = max(m, clamp(0.5 - (d[k] + rag * cloud_rag_k * cloud_rag * u), 0.0, 1.0));
	}
	return m;
}

float ground(vec2 p, vec2 size, float u) {
	float H = size.y;
	float bottom = H * 0.992 + up_noise1(p.x, 40.0 * u, seed + 41.0) * H * 0.003;
	float mask = 0.0;
	for (int i = 0; i < 3; i++) {
		if (i >= stroke_n) {
			break;
		}
		vec4 st = strokes[i];
		float uu = (p.x - st.x) / (st.y - st.x);
		float v = uu < st.w ? (st.w - uu) / st.w : (uu - st.w) / (1.0 - st.w);   // 0 at the peak, 1 at the ends
		float dome = pow(sqrt(clamp(1.0 - v * v, 0.0, 1.0)), 0.8);
		float top = bottom - st.z * dome + up_noise1(p.x, 300.0 * u, seed + 42.0 + float(i)) * H * 0.004;
		float body = clamp(p.y - top + 0.5, 0.0, 1.0) * clamp(bottom - p.y + 0.5, 0.0, 1.0)
			* step(0.0, uu) * step(uu, 1.0);
		mask = max(mask, body);
	}
	for (int i = 0; i < MAX_SLIVER; i++) {
		if (i >= sliver_n) {
			break;
		}
		vec4 sl = slivers[i];
		mask = max(mask, clamp(0.5 - capsule_sdf(p, sl.xy, vec2(sl.z, sl.y), sl.w), 0.0, 1.0));
	}
	for (int i = 0; i < 2; i++) {
		if (i >= streak_n) {
			break;
		}
		vec4 sk = streaks[i];
		float d = cone_sdf(p, sk.xy, sk.xy + vec2(sk.z, H * 0.001), H * 0.0022, H * 0.0006);
		mask = min(mask, clamp(d + 0.5, 0.0, 1.0));
	}
	// a horizontal fibre: the brush's hairs
	float fibre = up_noise(vec2(p.x / 12.0, p.y), u, seed + 44.0);
	return mask * (0.75 + 0.25 * step(0.3, fibre));
}

void fragment() {
	vec2 size = print_px;
	vec2 p = UV * size;
	float u = up_u(size);
	vec3 paper_lin = up_lin(paper);
	vec3 img = up_paper(p, u, seed, paper_lin);

	// the sky: bokashi from the top, clouds left bare
	vec4 sr = sky_rect.z > 0.0 ? sky_rect : vec4(0.0, 0.0, size);
	float ty = clamp((p.y - sr.y) / (sky_fade * sr.w), 0.0, 1.0);
	float dens = 1.0 - pow(ty, sky_curve);
	dens = clamp(dens + (up_noise(p, 260.0 * u, seed + 51.0) - 0.5) * 0.10 * sin(PI * ty), 0.0, 1.0);
	float sky = dens > 0.0 ? dens * (1.0 - clouds(p, u)) : 0.0;
	sky = sky > 0.0 ? sky * block_edge(p - sr.xy, sr.zw, u, seed + 61.0) : 0.0;
	if (sky > 0.0 && sky_pigment.a > 0.0) {
		float cov = sky * up_baren(p, u, seed + 71.0);
		vec3 pig = up_lin(sky_pigment.rgb) * up_paper(p, u, seed, vec3(1.0));
		img = mix(img, pig, clamp(cov, 0.0, 1.0)) * (1.0 - 0.3 * max(cov - 1.0, 0.0));
	} else if (sky > 0.0) {
		img *= pow(sky_transmit, vec3(sky * up_baren(p, u, seed + 71.0)));
	}

	// the ground: its own block, over the sky
	float g = p.y > size.y * 0.85 ? ground(p, size, u) : 0.0;
	g = g > 0.0 ? g * block_edge(p, size, u, seed + 81.0) : 0.0;
	if (g > 0.0) {
		img *= pow(ground_transmit, vec3(g * up_baren(p, u, seed + 91.0)));
	}
	COLOR = vec4(up_srgb(img), 1.0);
}
