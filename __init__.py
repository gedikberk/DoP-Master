
import bpy
import os
import bpy.utils.previews

preview_collections = {}

dop_last_window_dims = {}
dop_is_switching = False
dop_nav_running = False

dop_render_queue = []
dop_render_index = 0
dop_render_output_dir = ""
dop_render_base_name = ""
dop_render_orig_state = {}
dop_is_rendering = False

def dop_play_render_alert():
    try:
        import aud
        import math
        import struct
        import tempfile
        
        sound_path = os.path.join(tempfile.gettempdir(), "dop_render_alert.wav")
        
        if not os.path.exists(sound_path):
            import wave
            with wave.open(sound_path, 'w') as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(44100)
                for i in range(int(44100 * 0.15)):
                    t = float(i) / 44100.0
                    env = math.exp(-25.0 * t)
                    value = int(18000.0 * env * math.sin(2.0 * math.pi * 900.0 * t))
                    wav_file.writeframesraw(struct.pack('<h', value))
                    
        device = aud.Device()
        sound = aud.Sound(sound_path)
        device.play(sound)
    except Exception as e:
        print("DoP Master Sound Alert Error:", e)

def dop_cleanup_render_queue():
    global dop_is_rendering
    if not dop_is_rendering: return
    dop_is_rendering = False
    
    context = bpy.context
    orig = dop_render_orig_state
    
    if orig.get("camera_name"):
        cam_obj = bpy.data.objects.get(orig["camera_name"])
        if cam_obj:
            context.scene.camera = cam_obj
            try:
                dop_load_light_settings(context, cam_obj)
            except NameError:
                pass
        
    context.scene.render.resolution_x = orig.get("res_x", 1920)
    context.scene.render.resolution_y = orig.get("res_y", 1080)
    context.scene.render.filepath = orig.get("filepath", "")
    
    if hasattr(context.scene, "dop_props") and context.scene.dop_props.sound_alert:
        dop_play_render_alert()
    
    print("DoP Master Render Queue: Finished or Cancelled.")

def dop_trigger_next_render():
    bpy.ops.render.render('INVOKE_DEFAULT', write_still=True)
    return None

@bpy.app.handlers.persistent
def dop_render_complete_handler(scene):
    global dop_render_queue, dop_render_index, dop_render_output_dir, dop_render_base_name, dop_is_rendering
    if not dop_is_rendering:
        return
        
    dop_render_index += 1
    if dop_render_index >= len(dop_render_queue):
        dop_cleanup_render_queue()
        return
        
    cam_name = dop_render_queue[dop_render_index]
    context = bpy.context
    cam_obj = bpy.data.objects.get(cam_name)
    
    if cam_obj:
        context.scene.camera = cam_obj
        context.scene.render.resolution_x = cam_obj.data.dop_render_width
        context.scene.render.resolution_y = cam_obj.data.dop_render_height
        try:
            dop_load_light_settings(context, cam_obj)
        except NameError: pass
            
        safe_base = bpy.path.clean_name(dop_render_base_name)
        safe_cam = bpy.path.clean_name(cam_obj.name)
        file_name = f"{safe_base}-{safe_cam}"
        context.scene.render.filepath = os.path.join(dop_render_output_dir, file_name)
    
    bpy.app.timers.register(dop_trigger_next_render, first_interval=0.5)

@bpy.app.handlers.persistent
def dop_render_cancel_handler(scene):
    dop_cleanup_render_queue()

def dop_camera_autofit_timer():
    global dop_is_switching
    if dop_is_switching:
        return 0.1
        
    context = bpy.context
    if not context or not hasattr(context, "scene"):
        return 0.2

    props = getattr(context.scene, "dop_props", None)
    if props and props.use_arrow_keys:
        global dop_nav_running
        if not dop_nav_running:
            if context.area and context.area.type == 'VIEW_3D':
                 try:
                     bpy.ops.dop.arrow_navigation('INVOKE_DEFAULT')
                 except: pass

    try:
        active_ptrs = set()
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    space = area.spaces.active
                    if space.type == 'VIEW_3D':
                        rv3d = space.region_3d
                        if rv3d and rv3d.view_perspective == 'CAMERA':
                            for region in area.regions:
                                if region.type == 'WINDOW':
                                    dims = (region.width, region.height)
                                    area_ptr = str(area.as_pointer())
                                    last_dims = dop_last_window_dims.get(area_ptr)
                                    
                                    if last_dims is not None and last_dims != dims:
                                        dop_do_center = True
                                        if hasattr(context.scene, "dop_props") and not context.scene.dop_props.auto_center_view:
                                            dop_do_center = False
                                            
                                        if dop_do_center:
                                            window_y = 0
                                            window_width = 1
                                            window_height = 1
                                            ui_width = 0
                                            for r in area.regions:
                                                if r.type == 'WINDOW':
                                                    window_width = r.width
                                                    window_height = r.height
                                                    window_y = r.y
                                                elif r.type == 'UI':
                                                    ui_width = r.width

                                            window_top = window_y + window_height
                                            window_bottom = window_y
                                            covered_top = window_top
                                            covered_bottom = window_bottom

                                            for r in area.regions:
                                                if r.alignment == 'TOP' and r.height > 1:
                                                    if r.y < covered_top:
                                                        covered_top = r.y
                                                elif r.alignment == 'BOTTOM' and r.height > 1:
                                                    if r.y + r.height > covered_bottom:
                                                        covered_bottom = r.y + r.height

                                            top_offset = window_top - covered_top
                                            bottom_offset = covered_bottom - window_bottom
                                            
                                            offset_mult = 0.5
                                            if hasattr(context.scene, "dop_props"):
                                                offset_mult = context.scene.dop_props.center_offset_multiplier
                                                
                                            offset_x = 0.0
                                            offset_y = 0.0
                                            if ui_width > 1 and window_width > 0:
                                                offset_x = (ui_width / window_width) * offset_mult
                                                
                                            if window_height > 0:
                                                offset_y = ((top_offset - bottom_offset) / window_height) * 0.28

                                            rv3d.view_camera_offset = (offset_x, offset_y)
                                            rv3d.view_camera_zoom = 0.0
                                            with context.temp_override(window=window, area=area, region=region):
                                                try:
                                                    bpy.ops.view3d.view_center_camera()
                                                except Exception as e:
                                                    print(f"DoP Master Auto Center Warning (Timer): {e}")
                                                    
                                            rv3d.view_camera_offset = (offset_x, offset_y)
                                            if hasattr(context.scene, "dop_props"):
                                                rv3d.view_camera_zoom += context.scene.dop_props.center_zoom_offset
                                            region.tag_redraw()
                                                
                                        dop_last_window_dims[area_ptr] = dims
                    
                    active_ptrs.add(str(area.as_pointer()))
                    
        dead_keys = set(dop_last_window_dims.keys()) - active_ptrs
        for k in dead_keys:
            dop_last_window_dims.pop(k, None)
            
    except Exception as e:
        pass
        
    return 0.15

