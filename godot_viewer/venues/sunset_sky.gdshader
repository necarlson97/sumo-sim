// A smoggy sunset sky (venues/parts/sunset_sky.gd): a gradient by elevation,
// two of them (toward the sun / away from it) mixed by azimuth for the hue
// shift, a low sun with crisp halo rings cut by bands of smog, and chunky toon
// clouds on a plane overhead: scalloped puffs on a low-frequency mask, rim-lit
// on the edge facing the sun, their far side shaded with halftone dots (stuck
// to the clouds) and a solid shade, ink-lined. `now` (the replay clock) drifts
// them, so scrubbing just works.
shader_type sky;
render_mode use_debanding;

const int MAX_STOPS = 8;

uniform float now = 0.0;
// gradients: colour and elevation (sin of it) of each stop, toward / away from the sun
uniform vec4 toward[MAX_STOPS];
uniform vec4 away[MAX_STOPS];
uniform int stops = 0;
uniform float azimuth_power = 1.5;      // how tight round the sun's azimuth the warm side is
uniform vec3 below : source_color = vec3(0.6);   // under the horizon (the floor covers most)
// the sun
uniform vec3 sun_dir = vec3(0.0, 0.07, -1.0);
uniform float sun_size = 0.05;          // rad, radius
uniform vec3 sun_color : source_color = vec3(1.0, 0.95, 0.8);
uniform vec4 rings[3];                  // colour, opacity
uniform float ring_step = 0.6;          // each ring this share of the sun's radius wider
uniform float sun_flat = 0.85;          // squashed by the low air
// smog: horizontal bands low over the horizon
uniform vec3 smog : source_color = vec3(0.6, 0.45, 0.45);
uniform vec3 smog_lit : source_color = vec3(0.9, 0.7, 0.5);
uniform float smog_top = 0.12;          // sin of the elevation they reach
uniform float smog_amount = 0.5;
// clouds
uniform float cloud_scale = 0.3;        // sky units (1 = the plane's height) per cloud unit
uniform vec2 cloud_wind = vec2(0.004, 0.0015);   // plane units/s
uniform float coverage = 0.48;
uniform float puffiness = 0.55;
uniform float rim_width = 0.09;
uniform float shade_reach = 0.35;
uniform float dot_scale = 18.0;          // halftone cells per cloud unit
uniform float outline_w = 1.2;          // px
uniform vec3 rim : source_color = vec3(1.0, 0.85, 0.6);
uniform vec3 body_toward : source_color = vec3(0.6, 0.45, 0.5);
uniform vec3 body_away : source_color = vec3(0.8, 0.6, 0.65);
uniform vec3 cloud_shade : source_color = vec3(0.45, 0.35, 0.45);
uniform vec3 ink : source_color = vec3(0.25, 0.15, 0.2);
uniform float horizon_fade = 0.35;
// a distant volcano on the horizon: azimuth (turns), half the base's width and the height (degrees)
uniform vec3 volcano = vec3(0.39, 16.0, 5.0);
uniform vec3 volcano_lit : source_color = vec3(0.7, 0.55, 0.55);
uniform vec3 volcano_shade : source_color = vec3(0.6, 0.48, 0.52);
uniform float volcano_mix = 0.35;       // how much it stands out of the haze (0 gone)
// a rim light just inside its ridge (strongest on the flank toward the sun) and
// an aura over the sky round its outline, fading fast (far_islands' look)
uniform vec3 volcano_rim : source_color = vec3(1.0, 0.85, 0.7);
uniform vec3 volcano_rim_shape = vec3(0.3, 0.8, 0.4);     // width (deg), opacity on the sun's flank, share of that on the other
uniform vec3 volcano_aura : source_color = vec3(0.99, 0.97, 0.9);
uniform vec3 volcano_aura_shape = vec3(0.6, 2.5, 2.0);    // opacity at the edge, reach (deg), falloff (> 1 fades fast)
uniform vec3 plume : source_color = vec3(0.6, 0.5, 0.55);
uniform float plume_mix = 0.25;
uniform vec3 plume_tip : source_color = vec3(0.7, 0.45, 0.45);   // its colour at the top: redder
uniform float plume_base = 1.6;         // opacity at the crater, times plume_mix (fading to nothing at the top)
uniform vec3 plume_shape = vec3(10.0, 0.6, 0.12);   // height (deg), lean (deg across per deg up), rise (deg/s)
uniform vec3 crater_glow : source_color = vec3(1.0, 0.6, 0.4);
uniform float glow_mix = 0.5;      // clouds fade into the haze below this (sin elevation)
uniform float seed = 0.0;

