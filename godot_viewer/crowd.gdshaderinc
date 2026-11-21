// The crowd as MultiMeshes (spectator_instances.gd): each instance a spectator,
// posed in the vertex shader from a bone texture (spectator_clips.gd bones()), so
// each plays its own clip on its own clock and the CPU only sets `time`.
//
// The mesh is a seat's parts in its still pose, each vertex's bone (part) index
// in UV2.x. The texture holds, per row (a clip played from a still pose) and
// frame, every bone's skinning matrix (its pose times the inverse of its rest)
// as three RGBA texels (the matrix's rows). Per instance, INSTANCE_CUSTOM:
//   x  the clip's start (s, replay time; far ahead: the still pose)
//   y  the row
//   z  robe colour, w skin colour (8-bit r, g, b packed into one float)
//
// On top of whatever it plays, each spectator idles (crowd_idle_offset): breathes
// (UV2.y the vertex's breath weight, spectator.gd _breath_weight: shoulders, arms
// and head rise, the chest swells) and bobs its head a little, each at its own
// rate and phase from INSTANCE_ID. spectator_instances.gd idle_offset() is the
// same on the CPU (for faces): change both together.

uniform sampler2D crowd_bones : filter_nearest, repeat_disable;
// A venue's stands cut away round the camera (bleachers.gd): a bowl of `x`
// straight sections (0: no cut) whose podiums stand `y` m out; a spectator
// sitting further out than that is hidden while the camera (crowd_cam, xz)
// stands outside their section's podium plane, as the section itself is.
uniform vec2 crowd_cut = vec2(0.0);
uniform vec2 crowd_cam = vec2(0.0);
uniform float crowd_time = 0.0;        // s, replay time
uniform float crowd_fps = 30.0;        // frames per second in the texture
uniform int crowd_bone_count = 17;
uniform float crowd_frames[256];       // per row: how many frames
uniform float crowd_idle = 1.0;        // scales the idling (0: none)
uniform float crowd_breath_rise = 0.004;    // m, half a breath's rise (weight 1)
uniform float crowd_breath_swell = 0.003;   // m, half the chest's swell
uniform float crowd_breath_rate = 0.25;     // breaths a second (each 0.8 to 1.2 times it)
uniform vec2 crowd_bob = vec2(0.010, 0.006);    // m: the head's nod (forward), sway (sideways)
uniform float crowd_bob_rate = 0.15;        // their base cycles a second

vec3 crowd_unpack(float packed) {
	float v = floor(packed + 0.5);
	return vec3(floor(v / 65536.0), mod(floor(v / 256.0), 256.0), mod(v, 256.0)) / 255.0;
}

mat4 crowd_bone(int row, int frame, int bone) {
	int x = (frame * crowd_bone_count + bone) * 3;
	vec4 r0 = texelFetch(crowd_bones, ivec2(x, row), 0);
	vec4 r1 = texelFetch(crowd_bones, ivec2(x + 1, row), 0);
	vec4 r2 = texelFetch(crowd_bones, ivec2(x + 2, row), 0);
	// rows of the 3x4 matrix -> column-major mat4
	return mat4(vec4(r0.x, r1.x, r2.x, 0.0), vec4(r0.y, r1.y, r2.y, 0.0),
		vec4(r0.z, r1.z, r2.z, 0.0), vec4(r0.w, r1.w, r2.w, 1.0));
}

// One breath's phase for instance `id`: sin, -1..1.
float crowd_breath(float id) {
	float rate = crowd_breath_rate * (0.8 + 0.4 * fract(id * 0.7548777));
	return sin(TAU * (crowd_time * rate + fract(id * 0.6180340)));
}

// How far idling moves a vertex of breath weight `w` (head: the head's) for
// instance `id`, in the spectator's frame (+Z forward, +X their left).
vec3 crowd_idle_offset(float id, float w, bool head) {
	vec3 o = vec3(0.0, crowd_breath_rise * crowd_breath(id) * w, 0.0);
	if (head) {
		float r = crowd_bob_rate * (0.8 + 0.4 * fract(id * 0.4142136));
		float h1 = fract(id * 0.6180340), h2 = fract(id * 0.7548777);
		float h3 = fract(id * 0.5698403), h4 = fract(id * 0.4142136);
		float nod = 0.67 * sin(TAU * (crowd_time * r + h3)) + 0.33 * sin(TAU * (crowd_time * r * 2.31 + h1));
		float sway = 0.67 * sin(TAU * (crowd_time * r * 0.83 + h4)) + 0.33 * sin(TAU * (crowd_time * r * 1.77 + h2));
		o += vec3(sway * crowd_bob.y, -0.25 * max(nod, 0.0) * crowd_bob.x, nod * crowd_bob.x);
	}
	return o * crowd_idle;
}

// Pose `v` / `n` (the mesh's still pose) by this instance's clip at crowd_time,
// then idle it (`uv2`: the mesh's UV2, `id`: INSTANCE_ID).
// Whether the spectator sitting at `o` (world) is cut away (crowd_cut).
bool crowd_hidden(vec3 o) {
	if (crowd_cut.x < 3.0) {
		return false;
	}
	float step_a = TAU / crowd_cut.x;
	float a = round(atan(o.x, -o.z) / step_a) * step_a;
	vec2 d = vec2(sin(a), -cos(a));
	return dot(o.xz, d) > crowd_cut.y && dot(crowd_cam, d) > crowd_cut.y;
}

void crowd_pose(inout vec3 v, inout vec3 n, vec4 custom, vec2 uv2, int id) {
	float bone = uv2.x;
	int row = int(custom.y + 0.5);
	float frames = crowd_frames[row];
	float f = clamp((crowd_time - custom.x) * crowd_fps, 0.0, frames - 1.0);
	int f0 = int(floor(f));
	int f1 = min(f0 + 1, int(frames) - 1);
	float a = f - float(f0);
	int b = int(bone + 0.5);
	mat4 m = crowd_bone(row, f0, b) * (1.0 - a) + crowd_bone(row, f1, b) * a;
	v = (m * vec4(v, 1.0)).xyz;
	n = normalize(mat3(m) * n);
	float fid = float(id);
	v += crowd_idle_offset(fid, uv2.y, b == 12);
	if (b >= 13)     // the torso: the chest swells, most midway up
		v += n * crowd_breath_swell * crowd_idle * crowd_breath(fid) * sin(PI * uv2.y);
}
