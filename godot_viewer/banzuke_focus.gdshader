shader_type canvas_item;
// The dohyo-iri's banzuke card: the sheet a little darkened, except a lit
// rounded box (`focus`, in UV: x, y, w, h) over the wrestler in focus.

uniform vec4 focus = vec4(0.0, 0.0, 1.0, 1.0);
uniform float dim = 0.26;           // how much the sheet outside the box darkens
uniform float lift = 0.1;          // how much the box itself brightens
uniform float radius = 0.012;       // corner radius (UV of the width)
uniform float feather = 0.01;       // soft edge (UV of the width)
uniform vec4 shade : source_color = vec4(0.18, 0.18, 0.27, 1.0);
uniform float aspect = 0.75;        // width / height of the sheet
uniform vec4 ring : source_color = vec4(1.0, 0.54, 0.42, 1.0);   // the box's edge, in the wrestler's hue
uniform float ring_width = 0.006;   // UV of the width

void fragment() {
	vec4 c = texture(TEXTURE, UV);
	// box distance in width units, so corners stay round on a tall sheet
	vec2 p = UV * vec2(1.0, 1.0 / aspect);
	vec2 lo = focus.xy * vec2(1.0, 1.0 / aspect);
	vec2 half_size = focus.zw * vec2(1.0, 1.0 / aspect) * 0.5;
	vec2 q = abs(p - (lo + half_size)) - half_size + radius;
	float d = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - radius;
	float inside = 1.0 - smoothstep(-feather, feather, d);
	vec3 dark = mix(c.rgb, c.rgb * shade.rgb * 1.6, dim);
	vec3 lit = mix(c.rgb, vec3(1.0), lift);
	float edge = 1.0 - smoothstep(ring_width * 0.5, ring_width * 0.5 + feather * 0.4, abs(d));
	COLOR = vec4(mix(mix(dark, lit, inside), ring.rgb, edge * ring.a), c.a);
}