def dop_get_cameras_list(self, context):
    items = []
    cameras = [obj for obj in context.scene.objects if obj.type == 'CAMERA']
    cameras.sort(key=lambda x: x.name)
    
    for obj in cameras:
        items.append((obj.name, obj.name, f"Set {obj.name} as active camera", 'CAMERA_DATA', len(items)))
    
    if not items:
        items.append(("NONE", "No Cameras Found", "No cameras in scene", '', 0))
    return items

def dop_update_use_arrows(self, context):
    if self.use_arrow_keys:
        if context.area and context.area.type == 'VIEW_3D':
            rv3d = context.area.spaces.active.region_3d
            if rv3d:
                rv3d.view_perspective = 'CAMERA'
        else:
            for area in getattr(context.screen, 'areas', []):
                if area.type == 'VIEW_3D':
                    rv3d = area.spaces.active.region_3d
                    if rv3d:
                        rv3d.view_perspective = 'CAMERA'
                        break
        
        bpy.ops.dop.arrow_navigation('INVOKE_DEFAULT')

class DOP_OT_arrow_navigation(bpy.types.Operator):
    bl_idname = "dop.arrow_navigation"
    bl_label = "DoP Master Arrow Navigation"
    bl_description = "Handle arrow key navigation for cameras and lights."
    
    def modal(self, context, event):
        global dop_nav_running
        if not hasattr(context, "scene") or not context.scene:
            dop_nav_running = False
            return {'FINISHED'}
            
        dop_props = context.scene.dop_props
        
        if not dop_props.use_arrow_keys:
            dop_nav_running = False
            if event.type == 'MOUSEMOVE':
                return {'FINISHED'}
            return {'PASS_THROUGH'}

        is_in_camera_view = False
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                for space in area.spaces:
                    if space.type == 'VIEW_3D' and space.region_3d and space.region_3d.view_perspective == 'CAMERA':
                        is_in_camera_view = True
                        break
                if is_in_camera_view:
                    break
                    
        if not is_in_camera_view:
            dop_nav_running = False
            if event.type == 'MOUSEMOVE':
                return {'FINISHED'}
            return {'PASS_THROUGH'}

        if event.type == 'F3' and event.value == 'PRESS':
            dop_props.use_arrow_keys = False
            return {'FINISHED'}

        if event.type in {'LEFTMOUSE', 'RIGHTMOUSE'} and event.value == 'PRESS':
            mouse_in_ui = False
            for area in context.screen.areas:
                if area.type == 'VIEW_3D':
                    for region in area.regions:
                        if region.type == 'UI':
                            if (region.x <= event.mouse_x <= region.x + region.width and
                                region.y <= event.mouse_y <= region.y + region.height):
                                mouse_in_ui = True
                                break
                    if mouse_in_ui:
                        break
            
            if not mouse_in_ui:
                dop_props.use_arrow_keys = False
                dop_nav_running = False
                return {'PASS_THROUGH'}

        if not context.area or context.area.type != 'VIEW_3D':
            dop_nav_running = False
            if event.type == 'MOUSEMOVE':
                return {'FINISHED'}
            return {'PASS_THROUGH'}


        if event.value == 'PRESS':
            if event.type == 'LEFT_ARROW':
                bpy.ops.dop.cycle_camera(direction='PREV')
                return {'RUNNING_MODAL'}
            elif event.type == 'RIGHT_ARROW':
                bpy.ops.dop.cycle_camera(direction='NEXT')
                return {'RUNNING_MODAL'}
            elif event.type == 'UP_ARROW':
                dop_props.show_light_settings = True
                dop_props.all_lights_power *= 1.05
                return {'RUNNING_MODAL'}
            elif event.type == 'DOWN_ARROW':
                dop_props.show_light_settings = True
                dop_props.all_lights_power *= 0.95
                return {'RUNNING_MODAL'}

        return {'PASS_THROUGH'}

    def invoke(self, context, event):
        global dop_nav_running
        dop_nav_running = True
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

def dop_update_aspect_ratio(self, context):
    global dop_internal_res_update
    dop_internal_res_update = True
    
    w, h = 0, 0
    if self.dop_aspect_ratio == '16:9': w, h = 1920, 1080
    elif self.dop_aspect_ratio == '9:16': w, h = 1080, 1920
    elif self.dop_aspect_ratio == '1:1': w, h = 1080, 1080
    elif self.dop_aspect_ratio == '4:3': w, h = 1440, 1080
    elif self.dop_aspect_ratio == '3:4': w, h = 1080, 1440
    
    if w != 0:
        if self.dop_render_width != w:
            self.dop_render_width = w
        if self.dop_render_height != h:
            self.dop_render_height = h
            
    dop_internal_res_update = False

def dop_update_render_res(self, context):
    if context.scene.camera and context.scene.camera.data == self:
        context.scene.render.resolution_x = self.dop_render_width
        context.scene.render.resolution_y = self.dop_render_height
    
    global dop_internal_res_update
    if dop_internal_res_update:
        return

    w, h = self.dop_render_width, self.dop_render_height
    preset = 'CUSTOM'
    if w * 9 == h * 16: preset = '16:9'
    elif w * 16 == h * 9: preset = '9:16'
    elif w == h: preset = '1:1'
    elif w * 3 == h * 4: preset = '4:3'
    elif w * 4 == h * 3: preset = '3:4'
    
    if self.dop_aspect_ratio != preset:
        self.dop_aspect_ratio = preset

