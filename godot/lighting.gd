extends Node3D
## Presentation lighting is independent of the HASP clock and sensor state.
var sun := DirectionalLight3D.new()
var fill := DirectionalLight3D.new()
var settings := Environment.new()
var sky := ShaderMaterial.new()
var night := false

func _ready() -> void:
	var backdrop := CanvasLayer.new()
	backdrop.layer = -2
	add_child(backdrop)
	var gradient := ColorRect.new()
	gradient.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	gradient.mouse_filter = Control.MOUSE_FILTER_IGNORE
	sky.shader = Shader.new()
	sky.shader.code = """
shader_type canvas_item;
uniform bool evening;
void fragment() {
	vec2 p = UV - vec2(0.39,0.42);
	float falloff = smoothstep(0.08,0.83,length(p*vec2(1.35,1.0)));
	vec3 a = evening ? vec3(0.23,0.30,0.49) : vec3(0.42,0.69,0.70);
	vec3 b = evening ? vec3(0.028,0.05,0.13) : vec3(0.048,0.15,0.23);
	COLOR = vec4(mix(a,b,falloff),1.0);
}
"""
	gradient.material = sky
	backdrop.add_child(gradient)
	var env := WorldEnvironment.new()
	env.environment = settings
	settings.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	settings.background_mode = Environment.BG_CANVAS
	settings.background_canvas_max_layer = -2
	add_child(env)
	sun.rotation_degrees = Vector3(-53, -110, 0)
	sun.shadow_enabled = true
	sun.directional_shadow_max_distance = 85
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
	sun.shadow_bias = 0.045
	sun.shadow_normal_bias = 0.6
	add_child(sun)
	fill.rotation_degrees = Vector3(-30, 32, 0)
	fill.light_color = Color("99ccff")
	add_child(fill)
	if OS.get_name() != "macOS":
		get_viewport().msaa_3d = Viewport.MSAA_4X
	set_night(false)

func set_night(value: bool) -> void:
	night = value
	sky.set_shader_parameter("evening", value)
	sun.light_energy = 0.31 if value else 0.435
	sun.light_color = Color("96b4ff") if value else Color("ffe0ac")
	fill.light_energy = 0.14 if value else 0.17
	settings.ambient_light_color = Color("a1b6ff") if value else Color("fff3ff")
	settings.ambient_light_energy = 0.25 if value else 0.40
