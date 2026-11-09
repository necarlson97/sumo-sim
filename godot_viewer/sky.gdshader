// A soft vertical gradient behind everything: warm near the horizon, cool above.
shader_type sky;

uniform vec3 horizon : source_color = vec3(0.95, 0.93, 0.90);
uniform vec3 top : source_color = vec3(0.86, 0.88, 0.95);

void sky() {
	COLOR = mix(horizon, top, smoothstep(-0.02, 0.5, EYEDIR.y));
}
