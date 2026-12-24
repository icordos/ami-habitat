extends RefCounted
## Original procedural furniture. No external art or game assets required.

const Surfaces = preload("res://surfaces.gd")
const CREAM := Color("f4efe3")
const WOOD := Color("98704d")
const DARK := Color("354846")
const METAL := Color("9caaa9")
const GREEN := Color("588564")
const SENSOR_TYPES := ["temperature_sensor", "humidity_sensor", "illuminance_sensor", "pm10_sensor", "person_counter", "clock_sensor", "weather_station", "multisensor", "thermal_camera", "flood_sensor"]

static func solid(p: Node3D, at: Vector3, size: Vector3) -> StaticBody3D:
	var body := StaticBody3D.new()
	body.collision_layer = 2
	body.collision_mask = 0
	body.position = at
	p.add_child(body)
	var collision := CollisionShape3D.new()
	var shape := BoxShape3D.new()
	shape.size = size
	collision.shape = shape
	body.add_child(collision)
	return body

static func material(color: Color, roughness: float = 0.8) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = color
	m.roughness = roughness
	return m

static func box(p: Node3D, at: Vector3, size: Vector3, color: Color) -> MeshInstance3D:
	var n := MeshInstance3D.new()
	var mesh := BoxMesh.new()
	mesh.size = size
	n.mesh = mesh
	n.material_override = material(color)
	n.position = at
	p.add_child(n)
	return n

static func cylinder(p: Node3D, at: Vector3, radius: float, height: float, color: Color, top: float = -1.0) -> MeshInstance3D:
	var n := MeshInstance3D.new()
	var mesh := CylinderMesh.new()
	mesh.bottom_radius = radius
	mesh.top_radius = radius if top < 0 else top
	mesh.height = height
	mesh.radial_segments = 24
	n.mesh = mesh
	n.material_override = material(color)
	n.position = at
	p.add_child(n)
	return n

static func sphere(p: Node3D, at: Vector3, size: Vector3, color: Color) -> MeshInstance3D:
	var n := MeshInstance3D.new()
	var mesh := SphereMesh.new()
	mesh.radius = 0.5
	mesh.height = 1.0
	mesh.radial_segments = 16
	mesh.rings = 8
	n.mesh = mesh
	n.material_override = material(color)
	n.position = at
	n.scale = size
	p.add_child(n)
	return n

static func group(p: Node3D, at: Vector3, angle: float = 0) -> Node3D:
	var n := Node3D.new()
	n.position = at
	n.rotation.y = angle
	p.add_child(n)
	return n

static func legs(p: Node3D, w: float, d: float, height: float, color: Color = WOOD) -> void:
	for x in [-1, 1]:
		for z in [-1, 1]:
			box(p, Vector3(x * w / 2, height / 2, z * d / 2), Vector3(0.09, height, 0.09), color)

static func rug(p: Node3D, at: Vector3, size: Vector2, color: Color) -> void:
	Surfaces.rug(p, at, size, color)

static func warm_light(p: Node3D, at: Vector3, radius: float) -> void:
	var glow := OmniLight3D.new()
	glow.position = at
	glow.light_color = Color("ffae59")
	glow.omni_range = radius
	glow.light_energy = 0.65
	p.add_child(glow)

static func gallery(wall: Node3D, length: float) -> void:
	for side in [-1,1]:
		var at := Vector3(side*(length/4+0.46),1.64,0.15)
		box(wall, at, Vector3(1.13,1.33,0.12),Color("5d362a"))
		var canvas := box(wall, at+Vector3(0,0,0.07), Vector3(1.02,1.22,0.03),Color.WHITE)
		canvas.mesh = QuadMesh.new()
		canvas.mesh.size = Vector2(1.02,1.22)
		canvas.material_override.albedo_texture = Surfaces.print_texture(side > 0)

