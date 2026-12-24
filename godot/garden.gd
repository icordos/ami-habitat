extends RefCounted

const Props = preload("res://props.gd")
const Surfaces = preload("res://surfaces.gd")
var rng := RandomNumberGenerator.new()
var foliage: SphereMesh
var batches := {}

# Reuse one mesh and one draw call per shade for all foliage.
func _leaf(at: Vector3, size: Vector3, color: Color) -> void:
	if not batches.has(color):
		batches[color] = []
	var basis := Basis(Vector3.UP, rng.randf_range(-PI, PI)) * Basis.from_scale(size)
	batches[color].append(Transform3D(basis, at))

func _finish(p: Node3D) -> void:
	foliage = SphereMesh.new()
	foliage.radial_segments = 10
	foliage.rings = 5
	foliage.radius = 0.5
	foliage.height = 1.0
	for shade in batches:
		var instances := MultiMesh.new()
		instances.transform_format = MultiMesh.TRANSFORM_3D
		instances.mesh = foliage
		instances.instance_count = batches[shade].size()
		for i in range(instances.instance_count):
			instances.set_instance_transform(i, batches[shade][i])
		var cluster := MultiMeshInstance3D.new()
		cluster.multimesh = instances
		cluster.material_override = Props.material(shade)
		p.add_child(cluster)

func _tree(p: Node3D, at: Vector3, size: float, color: Color) -> void:
	var g := Props.group(p, at)
	g.scale = Vector3.ONE * size
	Props.solid(g, Vector3(0, 1.1, 0), Vector3(0.3, 2.2, 0.3))
	Props.cylinder(g, Vector3(0, 1.1, 0), 0.19, 2.2, Color("754634"), 0.08)
	Surfaces.contact(g, Vector3.UP * 0.012, Vector2(3.2,3.2))
	for side in [-1,1]:
		Props.cylinder(g, Vector3(side * 0.28, 1.56, 0), 0.092, 1.0, Color("85533a"), 0.046).rotation.z = -side * 0.72
	for i in range(13):
		var a := i * 2.4
		var r := 0.93 - i * 0.063
		var offset := Vector3(sin(a) * r, 1.91 + i * 0.12, cos(a) * r)
		var ball := Vector3(1.37, 1.46, 1.36) * rng.randf_range(0.78,1.22)
		_leaf(at + offset * size, ball * size, color.lightened(floori(i/4.0) * 0.062))
		for j in range(2):
			var spot := offset + Vector3(sin(j*2.7)*0.45,0.44,cos(j*2.7)*0.45)
			_leaf(at + spot * size, Vector3(0.5,0.44,0.55) * size, color.lightened(0.16))

func _flowers(at: Vector3, radius: float, shade: Color) -> void:
	for i in range(9):
		var a := i*2.4
		var pos := at + Vector3(sin(a),0,cos(a))*radius*sqrt(i/9.0)
		var h := rng.randf_range(0.16,0.38)
		_leaf(pos+Vector3.UP*h*0.42,Vector3(0.23,h,0.26),Color("357754") if i%2 else Color("94b653"))
		_leaf(pos+Vector3.UP*h,Vector3(0.145,0.115,0.145),shade)
		_leaf(pos+Vector3.UP*(h+0.052),Vector3(0.07,0.035,0.07),Color("ffb64b"))

