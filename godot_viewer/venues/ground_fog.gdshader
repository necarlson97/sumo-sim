// The ground fog (venues/parts/ground_fog.gd): a translucent bank lying on the
// ground, raymarched inside the box mesh it is on (its MODEL_MATRIX is the box:
// centre and full size). Its depth over each spot comes from the field viewport
// (ground_fog_field.gdshader), measured up from the local ground: the floor at
// `floor_y`, and over the dohyo the mound (its slopes and clay top, `mound`),
// where it is `mound_depth` deep rather than `depth`.
//
// One layer, a flat tint (`tint` opacity) or, with `halftone`, dots: wherever a ray runs through at least
// `min_run` m of fog before it meets the scene, the pixel takes a dot pattern
// in one colour (`fill` of each cell covered), so the fog reads as a single
// flat, see-through layer, like a riso print's tint. The dots sit on the fog
// itself, a grid of `dot_m` cells over the ground at the point where the ray
// came in, drifting with the `wind`, so they hold still as the camera moves
// (dots fixed to the screen swam); where cells shrink below `dot_min_px`
// pixels they fade into the flat tint they average to, so nothing shimmers. The
// scene is where the depth texture says (bodies standing in it) or the ground
// (worked out here: the dohyo's clay and floor are transparent, so they aren't
// in the depth texture, and a ray must not carry on underground). The scene's
// depth fog is applied by hand (`haze_*`).
shader_type spatial;
render_mode unshaded, cull_front, depth_draw_never, depth_test_disabled, shadows_disabled, fog_disabled, blend_mix;
#include "res://look.gdshaderinc"

uniform sampler2D field : filter_linear, repeat_disable;
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;
uniform vec2 centre = vec2(0.0);
uniform vec2 half_size = vec2(10.0);
uniform float floor_y = 0.0;
uniform float depth = 0.42;            // m: the bank's full depth on the floor
uniform float mound_depth = 0.25;      // m: ... and over the clay
uniform vec3 mound = vec3(0.0);        // the dohyo under it: top half, foot half, height (0: no mound)
uniform float min_run = 0.03;          // m of fog a ray must cross to show it
uniform float dot_m = 0.03;            // halftone cell on the ground, m
uniform float dot_min_px = 2.5;        // cells smaller than this on screen fade to a flat tint
uniform vec2 wind = vec2(0.0);         // m/s: the dots drift with it
uniform float now = 0.0;               // the replay clock
uniform float fill = 0.3;              // share of each cell a dot covers
uniform float opacity = 0.8;           // the dots'
uniform bool halftone = false;         // dots; else a flat tint of `tint` opacity
uniform float tint = 0.2;
uniform vec3 color : source_color = vec3(0.97, 0.95, 0.99);
uniform vec3 haze_color : source_color = vec3(0.9);
uniform vec3 haze = vec3(4.0, 16.0, 0.0);     // the scene fog: begin, end (m), amount

varying vec3 wpos;

