// The picture banzuke's figures as a print (picture_banzuke.gd `inked`): set as
// the material of the TextureRect that lays the 3D render (transparent
// background, figures already flattened to two tones) on the paper. The same
// hand as banzuke_ink.gdshader, for areas instead of strokes: the colour is
// pulled toward a printer's palette (less saturated, a touch darker), thinned
// in broad soft patches and fine specks so the paper shows through, the darker
// tone gets a faint grain of its own, and the silhouettes' edges are roughened.
// Positions are page pixels over `scale` (1 at 1800 px across).
shader_type canvas_item;
#include "res://look.gdshaderinc"

uniform float scale = 1.0;
uniform float saturation = 0.78;    // of the render's own
uniform float value = 0.96;         // brightness multiplier
uniform float levels = 0.0;         // > 1: posterize each channel to this many steps
uniform float thin = 0.22;          // ink lost at most in the broad patches
uniform float skip = 0.28;          // ... and in the fine specks
uniform float rough = 0.7;          // how far silhouette edges are pushed in / out
uniform float shade_grain = 0.08;   // darkening speckle in the darker tone
uniform vec3 paper : source_color = vec3(0.957, 0.925, 0.863);

void fragment() {
	vec2 p = FRAGCOORD.xy / scale;
	vec4 c = texture(TEXTURE, UV);
	float a = c.a;
	// edges come out of the multisample resolve blended with the clear colour
	// (transparent black): undo that so they don't print dark
	vec3 rgb = clamp(c.rgb / max(a, 1e-3), 0.0, 1.0);
	float lum = dot(rgb, vec3(0.299, 0.587, 0.114));
	rgb = mix(vec3(lum), rgb, saturation) * value;
	if (levels > 1.0) {
		rgb = floor(rgb * levels + 0.5) / levels;
	}
	float broad = look_noise(vec3(p / 200.0, 0.0)) * 0.6 + look_noise(vec3(p / 60.0, 3.1)) * 0.4;
	float fine = look_noise(vec3(p / 1.6, 7.7)) * 0.6 + look_noise(vec3(p / 4.0, 2.2)) * 0.4;
	float edge = look_noise(vec3(p / 3.0, 1.3)) * 0.7 + look_noise(vec3(p / 11.0, 5.3)) * 0.3;
	// the darker tone (lower luminance) carries a speckled grain, as a halftone would
	float dark = 1.0 - smoothstep(0.25, 0.75, lum);
	rgb *= 1.0 - shade_grain * dark * smoothstep(0.45, 0.8, look_noise(vec3(p / 2.2, 9.1)));
	// rough silhouette edges: the antialiased ramp's threshold moved by noise
	a = clamp((a - 0.5) * 1.6 + 0.5 + (edge - 0.5) * rough * step(a, 0.999), 0.0, 1.0);
	float t = thin * smoothstep(0.38, 0.78, broad);
	float s = skip * smoothstep(0.6, 0.86, fine);
	COLOR = vec4(rgb, a * (1.0 - t) * (1.0 - s));
}
