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
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;     // (its size, and what stands behind a notch fill)
uniform vec4 palette[32];        // sRGB in: Godot linearises a Color on its way into a vec4 uniform
uniform bool ink_set = false;
uniform float soft = 1.1;        // px: a Gaussian blur of the lines, sigma soft / 2 (--ink-soft=PX; 0 none)
// m: the notch fill (ink_open.comp, out w: a line's spike into a concave corner of the body,
// the neck, that the opening cut) is drawn where the main view shows something this much
// further than the nearest surface round it: the background, not more of a body
uniform float notch_far = 0.5;

float view_z(vec2 uv, float d, mat4 inv_proj) {
	vec4 v = inv_proj * vec4(uv * 2.0 - 1.0, d, 1.0);
	return -v.z / v.w;
}

// the pixel's cover with its notch fill where the background shows behind it
float cover_at(vec4 n, ivec2 mp, vec2 main_size, mat4 inv_proj) {
	if (n.w <= 0.0) {
		return n.y;
	}
	// the farthest surface round it (reverse z: the least), so the body's anti-aliased edge
	// pixel at the notch's apex, half background, is filled too
	ivec2 m = clamp(mp, ivec2(0), ivec2(main_size) - 1);
	float d = 1.0;
	for (int y = -1; y <= 1; y++) {
		for (int x = -1; x <= 1; x++) {
			d = min(d, texelFetch(depth_tex, clamp(m + ivec2(x, y), ivec2(0), ivec2(main_size) - 1), 0).r);
		}
	}
	vec2 uv = (vec2(m) + 0.5) / main_size;
	if (d > 0.0 && view_z(uv, d, inv_proj) - view_z(uv, n.z, inv_proj) < notch_far) {
		return n.y;
	}
	return min(n.y + n.w, 1.0);
}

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
	vec3 col = vec3(0.0);
	float cover = 0.0;
	if (soft > 0.0) {
		// blurred: the cover averaged round the pixel, the colours blended by their share
		// of it, the depth the most covered neighbour's
		float sig = soft * 0.5;
		float wsum = 0.0;
		float most = 0.0;
		for (int y = -2; y <= 2; y++) {
			for (int x = -2; x <= 2; x++) {
				float w = exp(-float(x * x + y * y) / (2.0 * sig * sig));
				wsum += w;
				vec4 n = texelFetch(ink_tex, clamp(ii + ivec2(x, y), ivec2(0), ink_size - 1), 0);
				if (n.x < 0.0) {
					continue;
				}
				n.y = cover_at(n, ip + ivec2(x, y), main_size, INV_PROJECTION_MATRIX);
				if (n.y <= 0.0) {
					continue;
				}
				cover += w * n.y;
				col += w * n.y * palette[clamp(int(n.x + 0.5), 0, 31)].rgb;
				if (n.y * w > most) {
					most = n.y * w;
					o.z = n.z;
				}
			}
		}
		col /= max(cover, 1e-5);
		cover /= wsum;
	} else if (o.x >= 0.0) {
		col = palette[clamp(int(o.x + 0.5), 0, 31)].rgb;
		cover = cover_at(o, ip, main_size, INV_PROJECTION_MATRIX);
	}
	if (cover <= 0.002) {
		discard;
	}
	ALBEDO = col;
	ALPHA = cover;
	DEPTH = o.z;
}