static func shelving(p: Node3D, w: float, d: float) -> void:
	for side in [-1,1]:
		var g := group(p,Vector3(side*(w/4+0.46),0,-d/2+0.39))
		if side < 0:
			solid(g,Vector3(0,0.99,0),Vector3(1.65,1.98,0.54))
			box(g,Vector3(0,1.0,-0.2),Vector3(1.64,2.0,0.1),Color("5a3830"))
			for x in [-0.8,0.8]:
				box(g,Vector3(x,1.0,0),Vector3(0.1,2.0,0.48),WOOD)
			for i in range(5):
				var y := 0.1 + i*0.47
				box(g,Vector3(0,y,0),Vector3(1.64,0.075,0.52),Color("b87746"))
				if i < 4:
					books(g,Vector3(-0.65+i%2*0.75,y+0.04,0.05))
					if i%2 == 0:
						books(g,Vector3(0.02,y+0.04,0.05))
					else:
						box(g,Vector3(-0.43,y+0.19,0.04),Vector3(0.53,0.28,0.37),Color("b78053"))
						box(g,Vector3(-0.43,y+0.21,0.23),Vector3(0.16,0.05,0.03),CREAM)
			plant(g,Vector3(0.48,2.02,0),0.54)
			warm_light(g,Vector3(-0.2,1.52,0.63),2.35)
			for i in [1,2,3,4]:
				var strip := box(g,Vector3(0,0.05 + i*0.47,0.18),Vector3(1.46,0.021,0.026),Color("ffcc82"))
				strip.material_override.emission_enabled = true
				strip.material_override.emission = Color("ff9c45")
		else:
			cabinet(g,Vector3(0,0,0.13),Color("3c6865"),1.7)
			plant(g,Vector3(0.49,1,0.12),0.86)
			books(g,Vector3(-0.7,1,0.2))
			var clock := cylinder(g,Vector3(0,1.94,-0.2),0.37,0.095,DARK)
			clock.rotation.x = PI/2
			cylinder(clock,Vector3(0,0.055,0),0.328,0.026,CREAM)
			for i in range(12):
				var tick := group(clock,Vector3.ZERO,TAU*i/12)
				box(tick,Vector3(0,0.075,0.27),Vector3(0.016,0.01,0.05),DARK)
			var hour := group(clock, Vector3.ZERO)
			var minute := group(clock, Vector3.ZERO)
			box(hour, Vector3(0,0.08,-0.085), Vector3(0.035,0.02,0.19), DARK)
			box(minute, Vector3(0,0.082,-0.12), Vector3(0.025,0.02,0.26), DARK)
			p.set_meta("clock_hands", [hour, minute])
			warm_light(g,Vector3(-0.25,1.7,0.47),2.6)
			for x in [-0.76,0.76]:
				box(g,Vector3(x,1.92,-0.23),Vector3(0.12,0.37,0.13),Color("765039"))
				var shade := cylinder(g,Vector3(x,1.95,-0.10),0.10,0.29,Color("ffbe6e"))
				shade.material_override.emission_enabled = true
				shade.material_override.emission = Color("ff9766")

static func plant(p: Node3D, at: Vector3, size: float = 1.0) -> void:
	var g := group(p, at)
	g.scale = Vector3.ONE * size
	cylinder(g, Vector3(0, 0.2, 0), 0.21, 0.4, Color("b77d5d"), 0.29)
	cylinder(g,Vector3(0,0.37,0),0.305,0.055,Color("ffcd92"))
	cylinder(g, Vector3(0, 0.41, 0), 0.25, 0.025, Color("514d37"))
	for i in range(7):
		var a := i * TAU / 7
		var leaf := sphere(g, Vector3(sin(a) * 0.18, 0.72 + (i % 3) * 0.08, cos(a) * 0.18), Vector3(0.24, 0.86, 0.32), [Color("216b53"),Color("508e42"),Color("91b446")][i%3])
		leaf.rotation = Vector3(cos(a) * 0.45, a, sin(a) * 0.45)

static func sofa(p: Node3D, at: Vector3, accent: Color, angle: float = 0) -> void:
	var g := group(p, at, angle)
	Surfaces.contact(g, Vector3.UP*0.046, Vector2(4.3,2.1))
	solid(g, Vector3(0, 0.55, 0), Vector3(2.9, 1.1, 1.08))
	legs(g, 2.5, 0.8, 0.22, DARK)
	box(g, Vector3(0, 0.38, 0), Vector3(2.9, 0.4, 1.05), accent.darkened(0.14))
	box(g, Vector3(0, 0.82, -0.44), Vector3(2.9, 0.73, 0.27), accent)
	for x in [-1, 1]:
		box(g, Vector3(x * 1.34, 0.68, 0), Vector3(0.27, 0.53, 1.08), accent)
	for x in [-0.87, 0, 0.87]:
		box(g, Vector3(x, 0.62, 0.04), Vector3(0.81, 0.19, 0.77), accent.lightened(0.13))
	for x in [-0.95, 0.95]:
		var cushion := box(g, Vector3(x, 0.88, -0.21), Vector3(0.43, 0.44, 0.18), Color("e5cc9c"))
		cushion.rotation.z = x * 0.18

static func table(p: Node3D, at: Vector3, size: Vector2, height: float = 0.85) -> Node3D:
	var g := group(p, at)
	Surfaces.contact(g, Vector3.UP*0.046, Vector2(size.x*1.65,size.y*2.15))
	solid(g, Vector3(0, height / 2, 0), Vector3(size.x, height + 0.12, size.y))
	legs(g, size.x - 0.25, size.y - 0.25, height - 0.08)
	box(g, Vector3(0, height, 0), Vector3(size.x, 0.12, size.y), WOOD.lightened(0.14))
	return g

static func chair(p: Node3D, at: Vector3, accent: Color, angle: float = 0) -> void:
	var g := group(p, at, angle)
	Surfaces.contact(g, Vector3.UP*0.046, Vector2(1.3,1.25))
	solid(g, Vector3(0, 0.57, 0), Vector3(0.61, 1.14, 0.61))
	legs(g, 0.43, 0.43, 0.46)
	box(g, Vector3(0, 0.49, 0), Vector3(0.61, 0.12, 0.61), accent)
	box(g, Vector3(0, 0.86, -0.26), Vector3(0.6, 0.67, 0.10), accent)

