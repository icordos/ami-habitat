extends RefCounted

const Garden = preload("res://garden.gd")
const Surfaces = preload("res://surfaces.gd")
const Props = preload("res://props.gd")
var styles: Dictionary = {}
var labels: Dictionary = {}
var devices: Dictionary = {}
var centers: Dictionary = {}
var wall_nodes: Array[Node3D] = []
var room_bounds: Dictionary = {}
var presence_sensors: Dictionary = {}

func build(parent: Node3D, rooms: Dictionary) -> Dictionary:
	styles = JSON.parse_string(FileAccess.get_file_as_string("res://room_styles.json"))
	labels.clear()
	devices.clear()
	centers.clear()
	wall_nodes.clear()
	room_bounds.clear()
	presence_sensors.clear()
	var clock_hands := []
	var keys: Array = rooms.keys()
	keys.sort_custom(func(a, b): return _order(a) < _order(b) if _order(a) != _order(b) else a < b)
	var w := 7.2
	for room in rooms.values():
		var wall_count := 0
		var floor_count := 0
		for entry in room.get("devices", []):
			if entry["device_type"] in Props.SENSOR_TYPES:
				continue
			elif entry["device_type"] in ["air_conditioner", "window_covering_controller", "timed_cover", "electrical_sensor", "hybrid_inverter", "solar_inverter"]:
				wall_count += 1
			else:
				floor_count += 1
		# Two furniture-free appliance strips; TV consoles need the widest pitch.
		w = maxf(w, maxf(ceil(floor_count / 2.0) * 1.8 + 1.3, wall_count * 1.4 + 1.3))
	var d := 6.4
	var hall := 1.7
	var single_room := keys.size() == 1
	var industrial: bool = rooms.values().any(func(room): return room.get("devices", []).any(func(device): return device.get("source") == "beia_lab"))
	var rows := maxi(1, ceili(keys.size() / 2.0))
	var width := w * (1 if single_room else 2) + hall
	var depth := rows * d
	var center := Vector3(-w / 2 if single_room else 0, 0, (rows - 1) * d / 2)
	var hall_center := Vector3(0, 0, center.z)
	var exterior := Garden.new()
	if industrial:
		exterior.build_industrial(parent, center, width, depth)
	else:
		exterior.build(parent, center, width, depth)
	Props.box(parent, center + Vector3(0, -0.2, 0), Vector3(width + 0.3, 0.4, depth + 0.3), Color("464e55") if industrial else Color("875442"))
	Props.solid(parent, center + Vector3(0, -0.18, 0), Vector3(width + 0.3, 0.4, depth + 0.3))
	# Close the back of the hallway while leaving the front entrance open.
	_wall(parent, Vector3(0, 0, -d / 2), Vector3(hall, 0.65, 0.17), Color("b7c0c7") if industrial else Color("e8e5da"), industrial)
	_floor(parent, hall_center, hall, depth, "tile" if industrial else "wood", Color("6b747b") if industrial else Color("c6a985"))
	for i in range(keys.size()):
		var rid: String = keys[i]
		var side := -1.0 if i % 2 == 0 else 1.0
		var row := floori(i / 2.0)
		var origin := Vector3(side * (w + hall) / 2, 0, row * d)
		centers[rid] = origin
		room_bounds[rid] = Rect2(Vector2(origin.x - w / 2, origin.z - d / 2), Vector2(w, d))
		var room := Props.group(parent, origin)
		room.name = rid
		var style := _style(rid)
		var wall := Color(style["wall"])
		_floor(room, Vector3.ZERO, w - 0.08, d - 0.06, style["floor"], Color(style["color"]))
		# Outside walls facing away from the camera retain their full height.
		if row == 0:
			var covered: bool = rooms[rid].get("devices", []).any(func(device): return device.device_type == "timed_cover")
			_window_wall(room, Vector3(0, 0, -d / 2), w, wall, covered or industrial, industrial)
		else:
			_wall(room, Vector3(0, 0, -d / 2), Vector3(w, 0.55, 0.16), wall, industrial)
		if side < 0:
			var outer := Props.group(room, Vector3(-w / 2, 0, 0), PI / 2)
			var outer_color := Color("417a7c") if style["furnishing"] == "office" else (Color("5a6872") if industrial else wall.darkened(0.13))
			_window_wall(outer, Vector3.ZERO, d, outer_color, industrial, industrial)
			if industrial:
				Props.industrial_wall_conduit(outer, d)
			else:
				Props.gallery(outer, d)
			if single_room and style["furnishing"] == "office" and floor_strip_clear(rooms[rid], w):
				Props.shelving(room, w, d)
				clock_hands.append(room.get_meta("clock_hands"))
		else:
			_wall(room, Vector3(w / 2, 0, 0), Vector3(0.17, 0.45, d), wall, industrial)
		if row == rows - 1 or i + 2 >= keys.size():
			_wall(room, Vector3(0, 0, d / 2), Vector3(w, 0.28, 0.17), wall, industrial)
		# Hall-facing partition has a real 1.25 m doorway opening.
		var jamb_color := Color("505b64") if industrial else Props.CREAM
		for z in [-1, 1]:
			_wall(room, Vector3(-side * w / 2, 0, z * (d / 4 + 0.31)), Vector3(0.17, 0.68, d / 2 - 0.625), wall, industrial)
			Props.box(room, Vector3(-side * w / 2, 0.37, z * 0.625), Vector3(0.23, 0.74, 0.07), jamb_color)
		Props.box(room, Vector3(-side * w / 2, 0.026, 0), Vector3(0.22, 0.025, 1.2), Color("707a82") if industrial else Props.WOOD)
		Props.furnish(room, style["furnishing"], Color(style["accent"]))
		if not rooms[rid].get("exact_devices", false):
			var sensor := Props.group(room, Vector3(-side * (w / 2 - 0.16), 0.81, -0.9), -side * PI / 2)
			Props.box(sensor, Vector3.ZERO, Vector3(0.25, 0.2, 0.10), Props.CREAM)
			var lens := Props.sphere(sensor, Vector3(0, -0.02, 0.055), Vector3(0.13, 0.11, 0.07), Color("c1d0c7"))
			var led := Props.box(sensor, Vector3(0, 0.067, 0.062), Vector3(0.06, 0.025, 0.018), Color("718a78"))
			var sensor_body := Props.solid(sensor, Vector3.ZERO, Vector3(0.3, 0.26, 0.18))
			sensor_body.collision_layer = 1
			sensor_body.set_meta("presence_room_id", rid)
			presence_sensors[rid] = {"root": sensor, "indicator": led, "lens": lens}
		var room_label := Label3D.new()
		room_label.visible = not single_room
		room_label.text = rid.replace("_", " ").to_upper()
		room_label.position = Vector3(0, 0.06, d / 2 - 0.53)
		room_label.rotation_degrees.x = -90
		room_label.pixel_size = 0.008
		room_label.font_size = 38
		room_label.modulate = Color("503633")
		room_label.outline_size = 0
		room_label.no_depth_test = false
		room.add_child(room_label)
		labels[rid] = room_label
		var entries: Array = rooms[rid].get("devices", [])
		_place_devices(room, entries, w, d)
		for entry in entries:
			if entry["device_type"] == "person_counter":
				presence_sensors[rid] = devices[entry["device_id"]]
	# Larger odd-room layouts fill the spare cell with a deck (or PV substation pad for industrial labs).
	if not single_room and keys.size() % 2 == 1:
		var patio := Vector3((w + hall) / 2, 0, (rows - 1) * d)
		if industrial:
			_floor(parent, patio, w, d, "tile", Color("636c73"))
			# Outdoor solar PV test rack and grid switchgear pad.
			exterior._solar_rack(parent, patio + Vector3(-0.9, 0.03, -1.2), 3, 0.0)
			exterior._solar_rack(parent, patio + Vector3(-0.9, 0.03, 1.1), 3, 0.0)
			var transformer := Props.group(parent, patio + Vector3(2.1, 0.03, 0.0))
			Props.solid(transformer, Vector3(0, 0.82, 0), Vector3(1.5, 1.64, 1.2))
			Props.box(transformer, Vector3(0, 0.78, 0), Vector3(1.42, 1.56, 1.1), Color("67727b"))
			Props.box(transformer, Vector3(0, 1.42, 0.56), Vector3(1.18, 0.12, 0.03), Color("d9a630"))
			for fx in [-0.45, -0.15, 0.15, 0.45]:
				Props.box(transformer, Vector3(fx, 0.74, 0.56), Vector3(0.14, 0.92, 0.04), Color("465058"))
			exterior._bollard(parent, patio + Vector3(2.8, 0.03, 1.6))
			exterior._bollard(parent, patio + Vector3(2.8, 0.03, -1.6))
			for bz in [-d / 2 + 0.35, d / 2 - 0.35]:
				Props.box(parent, patio + Vector3(0, 0.036, bz), Vector3(w - 0.6, 0.008, 0.08), Color("d9a630"))
		else:
			_floor(parent, patio, w, d, "wood", Color("a9997c"))
			Props.table(parent, patio, Vector2(1.7, 1.15))
			Props.chair(parent, patio + Vector3(0, 0, -0.9), Color("f0e8d1"))
			Props.chair(parent, patio + Vector3(0, 0, 0.9), Color("f0e8d1"), PI)
			Props.plant(parent, patio + Vector3(w / 2 - 0.8, 0, d / 2 - 0.8), 1.5)
			Props.plant(parent, patio + Vector3(w / 2 - 0.8, 0, -d / 2 + 0.8), 1.5)
	# Central corridor floor markings (safety stripes for industrial labs, runner rug for homes).
	if industrial:
		for sx in [-0.58, 0.58]:
			Props.box(parent, hall_center + Vector3(sx, 0.036, 0), Vector3(0.08, 0.008, maxf(1, depth - 1.2)), Color("d9a630"))
		Props.box(parent, Vector3(0, -0.108, depth - d / 2 + 0.45), Vector3(2.5, 0.2, 0.9), Color("7d868e"))
	else:
		Props.rug(parent, hall_center, Vector2(1.08, maxf(1, depth - 1.7)), Color("366971"))
		Props.box(parent, Vector3(0, -0.108, depth - d / 2 + 0.45), Vector3(2.4, 0.2, 0.85), Color("d8d1bd"))
	return {"clock_hands": clock_hands, "labels": labels, "devices": devices, "centers": centers, "center": center, "width": width, "depth": depth, "walls": wall_nodes,
		"room_bounds": room_bounds, "presence_sensors": presence_sensors,
		"spawn": Vector3(0, 0.1, depth - d / 2 - 1.2)}

