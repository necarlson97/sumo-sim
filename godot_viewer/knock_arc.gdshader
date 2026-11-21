// The knocked-silly hoop (knock_stars.gd): a camera-facing ribbon, UV.y -1 .. 1
// across it, paper white with a thin crisp edge of the tint either side so it
// reads on pale clay. Drawn over everything, under the stars.
shader_type spatial;
render_mode unshaded, depth_test_disabled, cull_disabled, shadows_disabled;

uniform vec3 paper : source_color = vec3(0.98, 0.97, 0.95);
uniform float edge = 0.3;             // share of the half width that is tint line
instance uniform vec4 tint : source_color = vec4(1.0);
instance uniform float fade = 1.0;

void fragment() {
	float d = abs(UV.y);
	float aa = fwidth(d) + 1e-5;
	float core = 1.0 - smoothstep(1.0 - edge - aa, 1.0 - edge + aa, d);
	ALBEDO = mix(tint.rgb, paper, core);
	ALPHA = (1.0 - smoothstep(1.0 - aa, 1.0, d)) * fade;
}
