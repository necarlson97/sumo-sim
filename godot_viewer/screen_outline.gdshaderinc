// Bodies' ink outlines found in screen space, each pixel searching for its own edges
// (prototype, `--outlines=screen`; `--outlines=seeds` is the two-pass version being
// built, screen_outline_seedline.gdshaderinc:
// Style.toon then leaves out the hull, line-through and late passes, keeping the
// stencil mark). Two full-screen passes on one quad (Style.screen_outline), drawn
// after the opaque scene and the bodies' stencil marks, before the icons:
//
// screen_outline.gdshader, off the bodies: ink on pixels within the outline's
// width of a body in front of them, and on the body's own edge pixels, its stencil
// keeping the ink off every sample the body covers, so the line meets the body
// along the body's MSAA edge, as the hull did, and nothing behind shows between
// (the clash star used to, through the edge pixels' background samples).
// screen_outline_body.gdshader (ON_BODY), on the bodies: where one stands in front
// of another (or of itself: an arm across the torso), ink on the one behind, kept
// off the front one's samples by the depth test (see fragment()), then
// screen_outline_depth.gdshader (ON_BODY, DEPTH_ONLY) writes those pixels' depth
// at the front body's.
//
// Each pixel looks out along DIRS directions up to `max_px` pixels for the nearest
// edge of a body on its near side. Its distance to the edge is measured to the
// body's silhouette tangent at each edge pixel found (from the normal buffer: a
// silhouette's normal lies in the screen plane, pointing out), not to pixel
// centres, so the line's outer side is smooth, not stepped; where the normal faces
// the camera (a seam into the clay) the pixel centre's distance stands in.
// The ink's width is the hull's, `width` m, so it thins with distance.
//
// Which body a pixel shows comes from the normal-roughness buffer's roughness:
// toon.gdshader writes 127 - 8 * bucket (in 1/127ths): bucket 0 anything not a
// body (roughness 1, as before), 1 a body's part without a line of its own (body
// marks, sagari: never ink, never makes ink), 2 + wrestler an outlined body
// (a 0, b 1, others 3), less 2 levels a colour slot (0..3: which of that body's
// line colours, `line_colors`). MSAA keeps one sample's value (no averaging:
// measured), so every level is on a code.
//
// An edge between neighbouring pixels a (nearer this pixel) and b (further out)
// has b on its near side when b is an outlined body and b is nearer than a by more
// than the depth gap, or they sit at about one depth and a is not a body (the seam
// where a body meets the clay, a bale, a prop) or another body of lower id (two
// wrestlers pressed together: the line goes on one of them). The pixel itself must
// stand to b as a does (not b's own surface). A body's own segments meeting at a
// joint make no edge (one id, no depth gap), as with the hull.
//
// `debug` (--outline-debug=N, the off-body pass; the on-body one draws nothing):
// 1 the body each pixel reads (grey none, white mute, red a, green b, blue others);
// 2 the raw roughness | normals; 5 nothing drawn (the buffers' cost); 6 why each
// pixel is or isn't ink (magenta ink, red off any body, blue mute, green searched
// and no edge); 7 white where a level is off every code (none expected); 8 every
// ink pixel solid magenta; 9 the same, written nearest (depth questions); 10 the
// off-body pass alone; 11 how each edge was placed (green the part's curvature,
// blue MSAA's colours, red the pixel's centre); 12 coverage as grey; 13 distance /
// width / how as rgb.

uniform float width = 0.010;
uniform float depth_gap = 0.02;      // m: the least depth step that separates two surfaces (a back roll's overhang drew, a mawashi meeting the thigh did not, as with the hull)
uniform float gap_per_m = 0.002;     // ... plus this much per metre of distance
uniform int max_px = 8;
uniform vec3 ink : source_color = vec3(0.180, 0.184, 0.271);
uniform int debug = 0;
uniform vec4 line_colors[32];     // by body code * 4 + slot (Style.screen_tag; arrive linear)
uniform bool line_colors_set = false;
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;
uniform sampler2D nr_tex : hint_normal_roughness_texture, filter_nearest;
uniform sampler2D screen_tex : hint_screen_texture, filter_nearest;

const int DIRS = 12;
const float FOLD_DEG = 35.0;    // normals further apart than this across a depth step make a fold
const float NUDGE = 0.0005;     // the line's depth this share of its distance in front (1.5 mm at 3 m)
const float OFF_AXIS = 0.7;     // px: a tangent's distance may undercut the pixel's centre distance by at most this (an edge lies within its pixel; 1.5 let a tangent seen off to the side ink a tooth every few rows)
const float MIN_CONTRAST = 0.06;     // linear rgb: body and background colours closer than this can't place an edge

void vertex() {
	POSITION = vec4(VERTEX.xy, 1.0, 1.0);
}

// The bucket at pixel `ip`: -1 none, 0 mute, 1.. outlined (line_id + 1).
int body_at(ivec2 ip) {
	float v = 127.0 - texelFetch(nr_tex, ip, 0).a * 127.0;     // the roughness as written (measured: no flag bit here)
	int bucket = int(floor((v + 0.5) / 8.0));
	float sub = (v - 8.0 * float(bucket)) / 2.0;     // the part's colour slot, 0..3
	if (bucket < 1 || bucket > 7 || abs(sub - round(sub)) > 0.2 || round(sub) > 3.0) {
		return -1;
	}
	return bucket - 1;
}

