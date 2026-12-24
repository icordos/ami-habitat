extends SceneTree
## Real geometry, input, live HASP actions, and contextual affordance refresh.

func _initialize() -> void:
	create_timer(45).timeout.connect(func():
		push_error("Context interaction test timed out")
		quit(1))
	_run.call_deferred()


func _check(ok: bool, message: String) -> void:
	if not ok:
		push_error(message)
		quit(1)
		await create_timer(60).timeout


func _settle(view) -> void:
	await physics_frame
	await physics_frame
	await process_frame
	while view.busy or view.interaction_busy:
		await process_frame


func _approach(view, id: String) -> void:
	var object: Node3D = view.device_visuals[id]["root"]
	view.resident.set_physics_process(false)
	view.resident.global_position = object.global_position + Vector3(0, 0, 0.75)
	view.resident.position.y = 0.0
	view.resident.velocity = Vector3.ZERO
	view.resident.model.rotation.y = PI
	view.resident._detect_room()
	await _settle(view)


func _run() -> void:
	var view = load("res://main.tscn").instantiate()
	root.add_child(view)
	await create_timer(2).timeout
	await _settle(view)
	view.picker.select(0)
	await view._load_selected()
	await _approach(view, "lights_308")
	await _check(view.interaction_target.get("id") == "lights_308", "Nearby lamp not detected; room=" + view.resident.current_room)
	await _check(view.interaction_panel.visible, "Lamp action prompt not visible")
	await _check(view.interaction_target["choices"][0]["action"] == "turn_on", "Off lamp must offer Turn on")
	var readout = view.device_visuals["internal_light_sensing_308"]["root"].get_node("Readout")
	var initial_readout: String = readout.text
	# The inspector selection must not redirect the nearby-object action.
	view._select_device("blinds_308")
	var key := InputEventKey.new()
	key.physical_keycode = KEY_F
	key.pressed = true
	view._unhandled_input(key)
	await _settle(view)
	await _check(view.interaction_target["choices"][0]["action"] == "turn_off", "F did not turn on lamp or refresh its action")
	await _check(view.device_visuals["lights_308"]["root"].get_node("Bulb").light_energy > 0, "Light model did not reflect backend action")
	await _check(view.selected_device == "blinds_308", "Interaction changed unrelated inspector selection")
	await _check(readout.text != initial_readout, "Indoor sensor display did not react to lamp on")
	var lux = await view._api("/workspaces/lab308/artifacts/internal_light_sensing_308/properties/state")
	await _check(is_equal_approx(float(lux), 500.98), "HASP sensor did not reflect initial lamp brightness")
	# Click executes the displayed contextual button.
	view.interaction_buttons.get_child(0).pressed.emit()
	await _settle(view)
	await _check(view.interaction_target["choices"][0]["action"] == "turn_on", "Click did not turn lamp off")
	await _check(readout.text == initial_readout, "Indoor sensor display did not return to baseline")
	# External backend changes replace the available action after the next snapshot.
	await view._api("/workspaces/lab308/artifacts/lights_308/actions/turn_on", HTTPClient.METHOD_POST, {})
	await view._poll()
	await _settle(view)
	await _check(view.interaction_target["choices"][0]["action"] == "turn_off", "External light update left stale prompt")
	if DisplayServer.get_name() != "headless":
		RenderingServer.force_draw()
		root.get_texture().get_image().save_png("user://ami-habitat-interaction.png")
	view.resident.model.rotation.y = 0
	await _settle(view)
	await _check(view.interaction_target.is_empty() and not view.interaction_panel.visible, "Facing away must hide actions")
	await _approach(view, "lights_308")
	view.resident.position.z += 3
	await _settle(view)
	await _check(view.interaction_target.is_empty(), "Out-of-reach light still interactable")
	# A solid obstruction prevents use even inside the same room.
	await _approach(view, "lights_308")
	var object: Node3D = view.device_visuals["lights_308"]["root"]
	var obstruction = view.Props.solid(view.world, object.global_position + Vector3(0, 1.0, 0.5), Vector3(1.0, 2.0, 0.1))
	await _settle(view)
	await _check(view.interaction_target.is_empty(), "Action offered through a wall")
	obstruction.free()
	await _approach(view, "blinds_308")
	await _check(view.interaction_target.get("id") == "blinds_308", "Nearby blinds not detected")
	await view._invoke_context("blinds_308", "open_cover", view.revision)
	await _settle(view)
	await _check(view.interaction_target["choices"][0]["action"] == "stop_cover", "Moving blinds must offer Stop")
	await view._invoke_context("blinds_308", "stop_cover", view.revision)
	await _settle(view)
	# A queued action must be cancelled if the resident walks away.
	await _approach(view, "lights_308")
	view.busy = true
	view._invoke_context("lights_308", "turn_off", view.revision)
	view.resident.position.z += 3
	await physics_frame
	await physics_frame
	view.busy = false
	await _settle(view)
	var state = await view._api("/workspaces/lab308/artifacts/lights_308/properties/state")
	await _check(state == "on", "Queued action executed after walking away")
	# Unsupported sensors must never offer actions.
	await _approach(view, "temperature_sensing_308")
	await _check(view.interaction_target.get("id", "") != "temperature_sensing_308", "Sensor advertised an unsupported action")
	var old_revision: int = view.revision
	await view._load_selected()
	await _approach(view, "lights_308")
	await view._invoke_context("lights_308", "turn_on", old_revision)
	state = await view._api("/workspaces/lab308/artifacts/lights_308/properties/state")
	await _check(state == "off", "Stale scenario action executed")
	print("AMI_HABITAT_INTERACTION_OK facing=ok reach=ok obstruction=ok input=ok state=ok actions=ok stale=ok")
	quit(0)
