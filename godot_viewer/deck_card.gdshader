shader_type canvas_item;
// A kimarite deck card's art (kimarite_deck.gd): deck_masks.gd's two coverage masks laid
// in flat colours, ink where the figures meet each other or the ground.
//   mask_a  R winner skin    G winner mawashi   B loser skin
//   mask_b  R loser mawashi  G the mound's clay B the straw bales
// The rest of each pixel (1 - their sum) is the card's ground, c_bg.

uniform sampler2D mask_a : filter_linear_mipmap;
uniform sampler2D mask_b : filter_linear_mipmap;
uniform vec3 c_ws : source_color = vec3(1.0, 0.7, 0.6);
uniform vec3 c_wm : source_color = vec3(0.4, 0.6, 0.9);
uniform vec3 c_ls : source_color = vec3(0.6, 0.6, 1.0);
uniform vec3 c_lm : source_color = vec3(1.0, 0.8, 0.5);
uniform vec3 c_clay : source_color = vec3(0.9, 0.82, 0.72);
uniform vec3 c_straw : source_color = vec3(1.0, 0.88, 0.55);
uniform vec3 c_bg : source_color = vec3(0.98, 0.97, 0.95);
uniform vec3 c_ink : source_color = vec3(0.18, 0.18, 0.27);
uniform float ink = 0.9;           // the lines' opacity
uniform float line_px = 1.0;       // the lines' half width, screen px
uniform float wash = 0.0;          // 0 the colours, 1 their greys (an undiscovered card)
uniform float fade = 1.0;          // the art's opacity over the card

// figure classes and the ground as one: the lines' weights
void weights(vec2 uv, out vec4 fig, out float ground, out vec3 gnd) {
	vec3 a = texture(mask_a, uv).rgb;
	vec3 b = texture(mask_b, uv).rgb;
	float s = a.r + a.g + a.b + b.r + b.g + b.b;
	float k = s > 1.0 ? 1.0 / s : 1.0;    // (anti-aliasing rounding can push the sum past 1)
	fig = vec4(a.r, a.g, a.b, b.r) * k;
	gnd = vec3(b.g, b.b, max(0.0, 1.0 - s)) * k;
	ground = gnd.x + gnd.y + gnd.z;
}

float diff(vec2 p, vec2 q) {
	vec4 f1; float g1; vec3 n1;
	vec4 f2; float g2; vec3 n2;
	weights(p, f1, g1, n1);
	weights(q, f2, g2, n2);
	vec4 d = abs(f1 - f2);
	return 0.5 * (d.x + d.y + d.z + d.w + abs(g1 - g2));
}

void fragment() {
	vec4 fig; float ground; vec3 gnd;
	weights(UV, fig, ground, gnd);
	vec3 col = fig.x * c_ws + fig.y * c_wm + fig.z * c_ls + fig.w * c_lm
		+ gnd.x * c_clay + gnd.y * c_straw + gnd.z * c_bg;
	vec2 px = fwidth(UV) * line_px;
	float e = max(diff(UV - vec2(px.x, 0.0), UV + vec2(px.x, 0.0)), diff(UV - vec2(0.0, px.y), UV + vec2(0.0, px.y)));
	e = max(e, max(diff(UV - px, UV + px), diff(UV + vec2(px.x, -px.y), UV + vec2(-px.x, px.y))) * 0.85);
	col = mix(col, c_ink, smoothstep(0.3, 0.7, e) * ink);
	float l = dot(col, vec3(0.2126, 0.7152, 0.0722));
	col = mix(col, vec3(l), wash);
	COLOR = vec4(col, fade);
}
