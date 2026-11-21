// Ground-hugging smoke's trails (venues/parts/smoke_trails.gd): one ribbon per
// particle, a MultiMesh instance each (INSTANCE_ID is the particle), drawn from
// the trail texture the compute step (smoke_trails.glsl) writes: row K is the
// particle's live position, rows 0..K-1 a ring of its past ones, the newest at
// `head` - 1; each sample's w is the particle's wrap count. Each segment is
// its own quad (UV.x: the vertex's sample, 0 newest; UV.y: the side; UV2.x:
// the segment), so one across a wrap's jump is left out and the old trail ages
// out where it was. Each vertex goes to its sample, out sideways to the camera by half `width`: an even,
// camera-facing band. Flat, unshaded, one translucent colour; the stencil lets
// every pixel be tinted once, so crossing trails merge into one even tone
// rather than piling up darker. `halftone`: instead of see-through colour, a
// screen of solid dots (`dot_px`) whose area is the colour's alpha. The end
// slides smoothly (`phase`) and tapers over `tail_share` of the trail: shrinks
// to a point (`tail` 1), or fades (2; a fading end can leave a seam where it
// crosses another trail, the stencil having let the faint one tint the pixel).
// Out of the way, as drifting_ash's flakes: trails near the camera fade out
// (`near_fade`) unless they're out at the screen's edge (`clear_middle`).
// Heads are rounded (the live one's and an orphaned trail's, cut off by a
// wrap or a start-over): the segment reaches half a width past the head and
// the fragments outside a half-disc round it are discarded.
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_never, shadows_disabled, blend_mix, world_vertex_coords;
stencil_mode read, write, compare_not_equal, 77;

uniform sampler2D trail : filter_nearest;
uniform int head = 0;           // trail rows written so far
uniform int rows = 32;          // K
uniform float width = 0.02;     // m
uniform vec4 color : source_color = vec4(0.93, 0.89, 0.97, 0.3);
uniform float phase = 0.0;      // the share of a row's time since the newest was written
uniform int tail = 1;           // 0 none, 1 shrink to a point, 2 fade out
uniform float tail_share = 0.3; // of the trail's length
uniform vec2 near_fade = vec2(1.5, 4.0);       // m from the camera: gone .. whole
uniform vec2 clear_middle = vec2(0.55, 0.85);  // screen radius (0 middle, 1 the edge's middle): faded .. kept
uniform bool halftone = false;
uniform float dot_px = 4.0;

vec4 sample_at(int pid, int k) {
	// k = 0: live; k >= 1: the ring, newest first. w: the particle's wrap count then
	int row = k == 0 ? rows : int(mod(float(head - k), float(rows)));
	if (k > 0 && head - k < 0) {
		row = rows;     // (not written yet: the trail is still growing)
	}
	return texelFetch(trail, ivec2(pid, row), 0);
}

varying float fade;
varying float cap_a;     // m ahead of the head's position (> 0: the cap), else far behind
varying float cap_s;     // m off the trail's middle
varying float cap_r;     // m: the cap's radius (half the head's width)

void vertex() {
	int pid = INSTANCE_ID;
	int k = int(UV.x + 0.5);         // this vertex's sample
	int seg = int(UV2.x + 0.5);      // its segment: samples seg .. seg + 1
	float side = UV.y * 2.0 - 1.0;
	vec4 s = sample_at(pid, k);
	vec3 p = s.xyz;
	// the end slides smoothly between the last two samples, so the trail keeps
	// one length instead of losing a sample at a time (the jitter)
	vec4 s_last = sample_at(pid, rows - 1);
	if (k == rows && s_last.w == s.w) {
		p = mix(s_last.xyz, p, 1.0 - phase);
	}
	// a segment across a wrap (its ends from either side of the jump) isn't drawn
	bool cut = sample_at(pid, seg).w != sample_at(pid, seg + 1).w;
	// its age along the trail, 0 at the head .. 1 at the end
	float age = k == 0 ? 0.0 : (k == rows ? 1.0 : (float(k - 1) + phase) / float(rows - 1));
	float end = clamp((1.0 - age) / max(tail_share, 1e-3), 0.0, 1.0);
	float w = cut ? 0.0 : (tail == 1 ? end : 1.0);
	fade = tail == 2 ? end : 1.0;
	vec4 vp = VIEW_MATRIX * vec4(p, 1.0);
	vec4 clip = PROJECTION_MATRIX * vp;
	float near = 1.0 - smoothstep(near_fade.x, near_fade.y, -vp.z);
	float middle = 1.0 - smoothstep(clear_middle.x, clear_middle.y, length(clip.xy / max(clip.w, 1e-4)));
	fade *= 1.0 - near * middle;
	// along the trail here, from neighbours on the same side of any wrap
	vec4 sn = sample_at(pid, max(k - 1, 0));
	vec4 so = sample_at(pid, min(k + 1, rows));
	vec3 tang = (sn.w == s.w ? sn.xyz : p) - (so.w == s.w ? so.xyz : p);
	if (dot(tang, tang) < 1e-10) {
		tang = vec3(1.0, 0.0, 0.0) * 1e-3;
	}
	vec3 cam = INV_VIEW_MATRIX[3].xyz;
	vec3 across = cross(normalize(tang), normalize(cam - p));
	float al = length(across);
	across = al > 1e-5 ? across / al : vec3(0.0, 1.0, 0.0);
	VERTEX = p + across * side * width * 0.5 * w;
	// the rounded head: a segment whose newer end is a trail's head (the live
	// one's, or an orphaned trail's, left behind by a wrap or a start-over)
	// reaches half a width on past it, cut to a half-disc in fragment()
	cap_s = side * width * 0.5 * w;
	cap_r = 0.0;
	cap_a = -1e3;
	bool headed = !cut && (seg == 0 || sample_at(pid, seg - 1).w != sample_at(pid, seg).w);
	if (headed) {
		float hage = seg == 0 ? 0.0 : (float(seg - 1) + phase) / float(rows - 1);
		float hw = width * 0.5 * (tail == 1 ? clamp((1.0 - hage) / max(tail_share, 1e-3), 0.0, 1.0) : 1.0);
		cap_r = hw;
		if (k == seg) {
			VERTEX += normalize(tang) * hw;
			cap_a = hw;
		} else {
			cap_a = -length(p - sample_at(pid, seg).xyz);
		}
	}
}

void fragment() {
	if (fade < 0.01 || (cap_a > 0.0 && cap_a * cap_a + cap_s * cap_s > cap_r * cap_r)) {
		discard;
	}
	ALBEDO = color.rgb;
	if (halftone) {
		vec2 f = fract(FRAGCOORD.xy / dot_px) - 0.5;
		float r = sqrt(color.a * fade / PI);
		if (length(f) > r) {
			discard;
		}
		ALPHA = 1.0;
	} else {
		ALPHA = color.a * fade;
	}
}
