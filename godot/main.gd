extends Node3D

const HouseBuilder = preload("res://house_builder.gd")
const Props = preload("res://props.gd")
const Resident = preload("res://resident.gd")
const Dashboard = preload("res://dashboard.gd")
const Interaction = preload("res://interaction.gd")

var lighting := preload("res://lighting.gd").new()
var base_url := "http://127.0.0.1:8088"
var world := Node3D.new()
var camera := Camera3D.new()
var picker := OptionButton.new()
var status := Label.new()
var query := Label.new()
var inspect := RichTextLabel.new()
var request := HTTPRequest.new()
var busy := false
var revision := -1
var selected_device := ""
var room_labels: Dictionary = {}
var device_meshes: Dictionary = {}
var device_buttons: Dictionary = {}
var device_list := VBoxContainer.new()
var load_button := Button.new()
var refresh_button := Button.new()
var last_state: Dictionary = {}
var device_names: Dictionary = {}
var device_visuals: Dictionary = {}
var overview := Label.new()
var detail_title := Label.new()
var selection_marker: Node3D
var house_center := Vector3.ZERO
var yaw := 36.0
var raw_attributes := false
var pending_click := Vector2(-1, -1)
var shell: Dictionary = {}
var resident: Resident
var presence_request := HTTPRequest.new()
var actor_id := ""
var presence_busy := false
var presence_dirty := true
var presence_elapsed := 0.0
var presence_revision := -1
var presence_label := Label.new()
var presence_buttons: Dictionary = {}
var selected_presence_room := ""
var presence_online := false
var device_controls := VBoxContainer.new()
var device_scroll := ScrollContainer.new()
var interaction_target: Dictionary = {}
var interaction_panel := PanelContainer.new()
var interaction_title := Label.new()
var interaction_buttons := VBoxContainer.new()
var interaction_feedback := Label.new()
var interaction_key := ""
var interaction_busy := false
var simuhome_notice: PanelContainer
var simuhome_notice_text: Label
var manual_lighting := false
var lighting_button: Button
var sim_toggle: Button
var sim_panel: PanelContainer
var sim_run_button: Button
var sim_reset_button: Button
var sim_time_slider: HSlider
var sim_time_label: Label
var sim_time_dragging := false
var sim_auto_check: CheckButton
var sim_summary: Label
var sim_speed_buttons: Dictionary = {}
var sim_sliders: Dictionary = {}
var sim_syncing := false
var sim_request := HTTPRequest.new()



func _ready() -> void:
	get_window().title = "%s v%s" % [ProjectSettings.get_setting("application/config/name"), ProjectSettings.get_setting("application/config/version", "dev")]
	device_names = JSON.parse_string(FileAccess.get_file_as_string("res://device_catalog.json"))
	var configured := OS.get_environment("AMI_HABITAT_API_URL")
	if configured.is_empty():
		configured = OS.get_environment("REALHOME_API_URL")
	if not configured.is_empty():
		base_url = configured.trim_suffix("/")
	add_child(world)
	add_child(camera)
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.current = true
	add_child(lighting)
	add_child(request)
	request.timeout = 10.0
	actor_id = Crypto.new().generate_random_bytes(16).hex_encode()
	add_child(presence_request)
	presence_request.timeout = 3.0
	presence_request.request_completed.connect(_presence_completed)
	add_child(sim_request)
	sim_request.timeout = 5.0
	sim_request.request_completed.connect(_sim_completed)
	Dashboard.mount(self)
	await _catalog()
	var timer := Timer.new()
	timer.wait_time = 1.0
	timer.timeout.connect(_poll)
	add_child(timer)
	timer.start()
	await _poll()
	if last_state.get("scenario_id") == null and picker.item_count > 0:
		await _load_selected()
	if "--build-smoke" in OS.get_cmdline_user_args():
		await _build_smoke()


func _build_smoke() -> void:
	var valid: bool = last_state.get("scenario_id", "") == "lab308" and device_meshes.size() == 7
	valid = valid and not device_names.is_empty() and not shell.is_empty() and resident != null
	var check := HTTPRequest.new()
	add_child(check)
	var error := check.request(base_url + "/_graph/query/action-effects", PackedStringArray(["Content-Type: application/json"]), HTTPClient.METHOD_POST,
		JSON.stringify({"workspace_id": "lab308", "action_url": base_url + "/workspaces/lab308/artifacts/blinds_308/actions/open_cover"}))
	if error == OK:
		var response: Array = await check.request_completed
		if response[1] == 200:
			var effects = JSON.parse_string(response[3].get_string_from_utf8())
			var properties: Array = []
			if effects is Dictionary:
				for effect in effects.get("effects", []):
					properties.append(effect.get("property_name", ""))
			valid = valid and "blinds_308_current_position" in properties and "internal_light_sensing_308_state" in properties
			var latest := check.request(base_url + "/_graph/query/action-effects", PackedStringArray(["Content-Type: application/json", "X-HASP-Variant: latest"]), HTTPClient.METHOD_POST,
				JSON.stringify({"workspace_id": "lab308", "action_url": base_url + "/workspaces/lab308/artifacts/lights_308/actions/light_turn_on"}))
			if latest == OK:
				response = await check.request_completed
				var current = JSON.parse_string(response[3].get_string_from_utf8())
				valid = valid and response[1] == 200 and current is Dictionary and current.get("effects", []).any(
					func(effect): return effect.get("property_name") == "illuminance" and effect.get("direction") == "increase")
			else:
				valid = false
		else:
			valid = false
	else:
		valid = false
	print("BUILD_SMOKE: PASS" if valid else "BUILD_SMOKE: FAIL")
	get_tree().quit(0 if valid else 1)


