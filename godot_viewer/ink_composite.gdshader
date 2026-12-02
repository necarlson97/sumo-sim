// The wrestlers' opened ink lines (ink_fx.gd `out_tex`) laid into the main view, a
// full-screen quad (ink_view.gd): the line colour from `palette` by index, its cover
// as alpha, its depth written (so icons behind the line stay behind it). Things the ink
// view doesn't draw (the gyoji, props, venue) hide a line where they stand more than
// HIDE_GAP in front of it; the bodies already hid what they hide in the ink view.
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_always, depth_test_disabled, shadows_disabled, fog_disabled;

uniform sampler2D ink_tex : filter_nearest;
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;
uniform vec4 palette[32];        // sRGB in: Godot linearises a Color on its way into a vec4 uniform
uniform bool ink_set = false;

const float HIDE_GAP = 0.15;     // m

void vertex() {
	POSITION = vec4(VERTEX.xy, 1.0, 1.0);
}

float lin(float z, mat4 inv_proj) {
	return -(inv_proj[2][2] * z + inv_proj[3][2]) / (inv_proj[2][3] * z + inv_proj[3][3]);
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
	float here = texelFetch(depth_tex, ip, 0).r;
	// (against the nearest surface the ink view has round the pixel, not the line's own
	// depth: that is its hull's back faces, behind the body, ink_open.comp)
	if (lin(here, INV_PROJECTION_MATRIX) < lin(o.z, INV_PROJECTION_MATRIX) - HIDE_GAP) {
		discard;
	}
	ALBEDO = palette[clamp(int(o.x + 0.5), 0, 31)].rgb;
	ALPHA = o.y;
	DEPTH = o.w;
}