// An integer hash (PCG) of a grid cell, exact on any GPU and any build of this
// shader. (The float one-liner it replaced, fract(p * 456.21 ...), lost ~0.2 of
// its value to rounding at the horizon's cells: some other build of the shader,
// rounding a little differently, drew other clouds there for a moment, torn
// along grid rows: the "cloud flicker", caught on video 2026-12-14.)
uint pcg(uint v) {
	uint s = v * 747796405u + 2891336453u;
	uint w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u;
	return (w >> 22u) ^ w;
}

// 0..1 for cell `p` (floored), `salt` picks an independent value for the same cell
float hash_s(vec2 p, uint salt) {
	ivec2 c = ivec2(floor(p));
	uint h = pcg(uint(c.x) + pcg(uint(c.y) + pcg(salt + uint(int(seed * 1000.0)))));
	return float(h >> 8u) / 16777216.0;
}

float hash(vec2 p) {
	return hash_s(p, 0u);
}

vec2 hash2(vec2 p) {
	return vec2(hash_s(p, 1u), hash_s(p, 2u));
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}

float fbm(vec2 p) {
	float v = 0.0;
	float a = 0.55;
	for (int i = 0; i < 3; i++) {
		v += a * vnoise(p);
		p = p * 2.03 + vec2(5.2, 1.3);
		a *= 0.45;
	}
	return v;
}

// value noise wrapping every `period` cells in x
float vnoise_p(vec2 p, float period) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	float x0 = mod(i.x, period);
	float x1 = mod(i.x + 1.0, period);
	return mix(mix(hash(vec2(x0, i.y)), hash(vec2(x1, i.y)), f.x), mix(hash(vec2(x0, i.y + 1.0)), hash(vec2(x1, i.y + 1.0)), f.x), f.y);
}

// the smog's long bands: az in turns
float smog_noise(float az, float e) {
	float drift = now * 0.0003;
	return vnoise_p(vec2((az + drift) * 19.0, e * 70.0), 19.0) * 0.6 + vnoise_p(vec2(az * 57.0, e * 160.0 + 3.0), 57.0) * 0.4;
}

// round puffs: positive inside one (its radius minus the distance)
float puffs(vec2 p) {
	vec2 c = floor(p);
	float v = -1.0;
	for (int y = -1; y <= 1; y++) {
		for (int x = -1; x <= 1; x++) {
			vec2 g = c + vec2(float(x), float(y));
			vec2 h = hash2(g);
			vec2 o = g + 0.2 + 0.6 * h;
			float r = 0.45 + 0.35 * hash_s(g, 3u);
			v = max(v, r - length(p - o));
		}
	}
	return v;
}

// > 0 inside a cloud
float cloud(vec2 uv) {
	float mask = fbm(uv * 0.45) - (1.0 - coverage);
	// the puffs scallop the mask's edge (centred, so they bite in as much as they
	// bulge out, and few float free)
	return mask * 3.0 + puffiness * (puffs(uv * 1.3) - 0.4);
}

// the volcano's ridge line, degrees above the horizon, at x (share of its half width)
float volcano_h(float x) {
	float c = 0.07;                         // the crater's half width
	float ax = abs(x);
	float t = clamp(1.0 - max(ax - c, 0.0) / (1.0 - c), 0.0, 1.0);
	float h = volcano.z * pow(t, 1.7);
	h -= volcano.z * 0.05 * (1.0 - smoothstep(0.0, c, ax));      // the crater's notch
	h += volcano.z * 0.04 * (vnoise(vec2(x * 9.0, 1.3)) - 0.5);  // a low-detail wobble
	return h;
}

// the plume, > 0 inside: v degrees above the crater, x degrees across from its middle
float plume_field(float x, float v) {
	float rise = max(v, 0.0);
	float k = rise / max(plume_shape.x, 1e-3);
	float xc = plume_shape.y * rise * (0.3 + 0.9 * k) + 0.25 * sin(rise * 0.5 - now * 0.07);   // bent over by the wind as it rises
	float hw = 1.4 + rise * 0.55;
	vec2 p = vec2((x - xc) * 0.6, (v - now * plume_shape.z) * 0.5);
	float n = fbm(p * 0.7 + 11.0) + 0.3 * puffs(p * 0.9);
	float body = 1.0 - abs(x - xc) / hw;
	// below the crater it narrows to nothing, its foot rounded off behind the
	// cone (a flat cut there drew a hard line where it began)
	float sunk = max(-v, 0.0);
	return body * 0.6 + (n - 0.45) * 1.8 - 0.1 - k * 0.9 - sunk * 1.5;
}

vec3 grad(vec4 s[MAX_STOPS], float e) {
	vec3 c = s[0].rgb;
	for (int i = 1; i < MAX_STOPS; i++) {
		if (i >= stops) {
			break;
		}
		c = mix(c, s[i].rgb, smoothstep(s[i - 1].a, s[i].a, e));
	}
	return c;
}