func _api(path: String, method: int = HTTPClient.METHOD_GET, payload: Dictionary = {}) -> Variant:
	if busy:
		return null
	busy = true
	load_button.disabled = path != "/api/state"
	refresh_button.disabled = true
	var err := request.request(base_url + path, ["Content-Type: application/json", "X-AmI-Habitat-Revision: " + str(revision)], method,
		JSON.stringify(payload) if method == HTTPClient.METHOD_POST else "")
	if err != OK:
		busy = false
		load_button.disabled = false
		refresh_button.disabled = false
		status.text = "Offline"
		return null
	var response: Array = await request.request_completed
	busy = false
	load_button.disabled = false
	refresh_button.disabled = false
	if response[0] != HTTPRequest.RESULT_SUCCESS:
		status.text = "Offline"
		status.tooltip_text = "Backend unavailable — " + base_url
		return null
	var data: Variant = JSON.parse_string(response[3].get_string_from_utf8())
	if response[1] != 200:
		status.text = "HTTP " + str(response[1])
		inspect.text = JSON.stringify(data, "  ")
		return null
	return data


func _catalog() -> void:
	var data: Variant = await _api("/api/scenarios")
	if not data is Array:
		return
	picker.clear()
	for entry in data:
		picker.add_item(entry["name"])
		picker.set_item_metadata(picker.item_count - 1, entry["id"])
		if entry["id"] == last_state.get("scenario_id"):
			picker.select(picker.item_count - 1)
	status.text = "%d scenarios" % data.size()
	var health: Variant = await _api("/api/health")
	if health is Dictionary:
		_update_simuhome_notice(health.get("simuhome", {}), data.any(func(entry): return entry.get("source") == "file"))


func _update_simuhome_notice(simuhome: Dictionary, has_episodes: bool) -> void:
	# Without a checkout the app falls back to its bundled core, which has no episodes.
	simuhome_notice.visible = not simuhome.get("found", true) and not has_episodes
	var config := OS.get_environment("AMI_HABITAT_CONFIG")
	simuhome_notice_text.text = "Looked in %s. Only the built-in homes are available. To add the SimuHome scenarios, set simuhome_dir in %s and restart." % [
		simuhome.get("path", ""), config if not config.is_empty() else "the configuration file"]


func _load_selected() -> void:
	if picker.selected < 0:
		return
	var scenario_id = picker.get_item_metadata(picker.selected)
	while busy:
		await get_tree().process_frame
	status.text = "Loading…"
	var data: Variant = await _api("/api/scenarios/load", HTTPClient.METHOD_POST,
		{"scenario_id": scenario_id})
	if data is Dictionary:
		_apply_state(data)


func _poll() -> void:
	if busy:
		return
	var data: Variant = await _api("/api/state")
	if data is Dictionary:
		_apply_state(data)