func _style(id: String) -> Dictionary:
	for key in styles:
		if key != "default" and key in id.to_lower():
			return styles[key]
	return styles["default"]

func _order(id: String) -> int:
	var priorities := ["garaj", "peroni", "telemetrie", "invertoare", "solaredge", "utility", "bath", "kitchen", "dining", "living", "bed", "office"]
	for i in range(priorities.size()):
		if priorities[i] in id:
			return i
	return 20

func _floor(p: Node3D, at: Vector3, w: float, d: float, type: String, color: Color) -> void:
	Surfaces.floor_finish(p, at, Vector2(w, d), type == "tile", color)

func _wall(p: Node3D, at: Vector3, size: Vector3, color: Color, industrial := false) -> void:
	var g := Props.group(p, at)
	# Cutaway walls remain solid at full height for the resident.
	Props.solid(g, Vector3(0, 1.35, 0), Vector3(size.x, 2.7, size.z))
	Props.box(g, Vector3(0, size.y / 2, 0), size, color)
	var trim := Color("59646d") if industrial else Props.CREAM
	Props.box(g, Vector3(0, size.y + 0.025, 0), Vector3(size.x + 0.035, 0.05, size.z + 0.035), trim)
	Props.box(g, Vector3(0, 0.06, 0), Vector3(size.x + 0.025, 0.12, size.z + 0.025), trim)
	wall_nodes.append(g)

