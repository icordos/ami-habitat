extends SceneTree


func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var view = load("res://main.tscn").instantiate()
	root.add_child(view)
	await create_timer(2.0).timeout
	while view.busy:
		await process_frame
	if view.picker.item_count == 0:
		push_error("Scenario catalog did not load")
		quit(1)
		return
	view.picker.select(0)
	await view._load_selected()
	if view.device_meshes.is_empty() or view.room_labels.is_empty():
		push_error("First scenario did not create rooms/devices")
		quit(1)
		return
	var first_revision: int = view.revision
	if view.device_visuals.size() != 7 or view.device_list.get_child_count() != 7:
		push_error("Lab 308 must have exactly seven selectable devices")
		quit(1)
		return
	# The lighting switch is a view preference and must leave the simulation alone.
	var reading: Label = view.device_buttons["internal_light_sensing_308"].get_meta("reading")
	if reading.text != "250 lx":
		push_error("Live dashboard is missing the indoor reading: " + reading.text)
		quit(1)
		return
	if DisplayServer.get_name() != "headless":
		await create_timer(0.35).timeout
		RenderingServer.force_draw()
		root.get_texture().get_image().save_png("user://ami-habitat-day.png")
	if view.query.text.is_empty() or view.query.size.y < 20:
		push_error("Missing or clipped scenario request")
		quit(1)
		return
	var toggle: Button = view.find_child("LightingSwitch", true, false)
	toggle.pressed.emit()
	if not view.lighting.night:
		push_error("Evening switch did not change lighting")
		quit(1)
		return
	if DisplayServer.get_name() != "headless":
		await create_timer(0.15).timeout
		RenderingServer.force_draw()
		root.get_texture().get_image().save_png("user://ami-habitat-evening.png")
	toggle.pressed.emit()
	if reading.text != "250 lx" or view.revision != first_revision:
		push_error("View lighting changed the active simulation")
		quit(1)
		return
	# Built-in Lab 308 has individually selectable sensing devices.
	for device in view.last_state["rooms"].get("lab308", {}).get("devices", []):
		if device.get("platform") != "sensor":
			continue
		var sensor_id: String = device["device_id"]
		var sensor: Dictionary = view.device_visuals[sensor_id]
		view.pending_click = view.camera.unproject_position(sensor["root"].global_position + Vector3(0, 0.95, 0))
		await physics_frame
		await physics_frame
		var unit: String = device["attributes"].get("unit_of_measurement", "")
		if view.selected_device != sensor_id or (not unit.is_empty() and not view.inspect.text.contains(unit)):
			push_error("Sensor picking or inspector failed: " + sensor_id + "; selected=" + view.selected_device + "; inspector=" + view.inspect.text)
			quit(1)
			return
		if not sensor["root"].has_node("Readout"):
			push_error("Sensor is missing its live display")
			quit(1)
			return
	if view.device_visuals.has("lights_308"):
		view._select_device("lights_308")
		if view.inspect.text.contains("Room environment") or view.inspect.text.contains("°C") or not view.inspect.text.contains("Brightness"):
			push_error("Dimmer inspector contains room readings or lacks brightness")
			quit(1)
			return
		await view._invoke_selected("turn_on", {"brightness": 255, "hs_color": [120, 100]})
		var bulb: OmniLight3D = view.device_visuals["lights_308"]["root"].get_node("Bulb")
		if bulb.light_energy < 0.69 or bulb.light_color.g < 0.99 or bulb.light_color.r > 0.01:
			push_error("Color or brightness action did not reach the 3D light")
			quit(1)
			return
		view._select_device("blinds_308")
		await view._invoke_selected("open_cover", {})
		await create_timer(1.3).timeout
		while view.busy:
			await process_frame
		await view._poll()
		var cover: Node3D = view.device_visuals["blinds_308"]["root"]
		if cover.get_node("Slats").scale.y >= 1.0 or cover.get_node("Daylight").light_energy <= 0.0:
			push_error("Timed blinds did not animate")
			quit(1)
			return
		await view._invoke_selected("stop_cover", {})
		view._select_device("lights_308")
	if DisplayServer.get_name() != "headless":
		await create_timer(0.1).timeout
		RenderingServer.force_draw()
		root.get_texture().get_image().save_png("user://ami-habitat-lab308-exact.png")
	# The compact BEIA panel keeps the timeline usable across live updates.
	for i in range(view.picker.item_count):
		if view.picker.get_item_metadata(i) == "beia":
			view.picker.select(i)
			break
	await view._load_selected()
	await process_frame
	var disclosure: Button = view.sim_panel.find_child("PhysicsDisclosure", true, false)
	if not disclosure or not view.sim_summary.is_visible_in_tree():
		push_error("BEIA physics controls did not open")
		quit(1)
		return
	var expanded_height: float = view.sim_panel.size.y
	disclosure.pressed.emit()
	var timeline: HSlider = view.sim_time_slider
	timeline.drag_started.emit()
	timeline.value = 23 * 60 + 59
	await create_timer(1.2).timeout
	if (view.sim_summary.is_visible_in_tree() or view.sim_panel.size.y >= expanded_height
			or not view.sim_run_button.is_visible_in_tree() or not disclosure.is_visible_in_tree()
			or not timeline.is_visible_in_tree() or view.sim_time_label.text != "23:59"):
		push_error("BEIA compact panel lost its controls or time preview")
		quit(1)
		return
	timeline.drag_ended.emit(true)
	await view.sim_request.request_completed
	while view.busy:
		await process_frame
	await view._poll()
	if (not view.status.text.begins_with("23:59:") or not view.lighting.night
			or not view.last_state.simulator.running):
		push_error("BEIA time jump did not update the clock and lighting while running")
		quit(1)
		return
	if DisplayServer.get_name() != "headless":
		RenderingServer.force_draw()
		root.get_texture().get_image().save_png("user://ami-habitat-beia-collapsed.png")
	disclosure.pressed.emit()
	await process_frame
	await process_frame
	if not view.sim_auto_check.is_visible_in_tree() or view.sim_panel.size.y < expanded_height:
		push_error("BEIA physics controls did not expand")
		quit(1)
		return
	var beia_revision: int = view.revision
	view.picker.select(view.picker.item_count - 1)
	await view._load_selected()
	if view.revision <= beia_revision:
		push_error("Scenario switch did not replace the scene")
		quit(1)
		return
	var did: String = view.device_buttons.keys()[0]
	view.device_buttons[did].pressed.emit()
	if not view.inspect.text.contains(did):
		push_error("Device inspector did not update")
		quit(1)
		return
	# Exercise the same physics picking path used by a scene click.
	var closest := ""
	var distance := INF
	for id in view.device_visuals:
		var visual: Dictionary = view.device_visuals[id]
		var target: Vector3 = visual["root"].global_position + Vector3(0, visual["size"].y / 2, 0)
		var candidate: float = view.camera.global_position.distance_to(target)
		if candidate < distance:
			distance = candidate
			closest = id
	var picked: Dictionary = view.device_visuals[closest]
	view.pending_click = view.camera.unproject_position(picked["root"].global_position + Vector3(0, picked["size"].y / 2, 0))
	await physics_frame
	await physics_frame
	if view.selected_device != closest:
		push_error("Clicking a 3D appliance did not select it")
		quit(1)
		return
	await create_timer(1.2).timeout
	if DisplayServer.get_name() != "headless":
		RenderingServer.force_draw()
		root.get_texture().get_image().save_png("user://ami-habitat-house.png")
	print("AMI_HABITAT_SMOKE_OK rooms=%d devices=%d revision=%d" % [view.room_labels.size(), view.device_meshes.size(), view.revision])
	quit(0)