func _apply_state(state: Dictionary) -> void:
	last_state = state
	if int(state["revision"]) != revision:
		revision = int(state["revision"])
		manual_lighting = false
		_build_world(state["rooms"])
		if state.has("simulator"):
			sim_toggle.show()
			sim_panel.show()
		else:
			sim_toggle.hide()
			sim_panel.hide()
			lighting.set_night(false)
			_lighting_changed()
		for i in range(picker.item_count):
			if picker.get_item_metadata(i) == state.get("scenario_id"):
				picker.select(i)
				break
	query.text = str(state.get("query", ""))
	query.tooltip_text = query.text
	status.mouse_filter = Control.MOUSE_FILTER_PASS
	status.tooltip_text = "Simulation time"
	status.text = str(state.get("current_time", "Offline")).right(8)
	var parts := status.text.split(":")
	if parts.size() == 3:
		var minutes := float(parts[1]) + float(parts[2])/60.0
		for hands in shell.clock_hands:
			hands[0].rotation.y = -TAU * (float(parts[0]) + minutes/60.0) / 12.0
			hands[1].rotation.y = -TAU * minutes/60.0
	overview.text = "%d devices  ·  %d room%s" % [device_list.get_child_count(), room_labels.size(), "" if room_labels.size()==1 else "s"]
	for room_id in state["rooms"]:
		var room: Dictionary = state["rooms"][room_id]
		for device in room.get("devices", []):
			var did: String = device["device_id"]
			if not device_visuals.has(did):
				continue
			var visual: Dictionary = device_visuals[did]
			var attrs: Dictionary = device["attributes"]
			var on: bool = (device.get("source") == "realhome_sensor" or device.get("platform") == "sensor"
				or attrs.get("state") == "on" or bool(attrs.get("1.OnOff.OnOff", false))
				or attrs.get("switch") == "on" or attrs.get("fan") == "on" or attrs.get("dehumidifier") == "on"
				or (attrs.has("climate") and attrs.get("climate") != "off")
				or attrs.get("status") in ["Producing", "Throttled"]
				or attrs.get("device_mode") == "Solar/Battery"
				or attrs.get("motion") == "on"
				or attrs.get("connectivity") == "on")
			visual["on"] = on
			device_buttons[did].get_meta("reading").text = Dashboard.reading(device)
			var indicator: StandardMaterial3D = device_meshes[did].material_override
			indicator.albedo_color = Color("89c06c") if on else Color("82908a")
			indicator.emission_enabled = on
			indicator.emission = Color("8bda68")
			var model: Node3D = visual["root"]
			if model.has_node("Readout"):
				var readout_val: Variant = attrs.get("state", attrs.get("temperature", attrs.get("max_temperature", 0)))
				model.get_node("Readout").text = _sensor_readout(readout_val)
			if model.has_node("Bulb"):
				model.get_node("Bulb").light_energy = (float(attrs.get("1.LevelControl.CurrentLevel", 254)) / 254.0) * 1.15 if on else 0.0
				if device["device_type"] == "color_light":
					model.get_node("Bulb").light_energy = float(attrs["brightness"]) / 255.0 * 1.15 if on else 0.0
					model.get_node("Bulb").light_color = Color.from_hsv(float(attrs["hs_color"][0]) / 360, float(attrs["hs_color"][1]) / 100, 1)
				var shade: StandardMaterial3D = model.get_node("Shade").material_override
				shade.emission_enabled = on
				shade.emission = model.get_node("Bulb").light_color
				shade.emission_energy_multiplier = model.get_node("Bulb").light_energy
			if model.has_node("Slats"):
				model.get_node("Slats").scale.y = clampf(float(attrs.get("1.WindowCovering.CurrentPositionLiftPercent100ths", 10000)) / 10000.0, 0.045, 1.0)
				if device["device_type"] == "timed_cover":
					var opening := clampf(float(attrs["current_position"]) / 100, 0, 1)
					model.get_node("Slats").scale.y = maxf(1.0 - opening, 0.045)
					var light := model.get_node("Daylight") as OmniLight3D
					light.light_energy = opening * 0.85
					light.visible = not lighting.night
	_update_inspector()
	_render_presence()
	_update_simulator_panel(state.get("simulator", {}))


func _toggle_lighting() -> void:
	lighting.set_night(not lighting.night)
	# Switching back to what the simulated sun shows resumes following it.
	var sim: Dictionary = last_state.get("simulator", {})
	manual_lighting = sim.is_empty() or lighting.night != lighting.is_solar_night(float(sim.get("sun_elevation", 30.0)))
	if not manual_lighting:
		_follow_sun(sim)
	_lighting_changed()


func _follow_sun(sim: Dictionary) -> void:
	lighting.set_solar(float(sim.get("sun_elevation", 30.0)), float(sim.get("cloud_cover", 20.0)), float(sim.get("clock_hour", 12.0)))


func _lighting_changed() -> void:
	Dashboard.update_lighting_button(lighting_button, lighting.night)
	for visual in device_visuals.values():
		var light = visual.root.get_node_or_null("Daylight")
		if light:
			light.visible = not lighting.night