func _window_wall(p: Node3D, at: Vector3, length: float, color: Color, has_blind := false, industrial := false) -> void:
	var g := Props.group(p, at)
	var opening := 1.9
	var flank := (length - opening) / 2
	_wall(g, Vector3(-(opening + flank) / 2, 0, 0), Vector3(flank, 2.55, 0.16), color, industrial)
	_wall(g, Vector3((opening + flank) / 2, 0, 0), Vector3(flank, 2.55, 0.16), color, industrial)
	_wall(g, Vector3.ZERO, Vector3(opening, 0.85, 0.16), color, industrial)
	Props.box(g, Vector3(0, 2.41, 0), Vector3(opening, 0.28, 0.16), color)
	var glass := Props.box(g, Vector3(0, 1.56, -0.025), Vector3(opening, 1.4, 0.035), Color("9ccbdd"))
	glass.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	glass.material_override.emission_enabled = true
	glass.material_override.emission = Color("87c5d7")
	glass.material_override.emission_energy_multiplier = 0.52
	var pillar := Color("4f5a63") if industrial else Color("915634")
	var frame := Color("59646d") if industrial else Props.CREAM
	for side in [-1,1]:
		var x: float = side*(length/2 - 0.1)
		Props.box(g, Vector3(x,1.3,0.09), Vector3(0.15,2.6,0.12), pillar)
		Props.box(g, Vector3(side*(opening/2+flank/2),0.38,0.095),Vector3(flank-0.18,0.7,0.055),color.darkened(0.14))
		Props.box(g, Vector3(side*(opening/2+flank/2),0.75,0.135),Vector3(flank-0.18,0.065,0.1), frame)
	Props.box(g,Vector3(0,2.58,0),Vector3(length,0.12,0.26), Color("465058") if industrial else Color("995e39"))
	for x in [-opening / 2, 0, opening / 2]:
		Props.box(g, Vector3(x, 1.55, 0.075), Vector3(0.065, 1.48, 0.11), frame)
	for y in [0.85, 1.56, 2.28]:
		Props.box(g, Vector3(0, y, 0.075), Vector3(opening + 0.1, 0.065, 0.13), frame)
	Props.box(g, Vector3(0, 0.84, 0.16), Vector3(opening + 0.23, 0.1, 0.37), frame)
	if not has_blind:
		Props.plant(g, Vector3(0.54, 0.89, 0.16), 0.34)

