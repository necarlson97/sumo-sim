// Event icons painted flat on the floor (a PlaneMesh): depth tested like the
// clay they lie on, so wrestlers stand in front of them.
shader_type spatial;
render_mode unshaded, cull_disabled, shadows_disabled;
#include "res://icon.gdshaderinc"

void fragment() {
	icon_fragment(UV, ALBEDO, ALPHA);
}
