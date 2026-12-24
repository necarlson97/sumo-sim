// A wrestler's ukiyo-e figure (ukiyoe_portrait.gd) printed on the same sheet as its background
// (ukiyoe_bg.gdshader): the figure is data/ukiyoe/<id>.png (scripts/ukiyoe.py --export: flat blocks and
// lines, clear background, no grain), each colour a pigment printed on the paper through the same baren
// as the background's inks (ukiyoe_print.gdshaderinc: the same worms and weave, on the same fibre, with the
// same seed, so the two layers meet seamlessly). On top, where
// a block took the ink unevenly it thins toward the paper (the paper under a block is bare, so it shows
// paper, not the sky) in broad soft patches and fine specks, the lines holding their ink better than the
// flat blocks, and the silhouette's edge is roughened. Over it all a veil: in broad soft patches the ink
// isn't quite opaque, so the sky and clouds show faintly through (`veil`, at `veil_scale`).
// A gyoji's figure (data/ukiyoe/gyoji/) has its rank's robe pattern laid on flat where `robe_mask` (its
// <id>_robe.png: the main robe block, lines cut out) says, before the printing: the replay viewer's shapes
// and colours (robe_pattern_sdf.gdshaderinc, set from gyoji_dress.gd look()) at their size in metres
// (`robe_px_m` print px a metre), running head to toe over `robe_span`, not following the folds.
shader_type canvas_item;
#include "res://look.gdshaderinc"
#include "res://ukiyoe_print.gdshaderinc"
#include "res://robe_pattern_sdf.gdshaderinc"

uniform vec2 print_px = vec2(1080.0, 1440.0);   // the picture's size, in the print's px
uniform vec2 page_at = vec2(0.0);   // its top left on a page of many (ukiyoe_crowd.gd), so their noise is one sheet's
uniform vec3 paper : source_color = vec3(0.886, 0.761, 0.592);
uniform float seed = 0.0;
uniform float thin = 0.25;          // a block's ink lost, at most, in the broad patches
uniform float skip = 0.35;          // ... and in the fine specks
uniform float line_hold = 0.6;      // how much less the dark lines thin (0: as much as the blocks)
uniform float rough = 0.6;          // how far the silhouette's edge is pushed in / out
uniform float veil = 0.05;          // the most the ink lets the background through, in the broad patches
uniform float veil_scale = 260.0;   // their size, in print units
uniform float grain = 0.07;         // a fine grain over the pigments: lightness up / down by this at most
uniform float warp_wander = 1.0;    // px at 1122: how far every line and edge wanders, broadly (the block margin's 1/5)
uniform float warp_rag = 0.6;       // ... and finely, the ragged fibre
uniform float bite_wander = 1.0;    // px at 1122: the silhouette bitten in on top, broadly (the margin's 1/4, as the stamps)
uniform float bite_rag = 0.75;      // ... and finely
uniform float wash = 0.0;           // a lightly inked page (ukiyoe_crowd.gd): every colour this share toward the paper ...
uniform float wash_grey = 0.0;      // ... and this share toward its own grey, first (the dark lines washed WASH_LINES as much)
const float WASH_LINES = 0.6;
uniform sampler2D robe_mask : hint_default_black, filter_linear;
uniform float robe_px_m = 645.0;    // print px a metre (meta.json px_per_cm x 100)
uniform vec2 robe_span = vec2(0.0, 1.0);    // UV.y of the figure's top and bottom: the pattern's colour top to bottom
uniform float regrade = 0.0;        // the look pass's gradient laid on again after the wash (which flattens the one
                                    // printed in), this share of it, over robe_span; the dark lines left out

