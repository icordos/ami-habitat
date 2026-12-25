extends RefCounted
## Desktop HUD. Keep live state and action dispatch in the scene controller.
const Surfaces = preload("res://surfaces.gd")
const INK := Color("102333")
const PANEL := Color("102333fa")
const TILE := Color("20394a")
const MINT := Color("70eed0")
const TEXT := Color("f5f8fa")
const MUTED := Color("acc3d2")
const GOLD := Color("ffd28c")
const PATHS := {
	"home":"M3 10L12 3 21 10V20H15V14H9V20H3Z",
	"clock":"M12 3a9 9 0 1 0 0.01 0M12 7V12L16 14",
	"refresh":"M21 5V11H15M20 10A8.3 8.3 0 1 0 19 17",
	"sun":"M12 7a5 5 0 1 0 .01 0M12 1V3M12 21V23M1 12H3M21 12H23M4 4L6 6M18 18L20 20M4 20L6 18M18 6L20 4",
	"moon":"M20.5 14A9 9 0 0 1 10 3.5 9 9 0 1 0 20.5 14Z",
	"temperature_sensor":"M9 14V5A3 3 0 0 1 15 5V14A5 5 0 1 1 9 14M12 9V18M18 6H21M18 10H20",
	"humidity_sensor":"M12 2Q5 11 5 15A7 7 0 0 0 19 15Q19 11 12 2Z",
	"light":"M9 17C9 14 5 13 5 9a7 7 0 0 1 14 0C19 13 15 14 15 17ZM10 21H14",
	"blinds":"M3 4H21M4 8H18M4 12H18M4 16H18M4 20H18M21 4V17",
	"person_counter":"M12 3a4 4 0 1 0 .01 0M4 21a8 7 0 0 1 16 0",
	"device":"M6 3H18Q20 3 20 5V19Q20 21 18 21H6Q4 21 4 19V5Q4 3 6 3ZM9 17H15M8 7H9",
	"mission":"M6 22V3M6 4Q10 1 14 4Q18 7 21 4V15Q18 18 14 15Q10 12 6 15",
	"keys":"M2 5H22V19H2ZM6 10H6.5M10 10H10.5M14 10H14.5M18 10H18.5M8 15H16",
	"focus":"M8 3H3V8M16 3H21V8M3 16V21H8M21 16V21H16M12 9a3 3 0 1 0 .01 0",
	"sim":"M4 17L10 11L14 15L20 7M16 7H20V11",
	"chevron_down":"M6 9L12 15L18 9",
	"chevron_right":"M9 6L15 12L9 18"
}
static var icons := {}

static func icon(key: String, color := MINT, size := 20) -> Texture2D:
	var id := key + color.to_html() + str(size)
	if not icons.has(id):
		var path: String = PATHS.get(key, PATHS.device)
		icons[id] = Surfaces.svg('<path transform="scale(%s)" d="%s" fill="none" stroke="#%s" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>' % [size/24.0, path, color.to_html(false)],size,size)
	return icons[id]

static func box(color: Color, radius := 10, pad := 10) -> StyleBoxFlat:
	var style := StyleBoxFlat.new()
	style.bg_color = color
	style.set_corner_radius_all(radius)
	style.set_content_margin_all(pad)
	return style

static func card(pad := 18) -> StyleBoxFlat:
	var style := box(PANEL,18,pad)
	style.border_color = Color("ffffff28")
	style.set_border_width_all(1)
	style.shadow_color = Color("04110140")
	style.shadow_size = 12
	style.shadow_offset = Vector2(0,5)
	return style

static func label(value: String, size := 14, color := TEXT, bold := false) -> Label:
	var item := Label.new()
	item.text = value
	item.add_theme_font_size_override("font_size",size)
	item.add_theme_color_override("font_color",color)
	if bold:
		var font := FontVariation.new()
		font.base_font = ThemeDB.fallback_font
		font.variation_embolden = 0.7
		item.add_theme_font_override("font",font)
	return item

