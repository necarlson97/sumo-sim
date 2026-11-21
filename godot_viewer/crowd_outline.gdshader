// outline.gdshader's ink hull for the crowd's MultiMeshes, posed by
// crowd.gdshaderinc; its colour the instance's skin with its HSV value moved
// by `value_up` (capped at 1), on both the skin and the robe parts.
shader_type spatial;
render_mode unshaded, cull_front, shadows_disabled;
#include "res://crowd.gdshaderinc"

uniform int part = 1;
uniform vec3 ink : source_color = vec3(0.18, 0.184, 0.27);
uniform float width = 0.007;
uniform float value_up = -0.05;        // added to the skin's HSV value (negative: darker)

varying vec3 tint;

void vertex() {
	crowd_pose(VERTEX, NORMAL, INSTANCE_CUSTOM, UV2, INSTANCE_ID);
	VERTEX += NORMAL * width;
	tint = crowd_unpack(INSTANCE_CUSTOM.w);
	if (crowd_hidden(MODEL_MATRIX[3].xyz)) {
		VERTEX = vec3(0.0);
	}
}

// HSV value up by k: scaling rgb by the new value over the old keeps hue and saturation.
vec3 value_raised(vec3 c, float k) {
	float v = max(max(c.r, c.g), c.b);
	return v > 0.0 ? c * (min(v + k, 1.0) / v) : vec3(k);
}

void fragment() {
	ALBEDO = pow(value_raised(tint, value_up), vec3(2.2));     // packed as sRGB
}
