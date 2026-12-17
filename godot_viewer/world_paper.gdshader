// The world map as a print (world_map.gd --paper): a riso-style sheet in five
// spot inks overprinted (multiplied) on paper, drawn straight from the
// exported fields (data/world/<seed>/), as tegata.gdshader draws its bands:
//   blue    the sea in flat tints by depth (the coast's echo lines and the
//           reefs knocked out to paper, seigaiha in the deep), rivers, and an
//           extra screen over the land's shade side (riso shading)
//   yellow, green, coral   the land's biomes as tint mixes
//   key     navy: terrace contours, hatching on the steep shade side, the frame
// Each ink is laid a little off register (shift_*), its edges wobbled by fine
// noise (rough), thinned in broad soft patches and starved in fine specks, as
// banzuke_ink / banzuke_print. Noise and offsets are in page pixels, `page_px`
// across the map, so the print zooms as one sheet.
shader_type spatial;
render_mode unshaded, cull_back;
#include "res://look.gdshaderinc"
#include "res://world_fields.gdshaderinc"

uniform sampler2D fields : filter_linear, repeat_disable;
uniform sampler2D extra : filter_linear, repeat_disable;
uniform sampler2D rivers : filter_linear_mipmap, repeat_disable;
uniform float map_size = 100.0;
uniform float texel = 0.0026;
uniform float page_px = 640.0;      // page pixels across the map
uniform float rough = 1.1;          // edge wobble (page px)
uniform float key_rough = 0.45;     // ... on the key plate's fine lines
uniform float thin = 0.22;          // ink lost at most in the broad patches
uniform float skip = 0.3;           // ... and in the fine specks
uniform float frame_gap = 0.018;    // the frame's outer rule, beyond the map (map units)
uniform bool frame_on = true;       // false: no rules (world_map.gd --borderless, the map's square alone)

uniform vec3 paper : source_color = vec3(0.965, 0.937, 0.886);
uniform vec3 ink_blue : source_color = vec3(0.384, 0.659, 0.898);     // riso cornflower
uniform vec3 ink_yellow : source_color = vec3(1.0, 0.91, 0.0);       // riso yellow
uniform vec3 ink_green : source_color = vec3(0.0, 0.66, 0.47);       // riso green, a touch teal
uniform vec3 ink_coral : source_color = vec3(1.0, 0.557, 0.569);     // riso coral
uniform vec3 ink_key : source_color = vec3(0.24, 0.33, 0.53);        // riso federal blue
uniform float shade_blue = 0.1;     // blue screen over the land's shade side
uniform float contour = 0.35;       // key ink on the terrace contours
uniform float hatching = 0.26;      // ... and the steep shade side's hatching
uniform vec2 shift_blue = vec2(0.0, 0.0);
uniform vec2 shift_yellow = vec2(1.3, -0.9);
uniform vec2 shift_green = vec2(-1.1, 1.0);
uniform vec2 shift_coral = vec2(0.9, 1.2);
uniform vec2 shift_key = vec2(-0.6, -0.5);

// tints per biome (lava, snow, rock, beach, mangrove, highland, jungle, grass, scrub)
const float YELLOW[9] = float[](0.9, 0.0, 0.08, 0.42, 0.32, 0.18, 0.42, 0.58, 0.5);
const float GREEN[9] = float[](0.0, 0.0, 0.0, 0.0, 0.55, 0.62, 0.72, 0.34, 0.0);
const float CORAL[9] = float[](0.85, 0.0, 0.3, 0.12, 0.0, 0.0, 0.0, 0.0, 0.28);
const float BLUE[9] = float[](0.0, 0.05, 0.22, 0.0, 0.14, 0.2, 0.06, 0.0, 0.0);

varying vec2 map_uv;

void vertex() {
	vec3 wp = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	map_uv = wp.xz / map_size + 0.5;
}

struct Site {
	bool inside;
	float h;
	int b;          // biome id on land, -1 at sea
	float depth;
	float cd;
	float reef;
	float lagoon;
	float river;
	float shade;
	float steep;
	float hh;       // height in terraces
};