static func row(parent: Node, gap := 10) -> HBoxContainer:
	var bar := HBoxContainer.new()
	bar.add_theme_constant_override("separation",gap)
	parent.add_child(bar)
	return bar

static func picture(parent: Node, key: String, color := MINT, size := 20) -> void:
	var image := TextureRect.new()
	image.texture = icon(key,color,size)
	image.stretch_mode = TextureRect.STRETCH_KEEP_CENTERED
	image.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(image)

static func expand(item: Control) -> void:
	item.size_flags_horizontal = Control.SIZE_EXPAND_FILL

static func primary(button: Button) -> void:
	for state in ["normal","hover","pressed","disabled"]:
		button.add_theme_stylebox_override(state,box(MINT.lightened(0.23) if state=="hover" else MINT))
	for state in ["font_color","font_hover_color","font_pressed_color","font_disabled_color"]:
		button.add_theme_color_override(state,INK)

static func panel(layer: CanvasLayer, theme: Theme, preset: int, rect: Rect2, pad := 12) -> PanelContainer:
	var item := PanelContainer.new()
	item.theme = theme
	layer.add_child(item)
	item.set_anchors_preset(preset)
	item.offset_left = rect.position.x
	item.offset_top = rect.position.y
	item.offset_right = rect.end.x
	item.offset_bottom = rect.end.y
	item.add_theme_stylebox_override("panel",card(pad))
	return item

static func tool(parent: Control, key: String, tip: String, callback: Callable) -> Button:
	var button := Button.new()
	button.icon = icon(key,TEXT)
	button.tooltip_text = tip
	button.focus_mode = Control.FOCUS_NONE
	button.pressed.connect(callback)
	parent.add_child(button)
	return button

static func theme_for_hud() -> Theme:
	var theme := Theme.new()
	theme.default_font_size = 14
	for type in ["Label","Button","OptionButton","CheckButton","PopupMenu"]:
		theme.set_color("font_color",type,TEXT)
		theme.set_color("font_hover_color",type,MINT)
		theme.set_color("font_pressed_color",type,MINT)
		theme.set_color("font_hover_pressed_color",type,MINT)
		theme.set_color("font_disabled_color",type,TEXT)
		if type == "Label":
			continue
		theme.set_stylebox("normal",type,box(TILE))
		theme.set_stylebox("hover",type,box(Color("2c4c5f")))
		theme.set_stylebox("pressed",type,box(Color("245454")))
		theme.set_stylebox("hover_pressed",type,box(Color("296260")))
		theme.set_stylebox("disabled",type,box(TILE))
	theme.set_stylebox("panel","PopupMenu",card(8))
	theme.set_stylebox("panel","TooltipPanel",card(10))
	theme.set_color("font_color","TooltipLabel",TEXT)
	theme.set_stylebox("separator","HSeparator",box(Color("304656"),0,1))
	theme.set_stylebox("grabber_area","HSlider",box(MINT,3,3))
	theme.set_stylebox("slider","HSlider",box(TILE,3,3))
	return theme

