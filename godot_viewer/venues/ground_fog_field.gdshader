// The ground fog's field (venues/parts/ground_fog.gd), drawn into a small float
// viewport every frame: each texel is a spot on the ground, R the fog's depth
// there as a share of the bank's full depth (ground_fog.gdshader measures it up
// from the local ground: the floor, or the mound's slopes and clay). Closed
// form in the replay clock `now`, like the dust and the skin, so scrubbing and
// slowmo just work:
//   the bank     low-detail noise carried by the `wind`, its own slow `churn`,
//                and swirled by curl noise (the curl of a drifting noise
//                potential, a divergence-free flow: `curl_*`) applied twice at
//                two sizes, so it turns in eddies instead of only sliding;
//                squared off into banks by `coverage` / `soft`, billowed on top
//                (`lumps`), thinned to nothing at the area's edge and inside an
//                optional `keep_out` square
//   stirs        a body part in it at time t clears a round spot (fast), which
//                refills over `refill` s; while it moved it dragged the bank
//                along (eddies, `drag`), each stir's pull easing in over
//                `drag_in` s and the whole pull soft-capped at `drag_max` m (a
//                foot leaves a stir every few cm: at full strength at once,
//                and summed, they jerked the bank by metres in a frame)
//   ripples      a thud sends a ring out across the bank (`ripple_*`)
// Stirs are texels of `stirs` (x: index, row 0: t, x, z, radius; row 1: vx,
// vz, strength), sorted by t; only [stir_from, stir_to) can still show.
// G holds the bank before stirs and ripples (for debugging), B the clearing.
shader_type canvas_item;
render_mode unshaded;
#include "res://look.gdshaderinc"

const int MAX_RIPPLES = 32;     // keep in step with ground_fog.gd

uniform sampler2D stirs : filter_nearest;
uniform int stir_from = 0;
uniform int stir_to = 0;
uniform vec4 ripples[MAX_RIPPLES];      // t, x, z, amplitude
uniform int ripple_n = 0;
uniform float now = 0.0;
uniform vec2 centre = vec2(0.0);        // world xz of the area's middle
uniform vec2 half_size = vec2(10.0);
uniform float noise_scale = 0.35;       // noise cells per metre
uniform float coverage = 0.45;          // noise level where the banks start
uniform float soft = 0.25;              // ... and are full this much above it
uniform vec2 wind = vec2(0.15, 0.05);   // m/s
uniform float churn = 0.04;             // the noise's own change per s
uniform float curl_scale = 0.45;        // swirl cells per metre (the second set is 2.3x finer)
uniform float curl_strength = 0.5;      // m the swirl moves the bank (the finer set: half)
uniform float curl_speed = 0.12;        // how fast the swirls turn over
uniform float lumps = 0.4;              // share of the depth the billows on top take
uniform float lump_scale = 3.0;         // their size, against the banks' noise
uniform float edge = 1.2;               // m at the area's edge it thins over
uniform vec2 keep_out = vec2(0.0);      // half size of a square round the middle kept clear (0: none)
uniform float keep_out_edge = 0.25;     // m it thins over, outside that
uniform float refill = 3.0;             // s for a cleared spot to fill back (1/e)
uniform float clear_in = 0.12;          // s for it to clear
uniform float drag = 0.5;               // s of a stir's velocity the bank is dragged by
uniform float drag_time = 1.5;          // s the drag relaxes over
uniform float drag_in = 0.4;            // s a stir's drag takes to come in
uniform float drag_max = 0.5;           // m: the summed drag's soft cap
uniform float ripple_speed = 2.5;       // m/s
uniform float ripple_width = 0.35;      // m
uniform float ripple_life = 1.2;        // s (1/e)

float fbm(vec3 p) {
	return look_noise(p) * 0.65 + look_noise(p * 2.1 + 11.0) * 0.35;
}

// the curl of a noise potential at p (in its own cells), a swirling flow with
// no sources or sinks, so the bank turns in eddies rather than bunching up
vec2 curl(vec2 p, float t, float seed) {
	const float e = 0.07;
	float n1 = look_noise(vec3(p + vec2(0.0, e), t + seed));
	float n2 = look_noise(vec3(p - vec2(0.0, e), t + seed));
	float n3 = look_noise(vec3(p + vec2(e, 0.0), t + seed));
	float n4 = look_noise(vec3(p - vec2(e, 0.0), t + seed));
	return vec2(n1 - n2, n4 - n3) / (2.0 * e);
}

void fragment() {
	vec2 xz = centre + (UV * 2.0 - 1.0) * half_size;
	float clear = 0.0;
	vec2 dragged = vec2(0.0);
	for (int i = stir_from; i < stir_to; i++) {
		vec4 a = texelFetch(stirs, ivec2(i, 0), 0);
		float age = now - a.x;
		if (age < 0.0) {
			break;
		}
		vec4 b = texelFetch(stirs, ivec2(i, 1), 0);
		float d = length(xz - a.yz);
		float k = 1.0 - smoothstep(a.w * 0.6, a.w * 1.6, d);
		if (k <= 0.0) {
			continue;
		}
		clear = max(clear, b.z * k * smoothstep(0.0, clear_in, age) * exp(-age / refill));
		dragged += b.xy * drag * k * smoothstep(0.0, drag_in, age) * exp(-age / drag_time);
	}
	dragged /= 1.0 + length(dragged) / drag_max;
	// carried by the wind, swirled (the swirls drift with it), dragged by the bodies
	vec2 p = xz - wind * now - dragged;
	vec2 sw = curl(p * curl_scale, now * curl_speed, 3.0) * curl_strength / 2.5;
	p += sw;
	p += curl(p * curl_scale * 2.3, now * curl_speed * 1.7, 9.0) * curl_strength * 0.5 / 2.5;
	vec2 q = p * noise_scale;
	float n = fbm(vec3(q, now * churn));
	vec2 e = half_size - abs(xz - centre);
	vec2 ko = abs(xz - centre) - keep_out;
	float out_k = keep_out.x > 0.0 ? smoothstep(0.0, keep_out_edge, max(ko.x, ko.y)) : 1.0;
	float body = smoothstep(coverage, coverage + soft, n) * smoothstep(0.0, edge, min(e.x, e.y)) * out_k;
	float billow = look_noise(vec3(q * lump_scale, now * churn * 2.0 + 5.0));
	float h = body * (1.0 - lumps + lumps * billow) * (1.0 - clear);
	for (int j = 0; j < ripple_n; j++) {
		vec4 r = ripples[j];
		float age = now - r.x;
		if (age < 0.0) {
			continue;
		}
		float d = length(xz - r.yz);
		float ring = 1.0 - smoothstep(0.0, ripple_width, abs(d - ripple_speed * age));
		// a swell where the bank is, a little crest of its own where it isn't
		h += r.w * ring * exp(-age / ripple_life) * (0.35 + 0.65 * body) / (1.0 + 0.15 * d) * out_k;
	}
	COLOR = vec4(h, body, clear, 1.0);
}
