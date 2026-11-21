// Where moss is painted on stone (stone.gdshader; venues/parts/moss.gd's carpets,
// moss_shell.gdshader, take over from it everywhere but the mortar). World space,
// so a wall, the step above it and a tōrō's roof share one set of patches.
//
// A surface takes moss where moss_score() > 1: its cover (how far it faces up,
// past `moss_up`, or how close it is to the floor, `moss_creep`, on any face, and
// at least `moss_side` anywhere)
// times patch noise plus `moss_amount`. Joints between cobbles add `moss_joint`.

uniform float moss_amount = 0.5;     // 0: bare .. 1: almost everything facing up
uniform float moss_scale = 1.4;      // 1/m: the patches' noise
uniform float moss_up = 0.55;        // normal.y where moss starts to hold
uniform float moss_creep = 0.3;      // m up from the floor moss climbs any face
uniform float moss_floor = -0.5;     // the floor's height (world y)
uniform float moss_side = 0.0;       // cover every face has however it faces (the mortar between stones: most of it)

float moss_score(vec3 p, vec3 n, float joint) {
	float up = smoothstep(moss_up - 0.2, moss_up + 0.2, n.y);
	float creep = 1.0 - smoothstep(0.0, moss_creep, p.y - moss_floor);
	float cover = max(max(up, creep * 0.85), moss_side);
	vec3 q = p * moss_scale;
	float nz = look_noise(q) * 0.65 + look_noise(q * 2.7 + vec3(11.0)) * 0.35;
	return cover * (nz + moss_amount) + joint;
}