def _dop_switch_camera_deferred(camera_name, step_tracker):
    global dop_is_switching
    context = bpy.context
    
    if not hasattr(context.scene, "dop_props") or context.scene.dop_props.camera_selector != camera_name:
        dop_is_switching = False
        return None

    camera_obj = bpy.data.objects.get(camera_name)
    if not camera_obj: 
        dop_is_switching = False
        return None
    
    if step_tracker[0] == 0:
        context.scene.camera = camera_obj
        context.view_layer.objects.active = camera_obj
        
        cam_data = camera_obj.data
        context.scene.render.resolution_x = cam_data.dop_render_width
        context.scene.render.resolution_y = cam_data.dop_render_height
        
        dop_load_light_settings(context, camera_obj)
        context.view_layer.update()
        
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    for space in area.spaces:
                        if space.type == 'VIEW_3D':
                            space.use_local_camera = False
                            rv3d = space.region_3d
                            if rv3d:
                                rv3d.view_perspective = 'CAMERA'
                                
        step_tracker[0] += 1
        return 0.001  # Blender'a çözünürlük UI boyutunu algılaması için 1 milisaniye müsaade et (flicker yapmaz)
        
    elif step_tracker[0] == 1:
        dop_do_center = getattr(context.scene.dop_props, "auto_center_view", True)
        
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    rv3d = area.spaces.active.region_3d
                    if rv3d:
                        if dop_do_center:
                            with context.temp_override(window=window, area=area):
                                rv3d.view_camera_offset = (0.0, 0.0)
                                rv3d.view_camera_zoom = 0.0
                                
                                try:
                                    bpy.ops.view3d.view_center_camera()
                                except Exception as e:
                                    print(f"DoP Master Auto Center Warning (Switch): {e}")
                                    
                                window_y = 0
                                window_width = 1
                                window_height = 1
                                ui_width = 0
                                for r in area.regions:
                                    if r.type == 'WINDOW':
                                        window_width = r.width
                                        window_height = r.height
                                        window_y = r.y
                                    elif r.type == 'UI':
                                        ui_width = r.width

                                window_top = window_y + window_height
                                window_bottom = window_y
                                covered_top = window_top
                                covered_bottom = window_bottom

                                for r in area.regions:
                                    if r.alignment == 'TOP' and r.height > 1:
                                        if r.y < covered_top:
                                            covered_top = r.y
                                    elif r.alignment == 'BOTTOM' and r.height > 1:
                                        if r.y + r.height > covered_bottom:
                                            covered_bottom = r.y + r.height

                                top_offset = window_top - covered_top
                                bottom_offset = covered_bottom - window_bottom
                                        
                                offset_x = 0.0
                                offset_y = 0.0
                                zoom_offset = getattr(context.scene.dop_props, "center_zoom_offset", 2.0)
                                
                                if ui_width > 1 and window_width > 0:
                                    offset_mult = getattr(context.scene.dop_props, "center_offset_multiplier", 0.5)
                                    offset_x = (ui_width / window_width) * offset_mult
                                    
                                if window_height > 0:
                                    offset_y = ((top_offset - bottom_offset) / window_height) * 0.28
                                    
                                rv3d.view_camera_offset = (offset_x, offset_y)
                                rv3d.view_camera_zoom += zoom_offset
                        else:
                            dop_restore_viewport_state(context, camera_obj, rv3d)
                            
                    for region in area.regions:
                        if region.type == 'WINDOW':
                            dop_last_window_dims[str(area.as_pointer())] = (region.width, region.height)
                            region.tag_redraw()
                            
        context.view_layer.update()
        dop_is_switching = False
        return None

def dop_update_active_camera(self, context):
    global dop_is_switching
    
    if context.scene.camera:
        dop_save_light_settings(context, context.scene.camera)
        dop_save_viewport_state(context, context.scene.camera)
        
    camera_name = self.camera_selector
    if camera_name and camera_name != "NONE":
        camera_obj = bpy.data.objects.get(camera_name)
        if camera_obj:
            try:
                bpy.ops.object.select_all(action='DESELECT')
            except Exception:
                pass
            camera_obj.select_set(True)
            context.view_layer.objects.active = camera_obj
            
            dop_is_switching = True
            tracker = [0]
            bpy.app.timers.register(lambda: _dop_switch_camera_deferred(camera_name, tracker), first_interval=0.001)


def dop_update_all_lights(self, context):
    multiplier = self.all_lights_power / 50.0
    for ld in bpy.data.lights:
        if ld.dop_initial_energy < -0.5:
            ld.dop_initial_energy = ld.energy
        
        ld.energy = ld.dop_initial_energy * multiplier

class DOP_LightEnergy(bpy.types.PropertyGroup):
    energy: bpy.props.FloatProperty(name="Energy")
    initial_energy: bpy.props.FloatProperty(name="Initial Energy")
    light_obj: bpy.props.PointerProperty(type=bpy.types.Object)

def dop_save_light_settings(context, camera_obj):
    if not camera_obj or camera_obj.type != 'CAMERA':
        return
    
    dop_props = context.scene.dop_props
    cam_data = camera_obj.data
    
    cam_data.dop_all_lights_power = dop_props.all_lights_power
    
    cam_data.dop_light_energies.clear()
    for obj in context.scene.objects:
        if obj.type == 'LIGHT':
            item = cam_data.dop_light_energies.add()
            item.name = obj.name
            item.light_obj = obj
            item.energy = obj.data.energy
            item.initial_energy = obj.data.dop_initial_energy
            
    cam_data.dop_lights_initialized = True

def dop_load_light_settings(context, camera_obj):
    if not camera_obj or camera_obj.type != 'CAMERA':
        return
    
    cam_data = camera_obj.data
    if not cam_data.dop_lights_initialized:
        return
    
    context.scene.dop_props.all_lights_power = cam_data.dop_all_lights_power
    
    for item in cam_data.dop_light_energies:
        light_obj = item.light_obj if item.light_obj else bpy.data.objects.get(item.name)
        if light_obj and light_obj.type == 'LIGHT':
            light_obj.data.energy = item.energy
            light_obj.data.dop_initial_energy = item.initial_energy

