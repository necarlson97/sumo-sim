// The world map's sea (world_map.gd): one big plane at sea level, coloured
// from the exported fields: banded bathymetry (posterized, soft band edges),
// lagoons, reef crests with breathing foam, echo lines rippling out from each
// coast, a faint seigaiha (wave-scale) pattern drifting in deep water, glints,
// the land's flat drop shadow and the soft ink coastline. Past the map's edge
// it is open deep sea.
shader_type spatial;
render_mode unshaded, cull_back;
#include "res://look.gdshaderinc"
#include "res://world_fields.gdshaderinc"

uniform sampler2D fields : filter_linear, repeat_disable;
uniform sampler2D extra : filter_linear, repeat_disable;
uniform float map_size = 100.0;
uniform float t = 0.0;
uniform float paper = 0.0;
uniform float texel = 0.0026;
uniform float ink_slope = 15.0;  // see world_terrain.gdshader
uniform float ink_alpha = 0.75;
uniform float shadow_alpha = 0.35;  // the land's drop shadow on the sea
uniform float seigaiha_scale = 70.0;     // scales across the map
uniform float seigaiha_alpha = 0.07;

uniform vec3 c0 : source_color = vec3(0.784, 0.949, 0.925);   // depth 0
uniform vec3 c1 : source_color = vec3(0.686, 0.878, 0.949);   // 0.04
uniform vec3 c2 : source_color = vec3(0.639, 0.784, 0.969);   // 0.12
uniform vec3 c3 : source_color = vec3(0.576, 0.69, 0.933);    // 0.26
uniform vec3 c4 : source_color = vec3(0.514, 0.588, 0.878);   // 0.45
uniform vec3 c_lagoon : source_color = vec3(0.749, 0.953, 0.902);
uniform vec3 c_reef : source_color = vec3(0.949, 0.984, 0.969);
uniform vec3 c_ink : source_color = vec3(0.18, 0.184, 0.271);
uniform vec3 c_shade : source_color = vec3(0.74, 0.72, 0.86);

varying vec2 map_uv;

void vertex() {
	vec3 wp = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	map_uv = wp.xz / map_size + 0.5;
}

vec3 band(float lo, float hi, vec3 a, vec3 b, float d) {
	float k = clamp((d - lo) / (hi - lo), 0.0, 1.0);
	k = 0.25 * smoothstep(0.0, 1.0, k) + 0.75 * smoothstep(0.85, 1.0, k);
	return mix(a, b, k);
}

vec4 sample_fields(vec2 uv) {
	if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0))))
		return vec4(-0.5, 0.0, 0.0, 0.1);
	return texture(fields, uv);
}

// the height on the smooth curve the land is cut on (world_fields.gdshaderinc)
float smooth_h(vec2 uv) {
	if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0))))
		return -0.5;
	return texture_bicubic(fields, uv).r;
}

// Seigaiha: rows of overlapping concentric-ring fans, each row over the one
// above. p in tiles (one fan across).
float seigaiha(vec2 p) {
	float R = 0.62;
	float row = floor(p.y / 0.5);
	for (int dj = 2; dj >= -1; dj--) {
		float j = row + float(dj);
		float ox = mod(j, 2.0) * 0.5;
		float i = floor(p.x - ox + 0.5);
		vec2 c = vec2(i + ox, j * 0.5);
		float dist = length(p - c);
		if (dist < R && p.y < c.y + 0.02) {
			float rings = fract(dist / R * 3.5);
			return smoothstep(0.82, 0.9, rings) * (1.0 - smoothstep(0.96, 1.0, rings));
		}
	}
	return 0.0;
}

void fragment() {
	vec2 uv = map_uv;
	vec4 f = sample_fields(uv);
	bool inside = all(greaterThanEqual(uv, vec2(0.0))) && all(lessThanEqual(uv, vec2(1.0)));
	vec4 e = inside ? texture(extra, uv) : vec4(0.0);
	float h = smooth_h(uv);
	float depth = max(-h, 0.0);
	vec3 col;
	if (depth < 0.04) col = band(0.0, 0.04, c0, c1, depth);
	else if (depth < 0.12) col = band(0.04, 0.12, c1, c2, depth);
	else if (depth < 0.26) col = band(0.12, 0.26, c2, c3, depth);
	else col = band(0.26, 0.45, c3, c4, depth);
	col = mix(col, c_lagoon, smoothstep(0.4, 0.6, e.g));

	// seigaiha in the deep, drifting slowly
	float deep = smoothstep(0.25, 0.4, depth);
	vec2 sp = uv * seigaiha_scale + vec2(t * 0.06, t * 0.02) * (1.0 - paper);
	col = mix(col, vec3(1.0), seigaiha(sp) * seigaiha_alpha * deep);

	// reef crests with foam that breathes
	float foam = look_noise(vec3(uv * 160.0, t * 0.6 * (1.0 - paper)));
	float reef = smoothstep(0.35, 0.6, e.r) * (0.75 + 0.35 * foam);
	col = mix(col, c_reef, clamp(reef, 0.0, 1.0));

	// echo lines rippling out from the coast
	float cd = f.a;
	if (h < 0.0 && inside) {
		for (int k = 0; k < 3; k++) {
			float ph = fract(t * 0.07 * (1.0 - paper) + float(k) / 3.0);
			float r = 0.006 + ph * 0.045;
			float lw = 0.0016;
			float a = 1.0 - smoothstep(lw * 0.3, lw, abs(cd - r));
			col = mix(col, vec3(1.0), a * 0.5 * (1.0 - ph) * smoothstep(0.0, 0.12, ph));
		}
		// the land's flat drop shadow (down and right)
		float hs = smooth_h(uv - vec2(0.006));
		col *= mix(vec3(1.0), c_shade, shadow_alpha * step(0.0, hs));
	}

	// glints
	vec2 gc = floor(uv * 180.0);
	float gh = look_hash(vec3(gc, 3.0));
	float tw = sin(t * 2.3 + gh * 60.0);
	float glint = step(0.985, gh) * smoothstep(0.85, 1.0, tw) * smoothstep(0.08, 0.2, depth) * (1.0 - paper);
	vec2 gl = fract(uv * 180.0) - 0.5;
	col = mix(col, vec3(1.0), glint * (1.0 - smoothstep(0.08, 0.2, length(gl * vec2(1.0, 2.5)))));

	float g = look_noise(vec3(FRAGCOORD.xy * 0.9, 0.0));
	col *= 1.0 + (g - 0.5) * 0.04;
	// the coast's ink, only where land really is within a texel (a steep
	// seabed near zero would otherwise read as a coastline, as would a flat
	// seabed); none where the shore shelves gently (see world_terrain)
	float hr = sample_fields(uv + vec2(texel, 0.0)).r;
	float hl = sample_fields(uv - vec2(texel, 0.0)).r;
	float hd = sample_fields(uv + vec2(0.0, texel)).r;
	float hu = sample_fields(uv - vec2(0.0, texel)).r;
	float hmax = max(max(hr, hl), max(hd, hu));
	float steep = coast_ink_on(e.a, ink_slope);
	float ink = 1.0 - smoothstep(0.4, 1.4, abs(h) / max(fwidth(h), 1e-6));
	col = mix(col, c_ink, ink_alpha * ink * float(inside) * step(0.0, hmax) * steep);
	ALBEDO = col;
}
