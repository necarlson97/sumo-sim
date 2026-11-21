// Draws the Turing state (turing_step.gdshader) as two flat colours with a
// crisp, antialiased edge at u = 0. The state is low-res and filtered, so the
// zero contour comes out as smooth curves at any window size.
shader_type canvas_item;

uniform sampler2D state : filter_linear, repeat_enable;
uniform vec4 ink : source_color = vec4(0.18, 0.184, 0.27, 1.0);
uniform vec4 paper : source_color = vec4(0.984, 0.973, 0.953, 1.0);
uniform float threshold = 0.0;

void fragment() {
	float u = texture(state, UV).r * 2.0 - 1.0 - threshold;
	float w = max(fwidth(u), 1e-4) * 0.75;
	COLOR = mix(paper, ink, smoothstep(-w, w, u));
}