def dop_save_viewport_state(context, camera_obj):
    if not camera_obj or camera_obj.type != 'CAMERA':
        return
    cam_data = camera_obj.data
    
    rv3d = None
    if context.area and context.area.type == 'VIEW_3D':
        rv3d = context.area.spaces.active.region_3d
    else:
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    rv3d = area.spaces.active.region_3d
                    break
            if rv3d: break
            
    if rv3d:
        cam_data.dop_view_camera_offset = rv3d.view_camera_offset
        cam_data.dop_view_camera_zoom = rv3d.view_camera_zoom
        cam_data.dop_viewport_saved = True

def dop_restore_viewport_state(context, camera_obj, rv3d):
    if not camera_obj or camera_obj.type != 'CAMERA' or not rv3d:
        return
    cam_data = camera_obj.data
    if cam_data.dop_viewport_saved:
        rv3d.view_camera_offset = cam_data.dop_view_camera_offset
        rv3d.view_camera_zoom = cam_data.dop_view_camera_zoom

def dop_update_passepartout(self, context):
    if self.global_passepartout:
        for cam in bpy.data.cameras:
            if cam.show_passepartout != self.show_passepartout:
                cam.show_passepartout = self.show_passepartout
            if abs(cam.passepartout_alpha - self.passepartout_alpha) > 0.001:
                cam.passepartout_alpha = self.passepartout_alpha

def dop_update_global_passepartout(self, context):
    if self.global_passepartout:
        cam_obj = context.scene.camera
        if not cam_obj or cam_obj.type != 'CAMERA':
            camera_name = self.camera_selector
            if camera_name and camera_name != "NONE":
                cam_obj = bpy.data.objects.get(camera_name)
                
        if cam_obj and cam_obj.type == 'CAMERA':
            self.show_passepartout = cam_obj.data.show_passepartout
            self.passepartout_alpha = cam_obj.data.passepartout_alpha
            
        dop_update_passepartout(self, context)

class DOP_Properties(bpy.types.PropertyGroup):
    camera_selector: bpy.props.EnumProperty(
        name="Active Camera",
        description="Select the active camera for the scene.",
        items=dop_get_cameras_list,
        update=dop_update_active_camera
    )
    use_arrow_keys: bpy.props.BoolProperty(
        name="Use Arrow Keys",
        description="Use arrow keys: Left/Right to cycle cameras, Up/Down to adjust all light power.",
        default=False,
        update=dop_update_use_arrows
    )
    auto_center_view: bpy.props.BoolProperty(
        name="Auto Center View",
        description="Automatically frame and center the camera in the viewport.",
        default=True
    )
    global_passepartout: bpy.props.BoolProperty(
        name="Global Passepartout",
        description="Synchronize passepartout settings across all cameras.",
        default=False,
        update=dop_update_global_passepartout
    )
    show_passepartout: bpy.props.BoolProperty(
        name="Show Passepartout",
        default=True,
        update=dop_update_passepartout
    )
    passepartout_alpha: bpy.props.FloatProperty(
        name="Alpha",
        default=0.5,
        min=0.0, max=1.0,
        subtype='FACTOR',
        update=dop_update_passepartout
    )
    show_camera_settings: bpy.props.BoolProperty(
        name="Show Camera Settings",
        description="",
        default=False
    )
    show_light_settings: bpy.props.BoolProperty(
        name="Show Light Settings",
        description="",
        default=False
    )
    show_render_queue: bpy.props.BoolProperty(
        name="Show Render Queue",
        description="",
        default=False
    )
    render_output_path: bpy.props.StringProperty(
        name="File Output",
        description="Select where rendered images will be saved.",
        subtype='DIR_PATH',
        default="//"
    )
    sound_alert: bpy.props.BoolProperty(
        name="Sound Alert",
        description="Play an acoustic signal upon completion of the render sequence.",
        default=True
    )
    all_lights_power: bpy.props.FloatProperty(
        name="All Lights",
        description="Master control for all light intensities (50 is default).",
        default=50.0,
        min=0.0,
        soft_max=100.0,
        update=dop_update_all_lights
    )
    show_individual_lights: bpy.props.BoolProperty(
        name="Show Individual Lights",
        description="",
        default=False
    )
    show_dof_settings: bpy.props.BoolProperty(
        name="Show Depth of Field Settings",
        description="",
        default=False
    )
    center_offset_multiplier: bpy.props.FloatProperty(
        name="Auto-Center N-Menu Offset",
        description="Modify lateral offset scalar. Set to 0.0 to disable shifting.",
        default=0.45,
        min=-2.0,
        max=2.0
    )
    center_zoom_offset: bpy.props.FloatProperty(
        name="Auto-Center Zoom Padding",
        description="Adjust post-frame zoom padding. Negative values zoom out, positive values zoom in.",
        default=2.0,
        min=-100.0,
        max=100.0
    )


class DOP_OT_cycle_camera(bpy.types.Operator):
    bl_idname = "dop.cycle_camera"
    bl_label = "Cycle Camera"
    bl_description = "Cycle through available cameras."
    
    direction: bpy.props.EnumProperty(
        items=[
            ('NEXT', "Next", "Next Camera"),
            ('PREV', "Previous", "Previous Camera")
        ]
    )
    
    def execute(self, context):
        cameras = [obj for obj in context.scene.objects if obj.type == 'CAMERA']
        if not cameras:
            self.report({'WARNING'}, "No cameras found in the scene")
            return {'CANCELLED'}
        
        cameras.sort(key=lambda x: x.name)
        camera_names = [cam.name for cam in cameras]
        
        current_name = context.scene.dop_props.camera_selector
        
        if current_name in camera_names:
            current_index = camera_names.index(current_name)
        else:
            current_camera = context.scene.camera
            if current_camera and current_camera.name in camera_names:
                current_index = camera_names.index(current_camera.name)
            else:
                current_index = 0
            
        if self.direction == 'NEXT':
            next_index = (current_index + 1) % len(cameras)
        else:
            next_index = (current_index - 1) % len(cameras)
            
        target_camera_name = camera_names[next_index]
        
        context.scene.dop_props.camera_selector = target_camera_name
        
        return {'FINISHED'}


class DOP_OT_reset_lights(bpy.types.Operator):
    bl_idname = "dop.reset_lights"
    bl_label = "Reset Lights"
    bl_description = "Reset all lights to their initial values."
    
    def execute(self, context):
        context.scene.dop_props.all_lights_power = 50.0
        return {'FINISHED'}


