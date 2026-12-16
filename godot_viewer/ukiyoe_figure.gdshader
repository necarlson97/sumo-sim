// A wrestler's ukiyo-e figure (ukiyoe_portrait.gd) printed on its background's paper: the figure is
// data/ukiyoe/<id>.png (scripts/ukiyoe.py --export: flat blocks, lines, clear background, no grain), and
// this gives it the woodblock's hand, the same as the background's (scripts/ukiyoe_bg.py) and the
// banzuke's (banzuke_print.gdshader): where a block took the ink unevenly the colour thins toward the
// paper in broad soft patches and fine specks (the paper under a block is bare, so it shows paper, not
// the sky), the baren's rubbing leaves a faint weave and curly worms, bare paper has its fibre, the
// lines hold their ink better than the flat blocks, and the silhouette's edge is roughened.
// Positions are the print's own pixels (UV * print_px), so the texture stays on the print at any size.
shader_type canvas_item;
#include "res://look.gdshaderinc"

uniform vec2 print_px = vec2(1080.0, 1440.0);
uniform vec3 paper : source_color = vec3(0.886, 0.761, 0.592);
uniform float thin = 0.32;          // a block's colour lost toward the paper, at most, in the broad patches
uniform float skip = 0.5;           // ... and in the fine specks
uniform float line_hold = 0.6;      // how much less the dark lines thin (0: as much as the blocks)
uniform float weave = 0.10;         // the baren's faint grid in the ink
uniform float worms = 0.3;          // its curly worms lifting the ink
uniform float fibre = 0.06;         // the paper's own speckle, everywhere
uniform float rough = 0.6;          // how far the silhouette's edge is pushed in / out
uniform float seed = 0.0;

void fragment() {
	vec2 p = UV * print_px;
	vec4 c = texture(TEXTURE, UV);
	vec3 rgb = c.rgb;
	float a = c.a;
	vec3 s3 = vec3(seed * 0.37, seed * 0.11, seed);
	float lum = dot(rgb, vec3(0.299, 0.587, 0.114));
	float ink = mix(1.0, 1.0 - line_hold, 1.0 - smoothstep(0.08, 0.3, lum));   // dark lines hold
	float broad = look_noise(vec3(p / 230.0, 0.0) + s3) * 0.6 + look_noise(vec3(p / 70.0, 3.1) + s3) * 0.4;
	float fine = look_noise(vec3(p / 1.4, 7.7) + s3) * 0.6 + look_noise(vec3(p / 3.6, 2.2) + s3) * 0.4;
	float t = thin * smoothstep(0.38, 0.8, broad);
	float s = skip * smoothstep(0.62, 0.88, fine);
	// worms: thin bright curls where a band of noise crosses its middle
	float wn = look_noise(vec3(p / vec2(26.0, 18.0), 11.3) + s3);
	float w = worms * (1.0 - smoothstep(0.0, 0.035, abs(wn - 0.5))) * smoothstep(0.3, 0.7, look_noise(vec3(p / 90.0, 4.0) + s3));
	float lift = clamp((t + s + w) * ink, 0.0, 1.0);
	rgb = mix(rgb, paper, lift);
	// the weave: a faint grid, darker where threads cross
	float g = 0.5 + 0.25 * (sin(p.x * 1.9) + sin(p.y * 1.9));
	rgb *= 1.0 - weave * g * (1.0 - lift);
	rgb *= 1.0 + fibre * (look_noise(vec3(p / 1.1, 5.5) + s3) - 0.5) * 2.0;
	// rough silhouette edge: the antialiased ramp's threshold moved by noise
	float edge = look_noise(vec3(p / 2.5, 1.3) + s3) * 0.7 + look_noise(vec3(p / 9.0, 5.3) + s3) * 0.3;
	a = clamp((a - 0.5) * 1.6 + 0.5 + (edge - 0.5) * rough * step(a, 0.999) * step(0.001, a), 0.0, 1.0);
	COLOR = vec4(rgb, a) * COLOR;
}
