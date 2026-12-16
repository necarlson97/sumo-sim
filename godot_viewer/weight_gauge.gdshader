// The lift's weight gauges (weight_gauge.gd): the weight icon (assets/icons/weight.png)
// as a camera-facing progress bar drawn over everything, like the event icons. Its
// alpha is the shape; inside it `bg`, filled from the bottom up to `value` in `fill`,
// then on up by `value2` more in `fill2` (a stacked share), a solid line across at
// `ghost` and a dotted one at `mark` (each < 0: none), and a paper outline all round.
// 0..1 runs from the base to the top of the weight's body; the ring on top fills only
// when the whole body is full. Also the flex gauge's (flex_gauge.gd).
shader_type spatial;
render_mode unshaded, depth_test_disabled, cull_disabled, shadows_disabled;

uniform sampler2D icon : filter_linear_mipmap_anisotropic, repeat_disable;
uniform vec4 outline : source_color = vec4(0.98, 0.97, 0.95, 1.0);
uniform float grow = 0.08;               // empty border round the art, so the outline fits
uniform float outline_uv = 0.035;        // outline width, in icon UV
uniform float base_v = 0.967;            // the body's bottom and top, in icon UV (y down)
uniform float top_v = 0.345;
uniform float line_uv = 0.022;           // the ghost / mark lines' width, in icon UV

instance uniform vec4 bg : source_color = vec4(0.9, 0.9, 0.9, 1.0);
instance uniform vec4 fill : source_color = vec4(0.3, 0.3, 0.3, 1.0);
instance uniform vec4 fill2 : source_color = vec4(0.5, 0.5, 0.5, 1.0);
instance uniform vec4 line : source_color = vec4(0.2, 0.2, 0.2, 1.0);
instance uniform float value = 0.0;
instance uniform float value2 = 0.0;
instance uniform float ghost = -1.0;
instance uniform float mark = -1.0;
instance uniform float fade = 1.0;

float mask(vec2 uv) {
	// sampled unconditionally, then masked (a texture() in a branch loses its
	// screen derivatives: a blurry mip and a faint frame round the art)
	vec2 inside = step(vec2(0.0), uv) * step(uv, vec2(1.0));
	return texture(icon, uv).a * inside.x * inside.y;
}

void vertex() {
	// a billboard keeping the node's position and scale (as icon.gdshader)
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(INV_VIEW_MATRIX[0], INV_VIEW_MATRIX[1], INV_VIEW_MATRIX[2], MODEL_MATRIX[3]);
	MODELVIEW_MATRIX = MODELVIEW_MATRIX * mat4(
		vec4(length(MODEL_MATRIX[0].xyz), 0.0, 0.0, 0.0),
		vec4(0.0, length(MODEL_MATRIX[1].xyz), 0.0, 0.0),
		vec4(0.0, 0.0, length(MODEL_MATRIX[2].xyz), 0.0),
		vec4(0.0, 0.0, 0.0, 1.0));
	MODELVIEW_NORMAL_MATRIX = mat3(MODELVIEW_MATRIX);
}

float band(float p, float at, float w) {
	return at < 0.0 ? 0.0 : 1.0 - smoothstep(0.5 * line_uv - w, 0.5 * line_uv + w, abs(p - at) * (base_v - top_v));
}

void fragment() {
	vec2 uv = (UV - 0.5) * (1.0 + 2.0 * grow) + 0.5;
	float a = mask(uv);
	float o = a;
	for (int i = 0; i < 12; i++) {
		float t = float(i) * 6.2831853 / 12.0;
		o = max(o, mask(uv + vec2(cos(t), sin(t)) * outline_uv));
	}
	float p = (base_v - uv.y) / (base_v - top_v);          // 0 at the base, 1 at the body's top
	float w = fwidth(p);
	float full = step(0.999, value + value2);
	float f1 = value > 0.001 ? 1.0 - smoothstep(value - w, value + w, p) : 0.0;
	float v12 = value + value2;
	float f2 = value2 > 0.001 ? 1.0 - smoothstep(v12 - w, v12 + w, p) : 0.0;
	if (p > 1.0) {                                         // the ring: all or nothing, the top share's colour
		f2 = full;
		f1 = full * (1.0 - step(0.001, value2));
	}
	vec3 inner = mix(bg.rgb, fill2.rgb, f2);
	inner = mix(inner, fill.rgb, f1);
	float wu = fwidth(uv.y);
	inner = mix(inner, line.rgb, band(p, ghost, wu) * line.a);
	float dots = step(0.5, fract(uv.x * 14.0));
	inner = mix(inner, line.rgb, band(p, mark, wu) * dots * 0.7);
	ALBEDO = mix(outline.rgb, inner, a);
	ALPHA = max(o * outline.a, a) * fade;
}
