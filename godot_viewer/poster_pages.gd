extends Node
## The league's posters as textures, for anything that shows them in the world
## (the kenshō parade's scrolls): each drawn once off screen, mipmapped, and
## handed over by `made`. Add this node, then `make(kind)` for each.
##
##   "map"      the world map's print (world_map.tscn embedded, --paper) at the
##              moment the rides have all filled in, before the zoom
##   "banzuke"  the English text banzuke (text_banzuke.gd)
##   "kanji"    the kanji text banzuke
##   "picture"  the picture banzuke (picture_banzuke.gd, English)
##   "crowd"    the ukiyo-e crowd banzuke, runs/ukiyoe/crowd/<pose>/crowd.png
##              (scripts\ukiyoe_crowd.py); null if none has been made
##   "portrait" the ukiyo-e portrait (ukiyoe_portrait.gd) of the top of the order
##
## Embedded copies never show scrolls of their own, so nothing nests.

signal made(kind: String, texture: Texture2D)

const KINDS := ["map", "banzuke", "kanji", "picture", "crowd", "portrait"]
const TextBanzuke = preload("res://text_banzuke.gd")
const PictureBanzuke = preload("res://picture_banzuke.gd")
const BanzukeData = preload("res://banzuke_data.gd")
const Style = preload("res://style.gd")


## Whether `kind` can be made here (the crowd print is a file that may not exist).
static func available(kind: String) -> bool:
	return kind != "crowd" or crowd_path() != ""


static func crowd_path() -> String:
	var root := ProjectSettings.globalize_path("res://").path_join("../runs/ukiyoe/crowd").simplify_path()
	var poses := Array(DirAccess.get_directories_at(root))
	poses.sort()
	if poses.has("salt"):
		poses.erase("salt")
		poses.push_front("salt")
	for pose in poses:
		var f: String = root.path_join(pose).path_join("crowd.png")
		if FileAccess.file_exists(f):
			return f
	return ""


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
			var vp := _viewport(Vector2i(1600, 900))
			var m = load("res://world_map.tscn").instantiate()
			m.embedded = true
			m.show_args = PackedStringArray(["--paper"])
			vp.add_child(m)
			await RenderingServer.frame_post_draw
			if m.overlay:
				m.set_show_time(maxf(m.zoom_at() - 0.3, 0.0))
			tex = await _grab(vp, 8)
			vp.queue_free()
		"crowd":
			var path := crowd_path()
			var img := Image.load_from_file(path) if path != "" else null
			if img:
				img.generate_mipmaps()
				tex = ImageTexture.create_from_image(img)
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
