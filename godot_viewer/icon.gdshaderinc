// Shared by icon.gdshader (billboards) and icon_decal.gdshader (flat on the
// floor): the gray art becomes a flat `tint`; any white baked into the art and
// a paper outline round it stay paper coloured, so icons read against a body
// of the same colour.

uniform sampler2D icon : source_color, filter_linear_mipmap;
uniform vec3 outline_color : source_color = vec3(0.98, 0.97, 0.95);
uniform float outline = 0.035;        // in uv units
uniform float pad = 0.08;             // empty border round the art, so the outline fits

instance uniform vec4 tint : source_color = vec4(1.0);
instance uniform float spin = 0.0;
instance uniform float fade = 1.0;

vec4 icon_art(vec2 uv) {
	uv = (uv - 0.5) * (1.0 + 2.0 * pad) + 0.5;
	return all(greaterThanEqual(uv, vec2(0.0))) && all(lessThanEqual(uv, vec2(1.0))) ? texture(icon, uv) : vec4(0.0);
}

void icon_fragment(vec2 uv, out vec3 albedo, out float alpha) {
	vec4 a = icon_art(uv);
	float ring = 0.0;
	for (int i = 0; i < 12; i++) {
		float ang = float(i) * TAU / 12.0;
		ring = max(ring, icon_art(uv + outline * vec2(cos(ang), sin(ang))).a);
	}
	float white = smoothstep(0.8, 0.95, dot(a.rgb, vec3(0.333)));
	albedo = mix(outline_color, mix(tint.rgb, outline_color, white), a.a);
	alpha = max(a.a, ring) * fade;
}
