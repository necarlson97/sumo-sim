// The world map's land (world_map.gd): a grid mesh lifted by the exported
// height (data/world/<seed>/fields.bin), coloured in the viewer's flat Memphis
// look: a pastel biome per pixel (the same table as sumo/worldgen.py
// classify), paler terraces as it climbs with a soft gradient and a fine rule
// in each, a two-tone hillshade whose shade multiplies toward lilac, rivers,
// glowing lava in active calderas, paper grain and a soft ink coastline.
shader_type spatial;
render_mode unshaded, cull_back;
#include "res://look.gdshaderinc"
#include "res://world_fields.gdshaderinc"

uniform sampler2D fields : filter_linear, repeat_disable;   // height, moisture, temperature, coast distance
uniform sampler2D extra : filter_linear, repeat_disable;    // reef, lagoon, lava
uniform sampler2D rivers : filter_linear_mipmap, repeat_disable;
uniform float height_scale = 7.0;
uniform float texel = 0.0026;
uniform float t = 0.0;
uniform float paper = 0.0;      // 0 live .. 1 the print finish (flatter, fewer tones)
uniform float ink_slope = 15.0; // coast steepness (extra.a) under which there is no ink
uniform float ink_alpha = 0.75;
uniform float shade_alpha = 0.6;  // the hillshade's shade side
uniform float lift = 0.03;      // the mesh floats this far over the sea plane; the coast is cut per pixel

uniform vec3 c_beach : source_color = vec3(1.0, 0.902, 0.69);
uniform vec3 c_mangrove : source_color = vec3(0.486, 0.788, 0.643);
uniform vec3 c_jungle : source_color = vec3(0.408, 0.769, 0.576);
uniform vec3 c_grass : source_color = vec3(0.722, 0.878, 0.557);
uniform vec3 c_scrub : source_color = vec3(1.0, 0.824, 0.612);
uniform vec3 c_highland : source_color = vec3(0.373, 0.69, 0.651);
uniform vec3 c_rock : source_color = vec3(0.776, 0.714, 0.851);
uniform vec3 c_snow : source_color = vec3(0.984, 0.973, 0.953);
uniform vec3 c_lava : source_color = vec3(1.0, 0.541, 0.42);
uniform vec3 c_river : source_color = vec3(0.624, 0.816, 0.961);
uniform vec3 c_paper : source_color = vec3(0.984, 0.973, 0.953);
uniform vec3 c_ink : source_color = vec3(0.18, 0.184, 0.271);
uniform vec3 c_shade : source_color = vec3(0.74, 0.72, 0.86);
uniform vec3 sun = vec3(-0.55, 0.58, -0.6);   // world x, up, z (map y)

varying vec2 map_uv;

void vertex() {
	map_uv = UV;
	// never under the sea plane, so the coast is not where the grid's
	// triangles cross it (that zig-zags with the cells) but where the
	// smooth height crosses zero, cut per pixel in fragment()
	float h = textureLod(fields, UV, 0.0).r;
	VERTEX.y = max(h, 0.0) * height_scale + lift;
}

vec3 biome(float h, float m, float tp, float cd, float slope, float lava) {
	if (lava > 0.3) return c_lava;
	if (tp < 0.2) return c_snow;
	if (h > 0.78 || slope > 1.6 || (h > 0.55 && m < 0.3)) return c_rock;
	if (h < 0.012) return c_beach;
	if (h < 0.05 && m > 0.45 && cd < 0.025 && tp > 0.6) return c_mangrove;
	if (h > 0.28 && m > 0.4) return c_highland;
	if (m > 0.55) return c_jungle;
	if (m > 0.28) return c_grass;
	return c_scrub;
}

void fragment() {
	vec4 f = texture(fields, map_uv);
	vec4 e = texture(extra, map_uv);
	float h = texture_bicubic(fields, map_uv).r;
	if (h < 0.0) discard;   // the sea (world_ocean) shows through
	float hx = texture(fields, map_uv + vec2(texel, 0.0)).r - texture(fields, map_uv - vec2(texel, 0.0)).r;
	float hy = texture(fields, map_uv + vec2(0.0, texel)).r - texture(fields, map_uv - vec2(0.0, texel)).r;
	vec2 grad = vec2(hx, hy) / (2.0 * texel);
	float slope = length(grad) * 0.08;
	vec3 col = biome(h, f.g, f.b, f.a, slope, e.b);

	// terraces: paler as it climbs, a soft gradient and a fine rule in each
	float step_h = 0.13;
	float hh = max(h, 0.0) / step_h;
	float band = floor(hh);
	float frac = hh - band;
	col = mix(col, c_paper, clamp(band * 0.07, 0.0, 0.35));
	col *= 0.95 + 0.07 * frac * (1.0 - paper);
	float rule = 1.0 - smoothstep(0.0, fwidth(hh) * 1.3, frac);
	col *= mix(1.0, 0.92, rule * step(0.5, band));

	// two-tone hillshade, shade toward lilac
	vec3 n = normalize(vec3(-grad.x * 2.2, 1.0, -grad.y * 2.2));
	float d = dot(n, normalize(sun));
	float shade = smoothstep(-0.62, -0.5, -d);
	col *= mix(vec3(1.0), c_shade, shade_alpha * shade);
	col = mix(col, vec3(1.0), 0.12 * smoothstep(0.9, 0.97, d) * (1.0 - paper));

	// rivers
	float r = texture(rivers, map_uv).r;
	col = mix(col, c_river, smoothstep(0.25, 0.6, r));

	// lava: a slow pulse and a flicker
	float glow = smoothstep(0.3, 0.6, e.b);
	float pulse = 0.5 + 0.5 * sin(t * 1.7) * (1.0 - paper);
	float flick = look_noise(vec3(map_uv * 900.0, t * 2.0));
	col = mix(col, mix(c_lava, vec3(1.0, 0.86, 0.55), 0.35 * pulse + 0.25 * flick), glow);

	// grain and the coastline's ink
	float g = look_noise(vec3(FRAGCOORD.xy * 0.9, 0.0));
	col *= 1.0 + (g - 0.5) * 0.05;
	// the coast's ink, on the land side of the smooth zero contour
	float ink = 1.0 - smoothstep(0.4, 1.4, h / max(fwidth(h), 1e-6));
	// and none at all where the shore shelves gently (a hard slope threshold:
	// a faded, broken line there flickers as the camera moves)
	float steep = coast_ink_on(e.a, ink_slope);
	col = mix(col, c_ink, ink_alpha * ink * steep);
	ALBEDO = col;
}
