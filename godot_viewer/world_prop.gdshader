// The world map's little props (world_props.gd): flat colour from the
// MultiMesh instance (or the material's albedo), a two-tone toon split toward
// lilac on the side away from the sun (the land's hillshade sun) and paper
// grain. `sway` rocks the mesh about its base (trees in the
// breeze), each instance on its own phase.
shader_type spatial;
render_mode unshaded, cull_back;
#include "res://look.gdshaderinc"

uniform vec3 albedo : source_color = vec3(1.0);
uniform vec3 c_shade : source_color = vec3(0.74, 0.72, 0.86);
uniform vec3 sun = vec3(-0.55, 0.58, -0.6);
uniform float shade_alpha = 0.55;
uniform float t = 0.0;
uniform float sway = 0.0;        // radians of lean at most
uniform float sway_height = 1.0; // the mesh's height (lean grows with it)

varying vec3 wn;

void vertex() {
	if (sway > 0.0) {
		float ph = float(INSTANCE_ID) * 1.618;
		float k = clamp(VERTEX.y / sway_height, 0.0, 1.0);
		float lean = sway * (0.6 * sin(t * 1.3 + ph) + 0.4 * sin(t * 2.9 + ph * 2.1));
		VERTEX.x += lean * VERTEX.y * k;
		VERTEX.z += 0.5 * lean * VERTEX.y * k * cos(ph);
	}
	wn = (MODEL_MATRIX * vec4(NORMAL, 0.0)).xyz;
}

void fragment() {
	vec3 col = albedo * COLOR.rgb;
	vec3 n = normalize(wn);
	float d = dot(n, normalize(sun));
	float shade = 1.0 - smoothstep(-0.08, 0.08, d);
	col *= mix(vec3(1.0), c_shade, shade_alpha * shade);
	float g = look_noise(vec3(FRAGCOORD.xy * 0.9, 0.0));
	col *= 1.0 + (g - 0.5) * 0.05;
	ALBEDO = col;
}
