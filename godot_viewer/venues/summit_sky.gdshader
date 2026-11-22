// The sky over a summit above the clouds (venues/parts/summit_sky.gd; Cyclone
// Hall): a pale high-altitude gradient by elevation, a small harsh sun, the
// night sky's stars (sky_stars.gdshaderinc) faint against the day, and below
// the horizon a sea of cloud on the curved earth (`cloud_depth` m under the
// eye, as far_islands.py's summit scan, so the band's peaks stand in it), its
// tops slowly wandering metaballs (masses merged by a smooth minimum, domes
// lit / shade split by the sun, a lower deck of smaller ones between them)
// drifting on the clock and hazed toward the
// horizon in flat steps (the twisters over it are parts/twisters.gd). All a
// function of the view direction and
// `now`, so scrubbing just works. fwidth only at the top level (inside a branch
// it draws dashed seams); everything else gets its pixel size handed in.
shader_type sky;
render_mode use_debanding;

const int MAX_STOPS = 8;

uniform float now = 0.0;
uniform vec4 stops[MAX_STOPS];          // colour (linear), sin of the elevation
uniform int stop_n = 0;
uniform vec3 below : source_color = vec3(0.5);     // (unused here: the cloud sea is under the horizon)

#include "res://venues/sky_stars.gdshaderinc"

// sun
uniform vec3 sun_dir = vec3(0.0, 0.3, -1.0);
uniform float sun_size = 0.008;          // rad, radius
uniform vec3 sun_color : source_color = vec3(1.0);
uniform vec4 sun_ring = vec4(1.0, 1.0, 1.0, 0.0);   // colour (linear), opacity: one crisp ring round it
uniform float ring_size = 2.6;           // sun radii
// cloud sea
uniform float cloud_depth = 2000.0;      // m under the eye
uniform float earth_r = 7.45e6;          // m: the earth's radius (with refraction)
uniform float puff = 900.0;              // m: a puff's cell
uniform float puff2 = 260.0;             // m: the small lumps on them
uniform vec2 cloud_wind = vec2(6.0, 2.0);   // m/s the tops drift
uniform float wander = 0.2;              // cells each ball wanders off its spot
uniform float wander_rate = 0.02;        // rad a second round its wander
uniform float blend = 0.25;              // the smooth minimum's reach (cells): how softly the balls merge
uniform vec3 cloud_lit : source_color = vec3(0.97);
uniform vec3 cloud_shade : source_color = vec3(0.86);
uniform vec3 cloud_deep : source_color = vec3(0.8);
uniform vec3 horizon : source_color = vec3(0.92);
uniform float lit_split = 0.22;          // N.L past which a puff's face is lit
uniform vec3 haze = vec3(25000.0, 160000.0, 4.0);   // m: haze starts, is whole; flat steps
uniform float haze_max = 0.85;
float vhash(vec2 p) {
	p = fract(p * vec2(0.1031, 0.1030));
	p += dot(p, p.yx + 33.33);
	return fract((p.x + p.y) * p.x);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(vhash(i), vhash(i + vec2(1, 0)), f.x), mix(vhash(i + vec2(0, 1)), vhash(i + vec2(1, 1)), f.x), f.y);
}

vec3 gradient(float e) {
	e = max(e, 0.0);
	vec3 c = stops[0].rgb;
	for (int i = 1; i < MAX_STOPS; i++) {
		if (i >= stop_n) {
			break;
		}
		c = mix(c, stops[i].rgb, clamp((e - stops[i - 1].a) / max(stops[i].a - stops[i - 1].a, 1e-4), 0.0, 1.0));
	}
	return c;
}

// distance along d to the cloud sea's top (a sphere earth_r round a centre
// cloud_depth + earth_r under the eye), or -1 past its horizon
float cloud_t(vec3 d) {
	float rc = earth_r + cloud_depth;
	float b = d.y * rc;
	float disc = b * b - (rc * rc - earth_r * earth_r);
	if (d.y >= 0.0 || disc < 0.0) {
		return -1.0;
	}
	return -b - sqrt(disc);
}