func _place_devices(room: Node3D, entries: Array, w: float, d: float) -> void:
	var floor_index := 0
	var wall_index := 0
	var sensor_index := 0
	var columns := maxi(1, floori((w - 1.3) / 1.8))
	for entry in entries:
		var type: String = entry["device_type"]
		var id: String = entry["device_id"]
		var at: Vector3
		var angle := 0.0
		if type in Props.SENSOR_TYPES:
			var side := signf(room.position.x)
			at = Vector3(-side * (w / 2 - 0.36), 0.045, 1.0 + sensor_index * 0.52)
			angle = -side * PI / 2
			if id.begins_with("external_"):
				at = Vector3(side * (w / 2 + 0.7), -0.32, d / 2 + 0.9)
				angle = 0
			else:
				sensor_index += 1
		elif type == "timed_cover":
			# Lab's blind is fitted over the existing rear window, whose sill is at 0.85 m.
			at = Vector3(0, 0.86, -d / 2 + 0.18)
		elif type in ["air_conditioner", "window_covering_controller", "electrical_sensor", "hybrid_inverter", "solar_inverter"]:
			at = Vector3(-w / 2 + 0.86 + wall_index * 1.4, 1.5 if type == "air_conditioner" else 0.1, -d / 2 + 0.18)
			wall_index += 1
		else:
			var row := floori(float(floor_index) / columns)
			var col := floor_index % columns
			at = Vector3(-w / 2 + 1.0 + col * 1.8, 0.045, d / 2 - 1.08 if row == 0 else -d / 2 + 0.65)
			floor_index += 1
		devices[id] = Props.device(room, id, type, at, angle)

# Preserve the rear appliance strip in dense scenarios.
func floor_strip_clear(room: Dictionary, width: float) -> bool:
	var floor_count := 0
	for device in room.get("devices", []):
		var kind: String = device.device_type
		if kind in ["air_conditioner", "window_covering_controller", "electrical_sensor", "hybrid_inverter", "solar_inverter"]:
			return false
		if kind not in Props.SENSOR_TYPES and kind != "timed_cover":
			floor_count += 1
	return floor_count <= floori((width - 1.3) / 1.8)
