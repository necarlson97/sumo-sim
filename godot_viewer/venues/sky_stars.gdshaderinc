// Stars and shooting stars for a sky shader (night_sky.gdshader, summit_sky.gdshader;
// set from GDScript by venues/parts/night_sky.gd, which summit_sky.gd extends). Stars
// sit on a 3D grid of cells over the direction sphere (no seam, no pole pinch), one at
// a random spot in some cells, small crisp discs in three off-whites with a little
// bloom and a slight twinkle; shooting stars live in `lanes`, each with its own period,
// one streak per period at a hashed moment, drawn in the gnomonic plane round its start
// (where its great circle is a straight line). `star_strength` scales how much of them
// shows (a pale day sky: faint). With `real_stars` (night_sky.gd's default) the stars are
// the real sky's instead (sky_catalogue.gd's textures from data/stars.json: an index whose
// texel names the up to two stars within reach of it, and the stars), turned by `sky_frame` (world direction to
// equatorial, venue.gd sky_frame(): the sun's time, date and latitude), sized by magnitude
// and tinted by B-V among the same three off-whites. Needs `now`. fwidth only at the top level (inside a
// branch it draws dashed seams): hand `px` in.

const int MAX_LANES = 4;

// stars
uniform float star_cells = 70.0;        // grid cells across the unit sphere's radius
uniform float star_share = 0.55;        // share of cells holding a star
uniform vec2 star_size = vec2(0.0011, 0.0026);   // rad: radius of the faintest .. the brightest
uniform float bright_power = 4.0;       // most stars small: size share = hash^power
uniform vec3 star_a : source_color = vec3(1.0, 0.98, 0.92);
uniform vec3 star_b : source_color = vec3(0.93, 0.95, 1.0);
uniform vec3 star_c : source_color = vec3(1.0, 0.94, 0.86);
uniform float min_px = 0.9;             // a star is never smaller on screen than this (px radius)
uniform float bloom = 0.35;             // the bloom's strength at the star's edge
uniform float bloom_reach = 2.2;        // ... and how far out it goes (star radii)
uniform float twinkle = 0.12;           // the size's wobble
uniform float horizon_fade = 0.12;      // sin elevation the stars fade in over
// the real sky (sky_catalogue.gd)
uniform bool real_stars = false;
uniform sampler2D star_index : filter_nearest, repeat_disable;   // RGBA8: (R*256+G) - 1, (B*256+A) - 1
uniform sampler2D star_data : filter_nearest, repeat_disable;    // a star a texel: unit direction, packed mag + B-V
uniform mat3 sky_frame = mat3(1.0);     // world direction -> equatorial (z the celestial pole)
uniform vec3 star_mags = vec3(5.5, -1.0, 1.3);   // faintest shown, brightest, power: size share = ((faintest - mag) / (faintest - brightest))^power
uniform float faint_alpha = 0.8;        // the faintest's opacity (the brightest 1)
// shooting stars
uniform vec4 lanes[MAX_LANES];          // period (s), duration (s), length (rad), offset
uniform int lane_n = 2;
uniform float trail_w = 0.0016;         // rad: half its width at the head
uniform vec3 meteor : source_color = vec3(1.0, 0.98, 0.94);
uniform vec2 meteor_elev = vec2(0.35, 0.95);    // sin of the elevations they start between
uniform float seed = 0.0;
uniform float star_strength = 1.0;     // how much of the stars and shooting stars shows (1 night .. faint by day)

float h1(float n) {
	return fract(sin(n * 12.9898 + 4.1414) * 43758.5453);
}

vec3 h3(vec3 p) {
	p = fract(p * vec3(0.1031, 0.1030, 0.0973));
	p += dot(p, p.yxz + 33.33);
	return fract((p.xxy + p.yxx) * p.zyx);
}

// cover (0..1) and colour of the stars at direction d; px: a pixel's size in rad
vec4 stars(vec3 d, float px) {
	vec3 g = d * star_cells;
	vec3 base = floor(g);
	float cover = 0.0;
	vec3 col = vec3(0.0);
	for (int i = -1; i <= 1; i++) {
		for (int j = -1; j <= 1; j++) {
			for (int k = -1; k <= 1; k++) {
				vec3 cell = base + vec3(float(i), float(j), float(k));
				vec3 h = h3(cell + seed * 17.0);
				if (h.x > star_share) {
					continue;
				}
				vec3 p = normalize(cell + 0.15 + 0.7 * h3(cell * 1.7 + 3.1 + seed));
				// only cells near the sphere's surface hold a star (else they'd crowd where it cuts many cells)
				if (abs(length(cell + 0.5) - star_cells) > 0.87) {
					continue;
				}
				float dist = length(d - p);      // (the chord: acos is too coarse this close)
				float b = pow(h.y, bright_power);
				float r = mix(star_size.x, star_size.y, b);
				r *= 1.0 + twinkle * sin(now * (1.3 + 2.0 * h.z) + h.z * 40.0);
				float rr = max(r, px * min_px);
				float dim = r / rr;      // shrunk below a pixel: fainter instead
				float disc = clamp((rr - dist) / px + 0.5, 0.0, 1.0) * mix(0.55, 1.0, dim);
				float glow = bloom * (0.4 + b) * exp(-max(dist - rr, 0.0) / (rr * bloom_reach * 0.35)) * step(rr, dist);
				float a = max(disc, glow);
				vec3 sc = h.z < 0.4 ? star_a : (h.z < 0.75 ? star_b : star_c);
				if (a > cover) {
					cover = a;
					col = sc;
				}
			}
		}
	}
	return vec4(col, cover);
}