static func books(p: Node3D, at: Vector3) -> void:
	for i in range(4):
		box(p, at + Vector3(i * 0.12, 0.17, 0), Vector3(0.1, 0.28 + (i % 2) * 0.09, 0.23), [Color("b87961"), Color("739797"), Color("d0bd8c"), Color("677f68")][i])

static func cabinet(p: Node3D, at: Vector3, accent: Color, width: float = 1) -> void:
	solid(p, at + Vector3(0, 0.49, 0), Vector3(width + 0.04, 0.98, 0.72))
	box(p, at + Vector3(0, 0.46, 0), Vector3(width, 0.9, 0.66), accent)
	box(p, at + Vector3(0, 0.94, 0), Vector3(width + 0.04, 0.1, 0.72), CREAM)
	box(p, at + Vector3(0, 0.46, 0.338), Vector3(width - 0.07, 0.76, 0.025), accent.lightened(0.08))
	box(p, at + Vector3(0, 0.73, 0.363), Vector3(0.26, 0.035, 0.035), Color("c7ae76"))

static func industrial_wall_conduit(wall: Node3D, length: float) -> void:
	# Galvanized cable tray, conduit runs, and technical placards instead of home paintings.
	for y in [1.92, 2.08]:
		box(wall, Vector3(0, y, 0.11), Vector3(length - 0.6, 0.045, 0.06), Color("79848d"))
	for side in [-1, 1]:
		var x: float = side * (length / 4.0 + 0.42)
		box(wall, Vector3(x, 1.56, 0.12), Vector3(0.86, 0.62, 0.08), Color("465059"))
		box(wall, Vector3(x, 1.56, 0.165), Vector3(0.76, 0.50, 0.02), Color("d5dde2"))
		box(wall, Vector3(x, 1.72, 0.18), Vector3(0.68, 0.09, 0.015), Color("d49f2a") if side < 0 else Color("3c7685"))
		for row in range(3):
			box(wall, Vector3(x - 0.08, 1.56 - row * 0.1, 0.18), Vector3(0.46, 0.032, 0.01), Color("5b6670"))


static func _steel_rack(p: Node3D, at: Vector3, width: float, height: float, depth: float, accent: Color) -> Node3D:
	var g := group(p, at)
	Surfaces.contact(g, Vector3.UP * 0.046, Vector2(width * 1.45, depth * 1.65))
	solid(g, Vector3(0, height / 2.0, 0), Vector3(width + 0.06, height, depth + 0.06))
	box(g, Vector3(0, height / 2.0, 0), Vector3(width, height, depth), Color("363f47"))
	box(g, Vector3(0, height / 2.0, depth / 2.0 + 0.01), Vector3(width - 0.1, height - 0.12, 0.025), Color("252c33"))
	var units := int(height / 0.26)
	for i in range(1, units):
		var y := 0.16 + i * 0.22
		if y > height - 0.15:
			break
		box(g, Vector3(0, y, depth / 2.0 + 0.028), Vector3(width - 0.16, 0.14, 0.02), Color("4b5660"))
		var led := box(g, Vector3(width * 0.34, y, depth / 2.0 + 0.042), Vector3(0.055, 0.025, 0.01), accent if i % 2 == 0 else Color("68c78a"))
		led.material_override.emission_enabled = true
		led.material_override.emission = led.material_override.albedo_color
	return g


static func _steel_workbench(p: Node3D, at: Vector3, size: Vector2, height: float = 0.9) -> Node3D:
	var g := group(p, at)
	Surfaces.contact(g, Vector3.UP * 0.046, Vector2(size.x * 1.35, size.y * 1.75))
	solid(g, Vector3(0, height / 2.0, 0), Vector3(size.x, height + 0.1, size.y))
	legs(g, size.x - 0.18, size.y - 0.18, height - 0.06, Color("4b555e"))
	box(g, Vector3(0, 0.24, 0), Vector3(size.x - 0.14, 0.045, size.y - 0.16), Color("68737c"))
	box(g, Vector3(0, height, 0), Vector3(size.x, 0.08, size.y), Color("58626b"))
	box(g, Vector3(0, height + 0.045, 0), Vector3(size.x - 0.06, 0.015, size.y - 0.06), Color("3c4952"))
	return g