class DOP_OT_open_gumroad(bpy.types.Operator):
    bl_idname = "dop.open_gumroad"
    bl_label = "Support"
    bl_description = "Support via Stripe."

    def execute(self, context):
        bpy.ops.wm.url_open(url="https://buy.stripe.com/fZubJ203w05veeke5P3ks00")
        return {'FINISHED'}


class DOP_OT_open_portfolio(bpy.types.Operator):
    bl_idname = "dop.open_portfolio"
    bl_label = "Creator Portfolio"
    bl_description = "Visit Creator Portfolio on Instagram."

    def execute(self, context):
        bpy.ops.wm.url_open(url="https://instagram.com/berkgedik")
        return {'FINISHED'}


class DOP_OT_open_bug_report(bpy.types.Operator):
    bl_idname = "dop.open_bug_report"
    bl_label = "Bug Report"
    bl_description = "Report a bug or request a feature on GitHub."

    def execute(self, context):
        bpy.ops.wm.url_open(url="https://github.com/gedikberk/dop-master/issues")
        return {'FINISHED'}



class DOP_ADDON_PT_preferences(bpy.types.AddonPreferences):
    bl_idname = __package__ if __package__ else "dop-master"
    
    show_manual: bpy.props.BoolProperty(
        name="Show Manual",
        default=False
    )

    def draw(self, context):
        layout = self.layout

        try:
            pcoll = preview_collections.get("main")
            if pcoll:
                logo = pcoll.get("pref_logo")
                if logo:
                    row = layout.row()
                    row.alignment = 'CENTER'
                    row.template_icon(icon_value=logo.icon_id, scale=6.5)
        except Exception:
            pass

        split = layout.split(factor=0.125)
        split.column() # Left spacer
        col = split.split(factor=0.857).column() # Middle 75% column

        box = col.box()
        row = box.row(align=True)
        row.alignment = 'LEFT'
        manual_icon = 'TRIA_DOWN' if self.show_manual else 'TRIA_RIGHT'
        row.prop(self, "show_manual", text="DoP Master Manual", icon=manual_icon, emboss=False)
        
        if self.show_manual:
            box.separator(factor=0.2)
            
            doc_text = [
                ("HEADING", "1. Overview"),
                ("BODY", "DoP Master is a comprehensive camera and light management toolkit"),
                ("BODY", "designed for Directors of Photography (DoPs) and 3D environment artists."),
                ("BODY", "It streamlines complex workflows into a single, elegant N-Panel,"),
                ("BODY", "offering per-camera settings, synchronized lighting memory,"),
                ("BODY", "and an asynchronous render queue."),
                ("SPACE", ""),
                ("HEADING", "2. Key Features"),
                ("SUBHEADING", "🎥 Integrated Camera Control"),
                ("BULLET", "• Quick Switch: Toggle between cameras using dropdowns or arrows."),
                ("BULLET", "• Smart Centering: Automatically offsets viewport for perfect framing."),
                ("BULLET", "• Auto Center View: Toggle this viewport centering on/off dynamically."),
                ("BULLET", "• Camera to View: A dedicated shortcut to lock camera to viewport."),
                ("SPACE", ""),
                ("SUBHEADING", "⌨️ Keyboard Navigation (Arrow Keys)"),
                ("BODY", "Activate Keyboard Mode to use:"),
                ("BULLET", "• Left / Right: Cycle through cameras."),
                ("BULLET", "• Up / Down: Dynamically adjust the Master Light Power."),
                ("BULLET", "• Auto-Safe: Automatically deactivates on clicks outside the panel."),
                ("SPACE", ""),
                ("SUBHEADING", "💾 Per-Camera Memory System"),
                ("BODY", "Each camera object stores its own technical metadata:"),
                ("BULLET", "• Resolution: Independent X/Y and cinematic presets (16:9, 1:1)."),
                ("BULLET", "• Lens Settings: Adjust Focal Length, Orthographic Scale, and Units."),
                ("BULLET", "• DoF: Quick-toggle DoF, assign Focus Objects, and tweak F-Stop."),
                ("BULLET", "• Passepartout: Fine-tune cinematic mask opacity for composition."),
                ("SPACE", ""),
                ("SUBHEADING", "💡 Intelligent Lighting Control"),
                ("BULLET", "• Master Power: Global slider to scale all scene lights proportionally."),
                ("BULLET", "• Individual Lights: Expand menu to control specific light energies."),
                ("BULLET", "• Dynamic Recall: Lighting restores automatically when swapping cameras."),
                ("SPACE", ""),
                ("SUBHEADING", "⏳ Asynchronous Render Queue"),
                ("BULLET", "• Batch Rendering: Select cameras and render in sequence."),
                ("BULLET", "• VRAM Optimization: Auto-switches to Solid Mode to prevent crashes."),
                ("BULLET", "• Smart Naming: Files saved as <FileName>-<CameraName>.png."),
                ("BULLET", "• Audio Alert: Plays an acoustic notification upon completion.")
            ]
            
            for item_type, text in doc_text:
                if item_type == "HEADING":
                    row = box.row()
                    icon_param = 'HELP' if "Overview" in text else 'PROPERTIES'
                    row.label(text=text, icon=icon_param)
                elif item_type == "SUBHEADING":
                    row = box.row()
                    row.label(text=text)
                elif item_type == "BULLET":
                    row = box.row()
                    split = row.split(factor=0.03)
                    split.separator()
                    split.label(text=text)
                elif item_type == "BODY":
                    row = box.row()
                    split = row.split(factor=0.01)
                    split.separator()
                    split.label(text=text)
                elif item_type == "SPACE":
                    pass

            box.separator(factor=0.2)

        col.separator(factor=1.0)

        row = col.row(align=True)
        row.operator("dop.open_portfolio", text="Creator Portfolio")
        row.operator("dop.open_gumroad", text="♥ Support")
        row.operator("dop.open_bug_report", text="Bug Report")



class DOP_OT_switch_camera(bpy.types.Operator):
    bl_idname = "dop.switch_camera"
    bl_label = "Switch Camera"
    bl_description = "Switch active camera."
    
    camera_name: bpy.props.StringProperty()
    
    def execute(self, context):
        context.scene.dop_props.camera_selector = self.camera_name
        return {'FINISHED'}

