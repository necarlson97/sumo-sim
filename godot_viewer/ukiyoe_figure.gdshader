// A wrestler's ukiyo-e figure (ukiyoe_portrait.gd) printed on the same sheet as its background
// (ukiyoe_bg.gdshader): the figure is data/ukiyoe/<id>.png (scripts/ukiyoe.py --export: flat blocks and
// lines, clear background, no grain), each colour a pigment printed on the paper through the same baren
// as the background's inks (ukiyoe_print.gdshaderinc: the same worms and weave, on the same fibre, with the
// same seed, so the two layers meet seamlessly). On top, where
// a block took the ink unevenly it thins toward the paper (the paper under a block is bare, so it shows
// paper, not the sky) in broad soft patches and fine specks, the lines holding their ink better than the
// flat blocks, and the silhouette's edge is roughened.
shader_type canvas_item;
#include "res://look.gdshaderinc"
#include "res://ukiyoe_print.gdshaderinc"

uniform vec2 print_px = vec2(1080.0, 1440.0);
uniform vec3 paper : source_color = vec3(0.886, 0.761, 0.592);
uniform float seed = 0.0;
uniform float thin = 0.25;          // a block's ink lost, at most, in the broad patches
uniform float skip = 0.35;          // ... and in the fine specks
uniform float line_hold = 0.6;      // how much less the dark lines thin (0: as much as the blocks)
uniform float rough = 0.6;          // how far the silhouette's edge is pushed in / out

void fragment() {
	vec2 p = UV * print_px;
	float u = min(print_px.x, print_px.y) / 1122.0;
	vec4 c = texture(TEXTURE, UV);
	float a = c.a;
	if (a <= 0.0) {
		discard;
	}
	vec3 paper_lin = up_lin(paper);
	float lum = dot(c.rgb, vec3(0.299, 0.587, 0.114));
	float hold = mix(1.0, 1.0 - line_hold, 1.0 - smoothstep(0.08, 0.3, lum));   // dark lines hold
	float broad = up_noise(p, 230.0 * u, seed + 101.0) * 0.6 + up_noise(p, 70.0 * u, seed + 102.0) * 0.4;
	float fine = up_noise(p, 1.4 * u, seed + 103.0) * 0.6 + up_noise(p, 3.6 * u, seed + 104.0) * 0.4;
	float lost = (thin * smoothstep(0.38, 0.8, broad) + skip * smoothstep(0.62, 0.88, fine)) * hold;
	float cov = up_baren(p, u, seed + 111.0) * clamp(1.0 - lost, 0.0, 1.0);
	// the figure's colours are opaque pigments, not see-through inks: on the warm paper a see-through
	// blue or lilac couldn't be bluer than the paper and would grey out, losing the wrestler's colour. So
	// each keeps its hue, and where the baren left less of it the paper shows through (where it pooled,
	// it prints a little deeper)
	vec3 fibre = up_paper(p, u, seed, vec3(1.0));
	vec3 rgb = mix(paper_lin, up_lin(c.rgb), clamp(cov, 0.0, 1.0)) * fibre * (1.0 - 0.3 * max(cov - 1.0, 0.0));
	// rough silhouette edge: the antialiased ramp's threshold moved by noise
	float edge = up_noise(p, 2.5 * u, seed + 121.0) * 0.7 + up_noise(p, 9.0 * u, seed + 122.0) * 0.3;
	a = clamp((a - 0.5) * 1.6 + 0.5 + (edge - 0.5) * rough * step(a, 0.999) * step(0.001, a), 0.0, 1.0);
	COLOR = vec4(up_srgb(rgb), a) * COLOR;
}
