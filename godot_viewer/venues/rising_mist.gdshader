// Rising mist (venues/parts/rising_mist.gd): faint plumes of metaballs rising
// out of the ground at vents. One MultiMesh of boxes, one per vent (its
// transform the box round everything the plume can reach; INSTANCE_CUSTOM the
// vent: x, ground y, z in world space, and w its size (floor(w) / 100: puffs,
// wobble and wander scale with it) plus a seed (fract(w))). Each fragment sphere-traces
// the plume's distance field: `puffs` round puffs, each born under the ground
// on a cycle of its own (staggered, so the vent never stops; wholly under the
// ground at birth and shrunk to nothing by its end, so nothing pops), swelling from
// `r_start` to its own size as it rises `rise` m (fast at first, then slower),
// leaning down the wind and wandering a little, all merged by a smooth minimum,
// its surface wobbled by low-detail noise rising with it, cut off at the
// vent's ground. Where the ray first meets it: one flat colour at `tint`
// opacity, fading to nothing by `fade_height` over the vent's ground and over
// the ring (`keep_out`). Round puffs look the same from every side, so the
// plume holds up as the camera moves. Closed form in the replay clock `now`.
// The scene's depth fog is applied by hand (`haze_*`), as ground_fog's.
shader_type spatial;
render_mode unshaded, cull_front, depth_draw_never, depth_test_disabled, shadows_disabled, fog_disabled, blend_mix;
#include "res://look.gdshaderinc"

const int MAX_PUFFS = 8;

uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;
uniform float now = 0.0;
uniform int puffs = 5;
uniform float period = 16.0;          // s a puff takes to rise, about
uniform float rise = 2.6;             // m it rises in that time
uniform float r_start = 0.35;         // m: a puff's radius as it leaves the ground ...
uniform vec2 r_end = vec2(1.0, 1.6);  // ... and at the top (each vent's own, between these)
uniform float blend = 0.6;            // m: the smooth minimum's reach
uniform vec2 wind = vec2(0.0);        // m/s
uniform float drift = 0.35;           // share of the wind they drift with
uniform float wander = 0.35;          // m they wander off their line
uniform float wobble = 0.12;          // m the surface is wobbled by noise
uniform float wobble_scale = 1.1;     // 1/m
uniform float tint = 0.18;
uniform float fade_height = 2.0;      // m over the vent's ground where it's gone
uniform float keep_out = 5.0;         // m: half the square over the ring it fades out of
uniform vec3 color : source_color = vec3(0.97, 0.95, 0.99);
uniform vec3 haze_color : source_color = vec3(0.9);
uniform vec3 haze = vec3(4.0, 16.0, 0.0);     // the scene fog: begin, end (m), amount

varying vec3 wpos;
varying flat vec4 vent;
varying flat vec3 box_c;     // the instance's box, world space (the fragment stage's MODEL_MATRIX lacks the instance's transform)
varying flat vec3 box_h;

float h1(float n) {
	return fract(sin(n * 12.9898 + 4.1414) * 43758.5453);
}

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	vent = INSTANCE_CUSTOM;
	box_c = MODEL_MATRIX[3].xyz;
	box_h = 0.5 * vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
}

float smin(float a, float b, float k) {
	float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0);
	return mix(b, a, h) - k * h * (1.0 - h);
}

// the plume's distance at p (a little conservative: the wobble)
float plume(vec3 p) {
	float k = floor(vent.w) / 100.0;       // this vent's size
	float sd = fract(vent.w) * 113.0;
	float P = period * (0.85 + 0.3 * h1(sd + 0.5));
	float R = mix(r_end.x, r_end.y, h1(sd + 0.9));
	float d = 1e3;
	for (int j = 0; j < MAX_PUFFS; j++) {
		if (j >= puffs) {
			break;
		}
		float age = mod(now + P * (float(j) + 0.3 * h1(sd + float(j))) / float(puffs) + sd, P);
		float u = age / P;
		float ease = 1.0 - (1.0 - u) * (1.0 - u);
		float ph = h1(sd + 7.0 + float(j)) * 6.2831853;
		// born wholly under the ground (wobble and all), so it comes up through it rather than appearing
		float below = (r_start + wobble) * k + 0.05;
		vec3 c = vec3(vent.x, vent.y - below + (rise + below) * ease, vent.z);
		c.xz += wind * drift * age + wander * k * u * vec2(sin(age * 0.45 + ph), cos(age * 0.37 + ph * 1.3));
		// and it shrinks away over the last of its life, pushed out past the blend's reach, so its
		// cycle's restart (back under the ground) takes nothing that still shows
		float gone = smoothstep(0.7, 1.0, u);
		float r = mix(r_start, R, sqrt(u)) * k * (1.0 - gone);
		d = smin(d, length(p - c) - r + gone * 2.0 * blend * k, blend * k);
	}
	vec3 q = p * wobble_scale - vec3(0.0, now * rise / period * wobble_scale, 0.0);
	d += wobble * k * (look_noise(q + fract(vent.w) * 31.0) - 0.5) * 2.0;
	return max(d, vent.y - p.y);     // nothing under the ground
}

void fragment() {
	vec3 ro = CAMERA_POSITION_WORLD;
	vec3 rd = normalize(wpos - ro);
	vec3 c = box_c;
	vec3 h = box_h;
	vec3 inv = 1.0 / rd;
	vec3 tn = min((c - h - ro) * inv, (c + h - ro) * inv);
	float t0 = max(max(max(tn.x, tn.y), tn.z), 0.0);
	float t1 = length(wpos - ro);
	float zd = texture(depth_tex, SCREEN_UV).r;
	vec4 view = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, zd, 1.0);
	t1 = min(t1, length(view.xyz / view.w));
	float t = t0;
	bool hit = false;
	for (int i = 0; i < 96; i++) {      // (enough that a long grazing ray never runs out: that flickered)
		if (t >= t1) {
			break;
		}
		float d = plume(ro + rd * t);
		if (d < 0.01) {
			hit = true;
			break;
		}
		t += max(d * 0.7, 0.02);
	}
	vec3 p = ro + rd * t;
	float a = tint * (1.0 - smoothstep(0.0, fade_height, p.y - vent.y));
	a *= smoothstep(keep_out - 0.6, keep_out + 0.6, max(abs(p.x), abs(p.z)));
	if (!hit || a < 0.002) {
		discard;
	}
	float fog = haze.z * clamp((t - haze.x) / max(haze.y - haze.x, 0.01), 0.0, 1.0);
	ALBEDO = mix(color, haze_color, fog);
	ALPHA = a;
}
