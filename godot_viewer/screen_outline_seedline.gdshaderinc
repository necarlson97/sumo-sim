// Bodies' ink outlines in screen space (the replay viewer's, docs/screen_outlines.md: Style.toon
// then leaves out the hull, line-through and late passes, keeping the stencil mark).
//
// What the line is, and where, is decided once per frame by compute passes
// (screen_outline_fx.gd, after the opaque pass): every outlined body pixel on the
// front side of an edge is a seed (screen_outline_seeds.comp: its edge point to a
// fraction of a pixel, from MSAA's colours, the way out across the edge, how sure
// the edge is, the line's width, depth and colour), its strength is smoothed along
// the edge (screen_outline_smooth.comp), and a jump flood gives every pixel its
// nearest inking seed (screen_outline_jfa.comp). Here a pixel's ink is the line's
// width times the seed's strength less the distance to its edge point: lines end
// round and taper where a fold dies away, and neighbouring pixels agree (each
// searching and judging on its own made line ends dither and junctions speckle).
//
// Three passes on one full-screen quad (Style.screen_outline), drawn after the
// opaque scene and the bodies' stencil marks, before the icons, in order:
// screen_outline.gdshader, off the bodies: the stencil keeps the ink off every sample
// a body covers, so the line meets the body along its MSAA edge, as the hull's did.
// screen_outline_body.gdshader (ON_BODY), on the bodies: where one stands in front
// of another (or of itself: an arm across the torso), the ink is written half a gap
// behind the front surface, so the depth test keeps it off the front's samples and
// lays it on those behind. screen_outline_depth.gdshader (ON_BODY, DEPTH_ONLY) then
// writes those pixels' depth at the front body's, so icons between the two stay
// behind the line.
//
// Which body a pixel shows comes from the normal-roughness buffer's roughness:
// toon.gdshader writes 127 - 8 * bucket - 2 * slot (in 1/127ths): bucket 0 anything
// not a body (roughness 1, as before), 1 a body's part without a line of its own
// (sagari: never ink, never makes ink), 2 + wrestler an outlined body (a 0, b 1,
// others 3), the slot (0..3) which of that body's line colours (Style.screen_tag).
//
// `debug` (--outline-debug=N): 1 the body each pixel reads (grey none, white mute,
// red a, green b, blue others); 2 the raw roughness | normals; 5 nothing drawn (the
// buffers' cost); 8 every ink pixel solid magenta; 9 the same, written nearest;
// 19 the seeds (r strength, g width / 8, b colour index / 32) and, off them, the
// field's distance to its seed / 16.

uniform float depth_gap = 0.02;      // m: the least depth step that separates two surfaces (keep in step with screen_outline_fx.gd)
uniform float gap_per_m = 0.002;     // ... plus this much per metre of distance
uniform vec3 ink : source_color = vec3(0.180, 0.184, 0.271);
uniform int debug = 0;
uniform vec4 line_colors[32];        // by body code * 4 + slot (Style.screen_tag; arrive linear)
uniform bool line_colors_set = false;
uniform float soft = 2.0;            // px over which both a line's edges fade (--outline-soft=PX; 1: anti-aliased only, the inner edge the masks')
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;
uniform sampler2D nr_tex : hint_normal_roughness_texture, filter_nearest;
uniform sampler2D screen_tex : hint_screen_texture, filter_nearest;     // the opaque scene: the bodies' colour under a soft inner edge
// the compute passes' results (screen_outline_fx.gd)
uniform sampler2D seed_a_tex : filter_nearest;     // pos.xy, u.xy
uniform sampler2D seed_b_tex : filter_nearest;     // strength (smoothed), width px, stored depth, colour index
uniform sampler2D field_tex : filter_nearest;      // the nearest inking seed's pixel, -1 none
uniform sampler2D prio_tex : filter_nearest;       // the front-first one's (screen_outline_jfa.comp)
uniform bool fx_set = false;

const float NUDGE = 0.0005;
const int CAND_R = 2;            // px: whose nearest seeds a pixel weighs (a line's width or so)

void vertex() {
	POSITION = vec4(VERTEX.xy, 1.0, 1.0);
}