class DOP_OT_render_queue(bpy.types.Operator):
    bl_idname = "dop.render_queue"
    bl_label = "Render Queue"
    bl_description = "Batch render all enabled cameras in the queue."

    def execute(self, context):
        global dop_render_queue, dop_render_index, dop_render_output_dir, dop_render_base_name, dop_render_orig_state, dop_is_rendering
        
        dop_props = context.scene.dop_props
        cameras = [obj for obj in context.scene.objects if obj.type == 'CAMERA' and obj.data.dop_render_enabled]
        
        if not cameras:
            self.report({'WARNING'}, "No cameras enabled for rendering.")
            return {'CANCELLED'}
            
        output_dir = bpy.path.abspath(dop_props.render_output_path)
        if not os.path.exists(output_dir):
            try:
                os.makedirs(output_dir)
            except Exception as e:
                self.report({'ERROR'}, f"Invalid output path: {str(e)}")
                return {'CANCELLED'}
                
        dop_props.use_arrow_keys = False
                
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    for space in area.spaces:
                        if space.type == 'VIEW_3D':
                            if space.shading.type == 'RENDERED':
                                space.shading.type = 'SOLID'
                
        dop_render_orig_state = {
            "camera_name": context.scene.camera.name if context.scene.camera else None,
            "filepath": context.scene.render.filepath,
            "res_x": context.scene.render.resolution_x,
            "res_y": context.scene.render.resolution_y
        }
        
        blend_path = bpy.data.filepath
        dop_render_base_name = os.path.splitext(os.path.basename(blend_path))[0] if blend_path else "Untitled"
        dop_render_output_dir = output_dir
        dop_render_queue = [cam.name for cam in cameras]
        dop_render_index = 0
        dop_is_rendering = True
        
        cam_name = dop_render_queue[0]
        cam_obj = bpy.data.objects.get(cam_name)
        if cam_obj:
            context.scene.camera = cam_obj
            context.scene.render.resolution_x = cam_obj.data.dop_render_width
            context.scene.render.resolution_y = cam_obj.data.dop_render_height
            dop_load_light_settings(context, cam_obj)
            
            safe_base = bpy.path.clean_name(dop_render_base_name)
            safe_cam = bpy.path.clean_name(cam_obj.name)
            file_name = f"{safe_base}-{safe_cam}"
            context.scene.render.filepath = os.path.join(dop_render_output_dir, file_name)
        
        bpy.ops.render.render('INVOKE_DEFAULT', write_still=True)
        
        self.report({'INFO'}, f"Starting Render Queue ({len(cameras)} cameras)")
        return {'FINISHED'}

