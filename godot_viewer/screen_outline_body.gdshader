// Bodies' outlines in screen space, on the bodies (one in front of another, or of
// itself): screen_outline.gdshaderinc.
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_always, shadows_disabled, fog_disabled;

#define ON_BODY
#include "res://screen_outline.gdshaderinc"
