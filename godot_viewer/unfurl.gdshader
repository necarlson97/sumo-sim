shader_type spatial;
// A page rolled up and unrolling (unfurl_paper.gd; unfurl.gd shows one over 2D). The mesh is just a UV grid: every
// vertex's place comes from its UV and `progress`, so the roll is closed form.
//
// Page frame: centred on the origin, x right, y up, the front facing +z, `page`
// (W, H) metres; UV (0, 0) top left. The paper unrolls along `axis` (0: down,
// from the top edge, a hanging scroll; 1: right, from the left edge, a hand
// scroll), or with `split` from the middle out both ways. The part still rolled
// lies on an Archimedean spiral round the roll's centre, a layer `thickness`
// further out each turn from a core of `core` radius: paper at q from the free
// end sits at radius r = sqrt(core^2 + thickness q / pi) (its arc length from
// the core), at angle phi = 2 q / (core + r). The roll rolls without slipping,
// curling toward the viewer, so the back of the paper is what shows on it.
render_mode cull_disabled, specular_disabled;

#include "res://look.gdshaderinc"

uniform sampler2D art : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform vec2 page = vec2(0.75, 1.0);       // m: the whole sheet, mount included
uniform float progress = 1.0;              // 0 rolled up .. 1 flat
uniform int axis = 0;                      // 0 unrolls downward, 1 rightward
uniform bool split = false;                // from the middle out, two rolls
uniform bool from_bottom = false;          // axis 0: held at the bottom edge, unrolling upward (the roll mirrored top to bottom)
// Scroll (split's two rolls, held open on a window of a long page): the mesh and
// art run `pad` m past each side of the window (the rolls' visible turns), and
// each roll holds that much more paper again (roll_l, roll_r m: the rest of the
// page, wound on), so its radius follows how far the page is scrolled.
uniform bool scroll = false;
uniform float pad = 0.0;
uniform float roll_l = 0.0;
uniform float roll_r = 0.0;
uniform float core = 0.012;                // m: the roll's innermost radius (the rod's)
uniform float thickness = 0.003;           // m: paper, layer to layer
uniform vec3 paper : source_color = vec3(0.984, 0.973, 0.953);   // under the art (Style.PAPER)
uniform vec3 back : source_color = vec3(0.90, 0.87, 0.81);        // the paper's back
uniform float mount = 0.0;                 // m: a border of mount_color round the art
uniform vec3 mount_color : source_color = vec3(0.55, 0.47, 0.42);
// Worn edges: crisp (a hard cut, no fade), wobbled by low-detail noise.
uniform float wear = 0.0;                  // 0 clean .. 1 ragged
uniform float wear_depth = 0.022;          // m: how far in the ragged edge reaches at wear 1
uniform float wear_freq = 9.0;             // 1/m: the edge's wobble scale
uniform float nicks = 0.6;                 // share of the wear that is small bites and tears
uniform float wear_band = 0.006;           // m: a band a shade darker inside the worn edge
uniform float wear_dark = 0.06;            // how much darker that band is
uniform int wear_seed = 0;
uniform vec3 back_edge : source_color = vec3(0.90, 0.87, 0.81);   // the back's border (back_border m wide)
uniform float back_border = 0.0;
// A hanging page's sway (kakejiku only; banner_sway.gd, UnfurlPaper.set_sway): the
// middle line a quadratic from the top centre through the middle (u1, the upper half's
// direction) to the bottom (u2 the lower half's), sway_len m long in all, the page
// across it along the bar (sheared, not turned, by a swing along it), turned by
// sway_twist at the bottom (none at the top), the rolled part
// riding the line where it leaves the flat.
uniform bool sway = false;
uniform vec3 sway_u1 = vec3(0.0, -1.0, 0.0);
uniform vec3 sway_u2 = vec3(0.0, -1.0, 0.0);
uniform float sway_twist = 0.0;
uniform float sway_len = 1.0;
// Shade (toon.gdshader's): crisp light / shade, grained edge.
uniform vec3 shade : source_color = vec3(0.80, 0.78, 0.88);
uniform float softness = 0.10;
uniform float shadow_depth = 0.6;

varying vec2 pg;       // m: the point on the flat page, from the top left (x right, y down)

