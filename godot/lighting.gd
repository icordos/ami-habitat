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
	sun.rotation_degrees = Vector3(-53, -110, 0)
	sky.set_shader_parameter("evening", value)
	sun.light_energy = 0.31 if value else 0.435
	sun.light_color = Color("96b4ff") if value else Color("ffe0ac")
	fill.light_energy = 0.14 if value else 0.17
	settings.ambient_light_color = Color("a1b6ff") if value else Color("fff3ff")
	settings.ambient_light_energy = 0.25 if value else 0.40


func is_solar_night(elevation_deg: float) -> bool:
	return elevation_deg < 2.0


func set_solar(elevation_deg: float, cloud_pct: float = 0.0, clock_hour: float = 12.0) -> void:
	# Drive scene sun angle, warmth, and day/night atmosphere from simulated solar elevation.
	var day := clampf((elevation_deg + 6.0) / 34.0, 0.0, 1.0)
	var cloud_dim := 1.0 - 0.32 * clampf(cloud_pct / 100.0, 0.0, 1.0)
	var golden := clampf(1.0 - absf(elevation_deg - 6.0) / 14.0, 0.0, 1.0)
	night = is_solar_night(elevation_deg)
	sky.set_shader_parameter("evening", night)
	var pitch := -clampf(maxf(elevation_deg, 12.0), 12.0, 72.0)
	# East to west by day; the dim night light swings back so no hour boundary jumps.
	var progress := fposmod(clock_hour - 6.0, 24.0) / 12.0
	var azimuth := -150.0 + (progress if progress <= 1.0 else 2.0 - progress) * 110.0
	sun.rotation_degrees = Vector3(pitch, azimuth, 0.0)
	var base_sun := Color("8aa8f5").lerp(Color("fff0d4"), day)
	sun.light_color = base_sun.lerp(Color("ffad66"), golden * 0.65)
	sun.light_energy = lerpf(0.24, 0.48 * cloud_dim, day)
	fill.light_energy = lerpf(0.12, 0.19 * cloud_dim, day)
	settings.ambient_light_color = Color("8ca3e8").lerp(Color("f5f6ff"), day).lerp(Color("ffd0a6"), golden * 0.35)
	settings.ambient_light_energy = lerpf(0.22, 0.42 * cloud_dim, day)
