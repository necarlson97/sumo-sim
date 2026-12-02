// The bodies' opened ink lines (ink_fx.gd `out_tex`) laid into the main view, a
// full-screen quad (ink_view.gd): the line colour from `palette` by index, its cover
// as alpha, depth tested and written at the nearest surface the ink view has round the
// pixel (ink_open.comp), so whatever stands in front of that (bales, props, dust,
// anything that wrote depth before it) hides the line, as it hid a hull, and icons
// behind the line stay behind it. Not the line's own depth: that is its hull's back
// faces, behind the body, so the body's own front pixels at its edge hid it in steps.
// Where a part meets other geometry the line is carried on by outline_through.gdshader
// in the main view, as it was for hulls.
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_always, shadows_disabled, fog_disabled;

uniform sampler2D ink_tex : filter_nearest;
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;     // (for its size only)
uniform vec4 palette[32];        // sRGB in: Godot linearises a Color on its way into a vec4 uniform
uniform bool ink_set = false;

void vertex() {
	POSITION = vec4(VERTEX.xy, 1.0, 1.0);
}

void fragment() {
	if (!ink_set) {
		discard;
	}
	ivec2 ip = ivec2(FRAGCOORD.xy);
	// the ink view's pixel at this screen position (by its share of the screen: the two
	// views' sizes differ for a frame or two after the window is resized)
	vec2 main_size = vec2(textureSize(depth_tex, 0));
	ivec2 ink_size = textureSize(ink_tex, 0);
	ivec2 ii = clamp(ivec2((vec2(ip) + 0.5) / main_size * vec2(ink_size)), ivec2(0), ink_size - 1);
	vec4 o = texelFetch(ink_tex, ii, 0);
	if (o.y <= 0.0 || o.x < 0.0) {
		discard;
	}
	ALBEDO = palette[clamp(int(o.x + 0.5), 0, 31)].rgb;
	ALPHA = o.y;
	DEPTH = o.z;
}