// sRGB `c` deepened as the replay's look pass deepens a figure `t` of the way down it (look.gdshaderinc
// look_gradient_at), as ukiyoe.py's look_grade prints the robe under it: robe_span is the printed figure's top and foot;
// `amt` of the way
vec3 look_down(vec3 c, float t, float amt) {
	float k = amt * look_grad_k * pow(clamp(t, 0.0, 1.0), look_grad.w);
	if (k <= 0.0) {
		return c;
	}
	vec3 lab = look_oklab(up_lin(c));
	float turn = look_grad.z * k;
	lab.yz = mat2(vec2(cos(turn), sin(turn)), vec2(-sin(turn), cos(turn))) * lab.yz * (1.0 + look_grad.y * k);
	lab.x += look_grad.x * k;
	return up_srgb(look_linear(lab));
}

// The robe pattern at print px `p` (its colour in rgb, its cover in a), flat on the picture.
vec4 robe_flat(vec2 p, float y) {
	float cell = robe_cell * robe_px_m;
	vec2 uv = p / cell;
	vec3 w = vec3(uv * 0.7, 0.0) + robe_seed;
	uv += (vec2(look_noise(w), look_noise(w + 31.7)) - 0.5) * 2.0 * robe_wobble;
	float px = max(fwidth(uv.x), fwidth(uv.y));
	float which;
	float d = robe_sdf(uv, 0.0, 0.5 * robe_stroke / robe_cell, which);
	float t = clamp((y - robe_span.x) / max(robe_span.y - robe_span.x, 1e-4), 0.0, 1.0);
	vec3 col = mix(robe_pat_top, robe_pat_bottom, t) + (robe_pat_alt - robe_pat_top) * which;
	return vec4(look_down(col, t, 1.0), clamp(0.5 - d / max(px, 1e-5), 0.0, 1.0));
}

varying vec4 modulate;

void vertex() {
	modulate = COLOR;   // fragment()'s COLOR comes multiplied by the texture: the deepening below is that, made explicit
}

