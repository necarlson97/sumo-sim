extends RefCounted
## The real sky's stars for sky_stars.gdshaderinc (night_sky.gd sets them), from
## scripts/star_catalogue.py's two files in data/: stars.json (ra, dec, V magnitude,
## B-V, brightest first) becomes the star texture, one texel per star in reading order
## (`STAR_W` wide; rgb its unit equatorial direction, z the north celestial pole, x
## toward ra 0; a = round((mag + 2) * 100) + B-V packed in the fraction, (bv + 0.4) / 2.4);
## stars_index.png, an octahedral map of the equatorial sphere naming in each texel the
## two brightest stars within reach of it, is loaded as is (read raw, not imported, so
## nothing compresses it). Built once, then shared.

const STAR_W := 128

static var _tex: Array = []


## [index texture, star texture], or [] without the files.
static func textures() -> Array:
	if not _tex.is_empty():
		return _tex
	var dir := ProjectSettings.globalize_path("res://").path_join("../data").simplify_path()
	var jp := dir.path_join("stars.json")
	var ip := dir.path_join("stars_index.png")
	if not FileAccess.file_exists(jp) or not FileAccess.file_exists(ip):
		push_warning("sky_catalogue: no %s / stars_index.png (scripts/star_catalogue.py)" % jp)
		return []
	var stars: Array = JSON.parse_string(FileAccess.get_file_as_string(jp))["stars"]
	var rows := int(ceil(stars.size() / float(STAR_W)))
	var data := PackedFloat32Array()
	data.resize(STAR_W * rows * 4)
	for i in stars.size():
		var s: Array = stars[i]
		var ra := deg_to_rad(float(s[0]))
		var dec := deg_to_rad(float(s[1]))
		data[i * 4] = cos(dec) * cos(ra)
		data[i * 4 + 1] = cos(dec) * sin(ra)
		data[i * 4 + 2] = sin(dec)
		data[i * 4 + 3] = roundf((float(s[2]) + 2.0) * 100.0) + clampf((float(s[3]) + 0.4) / 2.4, 0.0, 0.999)
	var simg := Image.create_from_data(STAR_W, rows, false, Image.FORMAT_RGBAF, data.to_byte_array())
	var iimg := Image.load_from_file(ip)
	iimg.convert(Image.FORMAT_RGBA8)
	_tex = [ImageTexture.create_from_image(iimg), ImageTexture.create_from_image(simg)]
	return _tex
