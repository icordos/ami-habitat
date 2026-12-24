extends SceneTree
## Exercise real locomotion, colliders, HTTP presence reporting and HASP reads.

func _initialize() -> void:
	create_timer(90).timeout.connect(func():
		push_error("Character integration test timed out")
		quit(1))
	_run.call_deferred()

func _check(ok: bool, message: String) -> void:
	if not ok:
		push_error(message)
		quit(1)
		# Keep the test from executing subsequent assertions on a broken scene.
		await create_timer(60).timeout

func _settle(view) -> void:
	await create_timer(1.3).timeout
	while view.busy or view.presence_busy:
		await process_frame

func _run() -> void:
	var view = load("res://main.tscn").instantiate()
	root.add_child(view)
	await create_timer(2.0).timeout
	while view.busy:
		await process_frame
	await _check(view.picker.item_count > 0, "Backend catalog unavailable")
	view.picker.select(view.picker.item_count - 1)
	var scenario := OS.get_environment("AMI_HABITAT_TEST_SCENARIO")
	if scenario.is_empty():
		scenario = OS.get_environment("REALHOME_TEST_SCENARIO")
	if not scenario.is_empty():
		var found := false
		for i in range(view.picker.item_count):
			if view.picker.get_item_metadata(i) == scenario:
				view.picker.select(i)
				found = true
		await _check(found, "Requested test scenario is missing: " + scenario)
	await view._load_selected()
	var resident = view.resident
	# The input action used by WASD/arrow keys drives camera-relative movement.
	var start: Vector3 = resident.position
	Input.action_press("walk_forward")
	await create_timer(0.25).timeout
	Input.action_release("walk_forward")
	await _check(resident.position.distance_to(start) > 0.2, "Keyboard movement failed")
	for rid in view.shell["centers"]:
		var center: Vector3 = view.shell["centers"][rid]
		var direction := Vector3(signf(center.x), 0, 0)
		# Approach each real doorway from the shared hallway.
		resident.position = Vector3(0, 0.1, center.z)
		resident.velocity = Vector3.ZERO
		resident.manual_direction = direction
		await create_timer(0.6).timeout
		resident.manual_direction = Vector3.ZERO
		await _check(resident.current_room == rid, "Cannot enter room " + rid)
		await _settle(view)
		await _check(view.presence_online, "Presence API disconnected")
		var path: String = "/workspaces/" + str(rid).uri_encode() + "/artifacts/__presence/properties/"
		var exact: bool = view.last_state["rooms"][rid].get("exact_devices", false)
		if exact:
			path = "/workspaces/" + str(rid).uri_encode() + "/artifacts/person_counter_308/properties/"
		var occupied = await view._api(path + "state")
		await _check(occupied == 1 if exact else occupied == true, "HASP did not detect resident in " + rid)
		await _check(view.last_state["rooms"][rid]["presence"]["people_count"] == 1, "Wrong people count")
		view._select_presence(rid)
		await _check(view.inspect.text.contains("Occupied"), "Sensor inspector did not update")
		if DisplayServer.get_name() != "headless":
			await create_timer(0.1).timeout # Allow deferred UI text/layout to reach the frame.
			RenderingServer.force_draw()
			root.get_texture().get_image().save_png("user://ami-habitat-character.png")
		resident.manual_direction = -direction
		await create_timer(0.6).timeout
		resident.manual_direction = Vector3.ZERO
		await _check(resident.current_room.is_empty(), "Room not cleared on leaving " + rid)
		await _settle(view)
		occupied = await view._api(path + "state")
		await _check(occupied == 0 if exact else occupied == false, "HASP presence not cleared in " + rid)
		# The cutaway partition looks low but must block walking through it.
		resident.position = Vector3(0, 0.1, center.z + 1.7)
		resident.velocity = Vector3.ZERO
		resident.manual_direction = direction
		await create_timer(0.7).timeout
		resident.manual_direction = Vector3.ZERO
		await _check(absf(resident.position.x) < 0.65, "Character walked through wall in " + rid)
		await _check(resident.current_room.is_empty(), "Wall collision triggered false presence")
	# A scenario replacement creates a new resident at the entrance.
	var old_revision: int = view.revision
	while view.busy:
		await process_frame
	await view._load_selected()
	await _settle(view)
	await _check(view.revision > old_revision, "Scenario did not reload")
	await _check(view.resident.current_room.is_empty(), "Scenario reload kept old room presence")
	for room in view.last_state["rooms"].values():
		await _check(room["presence"]["state"] == false, "Scenario reload kept stale occupancy")
	print("AMI_HABITAT_CHARACTER_OK rooms=%d keyboard=ok walls=ok HASP=ok reset=ok" % view.room_labels.size())
	quit(0)