Site site(vec2 uv) {
	Site s;
	s.inside = all(greaterThanEqual(uv, vec2(0.0))) && all(lessThanEqual(uv, vec2(1.0)));
	if (!s.inside) {
		s.h = -0.5; s.b = -1; s.depth = 0.5; s.cd = 1.0; s.reef = 0.0; s.lagoon = 0.0;
		s.river = 0.0; s.shade = 0.0; s.steep = 0.0; s.hh = 0.0;
		return s;
	}
	vec4 f = texture(fields, uv);
	vec4 e = texture(extra, uv);
	s.h = texture_bicubic(fields, uv).r;
	float hx = texture(fields, uv + vec2(texel, 0.0)).r - texture(fields, uv - vec2(texel, 0.0)).r;
	float hy = texture(fields, uv + vec2(0.0, texel)).r - texture(fields, uv - vec2(0.0, texel)).r;
	vec2 grad = vec2(hx, hy) / (2.0 * texel);
	float slope = length(grad) * 0.08;
	s.b = s.h > 0.0 ? biome_id(s.h, f.g, f.b, f.a, slope, e.b) : -1;
	s.depth = max(-s.h, 0.0);
	s.cd = f.a;
	s.reef = e.r;
	s.lagoon = e.g;
	s.river = s.h > 0.0 ? texture(rivers, uv).r : 0.0;
	vec3 n = normalize(vec3(-grad.x * 2.2, 1.0, -grad.y * 2.2));
	float d = dot(n, normalize(vec3(-0.55, 0.58, -0.6)));
	s.shade = smoothstep(-0.62, -0.5, -d);
	s.steep = smoothstep(0.25, 0.6, slope);
	s.hh = max(s.h, 0.0) / 0.13;
	return s;
}

// Seigaiha fans (as world_ocean.gdshader), 0..1 on the rings.
float seigaiha(vec2 p) {
	float R = 0.62;
	float row = floor(p.y / 0.5);
	for (int dj = 2; dj >= -1; dj--) {
		float j = row + float(dj);
		float ox = mod(j, 2.0) * 0.5;
		float i = floor(p.x - ox + 0.5);
		vec2 c = vec2(i + ox, j * 0.5);
		float dist = length(p - c);
		if (dist < R && p.y < c.y + 0.02) {
			float rings = fract(dist / R * 3.5);
			return smoothstep(0.8, 0.88, rings) * (1.0 - smoothstep(0.95, 1.0, rings));
		}
	}
	return 0.0;
}

// A line of width w (page px) where the scalar v crosses whole numbers, kept at
// least about one screen pixel wide.
float rule(float v, float w_page, float per_page) {
	float fw = max(fwidth(v), 1e-6);
	float d = abs(fract(v + 0.5) - 0.5);
	float half_w = max(w_page * per_page * 0.5, fw * 0.6);
	return 1.0 - smoothstep(half_w - fw * 0.5, half_w + fw * 0.5, d);
}

// The ink's texture: broad soft patches thin it, fine specks starve it.
float printed(float cov, vec2 p, float seed) {
	float broad = look_noise(vec3(p / 200.0, seed)) * 0.6 + look_noise(vec3(p / 60.0, seed + 3.1)) * 0.4;
	float fine = look_noise(vec3(p / 1.6, seed + 7.7)) * 0.6 + look_noise(vec3(p / 4.0, seed + 2.2)) * 0.4;
	float t = thin * smoothstep(0.38, 0.78, broad);
	float s = skip * smoothstep(0.6, 0.86, fine);
	return cov * (1.0 - t) * (1.0 - s);
}

// Where this ink's plate prints the pixel at page point p: off register by
// `shift` and wobbled at the edges.
vec2 plate_uv_r(vec2 p, vec2 shift, float seed, float r) {
	vec2 wob = vec2(look_noise(vec3(p / 3.0, seed)), look_noise(vec3(p / 3.0, seed + 5.0))) - 0.5;
	wob += (vec2(look_noise(vec3(p / 11.0, seed + 2.0)), look_noise(vec3(p / 11.0, seed + 9.0))) - 0.5) * 0.6;
	return (p + shift + wob * 2.0 * r) / page_px;
}