// a layer of metaballs at p (m): one ball per grid cell (`cell` m), each
// wandering slowly round its own spot, merged by a smooth minimum; the signed
// distance (in cells, < 0 inside) to the merged outline
float balls(vec2 p, float cell, float sd) {
	vec2 g = p / cell;
	vec2 base = floor(g);
	float d = 1e3;
	for (int i = -1; i <= 1; i++) {
		for (int j = -1; j <= 1; j++) {
			vec2 c = base + vec2(float(i), float(j));
			float h0 = vhash(c + sd);
			float h1 = vhash(c * 1.37 + sd + 9.1);
			float h2 = vhash(c * 2.11 + sd + 3.3);
			float w = wander_rate * (0.6 + 0.8 * h2);
			vec2 at = c + 0.5 + 0.6 * (vec2(h0, h1) - 0.5) + wander * vec2(cos(now * w + h0 * 6.28), sin(now * w * 0.83 + h1 * 6.28));
			float r = 0.5 + 0.2 * h2;      // (with the wander and blend, a ball never reaches past its 3 x 3 cells)
			float dk = length(g - at) - r;
			// smooth minimum: the balls run together into one soft-edged mass
			float hh = clamp(0.5 + 0.5 * (dk - d) / blend, 0.0, 1.0);
			d = mix(dk, d, hh) - blend * hh * (1.0 - hh);
		}
	}
	return d;
}

// a layer's top: a dome over each merged mass (cells; 0 outside)
float ball_top(vec2 p, float cell, float sd) {
	float v = max(-balls(p, cell, sd), 0.0);
	return sqrt(v * (1.8 - min(v, 0.9)));
}

// the cloud sea's colour at its point p (m), seen with a footprint fp (m a pixel)
vec3 cloud_sea(vec2 p, float fp, float dist) {
	vec2 q = p - cloud_wind * now;
	float detail = 1.0 - smoothstep(0.08, 0.3, fp / puff);
	vec3 sun_flat = normalize(vec3(sun_dir.x, max(sun_dir.y, 0.15), sun_dir.z));
	// the upper layer: big wandering masses, lit / shade by their domes' slope
	float e = 0.06;
	float h = ball_top(q, puff, 0.0);
	float hx = ball_top(q + vec2(e * puff, 0.0), puff, 0.0);
	float hb = ball_top(q + vec2(0.0, e * puff), puff, 0.0);
	vec3 n = normalize(vec3(-(hx - h) / e, 1.0, -(hb - h) / e));
	float aa = clamp(fp / puff * 4.0, 0.02, 1.0);
	float lit = smoothstep(lit_split - aa, lit_split + aa, dot(n, sun_flat));
	float inside = smoothstep(-aa * 0.5, aa * 0.5, h - 0.001);
	vec3 top = mix(cloud_shade, cloud_lit, mix(0.75, lit, detail));
	// the lower deck between them: smaller balls, in shade
	float d2 = balls(q + vec2(37.0, 91.0) * puff, puff2, 7.0);
	float aa2 = clamp(fp / puff2 * 2.0, 0.02, 1.0);
	float lower = 1.0 - smoothstep(-aa2, aa2, d2);
	vec3 deck = mix(cloud_shade, mix(cloud_shade, cloud_lit, 0.45), mix(0.5, lower, 1.0 - smoothstep(0.08, 0.3, fp / puff2)));
	vec3 c = mix(deck, top, inside);
	// haze in flat steps toward the horizon
	float hz = clamp((dist - haze.x) / max(haze.y - haze.x, 1.0), 0.0, 1.0);
	hz = haze.z > 0.0 ? floor(hz * haze.z + 0.5) / haze.z : hz;
	return mix(c, horizon, hz * haze_max);
}

void sky() {
	vec3 d = normalize(EYEDIR);
	float px = max(length(fwidth(EYEDIR)), 1e-5);     // (top level: see the note above)
	// the cloud sea's point along every ray (clamped past its horizon), so its
	// footprint can be taken here at the top level
	float tc = cloud_t(d);
	float rc = earth_r + cloud_depth;
	float dip = -sqrt(max(1.0 - (earth_r * earth_r) / (rc * rc), 0.0));     // sin of the cloud horizon's elevation
	float tclamp = tc > 0.0 ? tc : sqrt(rc * rc - earth_r * earth_r);
	vec2 cp = d.xz * tclamp;
	float fp = length(fwidth(cp));
	vec3 c = gradient(d.y);
	if (tc > 0.0) {
		c = AT_CUBEMAP_PASS ? mix(cloud_lit, horizon, 0.5) : cloud_sea(cp, fp, tc);
	}
	if (!AT_CUBEMAP_PASS) {
		if (d.y > dip) {
			c = sky_stars(c, d, px);
		}
		// the sun: a small crisp disc, one thin ring
		float sd = length(d - normalize(sun_dir));
		float disc = clamp((sun_size - sd) / px + 0.5, 0.0, 1.0);
		float rr = sun_size * ring_size;
		float ring = clamp((rr - sd) / px + 0.5, 0.0, 1.0) * clamp((sd - rr * 0.82) / px + 0.5, 0.0, 1.0);
		float above = clamp((d.y - dip) / px + 0.5, 0.0, 1.0);
		c = mix(c, sun_ring.rgb, ring * sun_ring.a * above);
		c = mix(c, sun_color, disc * above);
	}
	COLOR = c;
}
