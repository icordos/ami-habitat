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
	if actions.has("open_cover") or actions.has("close_cover"):
		var position: float = attrs.get("current_position", 0)
		if state in ["opening", "closing"] and actions.has("stop_cover"):
			result.append({"action": "stop_cover", "label": "Stop blinds"})
		if position < 100 and state != "opening" and actions.has("open_cover"):
			result.append({"action": "open_cover", "label": "Open blinds"})
		if position > 0 and state != "closing" and actions.has("close_cover"):
			result.append({"action": "close_cover", "label": "Close blinds"})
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