func build(p: Node3D, center: Vector3, width: float, depth: float) -> void:
	rng.seed = 308
	var lawn := center + Vector3.DOWN * 0.56
	var size := Vector3(width + 10, 0.45, depth + 9)
	Props.box(p, lawn, size, Color("78a95f"))
	Props.box(p, lawn - Vector3.UP*0.35, size - Vector3(0.23,0,0.23), Color("92664b"))
	Props.box(p, lawn - Vector3.UP*0.61, size - Vector3(0.58,0.12,0.58), Color("543f43"))
	Props.solid(p, lawn, size)
	for side in [-1, 1]:
		Props.solid(p, center + Vector3(side * (width / 2 + 5), 1, 0), Vector3(0.2, 3, depth + 9))
		Props.solid(p, center + Vector3(0, 1, side * (depth / 2 + 4.5)), Vector3(width + 10, 3, 0.2))
	var front := center.z + depth/2
	var back := center.z - depth/2
	for i in range(6):
		var pos := Vector3(0,-0.27,front + 1.04 + i*0.58)
		Props.box(p,pos,Vector3(1.48,0.1,0.48),Color("cfb58d").lightened(i%3*0.055))
		for side in [-1,1]:
			_flowers(pos + Vector3(side * 1.18,-0.065,0),0.38,Color("fff0b5") if i%2 else Color("ef7963"))
	for side in [-1,1]:
		for z in [1.1,3.8]:
			var post := Vector3(0.89 * side,-0.335,front+z)
			Props.box(p,post + Vector3.UP*0.32,Vector3(0.14,0.64,0.14),Props.DARK)
			var glass := Props.box(p,post + Vector3.UP*0.68,Vector3(0.22,0.22,0.22),Color("ffe196"))
			glass.material_override.emission_enabled = true
			glass.material_override.emission = Color("ffae50")
			Props.box(p,post + Vector3.UP*0.82,Vector3(0.28,0.06,0.28),Props.DARK)
			Props.warm_light(p,post + Vector3.UP*0.6,1.85)
		for i in range(ceili(depth/3.5)+1):
			var pos := Vector3(center.x+side*(width/2+rng.randf_range(2.95,3.58)),-0.335,back-1.6+i*3.5)
			if pos.z < front + 1.7:
				_tree(p,pos,rng.randf_range(0.78,1.2),[Color("397e59"),Color("82aa42"),Color("e39737")][posmod(i+side,3)])
		for i in range(ceili(depth/0.64)):
			var edge := Vector3(center.x+side*(width/2+0.72),-0.335,back + i*0.64)
			var h := rng.randf_range(0.59,1.15)
			_leaf(edge + Vector3.UP*h*0.28,Vector3(1.1,h,0.97),Color("397851") if i%2 else Color("66a344"))
			_flowers(edge + Vector3(side*0.58,0,0),0.41,Color("f7adcb") if i%2 else Color("fff4df"))
	# Border the foundation, keeping the hall entrance and external sensor clear.
	for i in range(ceili(width/0.54)):
		var x := center.x-width/2+i*0.54
		if absf(x)>1.3:
			var base := Vector3(x,-0.335,front+0.45)
			_leaf(base+Vector3.UP*0.1,Vector3(0.8,0.57,0.73),Color("347456"))
			_flowers(base+Vector3(0,0.1,0.25),0.32,[Color("fff5bf"),Color("ff8157"),Color("ffc143")][i%3])
	for i in range(ceili(width + 6)):
		var fence := Vector3(center.x - width/2 - 3 + i,0.14,back-2)
		Props.box(p,fence,Vector3(0.15,1,0.15),Color("d89c65"))
		Props.box(p,fence + Vector3.UP*0.5,Vector3(0.2,0.1,0.2),Props.CREAM)
		if i%4 == 2:
			_tree(p, fence + Vector3(0,-0.475,-1.1),rng.randf_range(0.68,1.07),Color("528d53") if i%8 == 2 else Color("cd6741"))
	for y in [0.02,0.42]:
		Props.box(p, Vector3(center.x,y,back-2),Vector3(width+6,0.13,0.1),Color("f3ca97"))
	for i in range(int(size.x * size.z * 1.4)):
		var at := center + Vector3(rng.randf_range(-0.49,0.49)*size.x,-0.331,rng.randf_range(-0.49,0.49)*size.z)
		if absf(at.x-center.x)<width/2 and absf(at.z-center.z)<depth/2:
			continue
		if absf(at.x)<0.91 and at.z>front:
			continue
		if i%10 == 0:
			_flowers(at,0.28,Color("fff6cd"))
		else:
			_leaf(at,Vector3(0.14,0.11,0.25),Color("99bc63") if i%2 else Color("689848"))
	_finish(p)


