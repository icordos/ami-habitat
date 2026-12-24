extends SceneTree
## Offline geometry checks, including room types absent from the default episode.
const Builder = preload("res://house_builder.gd")

func _initialize() -> void:
	_run.call_deferred()

func _run() -> void:
	var holder := Node3D.new()
	root.add_child(holder)
	var types: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://device_catalog.json"))
	var rooms: Dictionary = {}
	var names := ["bedroom", "office", "kitchen", "bathroom", "utility_room", "dining_room", "living_room"]
	for name in names:
		rooms[name] = {"devices": []}
	var index := 0
	for type in types:
		rooms[names[index % names.size()]]["devices"].append({"device_id": "test_" + type, "device_type": type})
		index += 1
	var result: Dictionary = Builder.new().build(holder, rooms)
	if not _check(result, types.size(), rooms.size()):
		return
	for child in holder.get_children():
		holder.remove_child(child)
		child.queue_free()
	rooms = {"dense_room": {"devices": []}, "wall_devices": {"devices": []}}
	for i in range(30):
		rooms["dense_room"]["devices"].append({"device_id": "tv_%d" % i, "device_type": "tv"})
	for i in range(14):
		rooms["wall_devices"]["devices"].append({"device_id": "ac_%d" % i, "device_type": "air_conditioner"})
	result = Builder.new().build(holder, rooms)
	if not _check(result, 44, 2):
		return
	var half_room_width: float = (float(result["width"]) - 1.7) / 4.0
	for visual in result["devices"].values():
		var pos: Vector3 = visual["root"].position
		if absf(pos.x) + visual["size"].x / 2 > half_room_width:
			_fail("Dense scenario device escaped its room")
			return
		for other in result["devices"].values():
			if visual == other or visual["root"].get_parent() != other["root"].get_parent():
				continue
			var a: AABB = AABB(pos, visual["size"])
			var b: AABB = AABB(other["root"].position, other["size"])
			if a.intersects(b):
				_fail("Dense scenario device models overlap")
				return
	# Verify BEIA industrial layout builds cleanly with all 5 spaces and exact equipment.
	for child in holder.get_children():
		holder.remove_child(child)
		child.queue_free()
	var beia_rooms := {
		"garaj": {"exact_devices": true, "devices": [
			{"device_id": "blue_air_garage", "device_type": "air_purifier", "source": "beia_lab"},
			{"device_id": "lg_garaj_hvac", "device_type": "air_conditioner", "source": "beia_lab"},
			{"device_id": "actuator_geam_2", "device_type": "timed_cover", "source": "beia_lab"},
			{"device_id": "weather_station_70_ee_50_2e_da_88", "device_type": "weather_station", "source": "beia_lab"},
			{"device_id": "optix_lg", "device_type": "multisensor", "source": "beia_lab"},
			{"device_id": "priza_inteligenta_fibaro", "device_type": "smart_plug", "source": "beia_lab"},
			{"device_id": "broadlink_rm4_pro_garaj", "device_type": "ir_blaster", "source": "beia_lab"},
			{"device_id": "rfbridge433", "device_type": "radio_bridge", "source": "beia_lab"},
			{"device_id": "homematic_ccu3", "device_type": "hub", "source": "beia_lab"},
			{"device_id": "camera_termica_1", "device_type": "thermal_camera", "source": "beia_lab"},
			{"device_id": "camera_termica_2", "device_type": "thermal_camera", "source": "beia_lab"},
			{"device_id": "televizor_samsung_qe75q800tatxxh", "device_type": "tv", "source": "beia_lab"},
		]},
		"peroni_22": {"exact_devices": true, "devices": [
			{"device_id": "deschidere_inchidere_geam_telecontact", "device_type": "timed_cover", "source": "beia_lab"},
			{"device_id": "flood_sensor_1", "device_type": "flood_sensor", "source": "beia_lab"},
			{"device_id": "flood_sensor_2", "device_type": "flood_sensor", "source": "beia_lab"},
			{"device_id": "flood_sensor_3", "device_type": "flood_sensor", "source": "beia_lab"},
			{"device_id": "flood_sensor_4", "device_type": "flood_sensor", "source": "beia_lab"},
			{"device_id": "flood_sensor_6", "device_type": "flood_sensor", "source": "beia_lab"},
		]},
		"telemetrie": {"exact_devices": true, "devices": [
			{"device_id": "smart_plug_0001dbe9a623ca", "device_type": "smart_plug", "source": "beia_lab"},
		]},
		"invertoare": {"exact_devices": true, "devices": [
			{"device_id": "solarassistant_effekta", "device_type": "hybrid_inverter", "source": "beia_lab"},
		]},
		"solaredge": {"exact_devices": true, "devices": [
			{"device_id": "solaredge_i4", "device_type": "solar_inverter", "source": "beia_lab"},
			{"device_id": "solaredge_i4_m1", "device_type": "electrical_sensor", "source": "beia_lab"},
		]},
	}
	result = Builder.new().build(holder, beia_rooms)
	if not _check(result, 22, 5):
		return
	print("AMI_HABITAT_HOUSE_OK: %d device types, 7 room styles, BEIA industrial layout" % types.size())
	quit(0)

func _check(result: Dictionary, count: int, room_count: int) -> bool:
	if result["devices"].size() != count or result["labels"].size() != room_count:
		_fail("House generation lost room or device identities")
		return false
	for id in result["devices"]:
		var model: Node3D = result["devices"][id]["root"]
		if model.get_child_count() < 3:
			_fail("Device model missing geometry")
			return false
	return true

func _fail(message: String) -> void:
	push_error(message)
	quit(1)