static func furnish(p: Node3D, kind: String, accent: Color) -> void:
	match kind:
		"living":
			rug(p, Vector3(0, 0, 0.05), Vector2(4.3, 3.25), Color("e6d7b8"))
			sofa(p, Vector3(0, 0, -0.85), accent)
			var coffee := table(p, Vector3(0, 0, 0.72), Vector2(1.55, 0.8), 0.43)
			box(coffee, Vector3(-0.3, 0.51, 0), Vector3(0.43, 0.035, 0.3), Color("ba7968"))
			plant(coffee, Vector3(0.42, 0.5, 0), 0.35)
			chair(p, Vector3(1.65, 0, 0.65), accent.lightened(0.15), -0.8)
		"dining":
			rug(p, Vector3.ZERO, Vector2(3.8, 3.8), Color("d4c7a6"))
			var t := table(p, Vector3.ZERO, Vector2(1.75, 2.1))
			plant(t, Vector3(0, 0.92, 0), 0.45)
			for x in [-1, 1]:
				for z in [-0.64, 0.64]:
					chair(p, Vector3(x * 1.26, 0, z), accent, x * PI / 2)
				cylinder(t, Vector3(x * 0.5, 0.927, 0.5), 0.21, 0.015, CREAM)
		"kitchen":
			for x in [-1.5, -0.5, 0.5, 1.5]:
				cabinet(p, Vector3(x, 0, -1.15), accent)
			box(p, Vector3(-0.65, 1.0, -1.15), Vector3(0.75, 0.015, 0.49), METAL)
			box(p, Vector3(-0.65, 1.01, -1.15), Vector3(0.55, 0.02, 0.32), DARK)
			cylinder(p, Vector3(-0.65, 1.17, -1.42), 0.025, 0.32, METAL)
			box(p, Vector3(-0.65, 1.32, -1.31), Vector3(0.055, 0.05, 0.25), METAL)
			box(p, Vector3(0.65, 1.003, -1.15), Vector3(0.8, 0.025, 0.53), DARK)
			for x in [0.42, 0.87]:
				for z in [-1.28, -1.02]:
					cylinder(p, Vector3(x, 1.023, z), 0.095, 0.012, METAL)
			cabinet(p, Vector3(0, 0, 0.65), accent, 2.4)
			for x in [-0.7, 0.7]:
				cylinder(p, Vector3(x, 0.35, 1.4), 0.035, 0.7, DARK)
				cylinder(p, Vector3(x, 0.71, 1.4), 0.27, 0.09, WOOD)
		"bath":
			solid(p, Vector3(-0.65, 0.35, -0.6), Vector3(2.05, 0.7, 1.05))
			solid(p, Vector3(1.25, 0.5, 0.65), Vector3(0.57, 1.0, 1.0))
			box(p, Vector3(-0.65, 0.33, -0.6), Vector3(2.05, 0.65, 1.05), CREAM)
			box(p, Vector3(-0.65, 0.67, -0.6), Vector3(1.77, 0.025, 0.79), Color("a6c6c5"))
			box(p, Vector3(-0.65, 0.69, -0.6), Vector3(1.4, 0.025, 0.57), Color("c3dfda"))
			cabinet(p, Vector3(1.15, 0, -0.65), accent, 0.95)
			sphere(p, Vector3(1.15, 1.01, -0.64), Vector3(0.62, 0.13, 0.46), CREAM)
			cylinder(p, Vector3(1.15, 1.14, -0.89), 0.025, 0.25, METAL)
			sphere(p, Vector3(1.25, 0.37, 0.8), Vector3(0.52, 0.5, 0.72), CREAM)
			box(p, Vector3(1.25, 0.62, 0.39), Vector3(0.57, 0.65, 0.22), CREAM)
			rug(p, Vector3(-0.65, 0, 0.55), Vector2(1.6, 0.7), Color("e4d6bd"))
		"bedroom":
			solid(p, Vector3(0, 0.45, 0), Vector3(2.2, 0.9, 2.65))
			rug(p, Vector3(0, 0, 0.15), Vector2(3.8, 3.7), Color("ded5c1"))
			box(p, Vector3(0, 0.26, 0), Vector3(2.15, 0.5, 2.6), WOOD)
			box(p, Vector3(0, 0.62, 0), Vector3(2.08, 0.3, 2.5), CREAM)
			box(p, Vector3(0, 0.81, 0.42), Vector3(2.12, 0.12, 1.64), accent)
			box(p, Vector3(0, 0.77, -1.3), Vector3(2.24, 1.4, 0.17), WOOD)
			for x in [-0.52, 0.52]:
				box(p, Vector3(x, 0.84, -0.83), Vector3(0.84, 0.16, 0.5), CREAM)
			cabinet(p, Vector3(-1.6, 0, -0.9), accent, 0.65)
		"office":
			rug(p, Vector3.ZERO, Vector2(4.15, 3.32), Color("28747a"))
			var desk := table(p, Vector3(0, 0, -0.6), Vector2(2.6, 0.95))
			box(desk,Vector3(0,0.66,-0.36), Vector3(2.4,0.3,0.1),Color("704230"))
			box(desk,Vector3(-0.93,0.5,0),Vector3(0.54,0.69,0.75),Color("754130"))
			for y in [0.29,0.53,0.73]:
				box(desk,Vector3(-0.93,y,0.38),Vector3(0.53,0.174,0.05),Color("ba7040"))
				box(desk,Vector3(-0.93,y,0.42),Vector3(0.17,0.026,0.025),CREAM)
			box(desk,Vector3(0,1.06,-0.18),Vector3(0.11,0.28,0.09),DARK)
			box(desk,Vector3(0,0.93,-0.18),Vector3(0.47,0.04,0.26),DARK)
			box(desk, Vector3(0, 1.41, -0.17), Vector3(1.14, 0.7, 0.08),Color("212334"))
			var screen := box(desk, Vector3(0, 1.41, -0.12), Vector3(1.06, 0.62, 0.012), Color.WHITE)
			screen.mesh = QuadMesh.new()
			screen.mesh.size = Vector2(1.06,0.62)
			screen.material_override.albedo_texture = Surfaces.print_texture(false)
			screen.material_override.emission_enabled = true
			screen.material_override.emission = Color("26404b")
			box(desk, Vector3(0, 0.925, 0.22), Vector3(1.18,0.018,0.41), DARK)
			box(desk, Vector3(-0.07, 0.95, 0.22), Vector3(0.65, 0.03, 0.2), CREAM)
			for i in range(3):
				box(desk, Vector3(-0.07, 0.971, 0.16+i*0.056), Vector3(0.58, 0.012, 0.028), METAL)
			sphere(desk,Vector3(0.43,0.96,0.23),Vector3(0.105,0.08,0.15),CREAM)
			books(desk, Vector3(0.74, 0.92, -0.17))
			plant(desk,Vector3(-1,0.915,-0.16),0.5)
			cylinder(desk,Vector3(-0.83,1.01,0.25),0.084,0.19,Color("f79f39"))
			cylinder(desk,Vector3(-0.83,1.11,0.25),0.07,0.01,Color("533229"))
			chair(p, Vector3(0, 0, 0.62), accent, PI-0.33)
			box(p,Vector3(0,0.87,0.91),Vector3(0.49,0.12,0.08),WOOD).rotation.y=-0.33
		"utility":
			var bench := table(p, Vector3(0, 0, -0.65), Vector2(3.1, 0.9))
			for i in range(3):
				box(bench, Vector3(-0.8 + i * 0.7, 1.0, 0), Vector3(0.48, 0.18, 0.55), CREAM.darkened(i * 0.06))
			for x in [-0.8, 0.8]:
				solid(p, Vector3(x, 0.35, 0.65), Vector3(0.85, 0.7, 0.85))
				cylinder(p, Vector3(x, 0.35, 0.65), 0.37, 0.65, Color("bca37b"), 0.45)
				for y in [0.17, 0.34, 0.51]:
					cylinder(p, Vector3(x, y, 0.65), 0.4, 0.025, Color("a48a64"), 0.4)
		"lab_garage":
			# Industrial IoT test bench, equipment rack, and floor safety marking.
			var bench := _steel_workbench(p, Vector3(-0.65, 0, -0.45), Vector2(2.4, 0.95))
			# Dual test monitors + oscilloscope on the ESD bench.
			for mx in [-0.55, 0.35]:
				box(bench, Vector3(mx, 1.24, -0.18), Vector3(0.72, 0.44, 0.06), Color("242b33"))
				var scr := box(bench, Vector3(mx, 1.24, -0.145), Vector3(0.64, 0.36, 0.015), Color("1f4252"))
				scr.material_override.emission_enabled = true
				scr.material_override.emission = Color("2e687a")
				box(bench, Vector3(mx, 0.98, -0.18), Vector3(0.1, 0.16, 0.08), Color("4f5962"))
			box(bench, Vector3(0.92, 1.08, 0.05), Vector3(0.38, 0.24, 0.32), Color("adb6bc"))
			box(bench, Vector3(0.92, 1.11, 0.215), Vector3(0.24, 0.14, 0.015), Color("1e4d45"))
			_steel_rack(p, Vector3(1.55, 0, -0.45), 0.85, 1.72, 0.78, accent)
			# Floor safety zone markings around the test bay.
			for z in [-1.25, 0.42]:
				box(p, Vector3(0.25, 0.036, z), Vector3(4.3, 0.008, 0.07), accent)
			return
		"lab_wet":
			# Peroni 22 wet-lab / utility sink bay (monitoring zone for the 5 flood sensors).
			var counter := _steel_workbench(p, Vector3(0, 0, -0.65), Vector2(3.1, 0.88))
			box(counter, Vector3(-0.75, 0.95, 0), Vector3(0.84, 0.04, 0.56), Color("aeb8be"))
			box(counter, Vector3(-0.75, 0.96, 0), Vector3(0.66, 0.05, 0.4), Color("46535c"))
			cylinder(counter, Vector3(-0.75, 1.15, -0.28), 0.025, 0.34, METAL)
			box(counter, Vector3(-0.75, 1.32, -0.16), Vector3(0.05, 0.045, 0.24), METAL)
			# Exposed copper/steel water supply pipes and manifold.
			for px in [-0.2, 0.55, 1.15]:
				cylinder(counter, Vector3(px, 0.45, -0.32), 0.032, 0.86, Color("b8734d") if px < 0.6 else Color("77838c"))
			# Floor drain grating in center of wet-lab zone.
			box(p, Vector3(0, 0.038, 0.48), Vector3(0.68, 0.01, 0.68), Color("4c565e"))
			for i in range(-2, 3):
				box(p, Vector3(0, 0.045, 0.48 + i * 0.11), Vector3(0.58, 0.008, 0.035), Color("88949c"))
			return
		"telemetry_bay":
			# Telemetrie metering & network telemetry racks.
			_steel_rack(p, Vector3(-0.85, 0, -0.45), 0.9, 1.78, 0.82, accent)
			_steel_rack(p, Vector3(0.25, 0, -0.45), 0.9, 1.78, 0.82, Color("68c78a"))
			var desk := _steel_workbench(p, Vector3(1.5, 0, -0.45), Vector2(1.25, 0.8), 0.86)
			box(desk, Vector3(0, 1.18, -0.1), Vector3(0.66, 0.4, 0.06), Color("242b33"))
			var m := box(desk, Vector3(0, 1.18, -0.065), Vector3(0.58, 0.32, 0.015), Color("204754"))
			m.material_override.emission_enabled = true
			m.material_override.emission = Color("317082")
			return
		"inverter_room":
			# Invertoare: 48V LiFePO4 battery bank rack + DC busbar enclosure.
			var rack := _steel_rack(p, Vector3(-0.75, 0, -0.45), 1.25, 1.65, 0.84, accent)
			# DC busbar & safety disconnect switch beside the battery rack.
			box(rack, Vector3(0.95, 0.9, 0), Vector3(0.42, 0.62, 0.3), Color("c8cfd4"))
			box(rack, Vector3(0.95, 0.96, 0.16), Vector3(0.16, 0.16, 0.04), Color("c43d33"))
			box(p, Vector3(-0.75, 0.036, 0.48), Vector3(2.5, 0.008, 0.07), Color("d49f2a"))
			return
		"solar_bay":
			# SolarEdge PV combiner & AC/DC grid switchgear cabinet.
			_steel_rack(p, Vector3(-0.75, 0, -0.45), 1.1, 1.68, 0.78, accent)
			var panel := group(p, Vector3(0.85, 0, -0.45))
			solid(panel, Vector3(0, 0.75, 0), Vector3(1.1, 1.5, 0.65))
			box(panel, Vector3(0, 0.75, 0), Vector3(1.05, 1.48, 0.58), Color("adb6bd"))
			box(panel, Vector3(0, 1.24, 0.305), Vector3(0.84, 0.12, 0.02), accent)
			box(panel, Vector3(0, 0.88, 0.305), Vector3(0.46, 0.28, 0.025), Color("232c33"))
			box(p, Vector3(0.05, 0.036, 0.48), Vector3(2.9, 0.008, 0.07), Color("d49f2a"))
			return
	plant(p, Vector3(-2.63, 0, -1.47), 1.19)

