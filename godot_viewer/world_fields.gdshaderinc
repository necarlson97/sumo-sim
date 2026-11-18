// Smooth reads of the world map's exported fields (world_terrain / world_ocean).
// A cubic B-spline (four bilinear taps) instead of plain bilinear: bilinear's
// zero contour bends at every grid cell, which reads as stair-steps where a
// shore shelves gently. The B-spline's contour is smooth (C2), so the coast,
// its ink and the land's drop shadow all follow one smooth curve.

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

// The coast ink's on/off from the exported coast steepness (extra.a, height
// per map unit, already averaged along the coast: scripts/world_map.py
// coast_steepness): a hard threshold, softened only enough not to alias.
float coast_ink_on(float steepness, float threshold) {
	return smoothstep(threshold * 0.95, threshold * 1.05, steepness);
}
