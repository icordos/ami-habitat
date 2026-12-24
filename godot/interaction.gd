extends RefCounted
## Context actions only use affordances advertised by the active backend.

const REACH := 1.4
const FACING_DOT := 0.55

static func choices(device: Dictionary) -> Array[Dictionary]:
	var result: Array[Dictionary] = []
	var actions: Dictionary = device.get("actions", {})
	var attrs: Dictionary = device.get("attributes", {})
	var state: String = str(attrs.get("state", ""))
	if state in ["on", "off"] or attrs.has("1.OnOff.OnOff"):
		var on: bool = state == "on" or bool(attrs.get("1.OnOff.OnOff", false))
		var action := "turn_off" if on else "turn_on"
		if actions.has(action):
			result.append({"action": action, "label": "Turn off" if on else "Turn on"})
	if attrs.has("switch") and (actions.has("switch_turn_on") or actions.has("switch_turn_off")):
		var sw_on: bool = str(attrs.get("switch", "off")) == "on"
		var sw_action := "switch_turn_off" if sw_on else "switch_turn_on"
		if actions.has(sw_action):
			result.append({"action": sw_action, "label": "Turn off" if sw_on else "Turn on"})
	if attrs.has("climate") and (actions.has("climate_turn_on") or actions.has("climate_turn_off")):
		var ac_on: bool = str(attrs.get("climate", "off")) != "off"
		var ac_action := "climate_turn_off" if ac_on else "climate_turn_on"
		if actions.has(ac_action):
			result.append({"action": ac_action, "label": "Turn AC off" if ac_on else "Turn AC on"})
	if attrs.has("fan") and (actions.has("fan_turn_on") or actions.has("fan_turn_off")):
		var fan_on: bool = str(attrs.get("fan", "off")) == "on"
		var fan_action := "fan_turn_off" if fan_on else "fan_turn_on"
		if actions.has(fan_action):
			result.append({"action": fan_action, "label": "Purifier off" if fan_on else "Purifier on"})
	var cover_state: String = str(attrs.get("cover", state))
	if actions.has("open_cover") or actions.has("close_cover") or actions.has("cover_open_cover") or actions.has("cover_close_cover"):
		var open_act := "cover_open_cover" if actions.has("cover_open_cover") else "open_cover"
		var close_act := "cover_close_cover" if actions.has("cover_close_cover") else "close_cover"
		var stop_act := "cover_stop_cover" if actions.has("cover_stop_cover") else "stop_cover"
		var noun := "window" if actions.has("cover_open_cover") else "blinds"
		var position: float = attrs.get("current_position", 0)
		if cover_state in ["opening", "closing"] and actions.has(stop_act):
			result.append({"action": stop_act, "label": "Stop " + noun})
		if position < 100 and cover_state != "opening" and actions.has(open_act):
			result.append({"action": open_act, "label": "Open " + noun})
		if position > 0 and cover_state != "closing" and actions.has(close_act):
			result.append({"action": close_act, "label": "Close " + noun})
	return result


static func find_target(view) -> Dictionary:
	if not is_instance_valid(view.resident) or not view.resident.controls_enabled:
		return {}
	var person = view.resident
	var room: Dictionary = view.last_state.get("rooms", {}).get(person.current_room, {})
	var facing: Vector3 = person.model.global_basis.z
	facing.y = 0
	facing = facing.normalized()
	var nearest := INF
	var found: Dictionary = {}
	for device in room.get("devices", []):
		var available := choices(device)
		var id: String = device["device_id"]
		if available.is_empty() or not view.device_visuals.has(id):
			continue
		var visual: Dictionary = view.device_visuals[id]
		var model: Node3D = visual["root"]
		var size: Vector3 = visual["size"]
		var local: Vector3 = model.to_local(person.global_position)
		var surface := Vector3(clampf(local.x, -size.x / 2, size.x / 2), local.y, clampf(local.z, -size.z / 2, size.z / 2))
		var distance: float = local.distance_to(surface)
		var offset: Vector3 = model.global_position - person.global_position
		offset.y = 0
		if distance > REACH or distance >= nearest or offset.normalized().dot(facing) < FACING_DOT:
			continue
		var eye: Vector3 = person.global_position + Vector3(0, 1.1, 0)
		var target: Vector3 = model.to_global(Vector3(0, size.y / 2, 0))
		if absf(eye.y - target.y) > 1.8:
			continue
		var ray := PhysicsRayQueryParameters3D.create(eye, target, 3)
		var hit: Dictionary = view.get_world_3d().direct_space_state.intersect_ray(ray)
		if hit.is_empty() or str(hit["collider"].get_meta("device_id", "")) != id:
			continue
		nearest = distance
		found = {"id": id, "room": person.current_room, "device": device, "choices": available,
			"anchor": model.to_global(Vector3(0, size.y + 0.3, 0))}
	return found