void sky() {
	vec3 d = EYEDIR;
	vec3 sd = normalize(sun_dir);
	float e = d.y;
	vec2 dh = normalize(d.xz + vec2(1e-5));
	vec2 sh = normalize(sd.xz);
	float w = pow(max(0.5 + 0.5 * dot(dh, sh), 0.0), azimuth_power);     // (max: a hair under 0 opposite the sun made NaN specks)
	float ee = max(e, 0.0);
	vec3 col = mix(grad(away, ee), grad(toward, ee), w);
	if (AT_CUBEMAP_PASS) {
		COLOR = e < 0.0 ? mix(col, below, smoothstep(0.0, -0.1, e)) : col;
	} else {
		// the sun: a squashed disc, rings round it
		vec3 sr = normalize(cross(vec3(0, 1, 0), sd));
		vec3 su = cross(sd, sr);
		vec2 q = vec2(dot(d, sr), dot(d, su) / sun_flat);
		// (fwidth from the smooth distance: the jump to 10 behind the viewer would
		// smear the rings along the great circle 90 degrees from the sun)
		float px = max(fwidth(length(q)), 1e-5);
		float a = dot(d, sd) > 0.0 ? length(q) : 10.0;
		vec3 sky0 = col;            // the sky with no sun, for what stands in front of it
		for (int k = 2; k >= 0; k--) {
			float rr = sun_size * (1.0 + float(k + 1) * ring_step);
			float m = 1.0 - smoothstep(rr - px, rr + px, a);
			col = mix(col, rings[k].rgb, m * rings[k].a);
		}
		col = mix(col, sun_color, 1.0 - smoothstep(sun_size - px, sun_size + px, a));
		vec3 sun_add = col - sky0;  // what the sun and its rings add here (the volcano and plume hide it)
		float cloud_cover = 0.0;    // how much a cloud already hides it
		// clouds on a plane overhead
		if (e > 0.0) {
			vec2 uv = d.xz / (e + 0.06) / cloud_scale + cloud_wind * now / cloud_scale;
			float f = cloud(uv);
			float fade = smoothstep(0.02, horizon_fade, e);
			float fw = max(fwidth(f), 1e-5);
			float inside = smoothstep(-fw, fw, f) * step(0.005, fade);
			if (inside > 0.0) {
				vec2 toward_sun = sh;
				float lit_edge = cloud(uv + toward_sun * rim_width);
				float deep = cloud(uv + toward_sun * shade_reach);
				vec3 body = mix(body_away, body_toward, w);
				vec3 cc = body;
				// shade: the side away from the sun, halftone where it begins
				float s = clamp(deep * 2.5, 0.0, 1.0);
				vec2 g = uv * dot_scale;
				g = vec2(g.x * 0.866 - g.y * 0.5, g.x * 0.5 + g.y * 0.866);
				vec2 cell = fract(g) - 0.5;
				float dr = sqrt(s) * 0.62;
				float dpx = max(fwidth(length(cell)), 1e-5);
				float dotm = 1.0 - smoothstep(dr - dpx, dr + dpx, length(cell));
				cc = mix(cc, cloud_shade, s > 0.85 ? 1.0 : dotm);
				// rim: the edge facing the sun
				float lw = max(fwidth(lit_edge), 1e-5);
				float rm = 1.0 - smoothstep(-lw, lw, lit_edge);
				cc = mix(cc, rim, rm * mix(0.45, 1.0, w));
				// a line round the edge (`ink`: any colour)
				float edge = f / fw;
				cc = mix(cc, ink, 1.0 - smoothstep(outline_w * 0.5, outline_w, edge));
				// the low ones fade into the haze
				cc = mix(col, cc, fade);
				col = mix(col, cc, inside);
				cloud_cover = inside * fade;
			}
		}
		// the volcano, far off: a silhouette barely out of the haze, its plume
		// leaning on the wind, in front of the far clouds; the smog bands (next)
		// pass in front of it
		// (no branch on the pixel here: fwidth needs its neighbours to run it too)
		if (volcano_mix > 0.0) {
			float ed = degrees(asin(clamp(e, -1.0, 1.0)));
			float da = (fract(atan(d.x, -d.z) / TAU - volcano.x + 0.5) - 0.5) * 360.0;
			float x = clamp(da / volcano.y, -2.0, 2.0);
			{
				float h = volcano_h(x);
				float vd = h - ed;
				float vw = max(fwidth(vd), 1e-5);
				float cone = smoothstep(-vw, vw, vd) * step(abs(x), 1.0);
				// degrees to the ridge across it, not straight down (+ inside)
				float slope = (volcano_h(x + 0.01) - volcano_h(x - 0.01)) / (0.02 * volcano.y);
				float dist = vd / sqrt(1.0 + slope * slope);
				float dw = max(fwidth(dist), 1e-5);
				float rise_in = smoothstep(0.0, min(volcano.z * 0.5, 3.0), ed);   // both sink into the horizon's haze
				// the aura, over the sky round it
				float ad = clamp(-dist / max(volcano_aura_shape.y, 1e-3), 0.0, 1.0);
				float aura = volcano_aura_shape.x * pow(1.0 - ad, volcano_aura_shape.z) * smoothstep(-dw, dw, -dist) * step(abs(x), 1.2) * rise_in;
				col = mix(col, volcano_aura, aura);
				// the flank toward the sun is lit, with a wobbly ridge between
				float sun_da = fract(atan(sd.x, -sd.z) / TAU - volcano.x + 0.5) - 0.5;
				float ridge = 0.12 * (vnoise(vec2(ed * 1.6, 4.0)) - 0.5);
				float lit = (x - ridge) * sign(sun_da) > 0.0 ? 1.0 : 0.0;
				vec3 vc = mix(volcano_shade, volcano_lit, lit);
				// lower down it sinks into the horizon's haze
				float haze = smoothstep(0.0, min(volcano.z * 0.8, 5.0), ed);     // (the first few degrees, however tall)
				// it hides the sun and its rings: behind it is the bare sky
				vec3 under = sky0;
				vec3 front = mix(under, vc, volcano_mix * haze);
				// the edge against the sun catches it: a thin bright rim near the sun
				float near_sun = 1.0 - smoothstep(sun_size * 1.2, sun_size * 4.0, a);
				float rim_d = 0.12 + 0.1 * near_sun;
				float vrim = (1.0 - smoothstep(rim_d - vw, rim_d + vw, vd)) * near_sun;
				front = mix(front, rings[0].rgb, vrim * 0.85);
				// the rim light: a crisp band just inside the ridge
				float rband = 1.0 - smoothstep(volcano_rim_shape.x - dw, volcano_rim_shape.x + dw, dist);
				float rk = volcano_rim_shape.y * mix(volcano_rim_shape.z, 1.0, lit) * rise_in;
				front = mix(front, volcano_rim, rband * rk);
				col = mix(col, front, cone);
				// a faint glow in the crater: a thin lip just under the ridge, inside the
				// notch (it was everything above a flat level near the top, which on the
				// true 31 degree cone cut a hard line across both peaks)
				float top = volcano.z * 0.97;
				float xw = max(fwidth(x), 1e-5);
				float in_notch = 1.0 - smoothstep(0.07 - xw, 0.07 + xw, abs(x));
				float lip = max(0.25, volcano.z * 0.012);
				float gl = in_notch * (1.0 - smoothstep(lip - dw, lip + dw, dist)) * cone;
				col = mix(col, crater_glow, gl * glow_mix);
				// the plume
				float v = ed - top;
				float pf = plume_field(clamp(da, -40.0, 40.0), v);
				float pw = max(fwidth(pf), 1e-5);
				float inp = smoothstep(-pw, pw, pf) * (1.0 - cone);
				// thicker at the crater, thinning and reddening toward the tip
				float up = clamp(v / (plume_shape.x * 1.5), 0.0, 1.0);
				vec3 pc = mix(plume, plume_tip, smoothstep(0.0, 0.8, up));
				float pop = inp * plume_mix * plume_base * pow(1.0 - up, 1.4);
				// the sun and its rings are behind it: it dims them more than its tint shows
				col -= sun_add * (1.0 - cloud_cover) * clamp(pop * 2.5, 0.0, 1.0) * (1.0 - cone);
				col = mix(col, pc, pop);
			}
		}
		// smog bands: long and flat, over the horizon and the sun
		if (e > -0.02 && e < smog_top) {
			// azimuth as turns, the noise wrapped round so it has no seam
			float az = atan(d.x, -d.z) / TAU;
			float n = smog_noise(az, e);
			float lim = mix(0.35, 0.75, smoothstep(0.0, smog_top, e)) + (1.0 - smog_amount) * 0.4;
			float band = n - lim;
			float pw = max(fwidth(band), 1e-5);
			float inb = smoothstep(-pw, pw, band);
			// its top edge catches the sun on the warm side
			float top = smog_noise(az, e + 0.004) - lim;
			vec3 sc = mix(smog, smog_lit, (top < 0.0 ? 1.0 : 0.0) * w);
			col = mix(col, mix(sc, col, 0.35), inb);
		}
		if (e < 0.0) {
			col = mix(col, below, smoothstep(0.0, -0.1, e));
		}
		COLOR = col;
	}
}