// The colour slot (0..3) of the body part at pixel `ip` (see body_at).
int slot_at(ivec2 ip) {
	float v = 127.0 - texelFetch(nr_tex, ip, 0).a * 127.0;
	int bucket = int(floor((v + 0.5) / 8.0));
	return clamp(int(round((v - 8.0 * float(bucket)) / 2.0)), 0, 3);
}

// Linear depth (m along the view axis) at pixel `ip`: of the inverse projection only
// the rows that make view z and w, which depend on the stored depth alone.
float lin_of(float z, mat4 inv_proj) {
	return -(inv_proj[2][2] * z + inv_proj[3][2]) / (inv_proj[2][3] * z + inv_proj[3][3]);
}

// The stored depth at linear depth `lin` (lin_of's inverse).
float raw_of(float lin, mat4 inv_proj) {
	return -(inv_proj[3][2] + lin * inv_proj[3][3]) / (lin * inv_proj[2][3] + inv_proj[2][2]);
}

float lin_depth(ivec2 ip, mat4 inv_proj) {
	return lin_of(texelFetch(depth_tex, ip, 0).r, inv_proj);
}

// How surely b (depth zb, body kb) lies on the near side of an edge with a (za, ka),
// 0..1. Nearer than a by the depth gap: sure, ramping in over half a gap either side
// (the line fades as a step dies out toward an intersection, instead of flickering
// on and off pixel by pixel). At about one depth, b wins over no body (a seam into
// the clay, a bale, a prop) and over another body of lower id (two wrestlers
// pressed together: the line goes on one of them), unless b is clearly farther.
float near_side_s(float za, int ka, float zb, int kb) {
	if (kb < 1) {
		return 0.0;
	}
	float gap = depth_gap + gap_per_m * zb;
	float dz = za - zb;
	if (ka == -1 || ka >= 1 && kb > ka) {
		return smoothstep(-1.5 * gap, -0.5 * gap, dz);
	}
	return smoothstep(0.5 * gap, 1.5 * gap, dz);
}

bool near_side(float za, int ka, float zb, int kb) {
	return near_side_s(za, ka, zb, kb) > 0.5;
}

vec3 to_srgb(vec3 c) {
	return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(vec3(0.0031308), c));
}