static func mount(view) -> void:
	var ui := CanvasLayer.new()
	view.add_child(ui)
	var theme := theme_for_hud()
	var brand := row(panel(ui,theme,Control.PRESET_TOP_LEFT,Rect2(20,20,0,64)),13)
	picture(brand,"home",MINT,30)
	brand.add_child(label(ProjectSettings.get_setting("application/config/name"),23,TEXT,true))
	brand.add_child(label("│",19,Color("557080")))
	picture(brand,"clock",GOLD,18)
	view.status.add_theme_color_override("font_color",GOLD)
	view.status.custom_minimum_size.x = 78
	view.status.clip_text = true
	view.status.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	brand.add_child(view.status)
	var mode := tool(brand,"moon","Switch to evening lighting",view._toggle_lighting)
	mode.name = "LightingSwitch"
	view.lighting_button = mode
	tool(brand,"focus","Reset camera  ·  Home",view._reset_camera)
	view.sim_toggle = tool(brand,"sim","Show or hide environment controls",func(): view.sim_panel.visible = not view.sim_panel.visible)
	view.sim_toggle.hide()
	var controls := row(panel(ui,theme,Control.PRESET_TOP_RIGHT,Rect2(-826,20,446,64)))
	view.picker.custom_minimum_size.x = 254
	view.picker.clip_text = true
	view.picker.fit_to_longest_item = false
	view.picker.focus_mode = Control.FOCUS_NONE
	expand(view.picker)
	controls.add_child(view.picker)
	view.load_button.text = "Load home"
	view.load_button.focus_mode = Control.FOCUS_NONE
	view.load_button.pressed.connect(view._load_selected)
	primary(view.load_button)
	controls.add_child(view.load_button)
	view.refresh_button.icon = icon("refresh",TEXT,19)
	view.refresh_button.focus_mode = Control.FOCUS_NONE
	view.refresh_button.tooltip_text = "Refresh scenarios"
	view.refresh_button.pressed.connect(view._catalog)
	controls.add_child(view.refresh_button)

	view.simuhome_notice = panel(ui, theme, Control.PRESET_TOP_RIGHT, Rect2(-826, 96, 446, 0), 14)
	view.simuhome_notice.hide()
	var notice_box := VBoxContainer.new()
	view.simuhome_notice.add_child(notice_box)
	var notice_head := row(notice_box, 8)
	var notice_title := label("SimuHome folder not found", 14, GOLD, true)
	expand(notice_title)
	notice_head.add_child(notice_title)
	var dismiss := Button.new()
	dismiss.text = "Dismiss"
	dismiss.focus_mode = Control.FOCUS_NONE
	dismiss.pressed.connect(view.simuhome_notice.hide)
	notice_head.add_child(dismiss)
	view.simuhome_notice_text = label("", 12, MUTED)
	view.simuhome_notice_text.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	notice_box.add_child(view.simuhome_notice_text)

	var sidebar := panel(ui,theme,Control.PRESET_RIGHT_WIDE,Rect2(-360,20,340,-40),20)
	var content := VBoxContainer.new()
	content.add_theme_constant_override("separation",10)
	sidebar.add_child(content)
	var heading := row(content)
	var title := label("Devices",25,TEXT,true)
	expand(title)
	heading.add_child(title)
	view.overview.add_theme_color_override("font_color",MINT)
	heading.add_child(view.overview)
	var location := row(content)
	picture(location,"person_counter",MUTED,17)
	view.presence_label.add_theme_color_override("font_color",MUTED)
	view.presence_label.clip_text = true
	expand(view.presence_label)
	location.add_child(view.presence_label)
	content.add_child(HSeparator.new())
	var scroll: ScrollContainer = view.device_scroll
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.custom_minimum_size.y = 290
	content.add_child(scroll)
	expand(view.device_list)
	view.device_list.add_theme_constant_override("separation",6)
	scroll.add_child(view.device_list)
	content.add_child(HSeparator.new())
	content.add_child(label("INSPECTOR",12,MINT,true))
	view.detail_title.add_theme_font_size_override("font_size",19)
	view.detail_title.clip_text = true
	content.add_child(view.detail_title)
	view.inspect.custom_minimum_size.y = 110
	view.inspect.bbcode_enabled = true
	view.inspect.add_theme_color_override("default_color",MUTED)
	content.add_child(view.inspect)
	content.add_child(view.device_controls)
	var raw := CheckButton.new()
	raw.text = "Device attributes"
	raw.focus_mode = Control.FOCUS_NONE
	raw.toggled.connect(func(value):
		view.raw_attributes = value
		view._update_inspector())
	content.add_child(raw)

	var task := panel(ui,theme,Control.PRESET_BOTTOM_WIDE,Rect2(20,-108,-400,88),13)
	var task_row := row(task,16)
	picture(task_row,"mission",GOLD,26)
	var copy := VBoxContainer.new()
	expand(copy)
	task_row.add_child(copy)
	copy.add_child(label("CURRENT REQUEST",11,GOLD,true))
	view.query.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	view.query.max_lines_visible = 2
	view.query.custom_minimum_size.y = 42
	view.query.size_flags_vertical = Control.SIZE_EXPAND_FILL
	view.query.text = "Choose a scenario to begin."
	copy.add_child(view.query)
	view.query.mouse_filter = Control.MOUSE_FILTER_PASS
	var help := panel(ui,theme,Control.PRESET_BOTTOM_RIGHT,Rect2(-674,-417,294,294),18)
	help.hide()
	var keys := VBoxContainer.new()
	keys.add_theme_constant_override("separation",8)
	help.add_child(keys)
	keys.add_child(label("Controls",18,TEXT,true))
	for pair in [["WASD / Arrows","Walk"],["Shift / Space","Run / Hop"],["F","Interact"],["R","Return to entry"],["Scroll","Zoom"],["Middle drag","Pan"],["Q / E","Rotate"],["Home","Reset camera"]]:
		var line := row(keys)
		var key := label(pair[0],14,MINT)
		key.custom_minimum_size.x = 124
		line.add_child(key)
		line.add_child(label(pair[1]))
	var toggle := tool(task_row,"keys","Show or hide keyboard controls",func(): help.visible = not help.visible)
	toggle.text = " Controls"
	toggle.toggle_mode = true
	toggle.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	view.interaction_panel.theme = theme
	view.interaction_panel.add_theme_stylebox_override("panel",card(12))
	view.interaction_panel.custom_minimum_size.x = 170
	view.interaction_panel.hide()
	ui.add_child(view.interaction_panel)
	var context := VBoxContainer.new()
	context.add_theme_constant_override("separation",7)
	view.interaction_panel.add_child(context)
	context.add_child(view.interaction_title)
	context.add_child(view.interaction_buttons)
	context.add_child(view.interaction_feedback)
	view.interaction_feedback.hide()

	view.sim_panel = panel(ui, theme, Control.PRESET_TOP_LEFT, Rect2(20, 96, 0, 0), 14)
	view.sim_panel.custom_minimum_size.x = 336
	view.sim_panel.hide()
	var layout := VBoxContainer.new()
	layout.add_theme_constant_override("separation", 8)
	view.sim_panel.add_child(layout)
	var sim_head := row(layout, 8)
	_add_timeline(view, layout)
	var sim_box := VBoxContainer.new()
	sim_box.add_theme_constant_override("separation", 8)
	layout.add_child(sim_box)
	var sim_title := Button.new()
	sim_title.name = "PhysicsDisclosure"
	sim_title.text = "ENVIRONMENT"
	sim_title.alignment = HORIZONTAL_ALIGNMENT_LEFT
	sim_title.focus_mode = Control.FOCUS_NONE
	sim_title.add_theme_font_size_override("font_size", 12)
	sim_title.add_theme_color_override("font_color", GOLD)
	sim_title.icon = icon("chevron_down", GOLD, 18)
	sim_title.tooltip_text = "Collapse environment controls"
	sim_title.pressed.connect(func():
		sim_box.visible = not sim_box.visible
		sim_title.icon = icon("chevron_down" if sim_box.visible else "chevron_right", GOLD, 18)
		sim_title.tooltip_text = "Collapse environment controls" if sim_box.visible else "Expand environment controls"
		view.sim_panel.reset_size.call_deferred())
	expand(sim_title)
	sim_head.add_child(sim_title)
	view.sim_run_button = Button.new()
	view.sim_run_button.text = "Pause"
	view.sim_run_button.focus_mode = Control.FOCUS_NONE
	view.sim_run_button.pressed.connect(view._sim_toggle_running)
	sim_head.add_child(view.sim_run_button)
	view.sim_reset_button = Button.new()
	view.sim_reset_button.text = "Reset"
	view.sim_reset_button.tooltip_text = "Return the clock, weather and room readings to the start of the scenario"
	view.sim_reset_button.focus_mode = Control.FOCUS_NONE
	view.sim_reset_button.pressed.connect(view._sim_reset)
	sim_head.add_child(view.sim_reset_button)

	view.sim_summary = label("Sun — · Out —", 12, MUTED)
	view.sim_summary.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	sim_box.add_child(view.sim_summary)

	var speeds := row(sim_box, 6)
	speeds.add_child(label("Speed", 12, MUTED))
	for spd in [1, 10, 60, 240]:
		var speed_val: float = float(spd)
		var btn := Button.new()
		btn.text = "%d×" % int(spd)
		btn.focus_mode = Control.FOCUS_NONE
		btn.pressed.connect(func(): view._send_sim({"speed": speed_val}))
		expand(btn)
		speeds.add_child(btn)
		view.sim_speed_buttons[int(spd)] = btn

	view.sim_auto_check = CheckButton.new()
	view.sim_auto_check.text = "Auto weather & load"
	view.sim_auto_check.focus_mode = Control.FOCUS_NONE
	view.sim_auto_check.toggled.connect(view._sim_auto_toggled)
	sim_box.add_child(view.sim_auto_check)

	var specs := [
		["outdoor_temperature", "Outdoor temp", -10.0, 45.0, 0.5, "°C"],
		["outdoor_humidity", "Outdoor humidity", 0.0, 100.0, 1.0, "%"],
		["outdoor_pm25", "Outdoor PM2.5", 0.0, 200.0, 1.0, "µg/m³"],
		["cloud_cover", "Cloud cover", 0.0, 100.0, 1.0, "%"],
		["base_load", "Building load", 0.0, 8000.0, 100.0, "W"],
	]
	for spec in specs:
		var key: String = spec[0]
		var caption: String = spec[1]
		var lo: float = spec[2]
		var hi: float = spec[3]
		var step: float = spec[4]
		var unit: String = spec[5]
		var hdr := row(sim_box, 6)
		var name_lbl := label(caption, 12, TEXT)
		expand(name_lbl)
		hdr.add_child(name_lbl)
		var val_lbl := label("—", 12, MINT, true)
		hdr.add_child(val_lbl)
		var slider := HSlider.new()
		slider.min_value = lo
		slider.max_value = hi
		slider.step = step
		slider.focus_mode = Control.FOCUS_NONE
		var entry := {"slider": slider, "row": hdr, "label": val_lbl, "name_label": name_lbl, "caption": caption, "unit": unit, "dragging": false}
		slider.drag_started.connect(func(): entry["dragging"] = true)
		slider.drag_ended.connect(func(changed):
			entry["dragging"] = false
			if changed:
				view._send_sim({key: float(slider.value)}))
		slider.value_changed.connect(func(v):
			val_lbl.text = "%.1f %s" % [float(v), unit] if step < 1.0 else "%.0f %s" % [float(v), unit])
		sim_box.add_child(slider)
		view.sim_sliders[key] = entry

