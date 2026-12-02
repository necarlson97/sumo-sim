// A body part's ink outline carried along where it meets other geometry
// (Style.toon with `body`, after outline.gdshader): where the part sinks into or
// presses against the clay, a bale or a prop, the line runs along that seam, as
// thick on screen as the rest of the outline.
//
// Drawn after everything opaque, over the part's hull (inflated, so it covers
// every pixel the line can reach), on pixels no body is nearest at (the stencil:
// body_mark.gdshader marks bodies, so a body's own segments and the other bodies
// are never painted). Each pixel looks at what is actually there, `s` (from the
// depth texture), and the plane of that surface: of the part, only what stands
// on the seen side of that plane can show, so the pixel is on the line when its
// view ray passes within `width` of that cut-down part (the part's own shape:
// `outline_shape`, Style.outline_shape). The least distance from a ray is taken
// across it, so the line is as thick on screen whether the seam is seen square
// on, at a grazing angle or under a bulge that overhangs it. `s` inside the part
// by more than `width` (or EDGE_PX pixels) is the clay over a sunk part (less is
// the seam itself: a part rests a hair into the clay), and `s` just off the
// part facing as its skin does is something worn on it (wraps): both left alone.
// `s` on the part's surface itself is an edge pixel shared with the clay (MSAA;
// the depth texture holds one depth a pixel): drawn, the stencil keeping the
// body's own samples clear. A wall in front of the body cuts the body away
// entirely (it is behind the wall's plane), so draws nothing.
// A part without a shape (x 0) draws nothing here.
// `outline_shape`: x 1 capsule (y radius, z half its segment, along local y),
// 2 sphere (y radius), 3 box (`outline_box` half extents, `outline_round` the
// edges' radius). `debug` (--outline-debug[=2]): 1 this pass in magenta; 2 every
// pixel its hull covers, by why: magenta drawn, green s inside the part, red s
// out of reach, blue s too far from the seam, cyan s on the part's skin (wraps:
// left alone), yellow no shape. Works for perspective and orthographic cameras.
shader_type spatial;
render_mode unshaded, cull_front, depth_test_disabled, depth_draw_never, shadows_disabled;
// only where nothing is marked: not on a body (body_mark.gdshader, 60), nor on
// face art (face_art.gdshader, 61), nor dust (60)
stencil_mode read, compare_greater, 60;

#include "res://skin.gdshaderinc"

uniform vec3 color : source_color = vec3(0.25, 0.24, 0.32);
uniform float width = 0.010;
uniform int debug = 0;
uniform float soft = 0.0;     // px: inked bodies (ink_view.gd) ramp the line's edge to match the ink's blur (Style.ink_soft); 0 a hard edge
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;
instance uniform vec3 glow_tint : source_color = vec3(0.98, 0.97, 0.95);
instance uniform float glow = 0.0;
instance uniform vec4 outline_shape : instance_index(12) = vec4(0.0);    // fixed slots: a mesh's passes share them
instance uniform vec3 outline_box : instance_index(13) = vec3(0.0);
instance uniform float outline_round : instance_index(14) = 0.0;

const float REACH = 0.3;     // m: the furthest a surface can be from the part and still meet it
const float ON_SKIN = 0.012;    // m: a surface this close to the part, facing as its skin does, is on it
const float OFF_SKIN = 0.004;   // m: ... but nearer than this is the part's own surface (wraps stand 12+ mm off)
const float EDGE_PX = 2.0;      // pixels: s this near the part's surface is the part itself, at its edge

// Signed distance from local point p to the part's own shape.
float part_sdf(vec3 p) {
	int kind = int(outline_shape.x + 0.5);
	if (kind == 1) {
		return length(vec3(p.x, p.y - clamp(p.y, -outline_shape.z, outline_shape.z), p.z)) - outline_shape.y;
	}
	if (kind == 2) {
		return length(p) - outline_shape.y;
	}
	vec3 d = abs(p) - (outline_box - vec3(outline_round));
	return length(max(d, 0.0)) + min(max(d.x, max(d.y, d.z)), 0.0) - outline_round;
}

vec3 part_grad(vec3 p) {
	const float e = 0.001;
	return normalize(vec3(
		part_sdf(p + vec3(e, 0.0, 0.0)) - part_sdf(p - vec3(e, 0.0, 0.0)),
		part_sdf(p + vec3(0.0, e, 0.0)) - part_sdf(p - vec3(0.0, e, 0.0)),
		part_sdf(p + vec3(0.0, 0.0, e)) - part_sdf(p - vec3(0.0, 0.0, e))) + 1e-9);
}

// The world point the depth buffer holds at screen uv.
vec3 surface_at(vec2 uv, mat4 inv_proj, mat4 inv_view) {
	float z = textureLod(depth_tex, uv, 0.0).r;
	vec4 v = inv_proj * vec4(uv * 2.0 - 1.0, z, 1.0);
	return (inv_view * vec4(v.xyz / v.w, 1.0)).xyz;
}

void vertex() {
	skin_displace(VERTEX, NORMAL, MODEL_MATRIX);
	VERTEX += NORMAL * 2.0 * width;
}

