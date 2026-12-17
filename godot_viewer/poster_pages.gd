extends Node
## The league's posters as textures, for anything that shows them in the world
## (the kenshō parade's scrolls): each drawn once off screen, mipmapped, and
## handed over by `made`. Add this node, then `make(kind)` for each.
##
##   "map"      the world map's print, borderless and square (world_map.tscn
##              embedded, --paper --borderless) at the moment the rides have all
##              filled in, before the zoom
##   "banzuke"  the English text banzuke (text_banzuke.gd)
##   "kanji"    the kanji text banzuke
##   "picture"  the picture banzuke (picture_banzuke.gd, English)
##   "crowd"    the ukiyo-e crowd banzuke (ukiyoe_crowd.gd); needs the portraits'
##              pictures (scripts\ukiyoe.py --export)
##   "portrait" the ukiyo-e portrait (ukiyoe_portrait.gd) of the top of the order
##
## Embedded copies never show scrolls of their own, so nothing nests.

signal made(kind: String, texture: Texture2D)

const KINDS := ["map", "banzuke", "kanji", "picture", "crowd", "portrait"]
const TextBanzuke = preload("res://text_banzuke.gd")
const PictureBanzuke = preload("res://picture_banzuke.gd")
const BanzukeData = preload("res://banzuke_data.gd")
const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")


## Whether `kind` can be made here (the crowd needs the portraits' exported pictures).
static func available(kind: String) -> bool:
	return kind != "crowd" or FileAccess.file_exists(Roster.dir().path_join("ukiyoe/meta.json"))


static func top_wrestler() -> String:
	var e := BanzukeData.entries()
	return str(e[0].get("id", "")) if not e.is_empty() else ""


func make(kind: String) -> void:
	var tex: Texture2D = null
	match kind:
		"banzuke", "kanji":
			var b := TextBanzuke.new()
			b.embedded = true
			b.english = kind == "banzuke"
			b.page_size = Vector2i(1200, 1600)
			add_child(b)
			await b.drawn
			tex = b.texture
			b.queue_free()
		"picture":
			var p := PictureBanzuke.new()
			p.embedded = true
			p.page_size = Vector2i(1200, 1600)
			add_child(p)
			tex = await _grab(p.vp, 10)
			p.queue_free()
		"map":
			var vp := _viewport(Vector2i(1400, 1400))
			var m = load("res://world_map.tscn").instantiate()
			m.embedded = true
			m.show_args = PackedStringArray(["--paper", "--borderless"])
			vp.add_child(m)
			await RenderingServer.frame_post_draw
			if m.overlay:
				m.set_show_time(maxf(m.zoom_at() - 0.3, 0.0))
			tex = await _grab(vp, 8)
			vp.queue_free()
		"crowd":
			var c = load("res://ukiyoe_crowd.gd").new()
			c.embedded = true
			add_child(c)
			tex = await _grab(c.vp, 6)
			c.queue_free()
		"portrait":
			var Portrait = load("res://ukiyoe_portrait.gd")
			var vp := _viewport(Vector2i(Portrait.CARD * 2.0))
			var holder := Control.new()
			holder.scale = Vector2(2, 2)
			vp.add_child(holder)
			var pt = Portrait.new()
			holder.add_child(pt)
			pt.setup(top_wrestler())
			tex = await _grab(vp, 8)
			vp.queue_free()
	made.emit(kind, tex)


func _viewport(px: Vector2i) -> SubViewport:
	var vp := SubViewport.new()
	vp.size = px
	vp.own_world_3d = true
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(vp)
	return vp


func _grab(vp: SubViewport, frames: int) -> Texture2D:
	for i in frames:
		await RenderingServer.frame_post_draw
	var img := vp.get_texture().get_image()
	img.generate_mipmaps()
	return ImageTexture.create_from_image(img)