static func _add_timeline(view, parent: VBoxContainer) -> void:
	var timeline := VBoxContainer.new()
	timeline.add_theme_constant_override("separation", 2)
	parent.add_child(timeline)
	var heading := row(timeline, 6)
	picture(heading, "clock", GOLD, 15)
	var title := label("Time of day", 12, TEXT)
	expand(title)
	heading.add_child(title)
	view.sim_time_label = label("00:00", 14, MINT, true)
	heading.add_child(view.sim_time_label)

	var slider := HSlider.new()
	view.sim_time_slider = slider
	slider.max_value = 24 * 60 - 1
	slider.step = 1
	slider.tick_count = 5
	slider.scrollable = false
	slider.focus_mode = Control.FOCUS_NONE
	slider.custom_minimum_size.y = 22
	slider.tooltip_text = "Drag to a time on the current simulated day"
	slider.value_changed.connect(func(minutes):
		view.sim_time_label.text = "%02d:%02d" % [floori(minutes / 60.0), int(minutes) % 60])
	slider.drag_started.connect(func(): view.sim_time_dragging = true)
	slider.drag_ended.connect(func(changed):
		view.sim_time_dragging = false
		if changed:
			view._send_sim({"clock_hour": slider.value / 60.0}))
	timeline.add_child(slider)

	var scale := row(timeline, 0)
	for hour in ["00:00", "06:00", "12:00", "18:00", "23:59"]:
		if scale.get_child_count() > 0:
			scale.add_spacer(false)
		scale.add_child(label(hour, 11, MUTED))

