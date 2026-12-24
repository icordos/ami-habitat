extends CharacterBody3D
## Local, camera-relative locomotion. Backend room presence is reported by main.gd.
signal room_changed(room_id: String)

const Props = preload("res://props.gd")
const SPEED := 2.6
var camera: Camera3D
var room_bounds: Dictionary = {}
var current_room := ""
var spawn := Vector3.ZERO
var manual_direction := Vector3.ZERO # Used by the movement integration test.
var controls_enabled := true
var model := Node3D.new()
var limbs: Array[Node3D] = []
var gait := 0.0

func _ready() -> void:
	name = "Resident"
	collision_layer = 4
	collision_mask = 3
	floor_snap_length = 0.25
	var collision := CollisionShape3D.new()
	var capsule := CapsuleShape3D.new()
	capsule.radius = 0.23
	capsule.height = 1.65
	collision.shape = capsule
	collision.position.y = 0.84
	add_child(collision)
	add_child(model)
	_build_person()
	for entry in [["walk_left", KEY_A, KEY_LEFT], ["walk_right", KEY_D, KEY_RIGHT],
		["walk_forward", KEY_W, KEY_UP], ["walk_back", KEY_S, KEY_DOWN]]:
		if not InputMap.has_action(entry[0]):
			InputMap.add_action(entry[0])
			for key in [entry[1], entry[2]]:
				var event := InputEventKey.new()
				event.physical_keycode = key
				InputMap.action_add_event(entry[0], event)

func _build_person() -> void:
	var skin := Color("c58f6b")
	var shirt := Color("218898")
	var pants := Color("263456")
	Props.sphere(model, Vector3(0, 1.14, 0), Vector3(0.54, 0.68, 0.34), shirt)
	Props.box(model, Vector3(0, 0.84, 0), Vector3(0.4, 0.17, 0.27), pants)
	Props.cylinder(model, Vector3(0, 1.48, 0), 0.09, 0.17, skin)
	Props.sphere(model, Vector3(0, 1.68, 0), Vector3(0.39, 0.44, 0.36), skin)
	Props.sphere(model, Vector3(0, 1.82, -0.025), Vector3(0.42, 0.23, 0.38), Color("443b34"))
	Props.sphere(model, Vector3(-0.09,1.87,0.07), Vector3(0.31,0.18,0.28),Color("593226"))
	Props.sphere(model, Vector3(0.1,1.85,0.08), Vector3(0.24,0.15,0.21),Color("502c23"))
	Props.cylinder(model,Vector3(0,1.42,0),0.155,0.07,Color("ffa857"))
	Props.box(model,Vector3(0,1.18,0.169),Vector3(0.021,0.43,0.012),Color("ffd19a"))
	Props.sphere(model, Vector3(0, 1.64, 0.18), Vector3(0.065, 0.075, 0.08), skin)
	for side in [-1, 1]:
		Props.sphere(model, Vector3(side * 0.087, 1.71, 0.166), Vector3(0.035, 0.037, 0.024), Color("303c36"))
		var arm := Props.group(model, Vector3(side * 0.31, 1.34, 0))
		Props.sphere(arm, Vector3(0, -0.13, 0), Vector3(0.20, 0.34, 0.21), shirt)
		Props.cylinder(arm, Vector3(0, -0.35, 0), 0.075, 0.28, skin)
		Props.sphere(arm, Vector3(0, -0.52, 0), Vector3(0.14, 0.17, 0.14), skin)
		limbs.append(arm)
		var leg := Props.group(model, Vector3(side * 0.115, 0.82, 0))
		Props.cylinder(leg, Vector3(0, -0.33, 0), 0.105, 0.66, pants, 0.12)
		Props.sphere(leg, Vector3(0, -0.705, 0.045), Vector3(0.22, 0.19, 0.38), Color("e06636"))
		Props.box(leg, Vector3(0, -0.785, 0.05), Vector3(0.195, 0.052, 0.305), Color("fff3e1"))
		limbs.append(leg)
	var marker := Props.group(self, Vector3(0, 2.39, 0))
	Props.cylinder(marker, Vector3(0, 0.13, 0), 0.15, 0.26, Color("7affd6"), 0)
	var lower := Props.cylinder(marker, Vector3(0, -0.13, 0), 0.15, 0.26, Color("16c7af"), 0)
	lower.rotation.x = PI

func respawn() -> void:
	position = spawn
	velocity = Vector3.ZERO
	_detect_room()

func _physics_process(delta: float) -> void:
	var direction := manual_direction
	if controls_enabled and direction.is_zero_approx() and is_instance_valid(camera):
		var input := Input.get_vector("walk_left", "walk_right", "walk_forward", "walk_back")
		var right := camera.global_basis.x
		var forward := camera.global_basis.z
		right.y = 0
		forward.y = 0
		direction = right.normalized() * input.x + forward.normalized() * input.y
	var speed := SPEED * (1.65 if controls_enabled and Input.is_physical_key_pressed(KEY_SHIFT) else 1.0)
	direction.y = 0
	direction = direction.limit_length()
	velocity.x = direction.x * speed
	velocity.z = direction.z * speed
	velocity.y -= 18 * delta
	if is_on_floor() and controls_enabled and Input.is_physical_key_pressed(KEY_SPACE):
		velocity.y = 4.0
	move_and_slide()
	if position.y < -3:
		respawn()
	var horizontal_speed := Vector2(get_real_velocity().x, get_real_velocity().z).length()
	if not direction.is_zero_approx():
		model.rotation.y = lerp_angle(model.rotation.y, atan2(direction.x, direction.z), minf(1, delta * 12))
	if horizontal_speed > 0.1:
		gait += delta * horizontal_speed * 4.5
	var swing := sin(gait) * minf(horizontal_speed / SPEED, 1.0) * 0.48
	for i in range(limbs.size()):
		limbs[i].rotation.x = swing * (1 if i in [0, 3] else -1)
	model.position.y = absf(sin(gait)) * minf(horizontal_speed / SPEED, 1.0) * 0.025
	_detect_room()

func _detect_room() -> void:
	var next_room := ""
	var point := Vector2(position.x, position.z)
	for id in room_bounds:
		var bounds: Rect2 = room_bounds[id]
		if bounds.grow(-0.10).has_point(point):
			next_room = id
			break
	if next_room != current_room:
		current_room = next_room
		room_changed.emit(current_room)
