// Dohyo dust (dust.gd): one cluster of it, raymarched inside the box mesh it is
// drawn on (its MODEL_MATRIX is the box: centre and full size). Two kinds of shape:
//   puffs   spheres merged by a smooth union (metaballs), so a cloud is one blob:
//           light dust
//   slugs   pellets with their trail, each a chain of SLUG_PTS spheres along its
//           recent path joined by round cones (as wide as the pellet, a slight
//           taper), so each is one thick arcing stroke: medium dust
// Flat two-tone light from `sun_dir` (a hard step, the shade a cool lilac),
// an ink outline `outline_w` m wide round every silhouette (inner ones too: world
// space like the wrestlers', outline.gdshader), and the
// hit's depth written so bodies in front hide it. It marks the bodies' stencil ref
// (body_mark.gdshader) so a body's outline never runs along a puff or pellet as
// it does along the clay (outline_through.gdshader).
shader_type spatial;
render_mode unshaded, cull_front, depth_draw_always, shadows_disabled, fog_disabled;
stencil_mode write, compare_always, 60;
#include "res://look.gdshaderinc"

const int MAX_PUFFS = 24;     // keep in step with dust.gd
const int MAX_SLUGS = 12;
const int SLUG_PTS = 6;
const float INNER_LINE = 8.0;    // outline widths behind the ink's start a hit still counts

uniform int puff_n = 0;
uniform vec4 puffs[MAX_PUFFS];                    // xyz centre (world), w radius
uniform int slug_n = 0;
uniform vec4 slugs[72];                           // MAX_SLUGS * SLUG_PTS: head first
uniform float blend = 0.04;                       // m, the puffs' smooth union
uniform vec3 sun_dir = vec3(0.4, 0.8, 0.3);       // toward the light, world
uniform float shade_at = 0.15;                    // n·l below which it's in shade
uniform vec3 puff_lit : source_color = vec3(0.95, 0.93, 0.90);
uniform vec3 puff_shade : source_color = vec3(0.78, 0.76, 0.88);
uniform vec3 slug_lit : source_color = vec3(0.80, 0.77, 0.73);
uniform vec3 slug_shade : source_color = vec3(0.60, 0.58, 0.74);
uniform vec3 ink : source_color = vec3(0.36, 0.35, 0.46);
uniform float outline_w = 0.005;      // m (the wrestlers' are 0.007)
uniform float grain = 0.03;
uniform vec3 clay : source_color = vec3(0.80, 0.79, 0.77);    // the dohyo's (dohyo.gdshader)
uniform float clay_mix = 0.35;                                // every colour this far toward it

varying vec3 wpos;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

float smin(float a, float b, float k) {
	float h = max(k - abs(a - b), 0.0) / k;
	return min(a, b) - h * h * k * 0.25;
}

// distance to a cone between spheres (a, r1) and (b, r2), capped by them (iq)
float round_cone(vec3 p, vec3 a, vec3 b, float r1, float r2) {
	vec3 ba = b - a;
	float l2 = dot(ba, ba);
	float rr = r1 - r2;
	float a2 = l2 - rr * rr;
	if (l2 < 1e-9 || a2 <= 1e-9) {     // one sphere inside the other
		return r1 > r2 ? length(p - a) - r1 : length(p - b) - r2;
	}
	float il2 = 1.0 / l2;
	vec3 pa = p - a;
	float y = dot(pa, ba);
	float z = y - l2;
	vec3 xv = pa * l2 - ba * y;
	float x2 = dot(xv, xv);
	float y2 = y * y * l2;
	float z2 = z * z * l2;
	float k = sign(rr) * rr * rr * x2;
	if (sign(z) * a2 * z2 > k) return sqrt(x2 + z2) * il2 - r2;
	if (sign(y) * a2 * y2 < k) return sqrt(x2 + y2) * il2 - r1;
	return (sqrt(x2 * a2 * il2) + y * rr) * il2 - r1;
}

float puff_d(vec3 p) {
	float d = 1e3;
	for (int i = 0; i < puff_n; i++) {
		d = smin(d, length(p - puffs[i].xyz) - puffs[i].w, blend);
	}
	return d;
}

float slug_d(vec3 p) {
	float d = 1e3;
	for (int s = 0; s < slug_n; s++) {
		int o = s * SLUG_PTS;
		for (int j = 0; j < SLUG_PTS - 1; j++) {
			vec4 a = slugs[o + j];
			vec4 b = slugs[o + j + 1];
			d = min(d, round_cone(p, a.xyz, b.xyz, a.w, b.w));
		}
	}
	return d;
}

float map(vec3 p) {
	return min(puff_d(p), slug_d(p));
}

vec3 normal_at(vec3 p, float e) {
	vec2 k = vec2(1.0, -1.0);
	return normalize(k.xyy * map(p + k.xyy * e) + k.yyx * map(p + k.yyx * e)
		+ k.yxy * map(p + k.yxy * e) + k.xxx * map(p + k.xxx * e));
}

void fragment() {
	vec3 ro = CAMERA_POSITION_WORLD;
	vec3 rd = normalize(wpos - ro);
	// the box (this mesh) in world: entry point, and the back face we're on
	vec3 c = MODEL_MATRIX[3].xyz;
	vec3 h = 0.5 * vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	vec3 inv = 1.0 / rd;
	vec3 t0 = (c - h - ro) * inv;
	vec3 t1 = (c + h - ro) * inv;
	vec3 tn = min(t0, t1);
	float t = max(max(max(tn.x, tn.y), tn.z), 0.0);
	float t_end = length(wpos - ro);
	// march the field grown by the outline's width: the first touch is ink unless
	// the true surface lies just behind it
	bool shell = false;
	for (int i = 0; i < 96; i++) {
		vec3 p = ro + rd * t;
		float d = map(p) - outline_w;
		if (d < 0.0005 * t) {
			shell = true;
			break;
		}
		t += d;
		if (t > t_end) {
			break;
		}
	}
	if (!shell) {
		discard;
	}
	float t_ink = t;
	float w = outline_w;
	bool hit = false;
	// (far enough to see past a crease where the grown field closes a gap,
	// short enough that a shape well in front of another still gets its line)
	for (int i = 0; i < 48; i++) {
		float d = map(ro + rd * t);
		if (d < 0.0005 * t) {
			hit = true;
			break;
		}
		t += d;
		if (t - t_ink > INNER_LINE * w) {
			break;
		}
	}
	vec3 col;
	if (hit) {
		vec3 p = ro + rd * t;
		vec3 n = normal_at(p, 0.0005 * t + 0.0005);
		bool is_slug = slug_d(p) < puff_d(p);
		float lit = step(shade_at, dot(n, normalize(sun_dir)));
		col = is_slug ? mix(slug_shade, slug_lit, lit) : mix(puff_shade, puff_lit, lit);
		col *= 1.0 + grain * (look_noise(p * 160.0) - 0.5) * 2.0;
	} else {
		t = t_ink;
		col = ink;
	}
	vec3 at = ro + rd * t;
	vec4 clip = PROJECTION_MATRIX * VIEW_MATRIX * vec4(at, 1.0);
	DEPTH = clip.z / clip.w;
	ALBEDO = mix(col, clay, clay_mix);
}