static func update_lighting_button(button: Button, night: bool) -> void:
	button.icon = icon("sun" if night else "moon", GOLD if night else TEXT)
	button.tooltip_text = "Switch to daylight" if night else "Switch to evening lighting"

static func device_row(title: String, type: String, room: String) -> Button:
	var button := Button.new()
	button.toggle_mode = true
	button.focus_mode = Control.FOCUS_NONE
	button.custom_minimum_size.y = 45 if room.is_empty() else 60
	var key := type
	match type:
		"clock_sensor": key = "clock"
		"color_light","dimmable_light","on_off_light": key = "light"
		"illuminance_sensor","solar_inverter","hybrid_inverter": key = "sun"
		"timed_cover","window_covering_controller": key = "blinds"
		"weather_station","thermal_camera": key = "temperature_sensor"
		"flood_sensor": key = "humidity_sensor"
		"multisensor": key = "person_counter"
	var color := GOLD if key in ["light","sun"] else (Color("ff987d") if key=="temperature_sensor" else MINT)
	var line := row(button,11)
	line.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT,Control.PRESET_MODE_MINSIZE,6)
	line.offset_left = 12
	line.offset_right = -12
	line.mouse_filter = Control.MOUSE_FILTER_IGNORE
	picture(line,key,color)
	var names := VBoxContainer.new()
	names.mouse_filter = Control.MOUSE_FILTER_IGNORE
	names.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	expand(names)
	line.add_child(names)
	var name_label := label(title)
	name_label.clip_text = true
	name_label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	names.add_child(name_label)
	if not room.is_empty():
		var subtitle := label(room,12,MUTED)
		subtitle.clip_text = true
		names.add_child(subtitle)
	var value := label("",14,color,true)
	line.add_child(value)
	button.set_meta("reading",value)
	return button

