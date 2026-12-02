## `-- --gpu-bench=S` (replay viewer): vsync off, a second to settle, then S
## seconds of the window's measured GPU and CPU render times; prints the mean and
## median of each and quits. Run it once per setting to compare them. The main view's
## GPU time leaves out other viewports' (the ink view's, a venue's sky): the whole
## frame's time ("frame"), the SubViewports' GPU time and primitives drawn (every
## viewport) are printed too.
extends Node

var seconds := 5.0
var _t := 0.0
var _gpu: Array[float] = []
var _cpu: Array[float] = []
var _frame: Array[float] = []
var _prims: Array[float] = []
var _sub: Array[float] = []
var _subs := []


func _ready() -> void:
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	RenderingServer.viewport_set_measure_render_time(get_viewport().get_viewport_rid(), true)


func _process(delta: float) -> void:
	_t += delta
	if _t < 1.0:
		return
	var vp := get_viewport().get_viewport_rid()
	_gpu.append(RenderingServer.viewport_get_measured_render_time_gpu(vp))
	_cpu.append(RenderingServer.viewport_get_measured_render_time_cpu(vp))
	if _subs.is_empty():
		_subs = get_tree().root.find_children("*", "SubViewport", true, false)
		for sv in _subs:
			RenderingServer.viewport_set_measure_render_time((sv as SubViewport).get_viewport_rid(), true)
	var sub := 0.0
	for sv in _subs:
		if is_instance_valid(sv):
			sub += RenderingServer.viewport_get_measured_render_time_gpu((sv as SubViewport).get_viewport_rid())
	_sub.append(sub)
	_frame.append(delta * 1000.0)
	_prims.append(Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME))
	if _t >= 1.0 + seconds:
		print("gpu-bench %s  frames %d  gpu mean %.3f ms median %.3f ms  cpu mean %.3f ms  subviewports gpu median %.3f ms (%d)  frame median %.3f ms  prims %.0f k  size %s" % [
			" ".join(OS.get_cmdline_user_args()), _gpu.size(), _mean(_gpu), _median(_gpu), _mean(_cpu),
			_median(_sub), _subs.size(), _median(_frame), _median(_prims) / 1000.0, get_viewport().get_visible_rect().size])
		get_tree().quit()


func _mean(a: Array[float]) -> float:
	var s := 0.0
	for v in a:
		s += v
	return s / maxf(a.size(), 1)


func _median(a: Array[float]) -> float:
	var b := a.duplicate()
	b.sort()
	return b[b.size() / 2] if b.size() > 0 else 0.0