vec2 plate_uv(vec2 p, vec2 shift, float seed) {
	return plate_uv_r(p, shift, seed, rough);
}

float blue_cov(Site s, vec2 uv) {
	if (s.b < 0) {
		float c = s.depth < 0.04 ? 0.26 : (s.depth < 0.12 ? 0.38 : (s.depth < 0.26 ? 0.52 : 0.66));
		c = mix(c, 0.2, smoothstep(0.4, 0.6, s.lagoon));
		if (s.inside) {
			// the coast's echo lines, knocked out
			float per_map = 1.0 / page_px;
			for (int k = 0; k < 3; k++) {
				float r = 0.007 + 0.011 * float(k);
				float fw = max(fwidth(s.cd), 1e-6);
				float w = max(0.9 * per_map, fw * 0.7);
				c *= 1.0 - 0.9 * (1.0 - smoothstep(w - fw * 0.5, w + fw * 0.5, abs(s.cd - r))) * (1.0 - 0.25 * float(k));
			}
			c *= 1.0 - 0.7 * smoothstep(0.35, 0.55, s.reef);   // reefs mostly knocked out
		}
		c += 0.2 * seigaiha(uv * 70.0) * smoothstep(0.25, 0.4, s.depth);
		return c;
	}
	float c = BLUE[s.b] + shade_blue * s.shade;
	c = max(c, 0.62 * smoothstep(0.25, 0.6, s.river));
	return c;
}

void fragment() {
	vec2 uv = map_uv;
	vec2 p = uv * page_px;
	vec3 col = paper;

	Site sb = site(plate_uv(p, shift_blue, 1.0));
	col *= mix(vec3(1.0), ink_blue, printed(blue_cov(sb, plate_uv(p, shift_blue, 1.0)), p, 1.0));

	Site sy = site(plate_uv(p, shift_yellow, 2.0));
	if (sy.b >= 0)
		col *= mix(vec3(1.0), ink_yellow, printed(YELLOW[sy.b], p, 2.0));

	Site sg = site(plate_uv(p, shift_green, 3.0));
	if (sg.b >= 0)
		col *= mix(vec3(1.0), ink_green, printed(GREEN[sg.b], p, 3.0));

	Site sc = site(plate_uv(p, shift_coral, 4.0));
	if (sc.b >= 0)
		col *= mix(vec3(1.0), ink_coral, printed(CORAL[sc.b], p, 4.0));

	// key plate: contours, hatching on the steep shade side, the frame
	vec2 kuv = plate_uv_r(p, shift_key, 5.0, key_rough);
	Site sk = site(kuv);
	vec2 kp = kuv * page_px;
	float key = 0.0;
	if (sk.b >= 0 && sk.b != B_SNOW) {
		key = max(key, contour * rule(sk.hh * 0.5, 0.7, 1.0) * step(1.5, sk.hh));   // every other terrace
		float hatch = rule((kp.x + kp.y) / 4.5, 0.9, 1.0 / 4.5);
		key = max(key, hatching * hatch * sk.shade * sk.steep);
	}
	// the frame: a thin rule at the map's edge, a heavier one outside it, bare
	// paper between and beyond
	vec2 e = min(kuv, 1.0 - kuv);
	float edge_d = min(e.x, e.y);          // > 0 inside the map
	float fw = max(fwidth(edge_d), 1e-6);
	float in_rule = 1.0 - smoothstep(0.0, fw * 1.2, abs(edge_d) - 0.7 / page_px);
	float outer = edge_d + frame_gap;      // > 0 inside the outer rule
	float out_rule = 1.0 - smoothstep(0.0, fw * 1.2, abs(outer) - 1.8 / page_px);
	float frame = frame_on ? 0.9 * max(in_rule, out_rule) : 0.0;
	if (edge_d < 0.0)
		col = paper;
	key = max(key, frame);
	col *= mix(vec3(1.0), ink_key, printed(key, p, 5.0));
	ALBEDO = col;
}