func _update_simulator_panel(sim: Variant) -> void:
	if not (sim is Dictionary) or sim.is_empty():
		return
	var elev := float(sim.get("sun_elevation", 30.0))
	var cloud := float(sim.get("cloud_cover", 20.0))
	if not manual_lighting:
		_follow_sun(sim)
		_lighting_changed()
	sim_syncing = true
	var running := bool(sim.get("running", true))
	sim_run_button.text = "Pause" if running else "Resume"
	if not sim_time_dragging:
		# Use the site's exact minutes instead of the rounded decimal clock_hour.
		var stamp: String = sim["sim_time"]
		sim_time_slider.value = stamp.substr(11, 2).to_int() * 60 + stamp.substr(14, 2).to_int()
	var auto := bool(sim.get("auto_weather", true))
	sim_auto_check.button_pressed = auto
	# Pins only matter while auto weather drives the other values.
	var pinned: Array = sim.get("manual_overrides", []) if auto else []
	sim_auto_check.text = ("Auto weather & load" if sim.has("base_load") else "Auto weather") + ("  ·  %d pinned" % pinned.size() if not pinned.is_empty() else "")
	sim_auto_check.tooltip_text = "Switch off and on again to release pinned values" if not pinned.is_empty() else ""
	sim_summary.text = "Sun %.1f°  ·  Out %.1f°C / %.0f%% RH\nPM2.5 %.0f µg/m³  ·  Cloud %.0f%%  ·  %.0f×" % [
		elev, float(sim.get("outdoor_temperature", 0.0)), float(sim.get("outdoor_humidity", 0.0)),
		float(sim.get("outdoor_pm25", 0.0)), cloud, float(sim.get("speed", 1.0)),
	]
	if sim.has("lg_hvac_state"):
		sim_summary.text += "\nHVAC: " + str(sim["lg_hvac_state"])
	var cur_speed := roundi(float(sim.get("speed", 1.0)))
	for spd in sim_speed_buttons:
		var btn: Button = sim_speed_buttons[spd]
		btn.modulate = Dashboard.MINT if int(spd) == cur_speed else Color.WHITE
	for key in sim_sliders:
		var entry: Dictionary = sim_sliders[key]
		entry["row"].visible = sim.has(key)
		entry["slider"].visible = sim.has(key)
		var is_pinned: bool = key in pinned
		entry["name_label"].text = entry["caption"] + ("  ·  pinned" if is_pinned else "")
		entry["name_label"].add_theme_color_override("font_color", Dashboard.GOLD if is_pinned else Dashboard.TEXT)
		if entry["dragging"] or not sim.has(key):
			continue
		var slider: HSlider = entry["slider"]
		var val := float(sim[key])
		slider.value = val
		var unit: String = entry["unit"]
		entry["label"].text = "%.1f %s" % [val, unit] if slider.step < 1.0 else "%.0f %s" % [val, unit]
	sim_syncing = false


func _sim_toggle_running() -> void:
	var sim: Variant = last_state.get("simulator", {})
	var running := bool(sim.get("running", true)) if sim is Dictionary else true
	_send_sim({"running": not running})


func _sim_reset() -> void:
	manual_lighting = false
	_send_sim({"reset": true})


func _sim_auto_toggled(pressed: bool) -> void:
	if sim_syncing:
		return
	_send_sim({"auto_weather": pressed})


func _send_sim(payload: Dictionary) -> void:
	if sim_request.get_http_client_status() != HTTPClient.STATUS_DISCONNECTED:
		sim_request.cancel_request()
	sim_request.request(base_url + "/api/environment", PackedStringArray(["Content-Type: application/json"]),
		HTTPClient.METHOD_POST, JSON.stringify(payload))


