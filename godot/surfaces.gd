extends RefCounted
## Procedural finishes. One plane per floor keeps seams stable at every zoom.
static var floor_shader: Shader
static var contact_material: ShaderMaterial
static var rugs := {}
static var prints := {}

static func _plane(p: Node3D, at: Vector3, size: Vector2, mat: Material) -> MeshInstance3D:
	var mesh := PlaneMesh.new()
	mesh.size = size
	var n := MeshInstance3D.new()
	n.mesh = mesh
	n.material_override = mat
	n.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	n.position = at
	p.add_child(n)
	return n

static func floor_finish(p: Node3D, at: Vector3, size: Vector2, tile: bool, color: Color) -> void:
	if not floor_shader:
		floor_shader = Shader.new()
		floor_shader.code = """
shader_type spatial;
uniform vec3 tint : source_color;
uniform vec2 span;
uniform bool tile;
float hash(vec2 p) {
	return fract(52.982 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}
void fragment(){
	vec2 p = UV * span;
	vec2 c = p / (tile ? vec2(0.72) : vec2(0.32, 1.94));
	if (!tile) c.y += hash(vec2(floor(c.x), 5.0)) * 3.2;
	float value = hash(floor(c));
	vec2 edge = 0.5 - abs(fract(c) - 0.5);
	vec2 aa = max(fwidth(c), vec2(0.0001));
	vec2 groove = 1.0 - smoothstep(vec2(0.0), aa + (tile ? vec2(0.012) : vec2(0.014, 0.002)), edge);
	float grain = sin(p.x*131.0 + 1.6*sin(p.y*4.0+value*15.0) + sin(p.x*61.0)) * 0.025;
	vec2 wall = min(UV, 1.0-UV) * span;
	float occlusion = smoothstep(0.0, 0.58, min(wall.x,wall.y));
	ALBEDO = tint * (0.90 + value*0.17 + (tile ? 0.0 : grain)) *
		(1.0 - 0.23 * max(groove.x,groove.y)) * mix(0.63,1.0,occlusion);
	ROUGHNESS = 0.93;
}
"""
	var mat := ShaderMaterial.new()
	mat.shader = floor_shader
	mat.set_shader_parameter("tint", color)
	mat.set_shader_parameter("span", size)
	mat.set_shader_parameter("tile", tile)
	_plane(p, at + Vector3.UP * 0.028, size, mat)

static func contact(p: Node3D, at: Vector3, size: Vector2) -> void:
	if not contact_material:
		contact_material = ShaderMaterial.new()
		contact_material.shader = Shader.new()
		contact_material.shader.code = """
shader_type spatial;
render_mode unshaded, shadows_disabled, depth_draw_never;
void fragment() {
	ALBEDO = vec3(0.06,0.034,0.09);
	ALPHA = 0.46 * pow(max(0.0,1.0-length(UV*2.0-1.0)),1.6);
}
"""
	_plane(p, at, size, contact_material)

static func svg(body: String, width: int, height: int) -> ImageTexture:
	var image := Image.new()
	image.load_svg_from_string('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">' % [width, height] + body + '</svg>')
	image.generate_mipmaps()
	return ImageTexture.create_from_image(image)

static func rug(p: Node3D, at: Vector3, size: Vector2, color: Color) -> void:
	var runner := size.y > size.x * 2.0
	var key := color.to_html() + str(runner)
	if not rugs.has(key):
		var mat := StandardMaterial3D.new()
		var base := color.to_html(false)
		var pattern := '<rect width="800" height="640" rx="26" fill="#%s"/>' % base
		pattern += '<rect x="18" y="16" width="764" height="608" rx="18" fill="none" stroke="#fbe1b1" stroke-width="5"/>'
		if not runner:
			pattern += '<path fill="none" stroke="#%s" stroke-width="9" d="M35 32H765V608H35Z"/>' % color.darkened(0.22).to_html(false)
			for x in range(100, 800, 100):
				for y in range(80, 600, 80):
					var shade := "f3c987" if (x + y) % 3 == 0 else color.lightened(0.24).to_html(false)
					pattern += '<path transform="translate(%d %d)" d="M0 -12L16 0 0 12 -16 0Z" fill="#%s"/>' % [x,y,shade]
			pattern += '<path d="M40 320L220 130 400 320 580 130 760 320 580 510 400 320 220 510Z" stroke="#ffe2aa" fill="none" stroke-width="8"/>'
		mat.albedo_texture = svg(pattern, 800, 640)
		mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
		rugs[key] = mat
	_plane(p, at + Vector3.UP * 0.039, size, rugs[key])

static func print_texture(warm: bool) -> ImageTexture:
	if not prints.has(warm):
		var sky := "ffbf81" if warm else "9cdadc"
		prints[warm] = svg("""
<rect width="450" height="540" fill="#fff3d4"/>
<rect x="24" y="24" width="402" height="492" fill="#%s"/>
<circle cx="266" cy="170" r="95" fill="#fff2b0"/>
<path d="M24 296L143 183 253 285 340 226 426 274V516H24Z" fill="#d97857"/>
<path d="M24 414L250 326 426 241V516H24Z" fill="#287982"/>
<path d="M24 360Q207 354 426 474V516H24Z" fill="#183f54"/>
<path d="M70 128l22 10 21 -10M135 96l18 9 16 -9" stroke="#183f54" stroke-width="6" fill="none"/>
""" % sky,450,540)
	return prints[warm]