vec3 to_linear(vec3 c) {
	return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

// Style.line_color on the body's colour as seen at `at` (lit / shaded): darkened
// 55%, 40% toward ink, a third back toward the colour.
// When the part's colour is known (Style.screen_tag: its slot's line colour, the
// hull's ink exactly), that.
vec3 line_at(ivec2 at, vec2 size) {
	at = clamp(at, ivec2(0), ivec2(size) - 1);
	int k = body_at(at);
	if (line_colors_set && k >= 1) {
		return line_colors[k * 4 + slot_at(at)].rgb;
	}
	vec3 c = to_srgb(texelFetch(screen_tex, at, 0).rgb);
	return to_linear(mix(mix(c * 0.45, to_srgb(ink), 0.4), c, 1.0 / 3.0));
}

// A body pixel's stored depth, read two pixels in from it (along `inward`) while
// that is still the same body, else one in, else its own. The resolved depth texture
// and the id buffer don't always keep the same MSAA sample, so an edge pixel can
// carry what is beside it (the background, or another body in front); one pixel in
// mostly can too, two in is the body's own. Taken as is, the line went hairline (a
// background depth sets its width), let icons behind draw over it, or inked a
// body's own edge pixels (its inside looked in front of it). (A median of the
// neighbourhood did as well, but its array and sort cost a millisecond a frame.)
float trusted_depth(ivec2 q, ivec2 inward, int kq, vec2 size) {
	ivec2 hi = ivec2(size) - 1;
	ivec2 r2 = clamp(q + 2 * inward, ivec2(0), hi);
	if (body_at(r2) == kq && body_at(clamp(q + inward, ivec2(0), hi)) == kq) {
		return texelFetch(depth_tex, r2, 0).r;
	}
	ivec2 r1 = clamp(q + inward, ivec2(0), hi);
	if (body_at(r1) == kq) {
		return texelFetch(depth_tex, r1, 0).r;
	}
	return texelFetch(depth_tex, q, 0).r;
}

// The same for a body pixel with no way in known: the nearest of its own and its
// four neighbours' of the same body. A pixel near the edge can carry what is
// behind (the background through MSAA), as can its neighbours along the edge, so
// "agrees with a neighbour" let it through and the body's own inside looked in front
// of it (a second line inside the outline). Erring nearer can only lose a pixel of
// ink where another body's depth came through instead.
float own_depth(ivec2 q, int kq, vec2 size, mat4 inv_proj) {
	ivec2 hi = ivec2(size) - 1;
	float z = texelFetch(depth_tex, q, 0).r;
	for (int i = 0; i < 4; i++) {
		ivec2 o = i == 0 ? ivec2(1, 0) : i == 1 ? ivec2(-1, 0) : i == 2 ? ivec2(0, 1) : ivec2(0, -1);
		ivec2 r = clamp(q + o, ivec2(0), hi);
		if (body_at(r) == kq) {
			z = max(z, texelFetch(depth_tex, r, 0).r);     // reverse z: larger is nearer
		}
	}
	return z;
}

// How much of pixel `at` is the body, from its MSAA-resolved colour between the
// body's (`body`) and the background's (`bg`); -1 when those two are too alike to tell.
float coverage(ivec2 at, vec3 body, vec3 bg) {
	vec3 c = texelFetch(screen_tex, at, 0).rgb;
	vec3 span = body - bg;
	float s2 = dot(span, span);
	if (s2 < MIN_CONTRAST * MIN_CONTRAST) {
		return -1.0;
	}
	return clamp(dot(c - bg, span) / s2, 0.0, 1.0);
}

// View-space position of pixel `at` at stored depth z.
vec3 view_pos(ivec2 at, float z, vec2 size, mat4 inv_proj) {
	vec2 ndc = (vec2(at) + 0.5) / size * 2.0 - 1.0;
	vec4 v = inv_proj * vec4(ndc, z, 1.0);
	return v.xyz / v.w;
}


// View-space normal at pixel `at`.
vec3 normal_at(ivec2 at) {
	return normalize(texelFetch(nr_tex, at, 0).rgb * 2.0 - 1.0);
}

// How surely body pixel b (stored depth zb) stands in front of pixel a (za) of the same
// body, as an arm across the torso or a belly roll over the torso does? b must be
// nearer by more than the depth gap, and either off a's tangent plane by that much
// (an arm across a torso that faces the camera) or meet a at a crease, their normals
// more than FOLD_DEG apart (two parts both turned edge-on where they meet). A body's
// own surface curving away near its silhouette is steeply deeper a few pixels on,
// but turns smoothly and stays on its tangent plane: a bare depth step took it for
// a fold and drew a second line inside the outline.
float stands_off(ivec2 a, float za, ivec2 b, float zb, vec2 size, mat4 inv_proj) {     // 0..1, ramped as near_side_s
	vec3 pa = view_pos(a, za, size, inv_proj);
	vec3 pb = view_pos(b, zb, size, inv_proj);
	float gap = depth_gap + gap_per_m * -pb.z;
	float step_s = smoothstep(0.5 * gap, 1.5 * gap, pb.z - pa.z);     // nearer by the gap (view z runs toward the camera)
	if (step_s <= 0.0) {
		return 0.0;
	}
	vec3 na = normal_at(a);
	float off_s = smoothstep(0.5 * gap, 1.5 * gap, dot(pb - pa, na));
	float crease_s = 1.0 - smoothstep(cos(radians(FOLD_DEG + 10.0)), cos(radians(FOLD_DEG - 10.0)), dot(na, normal_at(b)));
	return step_s * max(off_s, crease_s);
}

// How sure a fold within one body is, between its back pixel a and front pixel b
// (neighbours across the edge, b one step further from the viewer's side): the
// depth step and tangent-plane offset read one pixel further from the edge on each
// side, where each surface's own depth is clean (the two at the edge can carry the
// other's through MSAA, which read a real fold as nothing, pixel by pixel: a
// fading, hatched line), the crease from the normals at the edge itself.
float fold_strength(ivec2 a, ivec2 b, int k, vec2 size, mat4 inv_proj) {
	ivec2 hi = ivec2(size) - 1;
	ivec2 st = b - a;
	ivec2 a2 = clamp(a - st, ivec2(0), hi);
	ivec2 b2 = clamp(b + st, ivec2(0), hi);
	if (body_at(a2) != k) {
		a2 = a;
	}
	if (body_at(b2) != k) {
		b2 = b;
	}
	vec3 pa = view_pos(a2, texelFetch(depth_tex, a2, 0).r, size, inv_proj);
	vec3 pb = view_pos(b2, texelFetch(depth_tex, b2, 0).r, size, inv_proj);
	float gap = depth_gap + gap_per_m * -pb.z;
	float step_s = smoothstep(0.5 * gap, 1.5 * gap, pb.z - pa.z);
	if (step_s <= 0.0) {
		return 0.0;
	}
	float off_s = smoothstep(0.5 * gap, 1.5 * gap, dot(pb - pa, normal_at(a2)));
	float crease_s = 1.0 - smoothstep(cos(radians(FOLD_DEG + 10.0)), cos(radians(FOLD_DEG - 10.0)), dot(normal_at(a), normal_at(b)));
	return step_s * max(off_s, crease_s);
}

// How far (0..1) a surface with normal n at pixel `at` is turned from facing the
// camera toward edge-on, as a sphere's screen offset from its centre over its
// radius: sqrt(1 - (n . view)^2), 1 on the silhouette.
float turned(vec3 n, ivec2 at, vec2 size, mat4 inv_proj) {
	vec2 ndc = (vec2(at) + 0.5) / size * 2.0 - 1.0;
	vec4 v = inv_proj * vec4(ndc, 0.5, 1.0);
	vec3 r = normalize(v.xyz / v.w);
	bool ortho = abs(inv_proj[2][3]) < 1e-6;
	if (ortho) {
		r = vec3(0.0, 0.0, -1.0);
	}
	float g = dot(n, -r);
	return sqrt(max(1.0 - g * g, 0.0));
}

// Distance (px) from pixel centre p to the edge of the body at its pixel q, met
// stepping `stride` (one pixel, toward q from p's side, so into the body), and how it
// was placed (1 the part's curvature, 2 MSAA's colours, 3 q's centre).
// The way out, `u`, is the body's normal two pixels in (q's own can be what is
// beside it). The edge's offset from q's centre along u comes first from MSAA's
// colours: q's share of body colour, and the next pixel out's (between the body's
// colour two pixels in and the background's two out, all along u), give how far the
// body reaches past q's centre, to an eighth of a pixel, the same for every pixel
// that uses q. Where body and background are too alike in colour, the part's
// curvature across the edge (normals two and four pixels in along u: every body part
// is a sphere, capsule or rounded box) puts the silhouette where it turns edge-on;
// else q's centre. (Curvature first wobbled by a pixel or two from row to row on a
// gently curved part, 8-bit normals turning little over two pixels: dents along the
// outline.) Never under the centre distance less OFF_AXIS (a tangent seen far off to
// the side runs past p).
vec2 edge_dist(ivec2 p, ivec2 q, ivec2 stride, vec2 size, mat4 inv_proj) {
	vec2 pq = vec2(p - q);
	float centre = length(pq);
	ivec2 hi = ivec2(size) - 1;
	int kq = body_at(q);
	vec2 u = centre > 1e-3 ? pq / centre : vec2(0.0, -1.0);     // way out: from q to p unless the body says
	ivec2 s2 = clamp(q + 2 * stride, ivec2(0), hi);
	if (body_at(clamp(q + stride, ivec2(0), hi)) == kq && body_at(s2) == kq) {
		vec3 n2 = normal_at(s2);
		vec2 nu = vec2(n2.x, -n2.y);     // screen y runs down
		if (length(nu) > 0.05 && dot(nu, pq) > 0.0) {
			u = normalize(nu);
		}
	}
	float sq = dot(vec2(q), u);
	float k = abs(u.x) + abs(u.y);     // a pixel's width across an edge running across u
	// MSAA's colours
	ivec2 in2 = clamp(q + ivec2(round(-u * 2.0)), ivec2(0), hi);
	ivec2 out1 = clamp(q + ivec2(round(u)), ivec2(0), hi);
	ivec2 out2 = clamp(q + ivec2(round(u * 2.0)), ivec2(0), hi);
	if (body_at(in2) == kq && body_at(clamp(q + ivec2(round(-u)), ivec2(0), hi)) == kq && body_at(out2) != kq) {
		vec3 body = texelFetch(screen_tex, in2, 0).rgb;
		vec3 bg = texelFetch(screen_tex, out2, 0).rgb;
		float fq = coverage(q, body, bg);
		float fo = out1 == q ? 0.0 : coverage(out1, body, bg);
		if (fq >= 0.0) {
			float reach = clamp((fq - 0.5 + max(fo, 0.0)) * k, -0.5 * k, 1.5 * k);     // px past q's centre along u
			return vec2(max(dot(vec2(p), u) - (sq + reach), centre - OFF_AXIS), 2.0);
		}
	}
	// the part's curvature, read inward along u
	ivec2 i2 = in2;
	ivec2 i4 = clamp(q + ivec2(round(-u * 4.0)), ivec2(0), hi);
	if (body_at(i2) == kq && body_at(clamp(q + ivec2(round(-u * 3.0)), ivec2(0), hi)) == kq && body_at(i4) == kq) {
		float h2 = turned(normal_at(i2), i2, size, inv_proj);
		float h4 = turned(normal_at(i4), i4, size, inv_proj);
		float along = dot(vec2(i2 - i4), u);     // px from four in to two in, outward
		if (h2 - h4 > 0.01 && along > 0.5) {
			float radius = along / (h2 - h4);     // px: the part's screen radius across the edge
			float sil = dot(vec2(i2), u) + radius * (1.0 - h2);
			// the edge lies between q's centre and the next pixel out's (the samples
			// MSAA kept for them say body and not): half a pixel either side spare
			if (sil > sq - 0.5 && sil < sq + k + 0.5) {
				return vec2(max(dot(vec2(p), u) - sil, centre - OFF_AXIS), 1.0);
			}
		}
	}
	return vec2(max(dot(vec2(p), u) - sq, centre - OFF_AXIS), 3.0);
}

// The line's width (px) at body pixel q, as the hull's would show: the edge point
// and the same point moved `width` along the surface's normal (two pixels in, as
// q's own can be what is beside it), both projected, their distance on screen. Up
// close and off the screen's centre that is wider than `width` over the distance
// along the view axis (`w_flat`): a body near the camera had a line two thirds the
// hull's. Never under `w_flat` (a normal facing the camera, at a seam, projects short).
float hull_width(ivec2 q, ivec2 stride, int kq, float zq_raw, float w_flat, vec2 size, mat4 proj, mat4 inv_proj) {
	ivec2 hi = ivec2(size) - 1;
	ivec2 i2 = clamp(q + 2 * stride, ivec2(0), hi);
	if (body_at(i2) != kq) {
		return w_flat;
	}
	vec3 pq = view_pos(q, zq_raw, size, inv_proj);
	vec3 n = normal_at(i2);
	vec4 a = proj * vec4(pq, 1.0);
	vec4 b = proj * vec4(pq + n * width, 1.0);
	vec2 da = (a.xy / a.w - b.xy / b.w) * 0.5 * size;
	return max(length(da), w_flat);
}

// The on-body pass's ink for a pixel of the front body at its edge, where part of it
// is the body behind and the line drawn on that body must reach (-3: none).
vec4 front_edge_ink(ivec2 ip, int kp, float zp_raw, float zp, vec2 size, mat4 inv_proj, inout float depth, inout float back) {
	// nothing in front of this pixel: it may be the front body's own edge pixel,
	// part of it the body behind, where the line drawn on that body must reach.
	// Inked whole, at a depth half a gap behind this surface (see fragment():
	// `back` the body behind's, so the mask stays clear of this surface), so the
	// ink lands on the samples behind and stays off this body's own; left alone,
	// those samples kept the back body's colour, a thin strip inside the line
	ivec2 hi = ivec2(size) - 1;
	float best_s = 0.0;
	ivec2 best_o = ivec2(0);
	float best_z = 0.0;
	for (int d = 0; d < 8; d++) {
		ivec2 o = ivec2(round(vec2(cos(float(d) * TAU / 8.0), sin(float(d) * TAU / 8.0))));
		ivec2 r = clamp(ip + o, ivec2(0), hi);
		int kr = body_at(r);
		if (kr < 1) {
			continue;
		}
		float zr_raw = texelFetch(depth_tex, r, 0).r;
		float s_front = kr == kp ? stands_off(r, zr_raw, ip, zp_raw, size, inv_proj)
			: near_side_s(lin_of(zr_raw, inv_proj), kr, zp, kp);
		if (s_front > best_s) {
			best_s = s_front;
			best_o = o;
			best_z = zr_raw;
		}
	}
	best_s = smoothstep(0.0, 0.5, best_s);
	// only where the body behind is clearly further back: the depth mask cannot
	// part two surfaces that nearly meet (a thigh against the leg behind it), and
	// there the ink landed on this body's own edge samples, a scratchy contour
	// inside it; where they meet there is hardly a strip to fill anyway
	float gap_f = depth_gap + gap_per_m * zp;
	best_s *= smoothstep(1.0 * gap_f, 2.0 * gap_f, lin_of(best_z, inv_proj) - zp);
	if (best_s > 0.0 && debug != 17) {     // (17: without it, to compare)
		depth = zp_raw;
		back = best_z;
		return vec4(line_at(ip - best_o, size), best_s);
	}
	return vec4(-3.0);
}

// The ink at pixel ip (rgb its colour, a its coverage; a < 0: not drawn, -1 off
// any body, -2 a mute part, -3 searched, no edge), and `depth`, the edge's stored depth.
// `back`: the stored depth of the surface the ink lies on (this pixel's own, but
// for a front body's edge pixel inked for the body behind it, that body's).
vec4 ink_at(ivec2 ip, vec2 size, mat4 proj, mat4 inv_proj, out float depth, out float back) {
	depth = 0.0;
	back = texelFetch(depth_tex, ip, 0).r;
	int kp = body_at(ip);
	if (kp == 0) {
		return vec4(-2.0);     // a body's mute part: never ink
	}
#ifdef ON_BODY
	if (kp < 0) {
		return vec4(-1.0);
	}
	{
		// ink only near another body, or near this one's own surface well in front
		// (raw depths: two rings of eight, the second at max_px; a thin part between
		// them goes unlined)
		ivec2 hi = ivec2(size) - 1;
		float zp_raw = texelFetch(depth_tex, ip, 0).r;
		float gap_raw = zp_raw * (depth_gap + gap_per_m * lin_of(zp_raw, inv_proj)) / max(lin_of(zp_raw, inv_proj), 0.01);     // reverse z ~ 1 / distance
		bool near = false;
		for (int d = 0; d < 8 && !near; d++) {
			vec2 dir = vec2(cos(float(d) * TAU / 8.0), sin(float(d) * TAU / 8.0));
			for (int r = 1; r <= 2; r++) {
				ivec2 q = clamp(ip + ivec2(round(dir * float(max_px * r) * 0.5)), ivec2(0), hi);
				int kq = body_at(q);
				near = near || kq >= 1 && (kq != kp || abs(texelFetch(depth_tex, q, 0).r - zp_raw) > 0.5 * gap_raw);     // (either way: a front edge pixel inks too)
			}
		}
		if (!near) {
			return vec4(-1.0);
		}
	}
#else
	if (kp >= 1) {
		// a body's own pixel: ink if it is on its silhouette (background behind it
		// within two pixels), the stencil keeping the ink to the samples off the body
		// (so a pixel wholly the body's takes none: inking it is harmless). Only the
		// pixels touching background were taken before, but along a slanted edge one
		// whose MSAA kept a body sample, its neighbours all body too, can still be part
		// background: its background samples stayed light, specks inside the line.
		ivec2 hi = ivec2(size) - 1;
		ivec2 o_bg = ivec2(0);
		for (int d = 0; d < 16 && o_bg == ivec2(0); d++) {
			// the eight neighbours, then the eight at two pixels
			ivec2 o = ivec2(round(vec2(cos(float(d % 8) * TAU / 8.0), sin(float(d % 8) * TAU / 8.0)) * (d < 8 ? 1.0 : 2.0)));
			if (body_at(clamp(ip + o, ivec2(0), hi)) == -1) {
				o_bg = o;
			}
		}
		if (o_bg == ivec2(0)) {
			return vec4(-3.0);     // no background near it: no depth reads
		}
		ivec2 in_step = ivec2(sign(vec2(-o_bg)));
		float zp_raw = trusted_depth(ip, in_step, kp, size);
		float zp = lin_of(zp_raw, inv_proj);
		if (near_side(lin_depth(clamp(ip + o_bg, ivec2(0), hi), inv_proj), -1, zp, kp)) {
			depth = zp_raw;
			return vec4(line_at(ip + in_step, size), 1.0);
		}
		return vec4(-3.0);
	}
	// off any body: ink only near one, so look for one first (rings of eight every
	// two pixels out to max_px, no depth reads). Two rings, at max_px / 2 and max_px,
	// let a pixel a line's width out (over 4 px close up) see no body between their
	// spokes: skipped, a dent every few rows along the outline
	bool near = false;
	for (int d = 0; d < 8 && !near; d++) {
		vec2 dir = vec2(cos(float(d) * TAU / 8.0), sin(float(d) * TAU / 8.0));
		for (int r = 2; r <= max_px && !near; r += 2) {
			ivec2 q = clamp(ip + ivec2(round(dir * float(r))), ivec2(0), ivec2(size) - 1);
			near = body_at(q) >= 1;
		}
	}
	if (!near) {
		return vec4(-1.0);
	}
#endif
	bool ortho = proj[3][3] > 0.5;
	float px_per_m = abs(proj[1][1]) * size.y * 0.5;     // (y is flipped: [1][1] < 0)
	float zp_raw = kp >= 1 ? own_depth(ip, kp, size, inv_proj) : texelFetch(depth_tex, ip, 0).r;
	float zp = lin_of(zp_raw, inv_proj);
	// Two candidate edges: the one of the body nearest the camera (its line lies on
	// top: a head's over its own torso's, a front wrestler's over the other's
	// silhouette line) and the one nearest in pixels (whose line this pixel is most
	// surely on); drawn front over near. Each is measured once (edge_dist), only
	// for these two.
	float f_z = -1.0;            // front: its stored depth (reverse z: larger nearer)
	float f_c = 1e9;
	ivec2 f_q = ip;
	ivec2 f_stride = ivec2(0);
	float f_w = 0.0;
	float f_s = 0.0;             // how surely it is an edge on this pixel's side
	float n_c = 1e9;             // nearest in pixels
	ivec2 n_q = ip;
	ivec2 n_stride = ivec2(0);
	float n_w = 0.0;
	float n_s = 0.0;
	float n_z = 0.0;
	// the strongest any search way found each body's edge (its depth step and crease
	// read pixel by pixel are noisy where it is mid-ramp: as the candidate's own, the
	// line was hatched where a foot meets a shin)
	float s_body[8] = float[](0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0);
	int f_k = 0;
	int n_k = 0;
	float t_c[3] = float[](1e9, 1e9, 1e9);
	ivec2 t_q[3] = ivec2[](ivec2(0), ivec2(0), ivec2(0));
	ivec2 t_st[3] = ivec2[](ivec2(0), ivec2(0), ivec2(0));
	int t_k[3] = int[](-1, -1, -1);
	float t_s[3] = float[](0.0, 0.0, 0.0);
	float t_z[3] = float[](0.0, 0.0, 0.0);
	for (int d = 0; d < DIRS; d++) {
		float ang = (float(d) + 0.5) * TAU / float(DIRS);
		vec2 dir = vec2(cos(ang), sin(ang));
		float za = zp;
		float za_raw = zp_raw;
		int ka = kp;
		ivec2 prev = ip;
		for (int k = 1; k <= max_px; k++) {
			ivec2 q = ip + ivec2(round(dir * float(k)));
			if (q.x < 0 || q.y < 0 || q.x >= int(size.x) || q.y >= int(size.y)) {
				break;
			}
			int kb = body_at(q);
			float zb_raw = texelFetch(depth_tex, q, 0).r;
			float zb = lin_of(zb_raw, inv_proj);
			float edge_s;
			if (kb >= 1 && kb == ka) {
				// within one body: a fold only off the surface's tangent plane or at a
				// crease (its raw depth: one read in from an edge it is steeply nearer;
				// the farther / nearer of two pixels either side read curvature and a
				// nipple's bump as folds, speckling ink over the chest)
				edge_s = stands_off(prev, za_raw, q, zb_raw, size, inv_proj);
			} else {
				// a body's stored depth checked (trusted_depth: up to four more reads)
				// where the body changes
				if (kb >= 1) {
					zb_raw = trusted_depth(q, q - prev, kb, size);
					zb = lin_of(zb_raw, inv_proj);
				}
				edge_s = near_side_s(za, ka, zb, kb);
			}
			if (edge_s > 0.0) {
				float c = length(vec2(q - ip));
				float w_px = hull_width(q, q - prev, kb, zb_raw, width * px_per_m / (ortho ? 1.0 : max(zb, 0.01)), size, proj, inv_proj);
				float side_s = kb == kp ? stands_off(ip, zp_raw, q, zb_raw, size, inv_proj) : near_side_s(zp, kp, zb, kb);
				float s = min(edge_s, side_s);
				if (s > 0.0 && kb == ka) {
					s = fold_strength(prev, q, ka, size, inv_proj);     // how sure, from clean depths
				}
				if (s > 0.0 && c - 0.5 < w_px + 0.5 + OFF_AXIS) {
					// at the nearest inking body's depth: the line of a head in front
					// of its own torso must not sit back at the torso (icons between
					// drew over it)
					depth = max(depth, zb_raw);
					int kk = clamp(kb, 0, 7);
					s_body[kk] = max(s_body[kk], s);
					if (zb_raw > f_z * (1.0 + 1e-5) || zb_raw >= f_z * (1.0 - 1e-5) && c < f_c) {
						f_z = zb_raw; f_c = c; f_q = q; f_stride = q - prev; f_w = w_px; f_s = s; f_k = kk;
					}
					if (c < n_c) {
						n_c = c; n_q = q; n_stride = q - prev; n_w = w_px; n_s = s; n_k = kk; n_z = zb_raw;
					}
					// the three nearest edge pixels found (any body), for the averaged edge
					if (c < t_c[2]) {
						int at = c < t_c[0] ? 0 : c < t_c[1] ? 1 : 2;
						for (int m = 2; m > at; m--) {
							t_c[m] = t_c[m - 1]; t_q[m] = t_q[m - 1]; t_st[m] = t_st[m - 1]; t_k[m] = t_k[m - 1]; t_s[m] = t_s[m - 1]; t_z[m] = t_z[m - 1];
						}
						t_c[at] = c; t_q[at] = q; t_st[at] = q - prev; t_k[at] = kk; t_s[at] = s; t_z[at] = zb;
					}
				}
				if (edge_s >= 1.0) {
					break;     // a sure edge: nothing past it along this way is seen from here
				}
			}
			za = zb;
			za_raw = zb_raw;
			ka = kb;
			prev = q;
		}
	}
	if (n_c > 1e8) {
#ifdef ON_BODY
		return front_edge_ink(ip, kp, zp_raw, zp, size, inv_proj, depth, back);
#else
		return vec4(-3.0);
#endif
	}
	// a sure-enough edge draws solid (solid by half sure): only the last of a dying fold
	// fades. Used as is, every middling reading (a foot close over the shin) was
	// partial ink, which the readings' pixel-to-pixel noise made hatched
	f_s = smoothstep(0.15, 0.5, s_body[f_k]);
	n_s = smoothstep(0.15, 0.5, s_body[n_k]);
	float fz_lin = lin_of(f_z, inv_proj);
	if (f_k == n_k && lin_of(n_z, inv_proj) - fz_lin < depth_gap + gap_per_m * fz_lin) {
		// one surface's line: the nearest edge alone (the front one is for a front
		// body's or part's line over another's; on one surface it was some edge off
		// to the side, whose distance undershoots, and inked teeth along the outline).
		// Two parts of one body at different depths still draw front over near (the
		// farther part's line was drawn over the nearer one's where they almost met)
		f_q = n_q; f_stride = n_stride; f_w = n_w; f_s = n_s;
	}
	// the nearest body's edge, averaged over its edge pixels among the three nearest
	// found: each edge pixel's own estimate (its MSAA colours under shading and
	// shadow, its curvature) is a little off its neighbours', and taken alone that
	// moved the line's side by half a pixel from one pixel to the next (teeth)
	vec2 n_dh = vec2(0.0);
	float n_cnt = 0.0;
	float n_s_sum = 0.0;
	float n_lin = lin_of(n_z, inv_proj);
	for (int m = 0; m < 3; m++) {
		// on the nearest's own surface only (body and depth): two parts of one body
		// with edges within reach averaged the distances to two different edges,
		// scratches between a thigh and the leg behind it
		if (t_k[m] == n_k && t_c[m] < 1e8 && abs(t_z[m] - n_lin) < depth_gap + gap_per_m * n_lin) {
			vec2 dh = edge_dist(ip, t_q[m], t_st[m], size, inv_proj);
			n_dh += vec2(dh.x, n_cnt == 0.0 ? dh.y : 0.0);
			n_s_sum += t_s[m];
			n_cnt += 1.0;
		}
	}
	n_dh.x /= max(n_cnt, 1.0);
	// an edge lies between the last pixel out and its body pixel, so no farther than
	// that pixel's centre: estimates past it (a corner, two parts' edges near) left
	// partly inked specks in the middle of a thick line
	n_dh.x = min(n_dh.x, n_c);
	// its strength the mean of theirs too: one edge pixel's, read from a few depths
	// at a fading fold, jumped from 0 to 1 between neighbouring pixels (hatching)
	n_s = smoothstep(0.15, 0.5, n_s_sum / max(n_cnt, 1.0));     // (weak readings draw nothing: from 0 they left faint ghost arcs inside a part)
	if (f_k == n_k && f_q == n_q) {
		f_s = n_s;
	}
	vec2 f_dh = n_dh;
	if (f_q != n_q) {
		f_dh = edge_dist(ip, f_q, f_stride, size, inv_proj);
		f_dh.x = min(f_dh.x, f_c);
	}
	// a fading edge narrows its line (a taper to nothing) rather than thinning its
	// ink: what noise is left moves the line's side a little, not speckles its middle
	float f_cover = clamp(f_w * f_s - f_dh.x + 0.5, 0.0, 1.0);
	float n_cover = 0.0;
	if (n_q != f_q) {
		n_cover = clamp(n_w * n_s - n_dh.x + 0.5, 0.0, 1.0);
	}
	float cover = f_cover + (1.0 - f_cover) * n_cover;
#ifdef ON_BODY
	if (cover <= 0.0 && debug < 11) {
		// edges found, none inking here: still maybe the front body's edge pixel
		// (found edges of no strength left it the back body's colour)
		return front_edge_ink(ip, kp, zp_raw, zp, size, inv_proj, depth, back);
	}
#endif
	if (debug == 16) {     // exact, as stored: r nearest's distance / 8, g its centre distance / 8, b width / 8
		return vec4(to_linear(vec3(n_dh.x / 8.0, n_c / 8.0, n_w / 8.0)), 1.0);
	}
#ifndef ON_BODY
	if (debug == 13) {     // r: distance / 4, g: width / 4, b: how / 3, solid, wherever a body edge was found
		return vec4(f_dh.x / 4.0, f_w / 4.0, f_dh.y / 3.0, 1.0);
	}
#endif
	if (cover <= 0.0) {
		return vec4(-3.0);
	}
	if (debug == 15) {     // r: front's strength, g: its coverage before strength, b: nearest's strength (both passes)
		return vec4(f_s, clamp(f_w - f_dh.x + 0.5, 0.0, 1.0), n_s, 1.0);
	}
	if (debug == 12) {     // coverage as grey, solid (both passes)
		return vec4(vec3(cover), 1.0);
	}
	if (debug == 11) {     // how the edge was placed: green geometry, blue colours, red q's centre (both passes)
		float how = f_cover >= n_cover ? f_dh.y : n_dh.y;
		return vec4(how == 1.0 ? vec3(0.0, 0.8, 0.0) : how == 2.0 ? vec3(0.0, 0.2, 1.0) : vec3(1.0, 0.0, 0.0), 1.0);
	}
	vec3 col = line_at(f_q + f_stride, size) * f_cover + line_at(n_q + n_stride, size) * (1.0 - f_cover) * n_cover;
	return vec4(col / cover, cover);
}

void fragment() {
	vec2 size = vec2(textureSize(depth_tex, 0));     // (VIEWPORT_SIZE read far too small here)
	ivec2 ip = ivec2(FRAGCOORD.xy);
	float here = texelFetch(depth_tex, ip, 0).r;
	DEPTH = 1.0;     // the debug views: over everything
#ifdef ON_BODY
	if (debug != 0 && debug < 8 && debug != 1 && debug != 2 || debug == 10 || debug == 13 || debug == 14 || debug > 20) {     // (1, 2 here too: the stencil hides them on bodies in the other pass)
		discard;     // (10: the off-body pass alone, for its cost)
	}
#endif
	if (debug == 7) {
		float b = (127.0 - texelFetch(nr_tex, ip, 0).a * 127.0) / 8.0;
		ALBEDO = vec3(abs(b - round(b)) > 0.05 ? 1.0 : 0.0);
		ALPHA = 1.0;
	} else if (debug == 1 || debug == 2) {
		int kp = body_at(ip);
		vec4 nr = texelFetch(nr_tex, ip, 0);
		vec3 cols[5] = vec3[](vec3(1.0), vec3(1.0, 0.1, 0.1), vec3(0.1, 0.9, 0.1), vec3(1.0, 1.0, 0.0), vec3(0.1, 0.3, 1.0));
		ALBEDO = debug == 2 ? to_linear(FRAGCOORD.x < size.x * 0.5 ? vec3(nr.a) : nr.rgb)     // raw roughness | normal, as stored
			: kp < 0 ? vec3(0.3) : cols[min(kp, 4)];
		ALPHA = debug == 2 ? 1.0 : 0.85;
	} else if (debug == 5) {
		discard;     // the cost of the buffers alone
	} else {
		float edge_depth;
		float back_depth;
		vec4 c = ink_at(ip, size, PROJECTION_MATRIX, INV_PROJECTION_MATRIX, edge_depth, back_depth);
		if (debug == 6) {
			ALBEDO = c.a > 0.0 ? vec3(1.0, 0.0, 1.0) : c.a == -1.0 ? vec3(1.0, 0.0, 0.0)
				: c.a == -2.0 ? vec3(0.0, 0.2, 1.0) : vec3(0.0, 1.0, 0.0);
			ALPHA = c.a == -1.0 ? 0.2 : 1.0;
		} else {
			if (c.a <= 0.0) {
				discard;
			}
			ALBEDO = debug == 8 || debug == 9 ? vec3(1.0, 0.0, 1.0) : c.rgb;
			ALPHA = debug == 8 || debug == 9 ? 1.0 : c.a;     // 8: every ink pixel solid magenta
			// at the body's depth, so icons drawn after it stay behind it if they're
			// behind the body. No nearer than what's here, and NUDGE in front (reverse
			// z: ~ its share of the distance) so the depth test always passes: the
			// resolved depth texture and the MSAA samples it tests against differ a
			// little at edges, and a hair's nudge left speckled gaps
			DEPTH = debug == 9 ? 1.0 : max(edge_depth, here) * (1.0 + NUDGE);     // 9: nearest
#ifdef ON_BODY
#ifndef DEPTH_ONLY
			// On a body, the line goes on the one behind and must stay off the samples
			// of the one in front (no stencil can tell two parts of one body apart):
			// written half a gap behind the front one's surface, MSAA's depth test
			// passes it on the samples behind and drops it on the ones in front,
			// a sample-sharp inner edge instead of a pixel staircase.
			// (screen_outline_depth.gdshader then lifts these pixels to the front
			// body's depth, so icons between the two stay behind the line.)
			if (debug != 9) {
				float zf = lin_of(edge_depth, INV_PROJECTION_MATRIX);
				float gap = depth_gap + gap_per_m * zf;
				// where the surface behind closes in on the front one (a fold dying out),
				// the mask slides forward to the front surface: half a gap back would
				// reject the back's own samples, scattering the line's end into dots
				float apart = lin_of(back_depth, INV_PROJECTION_MATRIX) - zf;     // (the surface the ink lies on: for a front edge pixel, the body behind; its own here was the front, and the mask collapsed onto it)
				float back = raw_of(zf + 0.5 * gap * smoothstep(0.75 * gap, 1.5 * gap, apart), INV_PROJECTION_MATRIX);
				DEPTH = back;     // (not the pixel's own, nudged: a sloped surface's samples spread over more than a nudge, and rejected the ink in stripes)
			}
#endif
#endif
#ifdef DEPTH_ONLY
			ALBEDO = vec3(0.0);
			ALPHA = 0.0;
#endif
		}
	}
}
