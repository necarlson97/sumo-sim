// A wrestler's tegata palm print (tegata.gd), riso-style: three flat ink
// bands from data/tegata/<id>.png (scripts/tegata_lab.py), each channel the
// signed distance in mm to one band's edge (R the widest, lightest press, B the
// deepest). Each band is filled flat (the widest ringed in a thick line, the
// deeper ones in a thin one, or none at inner_mm 0), nudged off register a
// little, and starved of ink in soft specks where paper shows through.
// Its edges and density take banzuke_ink.gdshader's printed look: edges pushed
// in and out by fine noise (rough_mm), the ink thinned in broad soft patches.
// Noise is in screen pixels over `scale`, as banzuke_ink's (tegata.gd keeps the
// two in step).
shader_type canvas_item;
#include "res://look.gdshaderinc"

uniform sampler2D sdf : filter_linear, repeat_disable;
uniform float range_mm = 12.0;          // distance stored over -range .. +range
uniform vec2 tex_mm = vec2(160.0, 205.2);
uniform vec3 fill_0 : source_color = vec3(1.0, 0.85, 0.75);
uniform vec3 fill_1 : source_color = vec3(1.0, 0.6, 0.5);
uniform vec3 fill_2 : source_color = vec3(0.3, 0.5, 0.7);
uniform vec3 line : source_color = vec3(0.18, 0.18, 0.27);
uniform vec3 paper : source_color = vec3(0.98, 0.97, 0.95);
uniform float outer_mm = 2.0;           // line round the whole print
uniform float inner_mm = 1.0;           // lines round the deeper bands (0: none)
uniform vec2 shift_1 = vec2(0.7, -0.4); // misregistration of bands 1, 2 (mm)
uniform vec2 shift_2 = vec2(-0.6, 0.6);
uniform float speckle = 0.6;            // how much paper shows through the ink
uniform float seed = 0.0;
uniform float scale = 1.0;
uniform float rough_mm = 0.45;          // how far edges are pushed in / out
uniform float thin = 0.18;              // ink lost at most in the broad patches

float band(vec2 uv, int c) {
	vec4 t = texture(sdf, uv);
	float v = c == 0 ? t.r : (c == 1 ? t.g : t.b);
	return (v * 255.0 - 128.0) / 127.0 * range_mm;
}

void fragment() {
	// start from the first colour laid down, so soft edges don't fringe dark
	vec4 col = vec4(outer_mm > 0.0 ? line : fill_0, 0.0);
	vec2 fc = FRAGCOORD.xy;
	vec2 p = fc / scale;
	float broad = look_noise(vec3(p / 220.0, seed)) * 0.6 + look_noise(vec3(p / 70.0, seed + 3.1)) * 0.4;
	float edge = look_noise(vec3(p / 3.5, seed + 1.3)) * 0.55 + look_noise(vec3(p / 11.0, seed + 5.7)) * 0.45;
	float push = (edge - 0.5) * 2.0 * rough_mm;
	// two scales of grain: fine specks clumped by a coarser mottle
	float fine = look_noise(vec3(fc * 0.55, seed));
	float mottle = look_noise(vec3(fc * 0.06, seed + 11.0));
	for (int i = 0; i < 3; i++) {
		vec2 shift = i == 0 ? vec2(0.0) : (i == 1 ? shift_1 : shift_2);
		float d0 = band(UV - shift / tex_mm, i);
		float aa = max(fwidth(d0), 1e-4) * 0.9;
		float d = d0 + push;
		float w = i == 0 ? outer_mm : inner_mm;
		float a_line = w > 0.0 ? 1.0 - smoothstep(-aa, aa, d - w) : 0.0;
		float a_fill = 1.0 - smoothstep(-aa, aa, d);
		vec3 fill = i == 0 ? fill_0 : (i == 1 ? fill_1 : fill_2);
		// starved ink: lighter bands (light presses) show more paper
		float starve = smoothstep(0.58, 0.82, fine * 0.55 + mottle * 0.45) * speckle * (1.0 - 0.35 * float(i));
		fill = mix(fill, paper, starve * 0.7);
		col.rgb = mix(col.rgb, line, a_line);
		col.a = max(col.a, a_line);
		col.rgb = mix(col.rgb, fill, a_fill);
		col.a = max(col.a, a_fill);
	}
	col.a *= 1.0 - thin * smoothstep(0.38, 0.78, broad);
	COLOR = col;
}
