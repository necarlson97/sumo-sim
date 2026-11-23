shader_type canvas_item;
// One arrow of a directional pad (dir_pad.gd) as a progress bar: the arrow
// icon's alpha is the shape; inside it `bg` with `fill` sweeping from `from`
// (the arrow's base) toward `to` (its tip) by `value`, and an `outline` all
// round. A curved arrow sweeps along the straight line between its ends. The
// control is drawn larger than the arrow by `grow` on each side (share of the
// icon), so the outline has room past the icon's own margins. A second ring,
// `ring_color` (its colour) `ring_uv` wide just outside the outline, marks an imitated
// action (body_stamina.gd); 0 wide: none.

uniform sampler2D icon : filter_linear_mipmap, repeat_disable;
uniform vec4 outline : source_color = vec4(1.0);
uniform vec4 bg : source_color = vec4(0.5, 0.5, 0.5, 1.0);
uniform vec4 fill : source_color = vec4(0.9, 0.9, 0.9, 1.0);
uniform float value : hint_range(0.0, 1.0) = 0.0;
uniform float grow = 0.1;
uniform float outline_uv = 0.08;   // outline width, in icon UV
uniform vec2 from = vec2(0.5, 0.906);   // the arrow's base and tip, in icon UV
uniform vec2 to = vec2(0.5, 0.072);
uniform vec4 ring_color : source_color = vec4(1.0);
uniform float ring_uv = 0.0;

float mask(vec2 uv) {
	if (uv.x < 0.0 || uv.y < 0.0 || uv.x > 1.0 || uv.y > 1.0)
		return 0.0;
	return texture(icon, uv).a;
}

void fragment() {
	vec2 uv = (UV - 0.5) * (1.0 + 2.0 * grow) + 0.5;
	float a = mask(uv);
	float o = a;
	for (int i = 0; i < 16; i++) {
		float t = float(i) * 6.2831853 / 16.0;
		vec2 d = vec2(cos(t), sin(t));
		o = max(o, mask(uv + d * outline_uv));
		o = max(o, mask(uv + d * outline_uv * 0.5));
	}
	float r = 0.0;
	if (ring_uv > 0.0) {
		float far = outline_uv + ring_uv;
		for (int i = 0; i < 48; i++) {
			float t = float(i) * 6.2831853 / 48.0;
			vec2 d = vec2(cos(t), sin(t));
			for (int j = 1; j <= 3; j++)
				r = max(r, mask(uv + d * mix(outline_uv, far, float(j) / 3.0)));
		}
	}
	vec2 axis = to - from;
	float p = dot(uv - from, axis) / dot(axis, axis);     // 0 at the base, 1 at the tip
	float w = fwidth(p);
	float filled = value > 0.001 ? 1.0 - smoothstep(value - w, value + w, p) : 0.0;
	vec3 inner = mix(bg.rgb, fill.rgb, filled);
	vec3 edge = r > 0.0 ? mix(ring_color.rgb, outline.rgb, o) : outline.rgb;
	COLOR = vec4(mix(edge, inner, a), max(max(o * outline.a, a), r * ring_color.a));
}
