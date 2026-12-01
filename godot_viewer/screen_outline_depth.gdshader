// Bodies' outlines in screen space: after the on-body pass, its pixels' depth set to
// the front body's (no colour), so icons between two bodies stay behind the line
// drawn on the one behind: screen_outline.gdshaderinc.
shader_type spatial;
render_mode unshaded, cull_disabled, depth_draw_always, shadows_disabled, fog_disabled;

#define ON_BODY
#define DEPTH_ONLY
#include "res://screen_outline.gdshaderinc"
