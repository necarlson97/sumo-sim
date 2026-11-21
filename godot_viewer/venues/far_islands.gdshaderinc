// Shared by far_islands.gdshader (the land) and far_islands_aura.gdshader (its
// aura): the edge's low-detail wobble, so the aura follows the land's cut.

float fi_hash(vec2 p) {
	return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float fi_vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(fi_hash(i), fi_hash(i + vec2(1, 0)), f.x),
		mix(fi_hash(i + vec2(0, 1)), fi_hash(i + vec2(1, 1)), f.x), f.y) * 2.0 - 1.0;
}

// the band's uv with the edge's wobble (`tx` one texel in uv, `amp` texels up / down, `freq` noise cells a texel)
vec2 fi_edge_uv(vec2 uv, vec2 tx, float amp, float freq) {
	float cells = uv.x / tx.x * freq;
	float n = fi_vnoise(vec2(cells, 3.7)) + 0.5 * fi_vnoise(vec2(cells * 2.3, 9.1));
	return uv + vec2(0.0, n * amp * tx.y);
}
