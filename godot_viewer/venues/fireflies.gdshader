// Fireflies (venues/parts/fireflies.gd): small glowing spheres meandering
// about, each brightening and dimming on its own slow rhythm. One MultiMesh of
// camera-facing quads; each instance's INSTANCE_CUSTOM is its home (x, z in
// the part's frame), a seed and how high it likes to fly over the ground.
// Its whole path is a function of the replay clock `now` (nothing simulated):
//   wander   two sines a side round its home (`wander` m), slow
//   avoid    `field` (the part's frame over `extent`): r the height of whatever
//            stands below (dilated and smoothed, so they rise over graves and
//            plots ahead of them), gb a push away from what is too tall to fly
//            over (walls, trunks) and from the ring; it flies at r + its own
//            height, never over `max_height`
//   pulse    brightness 1 - `pulse` .. 1 on a period of its own
// Drawn as a crisp disc (never under `min_px`) with a small bloom round it,
// trailed by `trail_dots` smaller dots out to `trail_len` behind it, along the
// way it is heading (instances whose custom seed carries k = 1.., before the fract).
shader_type spatial;
render_mode unshaded, skip_vertex_transform, cull_disabled, depth_draw_never, shadows_disabled, blend_mix;

uniform float now = 0.0;
uniform sampler2D field : filter_linear, repeat_disable;
uniform float extent = 15.0;
uniform float wander = 1.4;
uniform float speed = 1.0;
uniform float push = 1.0;
uniform float max_height = 3.0;
uniform float keep_out = 5.0;          // m: half the square over the ring they stay out of
uniform float bob = 0.25;
uniform float radius = 0.022;
uniform float min_px = 1.1;
uniform float bloom = 0.35;
uniform float bloom_reach = 4.0;       // radii
uniform float pulse = 0.55;
uniform vec2 pulse_period = vec2(4.0, 9.0);
uniform vec3 color : source_color = vec3(1.0, 0.95, 0.6);
uniform vec3 core : source_color = vec3(1.0, 1.0, 0.9);
uniform int trail_dots = 3;             // dots in each one's trail
uniform float trail_len = 0.04;         // m from its middle to the last dot

varying vec2 q;
varying flat float glow_k;
varying flat float px_r;     // the disc's radius in quad units after the pixel floor
varying flat float dim;
varying flat float trail;    // 1 on a trail's dot: no bloom, fainter

float h1(float n) {
	return fract(sin(n * 12.9898 + 4.1414) * 43758.5453);
}

vec4 at(vec2 xz) {
	return textureLod(field, clamp(xz / (2.0 * extent) + 0.5, 0.0, 1.0), 0.0);
}

// where firefly `c` (its custom data, seed already fract) is at time t, in the part's frame
vec3 path(vec4 c, float sd, float t) {
	vec4 f1 = vec4(0.09 + 0.08 * h1(sd + 1.0), 0.21 + 0.1 * h1(sd + 2.0), 0.07 + 0.08 * h1(sd + 3.0), 0.17 + 0.1 * h1(sd + 4.0));
	vec4 ph = vec4(h1(sd + 5.0), h1(sd + 6.0), h1(sd + 7.0), h1(sd + 8.0)) * 6.2831853;
	vec2 xz = c.xy + wander * vec2(sin(t * f1.x + ph.x) + 0.45 * sin(t * f1.y + ph.y),
		cos(t * f1.z + ph.z) + 0.45 * sin(t * f1.w + ph.w));
	// out of the ring's square, straight out the nearest side
	vec2 ax = abs(xz);
	if (max(ax.x, ax.y) < keep_out) {
		xz = ax.x > ax.y ? vec2(sign(xz.x) * keep_out, xz.y) : vec2(xz.x, sign(xz.y) * keep_out);
	}
	// pushed off what is too tall (twice: the push can land it near another)
	xz += at(xz).gb * push;
	xz += at(xz).gb * push * 0.5;
	xz = clamp(xz, vec2(-extent + 0.3), vec2(extent - 0.3));
	float y = at(xz).r + c.w + bob * sin(t * (0.5 + 0.4 * h1(sd + 9.0)) + ph.x * 1.7);
	return vec3(xz.x, min(y, max_height), xz.y);
}

void vertex() {
	vec4 c = INSTANCE_CUSTOM;
	int k = int(floor(c.z));          // 0: the firefly; 1..: its trail's dots, further back
	c.z = fract(c.z);
	float sd = c.z * 97.0;
	float t = now * speed;
	vec3 p = path(c, sd, t);
	float size = 1.0;
	trail = 0.0;
	if (k > 0) {
		// dots behind it along the way it is heading, out to `trail_len` from its middle
		vec3 back = p - path(c, sd, t - 0.08 * speed);
		vec3 dir = length(back) > 1e-5 ? normalize(back) : vec3(0.0, 0.0, 1.0);
		float u = float(k) / float(trail_dots);
		p -= dir * mix(radius * 1.35, trail_len, u);
		size = mix(0.42, 0.22, u);
		trail = 1.0;
	}
	vec3 world = (MODEL_MATRIX * vec4(p, 1.0)).xyz;
	vec3 view = (VIEW_MATRIX * vec4(world, 1.0)).xyz;
	// the quad: bloom_reach radii across, turned to the camera; its radius floored at min_px
	float dist = max(-view.z, 0.05);
	float px = dist * 2.0 / (PROJECTION_MATRIX[1][1] * VIEWPORT_SIZE.y);    // m a pixel covers here
	float r = max(radius * size, px * min_px);
	dim = radius * size / r;
	float reach = r * bloom_reach;
	px_r = 1.0 / bloom_reach;
	q = VERTEX.xy * 2.0;
	VERTEX = view + vec3(VERTEX.xy * 2.0 * reach, 0.0);
	float P = mix(pulse_period.x, pulse_period.y, h1(sd + 10.0));
	float s = 0.5 + 0.5 * sin(6.2831853 * now / P + h1(sd + 7.0) * 6.2831853);
	glow_k = 1.0 - pulse * (1.0 - s * s * (3.0 - 2.0 * s));
}

void fragment() {
	float d = length(q);
	float w = max(fwidth(d), 1e-4);
	float disc = clamp((px_r - d) / w + 0.5, 0.0, 1.0);
	float halo = (1.0 - trail) * bloom * glow_k * exp(-max(d - px_r, 0.0) / (px_r * 1.2)) * step(px_r, d) * (1.0 - smoothstep(0.7, 1.0, d));
	float a = max(disc * mix(0.5, 1.0, dim) * (0.55 + 0.45 * glow_k) * (1.0 - 0.35 * trail), halo);
	if (a < 0.004) {
		discard;
	}
	ALBEDO = mix(color, core, 0.5 * glow_k * disc);
	ALPHA = a;
}