void vertex() {
	wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

// the ground: the dohyo's mound (if any) on the floor
float ground(vec2 xz) {
	if (mound.z <= 0.0) {
		return floor_y;
	}
	float m = max(abs(xz.x), abs(xz.y));
	return floor_y + mound.z * (1.0 - clamp((m - mound.x) / (mound.y - mound.x), 0.0, 1.0));
}

// the field at uv, B-spline bicubic from four bilinear taps: a smooth surface
// through the texels, so the fog's edge curves instead of following the texel
// grid in stair steps (as plain linear filtering did)
float field_at(vec2 uv) {
	vec2 size = vec2(textureSize(field, 0));
	vec2 st = uv * size - 0.5;
	vec2 i = floor(st);
	vec2 f = st - i;
	vec2 f2 = f * f;
	vec2 f3 = f2 * f;
	vec2 w0 = (1.0 - 3.0 * f + 3.0 * f2 - f3) / 6.0;
	vec2 w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0;
	vec2 w2 = (1.0 + 3.0 * f + 3.0 * f2 - 3.0 * f3) / 6.0;
	vec2 w3 = f3 / 6.0;
	vec2 s0 = w0 + w1;
	vec2 s1 = w2 + w3;
	vec2 c0 = (i - 0.5 + w1 / s0) / size;
	vec2 c1 = (i + 1.5 + w3 / s1) / size;
	return mix(mix(textureLod(field, vec2(c0.x, c0.y), 0.0).r, textureLod(field, vec2(c1.x, c0.y), 0.0).r, s1.x / (s0.x + s1.x)),
		mix(textureLod(field, vec2(c0.x, c1.y), 0.0).r, textureLod(field, vec2(c1.x, c1.y), 0.0).r, s1.x / (s0.x + s1.x)),
		s1.y / (s0.y + s1.y));
}

// the fog's top over a spot; none (well under the ground) where there's hardly any
float top(vec2 xz) {
	vec2 uv = (xz - centre) / (2.0 * half_size) + 0.5;
	float f = field_at(uv);
	float g = ground(xz);
	float on_mound = mound.z > 0.0 ? clamp((g - floor_y) / mound.z, 0.0, 1.0) : 0.0;
	// (eased in from nothing at f = 0.03, so a thin edge isn't a ledge)
	return f < 0.03 ? g - 1.0 : g + (f - 0.03) / 0.97 * mix(depth, mound_depth, on_mound);
}

void fragment() {
	vec3 ro = CAMERA_POSITION_WORLD;
	vec3 rd = normalize(wpos - ro);
	vec3 c = MODEL_MATRIX[3].xyz;
	vec3 h = 0.5 * vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	vec3 inv = 1.0 / rd;
	vec3 tn = min((c - h - ro) * inv, (c + h - ro) * inv);
	float t0 = max(max(max(tn.x, tn.y), tn.z), 0.0);
	float t1 = length(wpos - ro);
	// stop where an opaque thing is (a body standing in it)
	float zd = texture(depth_tex, SCREEN_UV).r;
	vec4 view = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, zd, 1.0);
	t1 = min(t1, length(view.xyz / view.w));
	if (t1 <= t0) {
		discard;
	}
	// how far the ray runs inside before the scene or the ground: above the fog
	// (and the ground), step as far as is safe (the height above both over how
	// fast they can rise along the ray: SLOPE), so a thin layer is never
	// stepped over; inside, small even steps; stop at the ground, or once
	// there's enough to show
	const float SLOPE = 1.5;
	const float IN_STEP = 0.008;      // (fine: it only runs until min_run is crossed, and 2 cm notched the edge)
	float run = abs(rd.y) + SLOPE * length(rd.xz);
	float inside = 0.0;
	float t = t0;
	float t_in = -1.0;
	float t_out = t0;      // the last step that was still above the fog
	for (int i = 0; i < 128; i++) {
		vec3 p = ro + rd * t;
		float g = ground(p.xz);
		if (p.y < g) {
			break;
		}
		float sa = p.y - top(p.xz);
		if (sa > 0.0) {
			t_out = t;
			t += max(min(sa, p.y - g) / run, 0.004);
		} else {
			if (t_in < 0.0) {
				// find where it came in (a big step lands part way into a thin
				// sliver at the bank's edge, losing some of its run: notches)
				float lo = t_out;
				float hi = t;
				for (int k = 0; k < 5; k++) {
					float mid = 0.5 * (lo + hi);
					vec3 pm = ro + rd * mid;
					if (pm.y - top(pm.xz) > 0.0) {
						lo = mid;
					} else {
						hi = mid;
					}
				}
				t = hi;
				p = ro + rd * t;
				g = ground(p.xz);
				sa = p.y - top(p.xz);
				t_in = t;
			}
			float st = min(IN_STEP, t1 - t);
			vec3 pb = ro + rd * (t + st);
			float sb = pb.y - top(pb.xz);
			float below = pb.y - ground(pb.xz);
			// leaving the top, or meeting the ground, within the step: only
			// the part before the crossing counts
			if (below < 0.0) {
				inside += st * (p.y - g) / max((p.y - g) - below, 1e-5);
				break;
			}
			inside += sb <= 0.0 ? st : st * (-sa) / (sb - sa);
			t += st;
			if (inside >= min_run) {
				break;
			}
		}
		if (t >= t1) {
			break;
		}
	}
	// the edge anti-aliased over about a pixel (from the run's own screen slope,
	// so it stays crisp: a fixed ramp in metres blurred thin edges over many
	// pixels); a hard cut on the stepped run was saw-toothed
	float cut = 0.75 * min_run;
	float edge_k = clamp((inside - cut) / max(fwidth(inside), 1e-5) + 0.5, 0.0, 1.0);
	if (edge_k <= 0.0) {
		discard;
	}
	// one flat layer of dots, on the fog where the ray came in
	vec3 p_in = ro + rd * t_in;
	vec2 uv = (p_in.xz - wind * now) / dot_m;
	float px = max(length(fwidth(uv)), 1e-4);     // cells per pixel
	vec2 f = fract(uv) - 0.5;
	float r = sqrt(fill / PI);
	float d = length(f) - r;
	float dots = 1.0 - smoothstep(-0.7 * px, 0.7 * px, d);
	float flat_k = smoothstep(0.6, 1.0, px * dot_min_px);
	float a = (halftone ? opacity * mix(dots, fill, flat_k) : tint) * edge_k;
	if (a <= 0.002) {
		discard;
	}
	vec3 col = mix(color, haze_color, haze.z * clamp((t_in - haze.x) / max(haze.y - haze.x, 0.01), 0.0, 1.0));
	ALBEDO = col;
	ALPHA = a;
}
