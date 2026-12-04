// Shared by gunbai.gdshader (the colour, blended) and gunbai_depth.gdshader (its depth,
// written only where the art is solid). Round the grip (`grip`, uv) the depth is pushed
// `grip_push` further away than the card is, fading out from `grip_r.x` to `grip_r.y`
// metres off the grip: held in the hand, its handle sits behind the hand's ink line (whose
// depth is near the hand's middle) rather than cutting across it, while further up it stays
// in front of the sleeve behind it.
#include "res://icon.gdshaderinc"

uniform float card_size = 0.6;            // m: the quad's side (gyoji.gd GUNBAI_SIZE)
uniform vec2 grip = vec2(0.5, 0.81);      // uv of the grip (gyoji.gd GUNBAI_GRIP)
uniform float grip_push = 0.04;           // m
uniform vec2 grip_r = vec2(0.07, 0.10);   // m: full push within x, none past y

float gunbai_depth(vec2 uv, vec3 vertex, mat4 proj) {
	float push = grip_push * (1.0 - smoothstep(grip_r.x, grip_r.y, length(uv - grip) * card_size));
	vec4 c = proj * vec4(vertex + normalize(vertex) * push, 1.0);
	return c.z / c.w;
}
