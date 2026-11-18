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

void fragment() {
	vec2 p = FRAGCOORD.xy / scale;
	float broad = look_noise(vec3(p / 220.0, 0.0)) * 0.6 + look_noise(vec3(p / 70.0, 3.1)) * 0.4;
	float fine = look_noise(vec3(p / 1.8, 7.7)) * 0.6 + look_noise(vec3(p / 4.5, 2.2)) * 0.4;
	float edge = look_noise(vec3(p / 3.5, 1.3));
	float a = COLOR.a;
	// the edge's antialiased ramp, with its threshold moved by noise
	a = clamp((a - 0.5) * 1.5 + 0.5 + (edge - 0.5) * rough * step(a, 0.999), 0.0, 1.0);
	float t = thin * smoothstep(0.38, 0.78, broad);
	float s = skip * smoothstep(0.58, 0.85, fine);
	COLOR.rgb = mix(COLOR.rgb, thin_ink, t / max(thin, 1e-4) * 0.4);
	COLOR.a = a * (1.0 - t) * (1.0 - s);
}
