shader_type canvas_item;
// The 2D twin of the event icons' look (icon.gdshaderinc): the grey art
// becomes a flat `tint`, any white baked into it (assets/hands' lines) stays
// paper coloured, and a paper outline goes round the whole icon. The control is drawn larger than the art by `pad` on
// each side (share of the art), so the outline fits.

uniform vec4 tint : source_color = vec4(1.0);
uniform vec3 outline_color : source_color = vec3(0.98, 0.97, 0.95);
uniform float outline = 0.05;       // in art UV
uniform float pad = 0.08;

vec4 art(sampler2D tex, vec2 uv) {
	vec2 inside = step(vec2(0.0), uv) * step(uv, vec2(1.0));
	return texture(tex, uv) * inside.x * inside.y;
}

void fragment() {
	vec2 uv = (UV - 0.5) * (1.0 + 2.0 * pad) + 0.5;
	vec4 a = art(TEXTURE, uv);
	float ring = 0.0;
	for (int i = 0; i < 12; i++) {
		float ang = float(i) * TAU / 12.0;
		ring = max(ring, art(TEXTURE, uv + outline * vec2(cos(ang), sin(ang))).a);
	}
	float white = smoothstep(0.8, 0.95, a.r / max(a.a, 0.001));
	vec3 body = mix(tint.rgb, outline_color, white);
	COLOR = vec4(mix(outline_color, body, a.a), max(a.a, ring));
}
