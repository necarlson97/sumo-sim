// A see-through bubble (aquarium.gd): a faint flat tint inside and a crisp
// white rim at its silhouette, where the surface turns edge-on to the eye
// (`rim` of the facing range). No outline shell: a solid inverted hull would
// show through the tint and make the bubble look filled. Unshaded, no blur
// (a pixel's antialiasing on the rim's inner edge).
shader_type spatial;
render_mode unshaded, blend_mix, cull_back, depth_draw_never, shadows_disabled;

uniform vec4 tint : source_color = vec4(1.0, 1.0, 1.0, 0.12);
uniform vec4 rim_color : source_color = vec4(1.0, 1.0, 1.0, 0.95);
uniform float rim = 0.45;      // facing (dot of normal and eye) under which the rim starts

void fragment() {
	float facing = abs(dot(normalize(NORMAL), normalize(VIEW)));
	float aa = fwidth(facing) * 0.75;
	float r = 1.0 - smoothstep(rim - aa, rim + aa, facing);
	ALBEDO = mix(tint.rgb, rim_color.rgb, r);
	ALPHA = mix(tint.a, rim_color.a, r);
}
