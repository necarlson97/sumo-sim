// A clear night sky (venues/parts/night_sky.gd): a gradient by elevation, lighter
// and hazier at the horizon; stars as small, crisp round dots in a few
// off-white shades, each with a little bloom round it; and now and then a
// shooting star streaking fast across, a bright head and a tapering tail. All
// a function of the view direction and `now` (the replay clock), so scrubbing
// just works. Stars sit on a 3D grid of cells over the direction sphere (no
// seam, no pole pinch), one at a random spot in some cells; shooting stars
// live in `lanes`, each with its own period, one streak per period at a
// hashed moment, drawn in the gnomonic plane round its start (where its great
// circle is a straight line). fwidth only at the top level (inside a branch it
// draws dashed seams).
shader_type sky;
render_mode use_debanding;

const int MAX_STOPS = 8;
const int MAX_LANES = 4;

uniform float now = 0.0;
uniform vec4 stops[MAX_STOPS];          // colour (linear), sin of the elevation
uniform int stop_n = 0;
uniform vec3 below : source_color = vec3(0.5);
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
// shooting stars
uniform vec4 lanes[MAX_LANES];          // period (s), duration (s), length (rad), offset
uniform int lane_n = 2;
uniform float trail_w = 0.0016;         // rad: half its width at the head
uniform vec3 meteor : source_color = vec3(1.0, 0.98, 0.94);
uniform vec2 meteor_elev = vec2(0.35, 0.95);    // sin of the elevations they start between
uniform float seed = 0.0;

float h1(float n) {
	return fract(sin(n * 12.9898 + 4.1414) * 43758.5453);
}

vec3 h3(vec3 p) {
	p = fract(p * vec3(0.1031, 0.1030, 0.0973));
	p += dot(p, p.yxz + 33.33);
	return fract((p.xxy + p.yxx) * p.zyx);
}

vec3 gradient(float e) {
	if (e < 0.0) {
		return below;
	}
	vec3 c = stops[0].rgb;
	for (int i = 1; i < MAX_STOPS; i++) {
		if (i >= stop_n) {
			break;
		}
		c = mix(c, stops[i].rgb, clamp((e - stops[i - 1].a) / max(stops[i].a - stops[i - 1].a, 1e-4), 0.0, 1.0));
	}
	return c;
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

void sky() {
	vec3 d = normalize(EYEDIR);
	float px = max(length(fwidth(EYEDIR)), 1e-5);     // (top level: see the note above)
	float e = d.y;
	vec3 c = gradient(e);
	if (!AT_CUBEMAP_PASS && e > 0.0) {
		float fade = smoothstep(0.0, horizon_fade, e);
		vec4 st = stars(d, px);
		c = mix(c, st.rgb, st.a * fade);
		for (int l = 0; l < MAX_LANES; l++) {
			if (l >= lane_n) {
				break;
			}
			vec4 m = shooting(d, px, l);
			c = mix(c, m.rgb, m.a * fade);
		}
	}
	COLOR = c;
}