class VIEW3D_PT_dop_panel(bpy.types.Panel):
    bl_label = "DoP Master"
    bl_idname = "VIEW3D_PT_dop_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'DoP Master'

    def draw(self, context):
        layout = self.layout
        dop_props = context.scene.dop_props

        try:
            pcoll = preview_collections.get("main")
            if pcoll:
                logo = pcoll.get("main_logo")
                if logo:
                    row = layout.row()
                    row.alignment = 'CENTER'
                    row.template_icon(icon_value=logo.icon_id, scale=2.0)
        except Exception:
            pass
            
        layout.separator(factor=0.5)

        top_settings_box = layout.box()
        top_settings_box.prop(dop_props, "use_arrow_keys", text="Use Arrow Keys", toggle=True)
        
        if getattr(context.space_data, "type", "") == 'VIEW_3D':
            top_settings_box.prop(context.space_data, "lock_camera", text="Camera to View", toggle=True)

        layout.separator(factor=0.5)

        selector_box = layout.box()
        row = selector_box.row(align=True)
        row.prop(context.scene.dop_props, "camera_selector", text="")
        
        row.separator(factor=0.4)
        
        row.operator("dop.cycle_camera", text="", icon='TRIA_LEFT').direction = 'PREV'
        row.separator(factor=0.4)
        row.operator("dop.cycle_camera", text="", icon='TRIA_RIGHT').direction = 'NEXT'
        
        camera_name = dop_props.camera_selector
        camera_obj = bpy.data.objects.get(camera_name)
        
        if camera_obj and camera_obj.type == 'CAMERA':
            cam_data = camera_obj.data
            
            
            box = layout.box()
            
            row = box.row(align=True)
            row.alignment = 'LEFT'
            icon = 'TRIA_DOWN' if dop_props.show_camera_settings else 'TRIA_RIGHT'
            row.prop(dop_props, "show_camera_settings", text="Camera Settings", icon=icon, emboss=False)
            
            if dop_props.show_camera_settings:
                box.separator(factor=0.4)
                
                row = box.row()
                split = row.split(factor=0.85)
                split.label(text="Auto Center View", icon='PIVOT_BOUNDBOX')
                split.prop(dop_props, "auto_center_view", text="")
                
                res_col = box.column(align=True)

                row = res_col.row(align=True)
                split = row.split(factor=0.5)
                
                label_col = split.column(align=True)
                label_col.label(text="Resolution")
                sub_label = label_col.row()
                sub_label.active = False
                sub_label.label(text="(Active Cam)")
                
                col_res = split.column(align=True)
                col_res.prop(cam_data, "dop_render_width", text="x:")
                col_res.prop(cam_data, "dop_render_height", text="y:")
                
                row = res_col.row(align=True)
                split = row.split(factor=0.5)
                split.label(text="Aspect Ratio")
                col_drop = split.column(align=True)
                col_drop.prop(cam_data, "dop_aspect_ratio", text="")
                
                box.separator(factor=0.2)
                row_offset = box.row()
                row_offset.prop(dop_props, "center_offset_multiplier", text="N-Menu Offset")
                
                row_zoom = box.row()
                row_zoom.prop(dop_props, "center_zoom_offset", text="Edge Padding")
                
                box.separator(factor=0.4)
                layout_lens = box.column(align=True)
                
                row = layout_lens.row(align=True)
                split = row.split(factor=0.5)
                split.label(text="Type")
                split.prop(cam_data, "type", text="")
                
                row = layout_lens.row(align=True)
                row.active = (cam_data.type in {'PERSP', 'PANO'})
                split = row.split(factor=0.5)
                split.label(text="Focal Length")
                split.prop(cam_data, "lens", text="")
                
                row = layout_lens.row(align=True)
                row.active = (cam_data.type == 'ORTHO')
                split = row.split(factor=0.5)
                split.label(text="Ortho Scale")
                split.prop(cam_data, "ortho_scale", text="")

                row = layout_lens.row(align=True)
                row.active = (cam_data.type == 'PERSP')
                split = row.split(factor=0.5)
                split.label(text="Lens Unit")
                split.prop(cam_data, "lens_unit", text="")

                box.separator(factor=0.4)
                
                layout_pass = box.column(align=True)
                row = layout_pass.row(align=True)
                split = row.split(factor=0.5)
                
                left_col = split.column(align=True)
                if dop_props.global_passepartout:
                    left_col.prop(dop_props, "show_passepartout", text="Passepartout")
                else:
                    left_col.prop(cam_data, "show_passepartout", text="Passepartout")
                
                right_col = split.column(align=True)
                if dop_props.global_passepartout:
                    right_col.active = dop_props.show_passepartout
                    right_col.prop(dop_props, "passepartout_alpha", text="")
                else:
                    right_col.active = cam_data.show_passepartout
                    right_col.prop(cam_data, "passepartout_alpha", text="")
                
                layout_pass.separator(factor=0.2)
                global_row = layout_pass.row(align=True)
                global_row.prop(dop_props, "global_passepartout", text="Passepartout is Global")
                
                box.separator(factor=0.4)

                dof_sub_box = box.box()
                dof_title_row = dof_sub_box.row(align=True)
                dof_title_row.alignment = 'LEFT'
                dof_icon = 'TRIA_DOWN' if dop_props.show_dof_settings else 'TRIA_RIGHT'
                dof_title_row.prop(dop_props, "show_dof_settings", text="Depth of Field", icon=dof_icon, emboss=False)
                
                if dop_props.show_dof_settings:
                    dof_sub_box.separator(factor=0.2)
                    dof = cam_data.dof
                    
                    row = dof_sub_box.row(align=True)
                    split = row.split(factor=0.5)
                    split.label(text="Use Depth of Field")
                    split.prop(dof, "use_dof", text="")
                    
                    col_dof = dof_sub_box.column(align=True)
                    col_dof.active = dof.use_dof
                    
                    row = col_dof.row(align=True)
                    split = row.split(factor=0.5)
                    split.label(text="Focus Object")
                    split.prop(dof, "focus_object", text="")

                    row = col_dof.row(align=True)
                    split = row.split(factor=0.5)
                    split.label(text="Focus Distance")
                    split.prop(dof, "focus_distance", text="")

                    row = col_dof.row(align=True)
                    split = row.split(factor=0.5)
                    split.label(text="F-Stop")
                    split.prop(dof, "aperture_fstop", text="")

        layout.separator(factor=0.2)
        
        light_settings_box = layout.box()
        row = light_settings_box.row(align=True)
        row.alignment = 'LEFT'
        icon = 'TRIA_DOWN' if dop_props.show_light_settings else 'TRIA_RIGHT'
        row.prop(dop_props, "show_light_settings", text="Light Power", icon=icon, emboss=False)
        
        if dop_props.show_light_settings:
            light_settings_box.separator(factor=0.2)
            
            col = light_settings_box.column(align=True)
            
            info_row = col.row()
            info_row.alignment = 'CENTER'
            info_row.active = False
            info_row.label(text="Affects Only This Camera.")
            
            master_row = col.row(align=True)
            master_row.prop(dop_props, "all_lights_power", text="All Lights")
            master_row.operator("dop.reset_lights", text="", icon='FILE_REFRESH')
            
            light_settings_box.separator(factor=0.2)
            
            sub_box = light_settings_box.box()
            sub_row = sub_box.row(align=True)
            sub_row.alignment = 'LEFT'
            sub_icon = 'TRIA_DOWN' if dop_props.show_individual_lights else 'TRIA_RIGHT'
            sub_row.prop(dop_props, "show_individual_lights", text="Individual Lights", icon=sub_icon, emboss=False)
            
            if dop_props.show_individual_lights:
                sub_box.separator(factor=0.2)
                
                lights = [obj for obj in context.scene.objects if obj.type == 'LIGHT']
                lights.sort(key=lambda x: x.name)
                
                if not lights:
                    sub_box.label(text="No Lights Found", icon='INFO')
                else:
                    for light_obj in lights:
                        row = sub_box.row()
                        row.prop(light_obj.data, "energy", text=light_obj.name)


        layout.separator(factor=0.2)
        
        rq_box = layout.box()
        row = rq_box.row(align=True)
        row.alignment = 'LEFT'
        rq_icon = 'TRIA_DOWN' if dop_props.show_render_queue else 'TRIA_RIGHT'
        row.prop(dop_props, "show_render_queue", text="Render Queue", icon=rq_icon, emboss=False)
        
        if dop_props.show_render_queue:
            rq_box.separator(factor=0.2)
            
            out_row = rq_box.row()
            out_split = out_row.split(factor=0.18)
            out_split.label(text="Output:")
            out_split.prop(dop_props, "render_output_path", text="")
            
            rq_box.separator(factor=0.2)
            
            cam_box = rq_box.box()
            cameras = [obj for obj in context.scene.objects if obj.type == 'CAMERA']
            cameras.sort(key=lambda x: x.name)
            
            if not cameras:
                cam_box.label(text="No Cameras Found", icon='INFO')
            else:
                for cam in cameras:
                    row = cam_box.row(align=True)
                    row.prop(cam.data, "dop_render_enabled", text="")
                    row.label(text=cam.name, icon='CAMERA_DATA')
            
            rq_box.separator(factor=0.4)
            
            action_row = rq_box.row()
            action_row.operator("dop.render_queue", text="Start Render Queue", icon='RENDER_STILL')
            action_row.prop(dop_props, "sound_alert", text="", icon='SPEAKER', toggle=True)

        layout.separator(factor=0.2)
        
        support_row = layout.row()
        support_row.alignment = 'CENTER' 
        support_row.operator("dop.open_gumroad", text="♥ Support")
        
        layout.separator(factor=0.1)
        
        version_row = layout.row()
        version_row.alignment = 'CENTER'
        version_row.active = False 
        version_row.label(text="DoP Master 1.0.0")
        
        layout.separator(factor=0.2)


