// Smooth reads of the world map's exported fields (world_terrain / world_ocean).
// A cubic B-spline (four bilinear taps) instead of plain bilinear: bilinear's
// zero contour bends at every grid cell, which reads as stair-steps where a
// shore shelves gently. The B-spline's contour is smooth (C2), so the coast
// and the land's drop shadow follow one smooth curve.

vec4 _bspline_w(float v) {
	vec4 n = vec4(1.0, 2.0, 3.0, 4.0) - v;
	vec4 s = n * n * n;
	float x = s.x;
	float y = s.y - 4.0 * s.x;
	float z = s.z - 4.0 * s.y + 6.0 * s.x;
	return vec4(x, y, z, 6.0 - x - y - z) * (1.0 / 6.0);
}

vec4 texture_bicubic(sampler2D tex, vec2 uv) {
	vec2 ts = vec2(textureSize(tex, 0));
	vec2 inv = 1.0 / ts;
	uv = uv * ts - 0.5;
	vec2 fxy = fract(uv);
	uv -= fxy;
	vec4 xc = _bspline_w(fxy.x);
	vec4 yc = _bspline_w(fxy.y);
	vec4 c = uv.xxyy + vec2(-0.5, 1.5).xyxy;
	vec4 s = vec4(xc.xz + xc.yw, yc.xz + yc.yw);
	vec4 off = (c + vec4(xc.yw, yc.yw) / s) * inv.xxyy;
	vec4 s0 = texture(tex, off.xz);
	vec4 s1 = texture(tex, off.yz);
	vec4 s2 = texture(tex, off.xw);
	vec4 s3 = texture(tex, off.yw);
	float sx = s.x / (s.x + s.y);
	float sy = s.z / (s.z + s.w);
	return mix(mix(s3, s2, sx), mix(s1, s0, sx), sy);
}

// Biome ids, the same table as sumo/worldgen.py classify (land only).
const int B_LAVA = 0;
const int B_SNOW = 1;
const int B_ROCK = 2;
const int B_BEACH = 3;
const int B_MANGROVE = 4;
const int B_HIGHLAND = 5;
const int B_JUNGLE = 6;
const int B_GRASS = 7;
const int B_SCRUB = 8;

int biome_id(float h, float m, float tp, float cd, float slope, float lava) {
	if (lava > 0.3) return B_LAVA;
	if (tp < 0.2) return B_SNOW;
	if (h > 0.78 || slope > 1.6 || (h > 0.55 && m < 0.3)) return B_ROCK;
	if (h < 0.012) return B_BEACH;
	if (h < 0.05 && m > 0.45 && cd < 0.025 && tp > 0.6) return B_MANGROVE;
	if (h > 0.28 && m > 0.4) return B_HIGHLAND;
	if (m > 0.55) return B_JUNGLE;
	if (m > 0.28) return B_GRASS;
	return B_SCRUB;
}