func _solar_rack(p: Node3D, at: Vector3, panels: int = 3, angle: float = 0.0) -> void:
	var g := Props.group(p, at, angle)
	var span := panels * 1.12
	Props.solid(g, Vector3(0, 0.55, 0), Vector3(span, 1.1, 1.2))
	for x in [-span * 0.38, 0.0, span * 0.38]:
		Props.box(g, Vector3(x, 0.42, -0.35), Vector3(0.08, 0.84, 0.08), Color("7d8790"))
		Props.box(g, Vector3(x, 0.22, 0.35), Vector3(0.08, 0.44, 0.08), Color("7d8790"))
	Props.box(g, Vector3(0, 0.52, 0), Vector3(span, 0.06, 0.08), Color("8b959e"))
	var array := Props.group(g, Vector3(0, 0.62, 0))
	array.rotation.x = 0.48
	Props.box(array, Vector3.ZERO, Vector3(span + 0.08, 0.05, 1.18), Color("b7c0c7"))
	for i in range(panels):
		var px := -span / 2.0 + 0.56 + i * 1.12
		var cell := Props.box(array, Vector3(px, 0.032, 0), Vector3(1.02, 0.02, 1.08), Color("163459"))
		cell.material_override.roughness = 0.25
		cell.material_override.metallic = 0.45
		for gx in [-0.34, 0.0, 0.34]:
			Props.box(array, Vector3(px + gx, 0.044, 0), Vector3(0.015, 0.005, 1.06), Color("8ba7c7"))
		for gz in [-0.35, 0.0, 0.35]:
			Props.box(array, Vector3(px, 0.044, gz), Vector3(1.0, 0.005, 0.015), Color("8ba7c7"))


func _bollard(p: Node3D, at: Vector3) -> void:
	Props.solid(p, at + Vector3.UP * 0.4, Vector3(0.18, 0.8, 0.18))
	Props.cylinder(p, at + Vector3.UP * 0.38, 0.075, 0.76, Color("d49f2a"))
	Props.cylinder(p, at + Vector3.UP * 0.58, 0.078, 0.11, Color("262d33"))
	Props.cylinder(p, at + Vector3.UP * 0.77, 0.076, 0.04, Color("3c454d"))


func _floodlight_pole(p: Node3D, at: Vector3, facing: float) -> void:
	var g := Props.group(p, at, facing)
	Props.solid(g, Vector3(0, 1.4, 0), Vector3(0.22, 2.8, 0.22))
	Props.box(g, Vector3(0, 0.12, 0), Vector3(0.32, 0.24, 0.32), Color("58626b"))
	Props.cylinder(g, Vector3(0, 1.55, 0), 0.055, 2.9, Color("7b858e"), 0.042)
	Props.box(g, Vector3(0, 2.96, 0.16), Vector3(0.08, 0.07, 0.42), Color("67727c"))
	Props.box(g, Vector3(0, 2.92, 0.38), Vector3(0.34, 0.1, 0.22), Color("364049"))
	var lamp := Props.box(g, Vector3(0, 2.86, 0.38), Vector3(0.28, 0.03, 0.16), Color("e6f4ff"))
	lamp.material_override.emission_enabled = true
	lamp.material_override.emission = Color("c5e6ff")
	lamp.material_override.emission_energy_multiplier = 1.4
	var glow := OmniLight3D.new()
	glow.position = Vector3(0, 2.45, 0.55)
	glow.light_color = Color("d8eeff")
	glow.omni_range = 4.6
	glow.light_energy = 0.45
	g.add_child(glow)


