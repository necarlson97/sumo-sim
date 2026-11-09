// Full-screen paper texture laid over the 3D view (under the UI): a faint
// fixed grain plus a soft vignette, like a print.
shader_type canvas_item;
#include "res://look.gdshaderinc"

uniform float grain = 0.014;
uniform float vignette = 0.07;
uniform vec3 vignette_color : source_color = vec3(0.55, 0.52, 0.66);

void fragment() {
	vec2 px = FRAGCOORD.xy;
	float n = look_noise(vec3(px * 0.9, 0.0));
	float v = smoothstep(0.45, 0.95, length(SCREEN_UV - 0.5) * 1.4);
	// mostly darkening specks, a few lightening ones
	COLOR = n > 0.5 ? vec4(vec3(1.0), (n - 0.5) * grain) : vec4(vignette_color * 0.5, (0.5 - n) * grain * 2.0);
	COLOR = mix(COLOR, vec4(vignette_color, 1.0), v * vignette);
	COLOR.a = max(COLOR.a, v * vignette);
}
