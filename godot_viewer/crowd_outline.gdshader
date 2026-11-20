// outline.gdshader's ink hull for the crowd's MultiMeshes, posed by
// crowd.gdshaderinc; its colour from the instance's (as Style.toon: the colour
// darkened, toward the ink).
shader_type spatial;
render_mode unshaded, cull_front, shadows_disabled;
#include "res://crowd.gdshaderinc"

uniform int part = 1;
uniform vec3 ink : source_color = vec3(0.18, 0.184, 0.27);
uniform float width = 0.007;

varying vec3 tint;

void vertex() {
	crowd_pose(VERTEX, NORMAL, INSTANCE_CUSTOM, UV2, INSTANCE_ID);
	VERTEX += NORMAL * width;
	tint = crowd_unpack(part == 0 ? INSTANCE_CUSTOM.w : INSTANCE_CUSTOM.z);
}

void fragment() {
	ALBEDO = mix(pow(tint * 0.45, vec3(2.2)), ink, 0.4);
}