func build_industrial(p: Node3D, center: Vector3, width: float, depth: float) -> void:
	# Concrete/asphalt industrial compound pad instead of a residential lawn.
	var pad := center + Vector3.DOWN * 0.56
	var size := Vector3(width + 11, 0.45, depth + 10)
	Props.box(p, pad, size, Color("5a636b"))
	Props.box(p, pad - Vector3.UP * 0.35, size - Vector3(0.22, 0, 0.22), Color("444c54"))
	Props.box(p, pad - Vector3.UP * 0.61, size - Vector3(0.56, 0.12, 0.56), Color("2f363d"))
	Props.solid(p, pad, size)
	for side in [-1, 1]:
		Props.solid(p, center + Vector3(side * (width / 2 + 5.5), 1, 0), Vector3(0.2, 3, depth + 10))
		Props.solid(p, center + Vector3(0, 1, side * (depth / 2 + 5.0)), Vector3(width + 11, 3, 0.2))
	var front := center.z + depth / 2
	var back := center.z - depth / 2

	# Concrete apron and entry walkway with yellow safety curb stripes.
	Props.box(p, Vector3(center.x, -0.32, center.z), Vector3(width + 1.8, 0.04, depth + 1.8), Color("707980"))
	Props.box(p, Vector3(0, -0.30, front + 2.4), Vector3(2.2, 0.06, 4.4), Color("7b848c"))
	for side in [-1, 1]:
		Props.box(p, Vector3(side * 1.04, -0.265, front + 2.4), Vector3(0.11, 0.015, 4.35), Color("d9a630"))
		_bollard(p, Vector3(side * 1.32, -0.33, front + 0.95))
		_bollard(p, Vector3(side * 1.32, -0.33, front + 3.85))
		_floodlight_pole(p, Vector3(center.x + side * (width / 2 + 3.4), -0.33, front + 1.5), -side * PI / 2)
		_floodlight_pole(p, Vector3(center.x + side * (width / 2 + 3.4), -0.33, back - 0.6), -side * PI / 2)

	# Ground-mounted solar PV rows along the rear yard (SolarEdge + Effekta arrays).
	var rear_z := back - 2.35
	var array_count := maxi(2, floori(width / 4.2))
	var spacing := width / float(array_count)
	for i in range(array_count):
		var ax := center.x - width / 2.0 + spacing * (i + 0.5)
		_solar_rack(p, Vector3(ax, -0.33, rear_z), 3, 0.0)

	# Side yard HVAC condenser & cable ducting along the left exterior.
	var condenser := Props.group(p, Vector3(center.x - width / 2 - 1.55, -0.33, center.z - 1.2), PI / 2)
	Props.solid(condenser, Vector3(0, 0.5, 0), Vector3(1.1, 1.0, 0.65))
	Props.box(condenser, Vector3(0, 0.5, 0), Vector3(1.05, 0.95, 0.58), Color("adb6bd"))
	var fan_ring := Props.cylinder(condenser, Vector3(-0.14, 0.52, 0.30), 0.32, 0.04, Color("313a42"))
	fan_ring.rotation.x = PI / 2
	for j in range(5):
		Props.box(condenser, Vector3(-0.14, 0.30 + j * 0.11, 0.33), Vector3(0.54, 0.018, 0.018), Color("707a82"))
	Props.box(condenser, Vector3(0.32, 0.52, 0.30), Vector3(0.24, 0.52, 0.03), Color("67727a"))

	# Galvanized steel perimeter security fence along the back and sides.
	var fence_left := center.x - width / 2 - 4.4
	var fence_right := center.x + width / 2 + 4.4
	var fence_back := back - 4.1
	var back_posts := ceili((fence_right - fence_left) / 1.8) + 1
	for i in range(back_posts):
		var fx := minf(fence_left + i * 1.8, fence_right)
		Props.box(p, Vector3(fx, 0.32, fence_back), Vector3(0.09, 1.32, 0.09), Color("76818a"))
	for y in [0.05, 0.55, 0.94]:
		Props.box(p, Vector3(center.x, y, fence_back), Vector3(fence_right - fence_left, 0.055, 0.045), Color("88939c"))
	for side in [-1, 1]:
		var sx := fence_left if side < 0 else fence_right
		var side_posts := ceili((front + 3.2 - fence_back) / 2.0) + 1
		for i in range(side_posts):
			var fz := minf(fence_back + i * 2.0, front + 3.2)
			Props.box(p, Vector3(sx, 0.32, fz), Vector3(0.09, 1.32, 0.09), Color("76818a"))
		for y in [0.05, 0.55, 0.94]:
			Props.box(p, Vector3(sx, y, (fence_back + front + 3.2) / 2.0), Vector3(0.045, 0.055, front + 3.2 - fence_back), Color("88939c"))
