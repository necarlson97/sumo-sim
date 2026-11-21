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

// Adds one light's contribution `c` (what would go on DIFFUSE_LIGHT) from a
// light() function. A local light marked as capped (light_specular 0.25, so
// SPECULAR_AMOUNT 0.5: a venue's spotlights, light_truss.gd) doesn't add up
// where it overlaps another capped one: each surface takes the brightest of
// them, never more than one light's colour. It goes on SPECULAR_LIGHT
// (unused otherwise: these shaders write their own light()) times the
// albedo, kept with max().
void look_light(inout vec3 diffuse, inout vec3 specular, vec3 albedo, vec3 c, bool directional, float amount) {
	if (!directional && amount < 0.75) {
		specular = max(specular, albedo * c);
	} else {
		diffuse += c;
	}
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

// look_reach for a light() that knows more: a capped local light (see
// look_light: SPECULAR_AMOUNT < 0.75, a venue's spotlight) is cut at the
// middle of its shadow's penumbra rather than its first trace (the soft
// filter's penumbra is dithered, and a cut near 0 turned it into ragged
// blotches on the bodies), and only lights surfaces turned toward it (`ndl`),
// so its edge on a body is the clean terminator, not self-shadow acne.
float look_reach_at(float attenuation, bool directional, float amount, float ndl) {
	if (!directional && amount < 0.75) {
		return smoothstep(0.4, 0.6, attenuation) * smoothstep(0.0, 0.08, ndl);
	}
	return look_reach(attenuation, directional);
}