// The bucket at pixel `ip`: -1 none, 0 mute, 1.. outlined.
int body_at(ivec2 ip) {
	float v = 127.0 - texelFetch(nr_tex, ip, 0).a * 127.0;     // the roughness as written (measured: no flag bit here)
	int bucket = int(floor((v + 0.5) / 8.0));
	float sub = (v - 8.0 * float(bucket)) / 2.0;
	if (bucket < 1 || bucket > 7 || abs(sub - round(sub)) > 0.2 || round(sub) > 3.0) {
		return -1;
	}
	return bucket - 1;
}

float lin_of(float z, mat4 inv_proj) {
	return -(inv_proj[2][2] * z + inv_proj[3][2]) / (inv_proj[2][3] * z + inv_proj[3][3]);
}

// The stored depth at linear depth `lin` (lin_of's inverse).
float raw_of(float lin, mat4 inv_proj) {
	return -(inv_proj[3][2] + lin * inv_proj[3][3]) / (lin * inv_proj[2][3] + inv_proj[2][2]);
}

vec3 to_linear(vec3 c) {
	return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

// The ink at pixel ip (rgb its colour, a its coverage; a < 0: none), and the seed's
// body's stored depth (`depth`) and colour index (`colour`).
vec4 ink_at(ivec2 ip, mat4 inv_proj, out float depth, out float colour, out bool on_own) {
	depth = 0.0;
	colour = 0.0;
	on_own = false;
	// the candidates: the seeds of the pixels round this one in both fields (plain
	// distance, and front first). Among those whose line covers this pixel fully, the nearest
	// surface's (its line lies on top, as the hull's did: a front wrestler's over the
	// other's outline), by depth buckets depth_gap deep, then the nearest within one (a
	// surface's seeds share a bucket: by depth alone they scattered); else the one
	// covering most (in a partly covered rim the line that covers most shows, or the
	// front line's light rim lay inside the other line)
	// far from every line (most of the screen): the nearest seed, and the front-first
	// field's, both past twice their lines' widths (by the nearest alone, a thin
	// line's seed near a wide one's outer edge ended the search there: wedges bitten
	// out of the wide line)
	vec4 f0 = texelFetch(field_tex, ip, 0);
	if (f0.x < 0.0) {
		return vec4(-1.0);
	}
	float w0 = texelFetch(seed_b_tex, ivec2(f0.xy), 0).g;
	float d0 = length(vec2(ip) - texelFetch(seed_a_tex, ivec2(f0.xy), 0).xy);
	vec4 fp = texelFetch(prio_tex, ip, 0);
	bool prio_near = fp.x >= 0.0 && length(vec2(ip) - texelFetch(seed_a_tex, ivec2(fp.xy), 0).xy)
		<= 2.0 * texelFetch(seed_b_tex, ivec2(fp.xy), 0).g + 1.0;
	if (d0 > 2.0 * w0 + 1.0 && !prio_near) {
		return vec4(-1.0);
	}
	ivec2 hi = textureSize(field_tex, 0) - 1;
	int kp = body_at(ip);
	vec4 a = vec4(0.0);
	vec4 b = vec4(0.0);
	float best = 1e20;
	float cover = 0.0;
	for (int i = 0; i < 2 * (2 * CAND_R + 1) * (2 * CAND_R + 1); i++) {
		int k = i % ((2 * CAND_R + 1) * (2 * CAND_R + 1));
		ivec2 o = ivec2(k % (2 * CAND_R + 1), k / (2 * CAND_R + 1)) - CAND_R;
		{
			ivec2 at = clamp(ip + o, ivec2(0), hi);
			vec4 f = i == k ? texelFetch(field_tex, at, 0) : texelFetch(prio_tex, at, 0);
			if (f.x < 0.0) {
				continue;
			}
			vec4 ca = texelFetch(seed_a_tex, ivec2(f.xy), 0);
			vec4 cb = texelFetch(seed_b_tex, ivec2(f.xy), 0);
			// a sure-enough edge draws its full width (by half sure); the last of a
			// dying fold narrows to nothing. Round ends past a line's last seed
			float w = cb.g * smoothstep(0.15, 0.5, cb.r);
			float d = length(vec2(ip) - ca.xy);
			// (no softer than the line is wide: a far line a pixel wide, faded over
			// more, never reached full ink and washed out to a light band)
			float sf = clamp(soft, 1.0, max(w, 1.0));
			float cv = clamp((w - d) / sf + 0.5, 0.0, 1.0);
			// soft: ink reaches soft / 2 onto the outlined surface itself (drawn in
			// front of it, `on_own`; the fade is applied after the loop); else that
			// edge is the masks', sample-sharp
			float across = dot(vec2(ip) - ca.xy, ca.zw);
			bool own = int(cb.a + 0.5) / 4 == kp;
			bool inner_fade = sf > 1.0;
			if (cv <= 0.0) {
				continue;
			}
#ifdef ON_BODY
			// the seed's own body on its inner side of the edge is the surface the line
			// outlines, never one it lies on: where it curves away at a grazing angle its
			// last pixels lie more than a gap behind the depth a pixel in, which the line
			// takes, and the depth mask let ink onto them (dark dots along the body's
			// edge). Skipped as a candidate, so another seed's line can still take the pixel
			if (own && across < -0.25 && !inner_fade) {
				continue;
			}
#endif
			float score = cv >= 1.0 ? floor(lin_of(cb.b, inv_proj) / depth_gap) * 1e4 + d
				: 1e9 - cv * 1e3 + d;
			if (score < best) {
				best = score;
				a = ca;
				b = cb;
				cover = cv;
			}
		}
	}
	if (cover <= 0.0) {
		return vec4(-3.0);
	}
	vec3 c = line_colors_set ? line_colors[int(b.a + 0.5)].rgb : ink;
	// soft (`sfi` px, no more than the line is wide): the line's inner edge blurs
	// into the outlined body as its outer edge does into what lies past it, by f, a
	// ramp centred on the edge over the chosen seed's signed distance (after the
	// choice, which goes by the outer edge alone, so the front surface's nearest
	// seed: in the choice the seed fading least always won and the fade was gone;
	// measured along each seed's own way out, whose tilt varies at a silhouette, the
	// inner edge was bumpy and flickered)
	float sfi = clamp(soft, 1.0, max(b.g * smoothstep(0.15, 0.5, b.r), 1.0));
	vec2 dc = vec2(ip) - a.xy;
	float across_c = dot(dc, a.zw);
	float f = clamp((across_c < 0.0 ? -length(dc) : length(dc)) / sfi + 0.5, 0.0, 1.0);
	bool surface = false;
#ifdef ON_BODY
	float zf = lin_of(b.b, inv_proj);
	float zh = lin_of(texelFetch(depth_tex, ip, 0).r, inv_proj);
	bool own_c = int(b.a + 0.5) / 4 == kp;
	// on the outlined surface itself: its body, and not a gap behind the edge's depth
	// (one-sided: a fold's back surface lies behind, and faded there it had holes;
	// toward a silhouette's middle the curve comes nearer, and a two-sided test lost
	// the fade there in patches)
	surface = own_c && zh - zf < depth_gap + gap_per_m * zf;
	if (sfi > 1.0 && own_c && !surface && across_c < -0.25) {
		// inside the outlined body's edge but not on its surface near the edge: a
		// smooth curve's last pixels at a grazing angle (as without soft: no ink, or
		// full ink in front of them drew a thin line a pixel or two inside the edge)
		return vec4(-3.0);
	}
	on_own = surface && sfi > 1.0 && across_c < 0.0;
#endif
	if (sfi > 1.0) {
		if (surface) {
			// ink over the outlined body's own samples, fading in
			cover = min(cover, f);
		} else if (f < 1.0) {
			// the samples on the line's side of the edge (background, or a body
			// behind) are under the line: what shows through its fading inner edge is
			// the outlined body's colour, a pixel inside the edge, not theirs (faded
			// over them, the background showed: a light strip between line and body)
			vec3 body = texelFetch(screen_tex, clamp(ivec2(round(a.xy - a.zw * 1.5)), ivec2(0),
				textureSize(screen_tex, 0) - 1), 0).rgb;
			c = mix(body, c, f);
		}
		if (cover <= 0.0) {
			return vec4(-3.0);
		}
	}
	depth = b.b;
	colour = b.a;
	return vec4(c, cover);
}

void fragment() {
	vec2 size = vec2(textureSize(depth_tex, 0));     // (VIEWPORT_SIZE read far too small here)
	ivec2 ip = ivec2(FRAGCOORD.xy);
	float here = texelFetch(depth_tex, ip, 0).r;
	DEPTH = 1.0;     // the debug views: over everything
#ifdef ON_BODY
	if (debug != 0 && debug != 1 && debug != 2 && debug != 8 && debug != 9 && debug != 19 && debug != 21) {
		discard;
	}
#endif
	if (!fx_set) {
		discard;
	} else if (debug == 21) {
		// numbers, not looks: the field's seed's strength, width / 8, distance / 8
		vec4 f = texelFetch(field_tex, ip, 0);
		if (f.x < 0.0) {
			discard;
		}
		vec4 a = texelFetch(seed_a_tex, ivec2(f.xy), 0);
		vec4 b = texelFetch(seed_b_tex, ivec2(f.xy), 0);
		ALBEDO = to_linear(vec3(b.r, b.g / 8.0, length(vec2(ip) - a.xy) / 8.0));
		ALPHA = 1.0;
	} else if (debug == 19) {
		vec4 f = texelFetch(field_tex, ip, 0);
		vec4 b = texelFetch(seed_b_tex, ip, 0);
		ALBEDO = b.g > 0.0 ? vec3(b.r, b.g / 8.0, b.a / 32.0)
			: f.x < 0.0 ? vec3(0.0) : vec3(length(vec2(ip) - texelFetch(seed_a_tex, ivec2(f.xy), 0).xy) / 16.0);
		ALPHA = 1.0;
	} else if (debug == 1 || debug == 2) {
		int kp = body_at(ip);
		vec4 nr = texelFetch(nr_tex, ip, 0);
		vec3 cols[5] = vec3[](vec3(1.0), vec3(1.0, 0.1, 0.1), vec3(0.1, 0.9, 0.1), vec3(1.0, 1.0, 0.0), vec3(0.1, 0.3, 1.0));
		ALBEDO = debug == 2 ? to_linear(FRAGCOORD.x < size.x * 0.5 ? vec3(nr.a) : nr.rgb)
			: kp < 0 ? vec3(0.3) : cols[min(kp, 4)];
		ALPHA = debug == 2 ? 1.0 : 0.85;
	} else if (debug == 5) {
		discard;
	} else {
		float edge_depth;
		float colour;
		bool on_own;
		vec4 c = ink_at(ip, INV_PROJECTION_MATRIX, edge_depth, colour, on_own);
		if (c.a <= 0.0) {
			discard;
		}
		ALBEDO = debug == 8 || debug == 9 ? vec3(1.0, 0.0, 1.0) : c.rgb;
		ALPHA = debug == 8 || debug == 9 ? 1.0 : c.a;
		// at the seed's body's depth, so icons drawn after stay behind the line if
		// they're behind that body; no nearer than what's here and NUDGE in front, so
		// the depth test passes (the resolved depth and the MSAA samples differ a
		// little at edges)
		DEPTH = debug == 9 ? 1.0 : max(edge_depth, here) * (1.0 + NUDGE);
#ifdef ON_BODY
#ifndef DEPTH_ONLY
		// on a body, the line lies on the one behind and must stay off the front's
		// samples: written half a gap behind the front surface, the depth test passes
		// it on the samples behind and drops it on the front's (a sample-sharp inner
		// edge). Where the surface behind closes in on the front one (a fold dying
		// out) the mask slides forward to the front surface, or it would reject the
		// back's own samples (dots); on the front body's own pixels it keeps the half gap
		if (debug != 9 && !on_own) {
			float zf = lin_of(edge_depth, INV_PROJECTION_MATRIX);
			float gap = depth_gap + gap_per_m * zf;
			float apart = lin_of(here, INV_PROJECTION_MATRIX) - zf;
			// the seed's body is this pixel's (its colour index is body * 4 + slot: by
			// slot, a mawashi pixel at a skin edge read as another body, the mask slid
			// onto the front and inked it)
			bool front_own = int(colour + 0.5) / 4 == body_at(ip) && abs(apart) < gap;
			float behind = front_own ? 0.5 * gap : 0.5 * gap * smoothstep(0.75 * gap, 1.5 * gap, apart);
			if (!front_own && apart > -gap) {
				// another body within a gap in front of the edge's depth (in contact,
				// as a mawashi under a belly): the line lies over it, just in front of
				// it (rejected by its depth there, it showed through in wedges)
				behind = min(behind, apart - 0.1 * gap);
			}
			DEPTH = raw_of(zf + behind, INV_PROJECTION_MATRIX);
		}
#endif
#endif
#ifdef DEPTH_ONLY
		ALBEDO = vec3(0.0);
		ALPHA = 0.0;
#endif
	}
}
