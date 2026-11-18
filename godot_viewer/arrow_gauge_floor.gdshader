// arrow_gauge.gdshader's progress-bar arrow, lying on the floor (a PlaneMesh,
// art tip at its -Z edge): the arrow icon's alpha is the shape; inside it `bg`
// with `fill` sweeping from `from` (the arrow's base) toward `to` (its tip) by
// `value`, and an `outline` all round. Depth tested like the clay it lies on,
// so wrestlers stand in front of it (as icon_decal.gdshader). Used by
// hint_arrow.gd.
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled;

uniform sampler2D icon : filter_linear_mipmap_anisotropic, repeat_disable;
uniform vec4 outline : source_color = vec4(0.98, 0.97, 0.95, 1.0);
uniform vec4 bg : source_color = vec4(0.8, 0.8, 0.8, 1.0);
uniform vec4 fill : source_color = vec4(0.3, 0.3, 0.3, 1.0);
uniform float grow = 0.08;               // empty border round the art, so the outline fits
uniform float outline_uv = 0.035;        // outline width, in icon UV
uniform vec2 from = vec2(0.5, 0.906);    // the arrow's base and tip, in icon UV
uniform vec2 to = vec2(0.5, 0.072);

instance uniform float value = 0.0;      // 0..1 filled
instance uniform float fade = 1.0;

float mask(vec2 uv) {
	// sampled unconditionally, then masked (a texture() in a branch loses its
	// screen derivatives: a blurry mip and a faint frame round the art)
	vec2 inside = step(vec2(0.0), uv) * step(uv, vec2(1.0));
	return texture(icon, uv).a * inside.x * inside.y;
}

void fragment() {
	vec2 uv = (UV - 0.5) * (1.0 + 2.0 * grow) + 0.5;
	float a = mask(uv);
	float o = a;
	for (int i = 0; i < 12; i++) {
		float t = float(i) * 6.2831853 / 12.0;
		o = max(o, mask(uv + vec2(cos(t), sin(t)) * outline_uv));
	}
	vec2 axis = to - from;
	float p = dot(uv - from, axis) / dot(axis, axis);     // 0 at the base, 1 at the tip
	float w = fwidth(p);
	float filled = value > 0.001 ? 1.0 - smoothstep(value - w, value + w, p) : 0.0;
	vec3 inner = mix(bg.rgb, fill.rgb, filled);
	ALBEDO = mix(outline.rgb, inner, a);
	ALPHA = max(o * outline.a, a) * fade;
}
