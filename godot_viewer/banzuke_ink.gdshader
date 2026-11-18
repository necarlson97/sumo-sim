// The banzuke's ink (banzuke_ink.gd): printed, not plotted. Set as the material
// of whatever draws the lettering and rules, it thins the ink in broad soft
// patches (a block that took the ink unevenly), lets the paper's fibre show
// through in fine specks, roughens the edges of the strokes, and warms the
// colour a little where the ink is thin. Positions are page pixels over
// `scale` (1 at 1800 px across), so the texture is the same at any --size.
shader_type canvas_item;
#include "res://look.gdshaderinc"

uniform float scale = 1.0;
uniform float thin = 0.16;          // ink lost at most in the broad patches
uniform float skip = 0.2;           // ... and in the fine specks
uniform float rough = 0.55;         // how far edges are pushed in / out
uniform vec3 thin_ink : source_color = vec3(0.30, 0.24, 0.22);
// Distance-field text (Style.font / BanzukeInk.font with msdf): at > 0, the
// fonts' msdf_pixel_range. Glyph edges are then rebuilt from the distance
// itself, pushed in and out by msdf_rough page pixels, so even small text
// prints ragged (the plain path can only move the 1-2 px antialiased ramp).
// Such glyphs should be drawn opaque, with `text_alpha` as their opacity.
// `msdf_thin` (share of the field's range) moves the edge inward: thinner
// strokes (a negative FontVariation embolden breaks a distance-field face).
uniform float msdf_px_range = 0.0;
uniform float msdf_thin = 0.0;
uniform float msdf_rough = 2.0;
uniform float text_alpha = 1.0;

void fragment() {
	vec2 p = FRAGCOORD.xy / scale;
	float broad = look_noise(vec3(p / 220.0, 0.0)) * 0.6 + look_noise(vec3(p / 70.0, 3.1)) * 0.4;
	float fine = look_noise(vec3(p / 1.8, 7.7)) * 0.6 + look_noise(vec3(p / 4.5, 2.2)) * 0.4;
	float edge = look_noise(vec3(p / 3.5, 1.3));
	float a = COLOR.a;
	vec2 tex_size = vec2(textureSize(TEXTURE, 0));
	if (msdf_px_range > 0.0 && tex_size.x > 16.0) {
		// a glyph from a distance-field atlas: its signed distance in screen px
		vec4 m = texture(TEXTURE, UV);
		float med = max(min(m.r, m.g), min(max(m.r, m.g), m.b));
		vec2 dest = vec2(1.0) / max(fwidth(UV), vec2(1e-6));
		float px = max(0.5 * dot(vec2(msdf_px_range) / tex_size, dest), 1.0);
		float push = ((edge - 0.5) * 0.6 + (look_noise(vec3(p / 9.0, 4.4)) - 0.5) * 0.4) * 2.0 * msdf_rough * scale;
		a = clamp((med - 0.5 - msdf_thin) * px + 0.5 + push, 0.0, 1.0) * text_alpha;
	} else {
		// the edge's antialiased ramp, with its threshold moved by noise
		a = clamp((a - 0.5) * 1.5 + 0.5 + (edge - 0.5) * rough * step(a, 0.999), 0.0, 1.0);
	}
	float t = thin * smoothstep(0.38, 0.78, broad);
	float s = skip * smoothstep(0.58, 0.85, fine);
	COLOR.rgb = mix(COLOR.rgb, thin_ink, t / max(thin, 1e-4) * 0.4);
	COLOR.a = a * (1.0 - t) * (1.0 - s);
}
