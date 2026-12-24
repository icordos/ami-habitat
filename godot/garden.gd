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