void vertex() {
	vec2 uv = UV;
	pg = uv * page;
	bool up = from_bottom && axis == 0 && !split && !scroll;
	if (up) {
		uv.y = 1.0 - uv.y;     // rolled as if hanging, then mirrored top to bottom below
	}
	vec3 flat_pos = vec3((uv.x - 0.5) * page.x, (0.5 - uv.y) * page.y, 0.0);
	float span = axis == 0 ? page.y : page.x;
	float c = axis == 0 ? uv.y : uv.x;
	vec3 dir = axis == 0 ? vec3(0.0, -1.0, 0.0) : vec3(1.0, 0.0, 0.0);
	float s = c * span;
	float L = span;
	if (split) {
		float side = c < 0.5 ? -1.0 : 1.0;
		s = abs(c - 0.5) * span;
		L = 0.5 * span;
		dir *= side;
	}
	float f = clamp(progress, 0.0, 1.0) * L;        // how much lies flat
	if (scroll) {      // page.x is the window plus a pad each side; s from the window's middle
		float side = c < 0.5 ? -1.0 : 1.0;
		float w = 0.5 * page.x - pad;
		s = abs(c - 0.5) * page.x;
		L = w + pad + (side < 0.0 ? roll_l : roll_r);   // this side's paper: flat half, pad, the rest wound
		f = clamp(progress, 0.0, 1.0) * w;
		dir = vec3(side, 0.0, 0.0);
	}
	vec3 n = vec3(0.0, 0.0, 1.0);
	vec3 pos = flat_pos;
	if (s > f) {
		float h = max(thickness, 1e-6);
		float qf = L - f;                           // the roll's whole length
		float q = max(L - s, 0.0);
		float rf = sqrt(core * core + h * qf / PI);
		float r = sqrt(core * core + h * q / PI);
		float a = 2.0 * qf / (core + rf) - 2.0 * q / (core + r);   // round from where it leaves the flat
		vec3 base = flat_pos - (s - f) * dir;      // the leaving line, level with this point
		vec3 centre = base + vec3(0.0, 0.0, rf);
		pos = centre + r * (-cos(a) * vec3(0.0, 0.0, 1.0) + sin(a) * dir);
		n = cos(a) * vec3(0.0, 0.0, 1.0) - sin(a) * dir;
	}
	if (up) {
		pos.y = -pos.y;
		n.y = -n.y;
	}
	if (sway && axis == 0 && !split && !up) {
		float top = 0.5 * page.y;
		float sl = min(s, f);                       // along the middle line
		float down = (top - pos.y) - sl;            // and on down from there (the roll)
		vec3 T = vec3(0.0, top, 0.0);
		vec3 M = T + sway_u1 * 0.5 * sway_len;
		vec3 P = M + sway_u2 * 0.5 * sway_len;
		vec3 K = 2.0 * M - 0.5 * (T + P);           // (so the curve passes through M)
		float q = sl / sway_len;
		vec3 cl = (1.0 - q) * (1.0 - q) * T + 2.0 * q * (1.0 - q) * K + q * q * P;
		vec3 tg = normalize(2.0 * (1.0 - q) * (K - T) + 2.0 * q * (P - K));
		// Rows stay along the bar (the top edge is pinned to it): a swing along the bar
		// shears the page rather than turning it, so the top corners stay on the bar.
		vec3 X = vec3(1.0, 0.0, 0.0);
		vec3 N = normalize(cross(tg, X));
		float a = sway_twist * q;
		vec3 ac = cos(a) * X - sin(a) * N;
		vec3 nn = normalize(cross(tg, ac));
		pos = cl + pos.x * ac + down * tg + pos.z * nn;
		n = n.x * ac - n.y * tg + n.z * nn;
	}
	VERTEX = pos;
	NORMAL = n;
}

float wear_noise(vec2 p) {
	vec3 q = vec3(p, float(wear_seed) * 7.31);
	return look_noise(q) * 0.65 + look_noise(q * 2.07 + 11.0) * 0.35;
}

void fragment() {
	// How far in from the nearest edge, against where the worn edge lies there.
	float e = min(min(pg.x, page.x - pg.x), min(pg.y, page.y - pg.y));
	float worn = 0.0;
	if (wear > 0.0) {
		float rough = wear_noise(pg * wear_freq);
		float bite = smoothstep(0.62, 0.9, wear_noise(pg * wear_freq * 4.3 + 37.0));
		worn = wear * wear_depth * ((1.0 - nicks) * rough * 0.55 + nicks * bite * 1.4 + 0.08);
		if (e < worn) {
			discard;
		}
	}
	vec3 c = paper;
	vec2 inner = page - 2.0 * mount;
	vec2 auv = (pg - mount) / inner;
	if (mount <= 0.0) {
		auv = clamp(auv, 0.0, 1.0);     // an edge pixel (MSAA) samples just off the page: the art's edge, not mount_color
	}
	if (any(lessThan(auv, vec2(0.0))) || any(greaterThan(auv, vec2(1.0)))) {
		c = mount_color;
	} else {
		vec4 t = texture(art, auv);
		if (t.a < 0.5 && mount <= 0.0) {
			discard;                                // the art's own shape (a tegata's corners)
		}
		c = mix(c, t.rgb, t.a);
	}
	if (!FRONT_FACING) {       // (from_bottom's two mirrors, uv and position, keep the winding)
		c = e < back_border ? back_edge : back;
	}
	if (wear > 0.0 && e < worn + wear_band * wear) {
		c *= 1.0 - wear_dark;
	}
	ALBEDO = c;
	ROUGHNESS = 1.0;
}

void light() {
	float s = look_shade(NORMAL, LIGHT, ATTENUATION, softness, shadow_depth);
	vec3 k = mix(vec3(1.0), shade, s);
	// toon.gdshader's: a directional light whole (one white light at energy 1, the
	// unfurl's own view: the art's own colours exactly), a venue's lamps to their reach
	look_light(DIFFUSE_LIGHT, SPECULAR_LIGHT, ALBEDO, look_reach_at(ATTENUATION, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT, dot(NORMAL, LIGHT)) * LIGHT_COLOR / PI * k, LIGHT_IS_DIRECTIONAL, SPECULAR_AMOUNT);
}