static func device(p: Node3D, id: String, type: String, at: Vector3, angle: float = 0) -> Dictionary:
	var g := group(p, at, angle)
	g.name = id
	if at.y < 0.08:
		Surfaces.contact(g,Vector3.UP*0.009,Vector2(1.24,1.1))
	var dimensions := Vector3(0.78, 1.05, 0.7)
	match type:
		"temperature_sensor", "humidity_sensor", "illuminance_sensor", "pm10_sensor", "person_counter", "clock_sensor", "weather_station", "multisensor", "thermal_camera", "flood_sensor":
			dimensions = Vector3(0.38, 1.12, 0.30)
			var accent: Color = {
				"temperature_sensor": Color("c78365"), "humidity_sensor": Color("689cad"),
				"illuminance_sensor": Color("c6ae57"), "pm10_sensor": Color("8e8ba8"),
				"person_counter": Color("7bb27a"), "clock_sensor": Color("7596a4"),
				"weather_station": Color("689cad"), "multisensor": Color("7bb27a"),
				"thermal_camera": Color("c76f54"), "flood_sensor": Color("5b8fa8"),
			}[type]
			cylinder(g, Vector3(0, 0.035, 0), 0.18, 0.07, METAL)
			box(g, Vector3(0, 0.40, 0), Vector3(0.07, 0.78, 0.07), METAL)
			box(g, Vector3(0, 0.92, 0), Vector3(0.38, 0.4, 0.24), CREAM)
			box(g, Vector3(0, 1.085, 0.13), Vector3(0.32, 0.045, 0.025), accent)
			box(g, Vector3(0, 0.95, 0.13), Vector3(0.30, 0.18, 0.025), DARK)
			var readout := Label3D.new()
			readout.name = "Readout"
			readout.position = Vector3(0, 0.95, 0.15)
			readout.pixel_size = 0.003
			readout.font_size = 24
			readout.outline_size = 0
			readout.modulate = Color("c6e4c1")
			g.add_child(readout)
			var label := Label3D.new()
			label.text = {
				"temperature_sensor": "°C", "humidity_sensor": "% RH", "illuminance_sensor": "LUX",
				"pm10_sensor": "PM10", "person_counter": "PEOPLE", "clock_sensor": "CLOCK",
				"weather_station": "WEATHER", "multisensor": "OPTIX",
				"thermal_camera": "THERMAL", "flood_sensor": "FLOOD",
			}[type]
			label.position = Vector3(0, 0.81, 0.14)
			label.pixel_size = 0.0025
			label.font_size = 22
			label.outline_size = 0
			label.modulate = DARK
			g.add_child(label)
		"laundry_washer", "laundry_dryer":
			box(g, Vector3(0, 0.49, 0), Vector3(0.83, 0.97, 0.75), CREAM)
			box(g, Vector3(0, 0.84, 0.39), Vector3(0.77, 0.18, 0.035), METAL)
			var rim := cylinder(g, Vector3(0, 0.46, 0.405), 0.28, 0.065, METAL)
			rim.rotation.x = PI / 2
			var door := cylinder(g, Vector3(0, 0.46, 0.447), 0.215, 0.02, Color("465c62"))
			door.rotation.x = PI / 2
			var dial := cylinder(g, Vector3(0.24, 0.84, 0.42), 0.053, 0.04, DARK)
			dial.rotation.x = PI / 2
		"refrigerator", "freezer":
			dimensions.y = 1.95
			box(g, Vector3(0, 0.95, 0), Vector3(0.84, 1.9, 0.76), Color("d6ddda"))
			for y in [0.56, 1.52]:
				box(g, Vector3(0, y, 0.39), Vector3(0.78, 0.85 if y < 1 else 0.65, 0.04), CREAM)
				box(g, Vector3(0.27, y, 0.44), Vector3(0.035, 0.3, 0.045), METAL)
		"dishwasher":
			cabinet(g, Vector3.ZERO, METAL, 0.83)
			box(g, Vector3(0, 0.84, 0.36), Vector3(0.74, 0.11, 0.045), DARK)
		"tv":
			dimensions = Vector3(1.5, 1.45, 0.6)
			cabinet(g, Vector3.ZERO, WOOD, 1.65)
			box(g, Vector3(0, 1.37, 0), Vector3(1.49, 0.86, 0.11), DARK)
			box(g, Vector3(0, 1.37, 0.062), Vector3(1.36, 0.73, 0.015), Color("436878"))
		"on_off_light", "dimmable_light", "color_light":
			dimensions = Vector3(0.65, 1.95, 0.65)
			cylinder(g, Vector3(0, 0.07, 0), 0.28, 0.1, DARK)
			cylinder(g, Vector3(0, 0.82, 0), 0.032, 1.5, Color("c2a570"))
			var shade := cylinder(g, Vector3(0, 1.69, 0), 0.37, 0.46, Color("ffd692"), 0.24)
			shade.name = "Shade"
			cylinder(g,Vector3(0,1.47,0),0.375,0.036,Color("bc643b"))
			cylinder(g,Vector3(0,1.915,0),0.25,0.03,Color("bc643b"))
			var bulb := OmniLight3D.new()
			bulb.name = "Bulb"
			bulb.position.y = 1.5
			bulb.light_color = Color("ffe2a4")
			bulb.omni_range = 4.7
			bulb.light_energy = 0.4
			g.add_child(bulb)
		"fan":
			dimensions.y = 1.6
			cylinder(g, Vector3(0, 0.05, 0), 0.3, 0.08, CREAM)
			cylinder(g, Vector3(0, 0.64, 0), 0.035, 1.2, METAL)
			var head := cylinder(g, Vector3(0, 1.28, 0), 0.33, 0.15, DARK)
			head.rotation.x = PI / 2
			var rotor := group(g, Vector3(0, 1.28, 0.09))
			rotor.name = "Rotor"
			for i in range(3):
				var blade := box(rotor, Vector3.ZERO, Vector3(0.5, 0.06, 0.015), METAL)
				blade.rotation.z = i * TAU / 3
		"timed_cover":
			# Rail sits above the real window; compress only the slats when opening.
			dimensions = Vector3(2.04, 1.55, 0.24)
			box(g, Vector3(0, 1.48, 0), Vector3(2.04, 0.12, 0.24), CREAM)
			var daylight := OmniLight3D.new()
			daylight.name = "Daylight"
			daylight.position = Vector3(0,0.94,0.36)
			daylight.light_color = Color("ffe6ae")
			daylight.omni_range = 4.2
			daylight.light_energy = 0.0
			g.add_child(daylight)
			var slats := group(g, Vector3(0, 1.36, 0.02))
			slats.name = "Slats"
			box(slats, Vector3(0,-0.65,-0.03), Vector3(1.88,1.42,0.015), Color("83583e"))
			for i in range(11):
				box(slats, Vector3(0, -i * 0.13, 0), Vector3(1.88, 0.102, 0.055), Color("e4bc88"))
			for x in [-0.71,0.71]:
				box(slats,Vector3(x,-0.65,0.05),Vector3(0.026,1.39,0.014),Color("8f5a3b"))
		"window_covering_controller":
			dimensions = Vector3(1.2, 1.9, 0.3)
			box(g, Vector3(0, 1.15, 0), Vector3(1.2, 1.5, 0.12), CREAM)
			box(g, Vector3(0, 1.15, 0.07), Vector3(1.05, 1.3, 0.04), Color("a8cbd0"))
			var slats := group(g, Vector3(0, 1.78, 0.12))
			slats.name = "Slats"
			for i in range(10):
				box(slats, Vector3(0, -i * 0.127, 0), Vector3(1.04, 0.075, 0.075), Color("e4d5b8"))
		"air_conditioner":
			dimensions = Vector3(1.15, 0.65, 0.4)
			box(g, Vector3(0, 0.32, 0), Vector3(1.18, 0.59, 0.39), CREAM)
			for i in range(5):
				box(g, Vector3(0, 0.11 + i * 0.054, 0.204), Vector3(1.02, 0.02, 0.02), METAL)
		"heat_pump":
			box(g, Vector3(0, 0.55, 0), Vector3(1, 1.1, 0.54), CREAM)
			var vent := cylinder(g, Vector3(0, 0.53, 0.3), 0.36, 0.035, DARK)
			vent.rotation.x = PI / 2
			for i in range(7):
				box(g, Vector3(0, 0.29 + i * 0.08, 0.33), Vector3(0.62, 0.017, 0.02), METAL)
		"rvc":
			dimensions = Vector3(0.7, 0.25, 0.7)
			cylinder(g, Vector3(0, 0.13, 0), 0.35, 0.24, DARK)
			cylinder(g, Vector3(0, 0.26, 0), 0.095, 0.04, METAL)
		"electrical_sensor":
			dimensions = Vector3(0.42, 0.62, 0.24)
			box(g, Vector3(0, 0.31, 0), dimensions, Color("cfd6db"))
			box(g, Vector3(0, 0.40, 0.125), Vector3(0.28, 0.18, 0.02), Color("1e2c36"))
			box(g, Vector3(0, 0.16, 0.125), Vector3(0.32, 0.05, 0.02), Color("d49f2a"))
		"hybrid_inverter":
			dimensions = Vector3(0.68, 0.96, 0.30)
			box(g, Vector3(0, 0.48, 0), dimensions, Color("cad3d8"))
			box(g, Vector3(0, 0.62, 0.155), Vector3(0.38, 0.20, 0.02), Color("1a2d36"))
			box(g, Vector3(0, 0.84, 0.155), Vector3(0.54, 0.06, 0.02), Color("4a8c76"))
			for i in range(4):
				box(g, Vector3(-0.22 + i * 0.145, 0.24, 0.155), Vector3(0.08, 0.24, 0.025), Color("58646d"))
		"solar_inverter":
			dimensions = Vector3(0.66, 0.94, 0.28)
			box(g, Vector3(0, 0.52, 0), Vector3(0.64, 0.72, 0.26), Color("e4e7e8"))
			box(g, Vector3(0, 0.11, 0), Vector3(0.58, 0.22, 0.24), Color("39434b"))
			box(g, Vector3(0, 0.76, 0.14), Vector3(0.52, 0.06, 0.02), Color("d4822e"))
			box(g, Vector3(0, 0.50, 0.14), Vector3(0.34, 0.18, 0.02), Color("232e38"))
		"smart_plug":
			dimensions = Vector3(0.36, 0.58, 0.36)
			cylinder(g, Vector3(0, 0.035, 0), 0.16, 0.07, METAL)
			box(g, Vector3(0, 0.28, 0), Vector3(0.28, 0.46, 0.24), Color("d8dfe3"))
			cylinder(g, Vector3(0, 0.32, 0.13), 0.085, 0.03, Color("303a42")).rotation.x = PI / 2
		"ir_blaster", "radio_bridge":
			dimensions = Vector3(0.40, 0.62, 0.40)
			box(g, Vector3(0, 0.18, 0), Vector3(0.34, 0.34, 0.34), Color("283138"))
			cylinder(g, Vector3(0, 0.38, 0), 0.14, 0.06, Color("46535e"))
			for ax in [-0.11, 0.11]:
				cylinder(g, Vector3(ax, 0.50, -0.08), 0.015, 0.30, Color("1d2429"))
		"hub":
			dimensions = Vector3(0.46, 0.52, 0.36)
			box(g, Vector3(0, 0.24, 0), Vector3(0.42, 0.44, 0.30), Color("c7d0d6"))
			box(g, Vector3(0, 0.34, 0.155), Vector3(0.32, 0.06, 0.02), Color("2f3b45"))
			box(g, Vector3(0, 0.20, 0.155), Vector3(0.34, 0.12, 0.015), Color("677580"))
		_:
			# Air-treatment towers, with a neutral fallback for future device models.
			cylinder(g, Vector3(0, 0.5, 0), 0.3, 0.95, CREAM, 0.27)
			cylinder(g, Vector3(0, 0.99, 0), 0.25, 0.035, DARK)
			for i in range(6):
				box(g, Vector3(0, 0.25 + i * 0.06, 0.295), Vector3(0.29, 0.022, 0.015), METAL)
	var indicator := box(g, Vector3(0.16, minf(dimensions.y - 0.1, 0.82), dimensions.z / 2 + 0.035), Vector3(0.065, 0.045, 0.035), Color("6ca793"))
	if type == "timed_cover":
		indicator.position = Vector3(0.84, 1.48, 0.14)
	var collider := StaticBody3D.new()
	collider.set_meta("device_id", id)
	g.add_child(collider)
	var collision := CollisionShape3D.new()
	var shape := BoxShape3D.new()
	shape.size = dimensions
	collision.shape = shape
	collision.position.y = dimensions.y / 2
	collider.add_child(collision)
	return {"root": g, "indicator": indicator, "type": type, "size": dimensions}