static func reading(device: Dictionary) -> String:
	var attrs: Dictionary = device.attributes
	if attrs.has("current_position"):
		return "%.0f%%" % float(attrs.current_position)
	if attrs.has("1.WindowCovering.CurrentPositionLiftPercent100ths"):
		return "%.0f%%" % (100 - float(attrs["1.WindowCovering.CurrentPositionLiftPercent100ths"])/100)
	if attrs.has("1.OnOff.OnOff"):
		return "On" if attrs["1.OnOff.OnOff"] else "Off"
	if device.get("source") == "beia_lab":
		if attrs.has("climate"):
			return "Off" if attrs.climate == "off" else "%s %.0f°C" % [str(attrs.climate).capitalize(), float(attrs.get("climate_temperature", 22))]
		if attrs.has("pm25"):
			return "%.0f µg/m³" % float(attrs.pm25)
		if attrs.has("switch"):
			return "On" if attrs.switch == "on" else "Off"
		if attrs.has("ac_power"):
			return "%.0f W" % float(attrs.ac_power)
		if attrs.has("pv_power"):
			return "%.0f W" % float(attrs.pv_power)
		if attrs.has("max_temperature"):
			return "%.1f °C" % float(attrs.max_temperature)
		if attrs.has("temperature"):
			return "%.1f °C" % float(attrs.temperature)
		if attrs.has("last_command_sent"):
			return str(attrs.last_command_sent)
		if attrs.has("last_code_received"):
			return str(attrs.last_code_received)
		if attrs.has("connectivity"):
			return "Online" if attrs.connectivity == "on" else "Offline"
	var state = attrs.get("state","")
	if device.device_type == "clock_sensor":
		return str(state).substr(11,8)
	if state is float or state is int:
		var units: String = attrs.get("unit",attrs.get("unit_of_measurement",""))
		var value := "%.1f" % float(state)
		return value.trim_suffix(".0") + (" " + units if not units.is_empty() and units != "persons" else "")
	return str(state).capitalize()
