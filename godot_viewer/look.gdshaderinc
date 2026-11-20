// Shared bits of the viewer's illustrated look (see style.gd): value noise for
// paper grain and a soft two-tone light ramp with cool, light shadows.

float look_hash(vec3 p) {
	p = fract(p * 0.1031);
	p += dot(p, p.zyx + 31.32);
	return fract((p.x + p.y) * p.z);
}

float look_noise(vec3 p) {
	vec3 i = floor(p);
	vec3 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(mix(look_hash(i), look_hash(i + vec3(1, 0, 0)), f.x),
	               mix(look_hash(i + vec3(0, 1, 0)), look_hash(i + vec3(1, 1, 0)), f.x), f.y),
	           mix(mix(look_hash(i + vec3(0, 0, 1)), look_hash(i + vec3(1, 0, 1)), f.x),
	               mix(look_hash(i + vec3(0, 1, 1)), look_hash(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}

// 0 in full light .. 1 in full shade: a wrapped lambert squeezed into a soft
// step, darkened further (but never fully) by cast shadows.
float look_shade(vec3 normal, vec3 light, float attenuation, float softness, float shadow_depth) {
	float wrap = dot(normal, light) * 0.5 + 0.5;
	float lit = smoothstep(0.5 - softness, 0.5 + softness, wrap);
	lit *= mix(1.0, attenuation, shadow_depth);
	return 1.0 - lit;
}

// Faint diagonal pen hatching in screen space, for the shaded side.
float look_hatch(vec2 frag) {
	return smoothstep(0.55, 0.85, fract((frag.x + frag.y) / 5.0));
}

// How much of a light reaches the surface: all of a directional light (its
// shadows are look_shade's), but a local light (a venue's lamp) only where
// its attenuation isn't spent, so its pool ends at its range with a crisp,
// antialiased edge rather than on the light clusters' blocky bounds (the ramp
// above never goes fully dark, so without this it would light everything the
// clusters hand it).
float look_reach(float attenuation, bool directional) {
	return directional ? 1.0 : smoothstep(0.0, 0.03, attenuation);
}