void fragment() {
	vec2 p = page_at + UV * print_px;
	float u = up_u(print_px);
	// the whole block cut a little unevenly, as the margin's edge (ukiyoe_bg.gdshader block_edge, at 1/5): the
	// picture looked up a wandering px away, so every line and the silhouette wobble and rag alike
	vec2 wv = vec2(up_noise(p, 140.0 * u, seed + 151.0), up_noise(p, 140.0 * u, seed + 152.0)) * 0.6
		+ vec2(up_noise(p, 28.0 * u, seed + 153.0), up_noise(p, 28.0 * u, seed + 154.0)) * 0.4 - 0.5;
	vec2 rv = vec2(up_noise(p, 5.0 * u, seed + 155.0), up_noise(p, 5.0 * u, seed + 156.0)) * 0.6
		+ vec2(up_noise(p, 2.0 * u, seed + 157.0), up_noise(p, 2.0 * u, seed + 158.0)) * 0.4 - 0.5;
	vec2 off = wv * 2.0 * warp_wander * u + rv * 2.0 * warp_rag * u;
	vec4 c = texture(TEXTURE, UV + off / print_px);
	float a = c.a;
	if (a <= 0.0) {
		discard;
	}
	vec4 pat = vec4(0.0);           // the robe's pattern, a block cut with the robe's (the same wander)
	if (robe_pattern > 0) {
		pat = robe_flat(p, UV.y);
		pat.a *= texture(robe_mask, UV + off / print_px).r;
		c.rgb = mix(c.rgb, pat.rgb, pat.a);
	}
	vec3 paper_lin = up_lin(paper);
	float lum = dot(c.rgb, vec3(0.299, 0.587, 0.114));
	float hold = mix(1.0, 1.0 - line_hold, 1.0 - smoothstep(0.08, 0.3, lum));   // dark lines hold
	float broad = up_soft(p, 230.0 * u, seed + 101.0);
	float fine = up_noise(p, 1.4 * u, seed + 103.0) * 0.6 + up_noise(p, 3.6 * u, seed + 104.0) * 0.4;
	float lost = (thin * smoothstep(0.38, 0.8, broad) + skip * smoothstep(0.62, 0.88, fine)) * hold;
	float cov = up_baren(p, u, seed + 111.0) * clamp(1.0 - lost, 0.0, 1.0);
	// the figure's colours are opaque pigments, not see-through inks: on the warm paper a see-through
	// blue or lilac couldn't be bluer than the paper and would grey out, losing the wrestler's colour. So
	// each keeps its hue, and where the baren left less of it the paper shows through (where it pooled,
	// it prints a little deeper)
	vec3 fibre = up_paper(p, u, seed, vec3(1.0));
	vec3 pig = up_lin(c.rgb);
	if (wash > 0.0 || wash_grey > 0.0) {
		float k = mix(WASH_LINES, 1.0, smoothstep(0.08, 0.3, lum));
		pig = mix(pig, vec3(dot(pig, vec3(0.2126, 0.7152, 0.0722))), wash_grey * k);
		pig = mix(pig, paper_lin, wash * k);
	}
	if (regrade > 0.0) {
		float t = clamp((UV.y - robe_span.x) / max(robe_span.y - robe_span.x, 1e-4), 0.0, 1.0);
		pig = up_lin(look_down(up_srgb(pig), t, regrade * smoothstep(0.08, 0.3, lum)));
	}
	// each colour printed over itself once more (the portraits were tuned with this deepening), washed as well
	vec4 deep = texture(TEXTURE, UV);
	deep.rgb = mix(deep.rgb, pat.rgb, pat.a);
	if (wash > 0.0 || wash_grey > 0.0) {
		float k = mix(WASH_LINES, 1.0, smoothstep(0.08, 0.3, lum));
		deep.rgb = mix(deep.rgb, vec3(dot(deep.rgb, vec3(0.299, 0.587, 0.114))), wash_grey * k);
		deep.rgb = mix(deep.rgb, vec3(1.0), wash * k);
	}
	vec3 rgb = mix(paper_lin, pig, clamp(cov, 0.0, 1.0)) * fibre * (1.0 - 0.3 * max(cov - 1.0, 0.0));
	// grain: a fine speckle of lighter and darker over the pigments
	float g = up_noise(p, 1.3 * u, seed + 141.0) * 0.6 + up_noise(p, 3.1 * u, seed + 142.0) * 0.4;
	rgb *= 1.0 + grain * (g - 0.5) * 2.0;
	// the silhouette alone bitten in, as the stamps' edges (the margin's 1/4): the alpha looked up again a
	// wandering px either side and the lowest kept, so the edge only moves inward
	vec2 bw = vec2(up_noise(p, 140.0 * u, seed + 161.0), up_noise(p, 140.0 * u, seed + 162.0)) * 0.6
		+ vec2(up_noise(p, 28.0 * u, seed + 163.0), up_noise(p, 28.0 * u, seed + 164.0)) * 0.4 - 0.5;
	vec2 br = vec2(up_noise(p, 5.0 * u, seed + 165.0), up_noise(p, 5.0 * u, seed + 166.0)) * 0.6
		+ vec2(up_noise(p, 2.0 * u, seed + 167.0), up_noise(p, 2.0 * u, seed + 168.0)) * 0.4 - 0.5;
	vec2 bo = (bw * 2.0 * bite_wander * u + br * 2.0 * bite_rag * u) / print_px;
	vec2 wuv = UV + off / print_px;
	a = min(a, min(texture(TEXTURE, wuv + bo).a, texture(TEXTURE, wuv - bo).a));
	// rough silhouette edge: the antialiased ramp's threshold moved by noise
	float edge = up_noise(p, 2.5 * u, seed + 121.0) * 0.7 + up_noise(p, 9.0 * u, seed + 122.0) * 0.3;
	a = clamp((a - 0.5) * 1.6 + 0.5 + (edge - 0.5) * rough * step(a, 0.999) * step(0.001, a), 0.0, 1.0);
	// the veil: large, soft patches where the ink is a little see-through (lines a little less so)
	float v = up_soft(p, veil_scale * u, seed + 131.0);
	a *= 1.0 - veil * smoothstep(0.3, 0.8, v) * mix(1.0, 0.6, 1.0 - hold);
	COLOR = vec4(up_srgb(rgb) * deep.rgb, a * deep.a) * modulate;
}