// Least distance from the view ray (through s, along r: both in the part's frame,
// r in world metres) to the part cut down to the seen side of the surface's plane
// (k = -dot(r, n), n facing the camera: how fast the ray goes under that plane per
// metre, so t * k is the half-space's signed distance at s + r t). The cut part
// is convex (capsule, sphere, box and a half-space), so the distance along a line
// is too, and a ternary search finds its least within REACH either side of s.
float ray_gap(vec3 sl, vec3 rl, float k) {
	float lo = -REACH;
	float hi = REACH;
	for (int i = 0; i < 28; i++) {
		float a = mix(lo, hi, 0.382);
		float b = mix(lo, hi, 0.618);
		float fa = max(part_sdf(sl + rl * a), a * k);
		float fb = max(part_sdf(sl + rl * b), b * k);
		if (fa < fb) {
			hi = b;
		} else {
			lo = a;
		}
	}
	float t = 0.5 * (lo + hi);
	return max(part_sdf(sl + rl * t), t * k);
}

void fragment() {
	vec3 why = vec3(1.0, 0.0, 1.0);     // magenta: drawn (see `debug`)
	float cover = 1.0;
	if (outline_shape.x < 0.5) {
		why = vec3(1.0, 1.0, 0.0);
	} else if (textureLod(depth_tex, SCREEN_UV, 0.0).r <= 0.0) {
		why = vec3(0.9, 0.0, 0.0);     // nothing there (the cleared depth: sky, a portrait's empty background)
	} else {
		vec2 px = 1.0 / VIEWPORT_SIZE;
		// an orthographic camera (portraits, posters) looks along one direction everywhere
		bool ortho = PROJECTION_MATRIX[3][3] > 0.5;
		vec3 s = surface_at(SCREEN_UV, INV_PROJECTION_MATRIX, INV_VIEW_MATRIX);
		// that surface's plane, from its neighbours (the nearer one each way, so an
		// edge of it doesn't tilt the plane), facing the camera
		vec3 sx1 = surface_at(SCREEN_UV + vec2(px.x, 0.0), INV_PROJECTION_MATRIX, INV_VIEW_MATRIX);
		vec3 sx0 = surface_at(SCREEN_UV - vec2(px.x, 0.0), INV_PROJECTION_MATRIX, INV_VIEW_MATRIX);
		vec3 sy1 = surface_at(SCREEN_UV + vec2(0.0, px.y), INV_PROJECTION_MATRIX, INV_VIEW_MATRIX);
		vec3 sy0 = surface_at(SCREEN_UV - vec2(0.0, px.y), INV_PROJECTION_MATRIX, INV_VIEW_MATRIX);
		vec3 dx = distance(sx1, s) < distance(sx0, s) ? sx1 - s : s - sx0;
		vec3 dy = distance(sy1, s) < distance(sy0, s) ? sy1 - s : s - sy0;
		vec3 n = normalize(cross(dx, dy));
		vec3 r = ortho ? -normalize(INV_VIEW_MATRIX[2].xyz) : normalize(s - CAMERA_POSITION_WORLD);
		n = dot(n, r) > 0.0 ? -n : n;
		mat4 to_local = inverse(MODEL_MATRIX);
		vec3 sl = (to_local * vec4(s, 1.0)).xyz;
		float sd = part_sdf(sl);
		// a pixel's width (m) at s: the part's own surface is within EDGE_PX of these
		float edge = EDGE_PX * 2.0 * (ortho ? 1.0 : distance(s, CAMERA_POSITION_WORLD)) / (PROJECTION_MATRIX[1][1] * VIEWPORT_SIZE.y);
		if (sd < -max(edge, width)) {
			why = vec3(0.0, 0.8, 0.0);
		} else if (sd > max(1.5 * edge, OFF_SKIN) && sd < ON_SKIN && dot(n, normalize(mat3(MODEL_MATRIX) * part_grad(sl))) > 0.7) {
			why = vec3(0.0, 0.8, 0.8);     // something worn on the part's skin (wraps)
		} else if (sd > REACH) {
			why = vec3(0.9, 0.0, 0.0);
		} else {
			// soft: the edge ramps over about the ink's blur (a Gaussian of sigma soft / 2
			// over a pixel's own anti-aliasing), by the ray's gap to the part in pixels
			float ramp = soft > 0.0 ? sqrt(1.0 + 1.5625 * soft * soft) * edge / EDGE_PX : 0.0;
			float gap = ray_gap(sl, mat3(to_local) * r, -dot(r, n));
			if (gap > width + 0.5 * ramp) {
				why = vec3(0.0, 0.3, 1.0);
			} else if (ramp > 0.0) {
				cover = clamp((width - gap) / ramp + 0.5, 0.0, 1.0);
			}
		}
	}
	bool keep = why == vec3(1.0, 0.0, 1.0);
	if (debug == 2) {
		ALBEDO = why;
	} else if (!keep) {
		discard;
	} else {
		ALBEDO = debug == 1 ? why : mix(color, glow_tint, glow);
	}
	ALPHA = debug == 0 ? cover : 1.0;
}