// equatorial direction q's texel in the index's octahedral map (scripts/star_catalogue.py)
ivec2 star_texel(vec3 q) {
	vec2 p = q.xy / (abs(q.x) + abs(q.y) + abs(q.z));
	if (q.z < 0.0) {
		p = (1.0 - abs(p.yx)) * vec2(p.x >= 0.0 ? 1.0 : -1.0, p.y >= 0.0 ? 1.0 : -1.0);
	}
	int n = textureSize(star_index, 0).x;
	return clamp(ivec2((p * 0.5 + 0.5) * float(n)), ivec2(0), ivec2(n - 1));
}

// catalogue star i (-1: none) seen at equatorial q: cover in a, colour in rgb
vec4 real_star(int i, vec3 q, float px) {
	if (i < 0) {
		return vec4(0.0);
	}
	int w = textureSize(star_data, 0).x;
	vec4 s = texelFetch(star_data, ivec2(i % w, i / w), 0);
	float mag = floor(s.a) / 100.0 - 2.0;
	if (mag > star_mags.x) {
		return vec4(0.0);
	}
	float bv = fract(s.a) * 2.4 - 0.4;
	float b = pow(clamp((star_mags.x - mag) / (star_mags.x - star_mags.y), 0.0, 1.0), star_mags.z);
	float hz = fract(sin(dot(s.xyz, vec3(127.1, 311.7, 74.7))) * 43758.5453);
	float dist = length(q - s.xyz);
	float r = mix(star_size.x, star_size.y, b);
	r *= 1.0 + twinkle * sin(now * (1.3 + 2.0 * hz) + hz * 40.0);
	float rr = max(r, px * min_px);
	float dim = r / rr;
	float disc = clamp((rr - dist) / px + 0.5, 0.0, 1.0) * mix(0.55, 1.0, dim);
	float glow = bloom * (0.4 + b) * exp(-max(dist - rr, 0.0) / (rr * bloom_reach * 0.35)) * step(rr, dist);
	float a = max(disc, glow) * mix(faint_alpha, 1.0, b);
	vec3 sc = bv < 0.35 ? mix(star_b, star_c, smoothstep(-0.1, 0.35, bv)) : mix(star_c, star_a, smoothstep(0.35, 1.2, bv));
	return vec4(sc, a);
}

vec4 stars_real(vec3 d, float px) {
	vec3 q = normalize(sky_frame * d);
	ivec4 ix = ivec4(round(texelFetch(star_index, star_texel(q), 0) * 255.0));
	vec4 a = real_star(ix.r * 256 + ix.g - 1, q, px);
	vec4 b = real_star(ix.b * 256 + ix.a - 1, q, px);
	return b.a > a.a ? b : a;
}

// a shooting star from lane l: cover and colour
vec4 shooting(vec3 d, float px, int l) {
	vec4 ln = lanes[l];
	float P = ln.x;
	float tt = now + ln.w;
	float cyc = floor(tt / P);
	float s = cyc * 7.31 + float(l) * 13.7 + seed * 3.1;
	float dur = ln.y * (0.8 + 0.4 * h1(s + 0.7));
	float t0 = h1(s) * (P - dur);
	float age = tt - cyc * P - t0;
	if (age < 0.0 || age > dur) {
		return vec4(0.0);
	}
	float prog = age / dur;
	// where it starts and which way it goes
	float az = h1(s + 1.3) * 6.2831853;
	float el = asin(mix(meteor_elev.x, meteor_elev.y, h1(s + 2.1)));
	vec3 S = vec3(sin(az) * cos(el), sin(el), -cos(az) * cos(el));
	vec3 up = vec3(0.0, 1.0, 0.0);
	vec3 east = normalize(cross(up, S));
	vec3 north = cross(S, east);
	float ang = h1(s + 4.9) * 6.2831853;
	vec3 T = normalize(cos(ang) * east + (0.6 * sin(ang) - 0.55) * north);     // any way, mostly falling
	vec3 B = cross(S, T);
	float dz = dot(d, S);
	if (dz <= 0.2) {
		return vec4(0.0);
	}
	vec2 q = vec2(dot(d, T), dot(d, B)) / dz;       // gnomonic plane round S, T along +x
	float L = ln.z;
	float head = tan(L * prog);
	float tail = tan(max(L * prog - L * 0.45, 0.0));
	float x = clamp(q.x, tail, head);
	float along = (x - tail) / max(head - tail, 1e-5);
	float w = trail_w * along;
	float dist = length(q - vec2(x, 0.0));
	float a = clamp((w - dist) / px + 0.5, 0.0, 1.0);
	a *= smoothstep(0.0, 0.12, prog) * (1.0 - smoothstep(0.75, 1.0, prog));
	// the head, a touch wider, with a small bloom
	float hd = length(q - vec2(head, 0.0));
	float hr = trail_w * 1.35;
	float hdisc = clamp((hr - hd) / px + 0.5, 0.0, 1.0);
	float hglow = bloom * exp(-max(hd - hr, 0.0) / (hr * bloom_reach * 0.35)) * step(hr, hd);
	a = max(a, max(hdisc, hglow) * (1.0 - smoothstep(0.8, 1.0, prog)));
	return vec4(meteor, a);
}

// the stars and the shooting stars over colour c at direction d (elevation e > 0)
vec3 sky_stars(vec3 c, vec3 d, float px) {
	float fade = smoothstep(0.0, horizon_fade, d.y) * star_strength;
	vec4 st = real_stars ? stars_real(d, px) : stars(d, px);
	c = mix(c, st.rgb, st.a * fade);
	for (int l = 0; l < MAX_LANES; l++) {
		if (l >= lane_n) {
			break;
		}
		vec4 m = shooting(d, px, l);
		c = mix(c, m.rgb, m.a * fade);
	}
	return c;
}
