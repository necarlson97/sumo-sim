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

uniform sampler2D crowd_bones : filter_nearest, repeat_disable;
uniform float crowd_time = 0.0;        // s, replay time
uniform float crowd_fps = 30.0;        // frames per second in the texture
uniform int crowd_bone_count = 17;
uniform float crowd_frames[256];       // per row: how many frames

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

// Pose `v` / `n` (the mesh's still pose) by this instance's clip at crowd_time.
void crowd_pose(inout vec3 v, inout vec3 n, vec4 custom, float bone) {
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
}
