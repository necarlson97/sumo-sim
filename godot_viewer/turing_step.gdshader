// One step of a Turing (activator-inhibitor) pattern, the McCabe kind:
// each texel compares a small-disc average of the state (activator) with a
// wide-ring average (inhibitor) and moves toward +1 where the activator wins,
// -1 where it loses. Settles into labyrinths a few inhibitor radii wide.
// To keep it crawling, the inhibitor radius and its stretch direction drift
// over space and time on low-frequency noise. State u in [-1, 1] is
// stored as R = u / 2 + 1/2 (canvas output clamps below 0) in an HDR 2D viewport. turing_lab.gd ping-pongs it.
shader_type canvas_item;
render_mode unshaded, blend_disabled;

uniform sampler2D prev : filter_linear, repeat_enable;
uniform vec2 texel = vec2(0.002);
uniform float time = 0.0;
uniform bool seed = false;
uniform float r_act = 1.6;       // activator disc radius, texels
uniform float r_inh = 4.2;       // inhibitor ring radius, texels
uniform float rate = 0.12;       // how far a step moves the state
uniform float drift = 0.22;      // inhibitor radius swing (share of r_inh)
uniform float stretch = 0.08;    // inhibitor anisotropy, drifting direction
uniform float drift_speed = 0.04;
uniform float bias = 0.0;        // > 0 favours ink, < 0 paper
uniform vec3 brush = vec3(-1.0); // xy uv, z radius in uv; < 0 off
uniform float brush_sign = 1.0;

float hash(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}

float vnoise(vec2 p) {
	vec2 i = floor(p), f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x),
			mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), u.x), u.y);
}

float ring(vec2 uv, vec2 ax, vec2 ay, float r, int n, float turn) {
	float s = 0.0;
	for (int i = 0; i < n; i++) {
		float a = (float(i) + turn) * 6.2831853 / float(n);
		vec2 o = (ax * cos(a) + ay * sin(a)) * r;
		s += texture(prev, uv + o * texel).r * 2.0 - 1.0;
	}
	return s / float(n);
}

void fragment() {
	vec2 uv = UV;
	if (seed) {
		COLOR = vec4(hash(uv * 977.0 + time), 0.0, 0.0, 1.0);
	} else {
		float u = texture(prev, uv).r * 2.0 - 1.0;
		vec2 aspect = vec2(texel.y / texel.x, 1.0);
		vec2 np = uv * aspect * 2.2;
		float t = time * drift_speed;
		float n1 = vnoise(np + vec2(t, -0.7 * t));
		float n2 = vnoise(np * 0.7 + vec2(-0.6 * t, t) + 17.0);
		float ri = r_inh * (1.0 + drift * (n1 * 2.0 - 1.0));
		float ang = n2 * 6.2831853 * 1.5;
		vec2 dir = vec2(cos(ang), sin(ang));
		vec2 ax = dir * (1.0 + stretch);
		vec2 ay = vec2(-dir.y, dir.x) * (1.0 - stretch * 0.5);

		// Diffuse first (a small blur replaces the texel), so pixel-scale
		// noise dies out and edges stay a couple of texels soft.
		float smooth_u = (u + ring(uv, vec2(1, 0), vec2(0, 1), 1.0, 8, 0.0) * 3.0) / 4.0;
		float act = (smooth_u + ring(uv, vec2(1, 0), vec2(0, 1), r_act, 8, 0.5) * 2.0) / 3.0;
		float inh = (ring(uv, ax, ay, ri, 16, 0.0)
				+ ring(uv, ax, ay, ri * 0.7, 12, 0.5)
				+ ring(uv, ax, ay, ri * 0.4, 8, 0.25)) / 3.0;
		float d = act - inh + bias;
		u = clamp(smooth_u + rate * clamp(d * 4.0, -1.0, 1.0), -1.0, 1.0);

		if (brush.z > 0.0) {
			vec2 bd = (uv - brush.xy) * aspect;
			if (length(bd) < brush.z) {
				u = brush_sign > 0.0
						? hash(uv * 613.0 + time) * 2.0 - 1.0
						: -1.0;
			}
		}
		COLOR = vec4(u * 0.5 + 0.5, 0.0, 0.0, 1.0);
	}
}