func _sim_completed(result: int, code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	if result != HTTPRequest.RESULT_SUCCESS or code != 200:
		return
	var data: Variant = JSON.parse_string(body.get_string_from_utf8())
	if data is Dictionary:
		last_state["simulator"] = data
		_update_simulator_panel(data)
		_poll()


func _sensor_readout(value: Variant) -> String:
	if value is String:
		return str(value).substr(11, 8) if "T" in value else str(value)
	return "%.1f" % float(value)


func _device_title(device: Dictionary) -> String:
	if device.get("source") == "beia_lab" and device.has("name"):
		return str(device["name"])
	if device.get("source") == "virtual_yaml" and device["device_type"] == "illuminance_sensor":
		return "External light sensor" if str(device["device_id"]).begins_with("external_") else "Internal light sensor"
	return device_names.get(device["device_type"], device["device_type"].capitalize())


func _update_inspector() -> void:
	if not selected_presence_room.is_empty():
		var room: Dictionary = last_state.get("rooms", {}).get(selected_presence_room, {})
		var presence: Dictionary = room.get("presence", {"state": false, "people_count": 0})
		detail_title.text = "People presence"
		inspect.text = selected_presence_room.replace("_", " ").capitalize() + "\n[b]" + ("Occupied" if presence["state"] else "Empty") + "[/b]\nPeople detected: %d\nUpdates when a resident enters or leaves this room." % int(presence["people_count"])
		if raw_attributes:
			inspect.text += "\n\n" + JSON.stringify(presence, "  ")
		return
	if selected_device.is_empty():
		return
	for rid in last_state.get("rooms", {}):
		var room: Dictionary = last_state["rooms"][rid]
		for device in room.get("devices", []):
			if device["device_id"] != selected_device:
				continue
			var attrs: Dictionary = device["attributes"]
			detail_title.text = _device_title(device)
			var description: String = str(rid).replace("_", " ").capitalize() + "\n\n"
			if device.get("source") == "realhome_sensor":
				description += "[b]%.1f %s[/b]\n\nLive sensor reading\n\n" % [float(attrs["state"]), str(attrs["unit"])]
			if device.get("source") == "virtual_yaml":
				if device.get("platform") == "sensor":
					description += "[b]%s %s[/b]\n\n" % [str(attrs["state"]), str(attrs.get("unit_of_measurement", ""))]
					if device["device_type"] == "person_counter":
						description += ("Occupied" if int(attrs["state"]) > 0 else "Empty") + "\n\n"
				else:
					description += "[b]" + str(attrs["state"]).capitalize() + "[/b]\n\n"
				if attrs.has("brightness"):
					description += "Brightness: %d / 255\nHue: %.0f° · Saturation: %.0f %%\n\n" % [attrs["brightness"], attrs["hs_color"][0], attrs["hs_color"][1]]
				if attrs.has("current_position"):
					description += "Open: %.1f %%\nFull travel: %d s · Update: %d s\n\n" % [attrs["current_position"], attrs["open_close_duration"], attrs["open_close_tick"]]
			if device.get("source") == "beia_lab":
				var lines: Array[String] = []
				for key in attrs:
					if key in ["open_close_duration", "open_close_tick"]:
						continue
					lines.append("%s: [b]%s[/b]" % [str(key).replace("_", " ").capitalize(), str(attrs[key])])
				description += "\n".join(lines.slice(0, 6)) + "\n\n"
			if attrs.has("1.OnOff.OnOff"):
				description += "[b]" + ("Powered on" if attrs["1.OnOff.OnOff"] else "Powered off") + "[/b]\n\n"
			if attrs.has("1.LevelControl.CurrentLevel"):
				description += "Brightness setting: %.0f %%\n\n" % (float(attrs["1.LevelControl.CurrentLevel"]) / 254.0 * 100)
			description += "[font_size=11]" + selected_device + "[/font_size]"
			if raw_attributes:
				description += "\n\n" + JSON.stringify(attrs, "  ")
			inspect.text = description.replace("\n\n", "\n")
			return


func _select_device(id: String) -> void:
	selected_presence_room = ""
	for button in presence_buttons.values():
		button.button_pressed = false
	selected_device = id
	for did in device_buttons:
		device_buttons[did].button_pressed = did == id
	if device_buttons.has(id):
		device_scroll.ensure_control_visible.call_deferred(device_buttons[id])
	if device_visuals.has(id):
		var visual: Dictionary = device_visuals[id]
		selection_marker.visible = true
		selection_marker.global_position = visual["root"].global_position + Vector3(0, visual["size"].y + 0.6, 0)
	_update_inspector()
	_build_device_controls()


func _select_presence(room_id: String) -> void:
	for device in last_state["rooms"][room_id].get("devices", []):
		if device["device_type"] == "person_counter":
			_select_device(device["device_id"])
			return
	_clear_device_controls()
	selected_device = ""
	selected_presence_room = room_id
	for button in device_buttons.values():
		button.button_pressed = false
	for id in presence_buttons:
		presence_buttons[id].button_pressed = id == room_id
	device_scroll.ensure_control_visible.call_deferred(presence_buttons[room_id])
	selection_marker.visible = true
	selection_marker.global_position = shell["presence_sensors"][room_id]["root"].global_position + Vector3(0, 0.6, 0)
	_update_inspector()


func _render_presence() -> void:
	if not is_instance_valid(resident):
		return
	var where: String = resident.current_room.replace("_", " ").capitalize() if not resident.current_room.is_empty() else "Hallway / outdoors"
	presence_label.text = where + ("    ·    Connected" if presence_online else "    ·    Connecting…")
	for rid in last_state.get("rooms", {}):
		if not shell["presence_sensors"].has(rid):
			continue
		var data: Dictionary = last_state["rooms"][rid].get("presence", {"state": false, "people_count": 0})
		var sensor: Dictionary = shell["presence_sensors"][rid]
		var m: StandardMaterial3D = sensor["indicator"].material_override
		m.albedo_color = Color("7eda55") if data["state"] else Color("718a78")
		m.emission_enabled = data["state"]
		m.emission = Color("7eda55")
		if presence_buttons.has(rid):
			presence_buttons[rid].get_meta("reading").text = str(int(data["people_count"]))
		for device in last_state["rooms"][rid].get("devices", []):
			if device["device_type"] == "person_counter":
				device["attributes"]["state"] = int(data["people_count"])
				device_visuals[device["device_id"]]["root"].get_node("Readout").text = str(data["people_count"])
	_update_inspector()


func _send_presence() -> void:
	if presence_busy or not is_instance_valid(resident) or last_state.get("scenario_id") == null:
		return
	if not presence_dirty and presence_elapsed < 1.0:
		return
	presence_busy = true
	presence_dirty = false
	presence_elapsed = 0.0
	presence_revision = revision
	var room_id: Variant = resident.current_room if not resident.current_room.is_empty() else null
	var error := presence_request.request(base_url + "/api/character/presence", ["Content-Type: application/json"], HTTPClient.METHOD_POST,
		JSON.stringify({"actor_id": actor_id, "room_id": room_id, "revision": revision}))
	if error != OK:
		presence_busy = false
		presence_online = false
		_render_presence()


func _presence_completed(result: int, code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	presence_busy = false
	if presence_revision != revision:
		presence_dirty = true
		return
	presence_online = result == HTTPRequest.RESULT_SUCCESS and code == 200
	if presence_online:
		var data: Variant = JSON.parse_string(body.get_string_from_utf8())
		if data is Dictionary and int(data.get("revision", -1)) == revision:
			for rid in data.get("rooms", {}):
				if last_state.get("rooms", {}).has(rid):
					last_state["rooms"][rid]["presence"] = data["rooms"][rid]
	_render_presence()


func _build_world(rooms: Dictionary) -> void:
	interaction_target = {}
	interaction_key = ""
	interaction_panel.hide()
	_clear_device_controls()
	presence_request.cancel_request()
	presence_busy = false
	presence_dirty = true
	presence_online = false
	for child in world.get_children():
		world.remove_child(child)
		child.queue_free()
	for child in device_list.get_children():
		device_list.remove_child(child)
		child.queue_free()
	device_buttons.clear()
	presence_buttons.clear()
	device_meshes.clear()
	selected_device = ""
	selected_presence_room = ""
	detail_title.text = "Select a device"
	inspect.text = "Click a device here or in the house for live readings and controls. Face it and press F to use its first available action."
	var builder := HouseBuilder.new()
	shell = builder.build(world, rooms)
	room_labels = shell["labels"]
	device_visuals = shell["devices"]
	house_center = shell["center"]
	for rid in rooms:
		var location: String = rid.capitalize() if rooms.size() > 1 else ""
		for device in rooms[rid].get("devices", []):
			var did: String = device["device_id"]
			device_meshes[did] = device_visuals[did]["indicator"]
			var title := _device_title(device)
			if title != "Light sensor":
				title = title.trim_suffix(" sensor")
			var button := Dashboard.device_row(title,device.device_type,location)
			button.tooltip_text = did
			button.pressed.connect(func(): _select_device(did))
			device_list.add_child(button)
			device_buttons[did] = button
			if device["device_type"] == "person_counter":
				presence_buttons[rid] = button
		if rooms[rid].get("exact_devices", false):
			continue
		var sensor_button := Dashboard.device_row("Presence","person_counter",location)
		sensor_button.pressed.connect(func(): _select_presence(rid))
		device_list.add_child(sensor_button)
		presence_buttons[rid] = sensor_button
	selection_marker = Node3D.new()
	world.add_child(selection_marker)
	Props.cylinder(selection_marker, Vector3(0, 0.06, 0), 0.135, 0.12, Color("fff3b1"), 0)
	var lower := Props.cylinder(selection_marker, Vector3(0, -0.10, 0), 0.135, 0.20, Color("ffac40"), 0)
	lower.rotation.x = PI
	selection_marker.visible = false
	resident = Resident.new()
	resident.camera = camera
	resident.room_bounds = shell["room_bounds"]
	resident.spawn = shell["spawn"]
	resident.position = shell["spawn"]
	resident.room_changed.connect(func(_room):
		presence_dirty = true
		_render_presence())
	world.add_child(resident)
	_reset_camera()


func _clear_device_controls() -> void:
	device_scroll.custom_minimum_size.y = 290
	for child in device_controls.get_children():
		device_controls.remove_child(child)
		child.queue_free()


func _action_button(parent: Node, title: String, action: String, args: Dictionary = {}) -> void:
	var button := Button.new()
	button.text = title
	button.focus_mode = Control.FOCUS_NONE
	button.pressed.connect(func(): _invoke_selected(action, args))
	Dashboard.expand(button)
	parent.add_child(button)


func _build_device_controls() -> void:
	_clear_device_controls()
	for room in last_state.get("rooms", {}).values():
		for device in room.get("devices", []):
			if device["device_id"] != selected_device or device.get("actions", {}).is_empty():
				continue
			device_scroll.custom_minimum_size.y = 245
			var attrs: Dictionary = device["attributes"]
			var buttons := HBoxContainer.new()
			device_controls.add_child(buttons)
			if device["device_type"] == "color_light":
				_action_button(buttons, "On", "turn_on")
				_action_button(buttons, "Off", "turn_off")
				var brightness := HSlider.new()
				brightness.min_value = 0
				brightness.max_value = 255
				brightness.step = 1
				brightness.value = attrs["brightness"]
				brightness.tooltip_text = "Brightness (0–255)"
				brightness.focus_mode = Control.FOCUS_NONE
				device_controls.add_child(brightness)
				var color := ColorPickerButton.new()
				color.color = Color.from_hsv(float(attrs["hs_color"][0]) / 360, float(attrs["hs_color"][1]) / 100, 1)
				color.edit_alpha = false
				color.custom_minimum_size = Vector2(60, 26)
				color.tooltip_text = "Light color"
				buttons.add_child(color)
				var apply := Button.new()
				apply.text = "Apply brightness & color"
				apply.focus_mode = Control.FOCUS_NONE
				apply.pressed.connect(func(): _invoke_selected("turn_on", {"brightness": int(brightness.value), "hs_color": [color.color.h * 360, color.color.s * 100]}))
				Dashboard.primary(apply)
				device_controls.add_child(apply)
			elif device.get("source") == "beia_lab":
				var acts: Dictionary = device.get("actions", {})
				if acts.has("switch_turn_on"):
					_action_button(buttons, "Turn on", "switch_turn_on")
					_action_button(buttons, "Turn off", "switch_turn_off")
				elif acts.has("cover_open_cover"):
					_action_button(buttons, "Open", "cover_open_cover")
					_action_button(buttons, "Close", "cover_close_cover")
					_action_button(buttons, "Stop", "cover_stop_cover")
					if acts.has("cover_set_cover_position"):
						var pos_slider := HSlider.new()
						pos_slider.min_value = 0
						pos_slider.max_value = 100
						pos_slider.step = 1
						pos_slider.value = float(attrs.get("current_position", 0))
						pos_slider.focus_mode = Control.FOCUS_NONE
						device_controls.add_child(pos_slider)
						var apply_pos := Button.new()
						apply_pos.text = "Set opening"
						apply_pos.focus_mode = Control.FOCUS_NONE
						apply_pos.pressed.connect(func(): _invoke_selected("cover_set_cover_position", {"position": int(pos_slider.value)}))
						Dashboard.primary(apply_pos)
						device_controls.add_child(apply_pos)
				elif acts.has("climate_set_hvac_mode"):
					_action_button(buttons, "Cool", "climate_set_hvac_mode", {"hvac_mode": "cool"})
					_action_button(buttons, "Heat", "climate_set_hvac_mode", {"hvac_mode": "heat"})
					_action_button(buttons, "Off", "climate_set_hvac_mode", {"hvac_mode": "off"})
					var temp_slider := HSlider.new()
					temp_slider.min_value = 16
					temp_slider.max_value = 30
					temp_slider.step = 0.5
					temp_slider.value = float(attrs.get("climate_temperature", 22))
					temp_slider.focus_mode = Control.FOCUS_NONE
					device_controls.add_child(temp_slider)
					var apply_temp := Button.new()
					apply_temp.text = "Set temperature"
					apply_temp.focus_mode = Control.FOCUS_NONE
					apply_temp.pressed.connect(func(): _invoke_selected("climate_set_temperature", {"temperature": float(temp_slider.value)}))
					Dashboard.primary(apply_temp)
					device_controls.add_child(apply_temp)
				elif acts.has("fan_set_percentage"):
					_action_button(buttons, "Purifier 100%", "fan_set_percentage", {"percentage": 100})
					_action_button(buttons, "Auto", "fan_set_preset_mode", {"preset_mode": "auto"})
					_action_button(buttons, "Off", "fan_turn_off")
					var dehum_row := HBoxContainer.new()
					device_controls.add_child(dehum_row)
					_action_button(dehum_row, "Dehum On", "dehumidifier_turn_on")
					_action_button(dehum_row, "Dehum Off", "dehumidifier_turn_off")
			else:
				_action_button(buttons, "Open", "open_cover")
				_action_button(buttons, "Close", "close_cover")
				_action_button(buttons, "Stop", "stop_cover")
				var position_slider := HSlider.new()
				position_slider.min_value = 0
				position_slider.max_value = 100
				position_slider.step = 1
				position_slider.value = attrs["current_position"]
				position_slider.tooltip_text = "Open percentage (0–100)"
				position_slider.focus_mode = Control.FOCUS_NONE
				device_controls.add_child(position_slider)
				var apply := Button.new()
				apply.text = "Set opening"
				apply.focus_mode = Control.FOCUS_NONE
				apply.pressed.connect(func(): _invoke_selected("set_cover_position", {"position": int(position_slider.value)}))
				Dashboard.primary(apply)
				device_controls.add_child(apply)


func _invoke_selected(action: String, args: Dictionary) -> void:
	var target := selected_device
	var expected_revision := revision
	var room_id := ""
	for rid in last_state["rooms"]:
		for device in last_state["rooms"][rid].get("devices", []):
			if device["device_id"] == target:
				room_id = rid
	while busy:
		await get_tree().process_frame
	if room_id.is_empty() or revision != expected_revision:
		return
	var response: Variant = await _api("/workspaces/%s/artifacts/%s/actions/%s" % [room_id.uri_encode(), target.uri_encode(), action], HTTPClient.METHOD_POST, args)
	if response is Dictionary:
		await _poll()


func _update_interaction() -> void:
	interaction_target = Interaction.find_target(self)
	if interaction_target.is_empty():
		interaction_panel.hide()
		interaction_key = ""
		return
	var anchor: Vector3 = interaction_target["anchor"]
	if camera.is_position_behind(anchor):
		interaction_panel.hide()
		return
	var point := camera.unproject_position(anchor)
	var viewport_size := get_viewport().get_visible_rect().size
	if point.x < 0 or point.x > viewport_size.x - 360 or point.y < 86 or point.y > viewport_size.y - 120:
		interaction_panel.hide()
		return
	var key: String = str(revision) + interaction_target["id"] + JSON.stringify(interaction_target["choices"])
	if key != interaction_key:
		interaction_key = key
		interaction_feedback.hide()
		interaction_title.text = _device_title(interaction_target["device"])
		for child in interaction_buttons.get_children():
			interaction_buttons.remove_child(child)
			child.queue_free()
		for i in range(interaction_target["choices"].size()):
			var choice: Dictionary = interaction_target["choices"][i]
			var button := Button.new()
			button.text = ("[F]  " if i == 0 else "") + choice["label"]
			button.focus_mode = Control.FOCUS_NONE
			button.pressed.connect(_invoke_context.bind(interaction_target["id"], choice["action"], revision))
			if i == 0:
				Dashboard.primary(button)
			interaction_buttons.add_child(button)
		interaction_panel.reset_size()
	for button in interaction_buttons.get_children():
		button.disabled = interaction_busy
	interaction_panel.position = Vector2(clampf(point.x - interaction_panel.size.x / 2, 20, maxf(20, viewport_size.x - 380 - interaction_panel.size.x)),
		clampf(point.y - interaction_panel.size.y, 94, maxf(94, viewport_size.y - 128 - interaction_panel.size.y)))
	interaction_panel.show()


func _invoke_context(target: String, action: String, expected_revision: int) -> void:
	if interaction_busy:
		return
	interaction_busy = true
	while busy:
		await get_tree().process_frame
	# Refresh geometry before using a queued click; walking away cancels it.
	await get_tree().physics_frame
	await get_tree().process_frame
	if revision != expected_revision or interaction_target.get("id", "") != target or not interaction_panel.visible:
		interaction_busy = false
		return
	var allowed := false
	for choice in interaction_target["choices"]:
		if choice["action"] == action:
			allowed = true
	if not allowed:
		interaction_busy = false
		return
	while busy:
		await get_tree().process_frame
	if revision != expected_revision or interaction_target.get("id", "") != target:
		interaction_busy = false
		return
	var room_id: String = interaction_target["room"]
	interaction_feedback.text = "Working…"
	interaction_feedback.show()
	var response: Variant = await _api("/workspaces/%s/artifacts/%s/actions/%s" % [room_id.uri_encode(), target.uri_encode(), action], HTTPClient.METHOD_POST, {})
	if response is Dictionary:
		await _poll()
		_update_interaction()
	if revision == expected_revision and interaction_target.get("id", "") == target:
		interaction_feedback.text = "Done" if response is Dictionary else "Could not complete action. Try again."
		interaction_feedback.show()
	interaction_busy = false


func _reset_camera() -> void:
	yaw = 36.0
	camera.size = maxf(12.4, (float(shell.get("width",16)) + float(shell.get("depth",16))) * 0.69)
	_orient_camera()


func _orient_camera() -> void:
	camera.position = house_center + Vector3(sin(deg_to_rad(yaw)) * 32, 27, cos(deg_to_rad(yaw)) * 32)
	camera.look_at(house_center)
	camera.h_offset = camera.size * 0.166
	camera.v_offset = camera.size * 0.066


func _process(delta: float) -> void:
	if is_instance_valid(resident):
		resident.controls_enabled = not picker.get_popup().visible
	presence_elapsed += delta
	_send_presence()
	for visual in device_visuals.values():
		if visual.get("on", false) and visual["root"].has_node("Rotor"):
			visual["root"].get_node("Rotor").rotation.z += delta * 9
	if is_instance_valid(selection_marker):
		selection_marker.rotation.y += delta * 0.7


func _physics_process(_delta: float) -> void:
	_update_interaction()
	if pending_click.x < 0:
		return
	var origin := camera.project_ray_origin(pending_click)
	var target := origin + camera.project_ray_normal(pending_click) * 200
	var hit := get_world_3d().direct_space_state.intersect_ray(PhysicsRayQueryParameters3D.create(origin, target, 1))
	pending_click = Vector2(-1, -1)
	if not hit.is_empty() and hit["collider"].has_meta("device_id"):
		_select_device(hit["collider"].get_meta("device_id"))
	elif not hit.is_empty() and hit["collider"].has_meta("presence_room_id"):
		_select_presence(hit["collider"].get_meta("presence_room_id"))


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo and event.physical_keycode == KEY_F and interaction_panel.visible and not interaction_target.is_empty():
		_invoke_context(interaction_target["id"], interaction_target["choices"][0]["action"], revision)
		get_viewport().set_input_as_handled()
		return
	if event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_WHEEL_UP:
			camera.size = maxf(5, camera.size * 0.9)
		elif event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			camera.size = minf(200, camera.size * 1.1)
		elif event.button_index == MOUSE_BUTTON_LEFT:
			pending_click = event.position
	if event is InputEventMouseMotion and Input.is_mouse_button_pressed(MOUSE_BUTTON_MIDDLE):
		camera.position += (-camera.global_basis.x * event.relative.x + camera.global_basis.y * event.relative.y) * camera.size / 900.0
	if event is InputEventKey and event.pressed:
		if event.keycode == KEY_Q or event.keycode == KEY_E:
			yaw += -15 if event.keycode == KEY_Q else 15
			_orient_camera()
		elif event.keycode == KEY_HOME:
			_reset_camera()
		elif event.keycode == KEY_R and is_instance_valid(resident):
			resident.respawn()