dop_classes = (
    DOP_Properties,
    DOP_LightEnergy,
    DOP_OT_cycle_camera,
    DOP_OT_arrow_navigation,
    DOP_OT_reset_lights,
    DOP_OT_open_gumroad,
    DOP_OT_open_portfolio,
    DOP_OT_open_bug_report,
    DOP_OT_switch_camera,
    DOP_OT_render_queue,
    DOP_ADDON_PT_preferences,
    VIEW3D_PT_dop_panel,
)

def register():
    pcoll = bpy.utils.previews.new()
    addon_dir = os.path.dirname(__file__)
    
    main_logo_path = os.path.join(addon_dir, "DOP_Master_Logo.png")
    if os.path.exists(main_logo_path):
        try:
            pcoll.load("main_logo", main_logo_path, 'IMAGE')
        except Exception:
            pass
            
    pref_logo_path = os.path.join(addon_dir, "DoP-Master_Pref-Icon.png")
    if os.path.exists(pref_logo_path):
        try:
            pcoll.load("pref_logo", pref_logo_path, 'IMAGE')
        except Exception:
            pass
    
    preview_collections["main"] = pcoll
    
    for cls in dop_classes:
        bpy.utils.register_class(cls)
    
    bpy.types.Scene.dop_props = bpy.props.PointerProperty(type=DOP_Properties)
    
    bpy.types.Camera.dop_render_width = bpy.props.IntProperty(
        name="Width",
        description="Render width for this camera",
        default=1920,
        min=1,
        subtype='PIXEL',
        update=dop_update_render_res
    )
    bpy.types.Camera.dop_render_height = bpy.props.IntProperty(
        name="Height",
        description="Render height for this camera",
        default=1080,
        min=1,
        subtype='PIXEL',
        update=dop_update_render_res
    )
    bpy.types.Camera.dop_render_enabled = bpy.props.BoolProperty(
        name="Include in Render Queue",
        default=True
    )
    bpy.types.Camera.dop_aspect_ratio = bpy.props.EnumProperty(
        name="Aspect Ratio",
        description="Standard aspect ratios for rendering",
        items=[
            ('16:9', "16:9", "16:9 Landscape"),
            ('9:16', "9:16", "9:16 Portrait"),
            ('1:1', "1:1", "1:1 Square"),
            ('4:3', "4:3", "4:3 Standard"),
            ('3:4', "3:4", "3:4 Portrait"),
            ('CUSTOM', "Custom", "Custom resolution"),
        ],
        default='16:9',
        update=dop_update_aspect_ratio
    )
    
    bpy.types.Camera.dop_all_lights_power = bpy.props.FloatProperty(
        name="DOP All Lights Power",
        default=50.0
    )
    bpy.types.Camera.dop_light_energies = bpy.props.CollectionProperty(type=DOP_LightEnergy)
    bpy.types.Camera.dop_lights_initialized = bpy.props.BoolProperty(default=False)
    
    bpy.types.Camera.dop_view_camera_offset = bpy.props.FloatVectorProperty(
        name="View Camera Offset",
        size=2,
        default=(0.0, 0.0)
    )
    bpy.types.Camera.dop_view_camera_zoom = bpy.props.FloatProperty(
        name="View Camera Zoom",
        default=0.0
    )
    bpy.types.Camera.dop_viewport_saved = bpy.props.BoolProperty(default=False)
    
    bpy.types.Light.dop_initial_energy = bpy.props.FloatProperty(
        name="Initial Energy",
        description="Stored initial energy for reset",
        default=-1.0
    )
    
    bpy.app.timers.register(dop_camera_autofit_timer, persistent=True)
    bpy.app.handlers.render_complete.append(dop_render_complete_handler)
    bpy.app.handlers.render_cancel.append(dop_render_cancel_handler)
    
    print("DoP Master Registered!")

def unregister():
    if bpy.app.timers.is_registered(dop_camera_autofit_timer):
        bpy.app.timers.unregister(dop_camera_autofit_timer)
    if dop_render_complete_handler in bpy.app.handlers.render_complete:
        bpy.app.handlers.render_complete.remove(dop_render_complete_handler)
    if dop_render_cancel_handler in bpy.app.handlers.render_cancel:
        bpy.app.handlers.render_cancel.remove(dop_render_cancel_handler)

    global dop_is_rendering, dop_nav_running, dop_is_switching
    dop_is_rendering = False
    dop_nav_running = False
    dop_is_switching = False

    if hasattr(bpy.types.Scene, "dop_props"):
        del bpy.types.Scene.dop_props
        
    if hasattr(bpy.types.Camera, "dop_render_width"):
        del bpy.types.Camera.dop_render_width
    if hasattr(bpy.types.Camera, "dop_render_height"):
        del bpy.types.Camera.dop_render_height
    if hasattr(bpy.types.Camera, "dop_aspect_ratio"):
        del bpy.types.Camera.dop_aspect_ratio
    
    if hasattr(bpy.types.Camera, "dop_all_lights_power"):
        del bpy.types.Camera.dop_all_lights_power
    if hasattr(bpy.types.Camera, "dop_light_energies"):
        del bpy.types.Camera.dop_light_energies
    if hasattr(bpy.types.Camera, "dop_lights_initialized"):
        del bpy.types.Camera.dop_lights_initialized
        
    if hasattr(bpy.types.Camera, "dop_view_camera_offset"):
        del bpy.types.Camera.dop_view_camera_offset
    if hasattr(bpy.types.Camera, "dop_view_camera_zoom"):
        del bpy.types.Camera.dop_view_camera_zoom
    if hasattr(bpy.types.Camera, "dop_viewport_saved"):
        del bpy.types.Camera.dop_viewport_saved
        
    for cls in reversed(dop_classes):
        bpy.utils.unregister_class(cls)
    
    for pcoll in preview_collections.values():
        bpy.utils.previews.remove(pcoll)
    preview_collections.clear()
    
    print("DoP Master Unregistered!")

if __name__ == "__main__":
    register()




