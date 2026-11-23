// footstep_plan.gd's flat marks on the clay (a 1 m PlaneMesh scaled to `span` m): kind 0 a ring
// of `radius` m and `width` m line, kind 1 a dashed strip along the plane's x (`span` m long,
// dashes `dash` m). Crisp edges (a pixel's antialiasing only), depth tested like the clay.
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled, depth_draw_never;

instance uniform vec4 color : source_color = vec4(0.18, 0.18, 0.27, 1.0);
instance uniform float fade = 1.0;
instance uniform float kind = 0.0;
instance uniform float span = 1.0;
instance uniform float radius = 0.2;
instance uniform float width = 0.02;
instance uniform float dash = 0.06;

void fragment() {
	float a;
	if (kind < 0.5) {
		float d = abs(length(UV - 0.5) * span - radius) - 0.5 * width;
		float px = fwidth(d);
		a = 1.0 - smoothstep(-px, px, d);
	} else {
		float x = UV.x * span;
		float f = abs(fract(x / dash) - 0.5) - 0.25;     // half on, half off
		float px = fwidth(x / dash);
		a = 1.0 - smoothstep(-px, px, f);
	}
	ALBEDO = color.rgb;
	ALPHA = a * fade * color.a;
}
