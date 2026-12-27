# SPDX-License-Identifier: GPL-3.0-or-later
bl_info = {"name":"Hal Voice Studio (Native)","author":"Artifact","version":(0,5,1),"blender":(4,3,0),"location":"View3D > Sidebar > Hal","category":"3D View"}
import bpy, json, math, os, pathlib, subprocess, time, zlib, stat
from mathutils import Vector
from . import studio_tools as st
ROOT=pathlib.Path(__file__).resolve().parent
def native_helper(name):
    """Blender's legacy ZIP extractor does not preserve executable mode."""
    if name not in {"hal_native", "hal_keychain"}:
        raise ValueError("Unknown packaged helper")
    path=ROOT/name
    if path.is_symlink() or not path.is_file():
        raise OSError("Missing or invalid packaged native helper; rebuild/install from source.")
    mode=path.stat().st_mode
    if not mode & stat.S_IXUSR:
        path.chmod(mode | stat.S_IXUSR)
    # Do not change quarantine attributes, signatures, or macOS security settings.
    return str(path)
proc=None
status="Ready • microphone off"
last_message=""
stream=b""
api_key=""
mic_peak=0.0
mic_packets=0
output_frames=0
played_frames=0
native_db=-160.0
DEVICE_SETTINGS=pathlib.Path.home()/ "Library"/"Application Support"/"Blender"/"hal_voice_devices.json"
device_items={"input":[("SYSTEM","System default","Use macOS default",0)],"output":[("SYSTEM","System default","Use macOS default",0)]}
device_strings=[]
restoring_devices=False
def load_devices():
    global device_items
    try:
        r=subprocess.run([native_helper("hal_native"),"--devices"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=4,check=True)
        data=json.loads(r.stdout)
        for direction in ("input","output"):
            items=[("SYSTEM","System default","Follow macOS default",0)]
            used={0}
            for d in data.get(direction,[]):
                uid=d["uid"];n=(zlib.crc32(uid.encode()) & 0x7fffffff) or 1
                while n in used:n+=1
                used.add(n)
                label=d["name"]+(" (default)" if d.get("default") else "")
                items.append((uid,label,label,n))
            device_items[direction]=items
            device_strings.extend(items)
        return True
    except (OSError,ValueError,subprocess.SubprocessError):return False
def load_choices():
    try:return json.loads(DEVICE_SETTINGS.read_text())
    except (OSError,ValueError):return {}
def persist_devices(self,ctx):
    if restoring_devices:return
    try:
        DEVICE_SETTINGS.write_text(json.dumps({"input":self.hal_input_device,"output":self.hal_output_device}))
    except OSError:pass
def mic_items(self,ctx):return device_items["input"]
def speaker_items(self,ctx):return device_items["output"]
def restore_choices(wm):
    global restoring_devices
    restoring_devices=True
    d=load_choices()
    for direction in ("input","output"):
        value=d.get(direction,"SYSTEM")
        if value not in {item[0] for item in device_items[direction]}:value="SYSTEM"
        setattr(wm,"hal_"+direction+"_device",value)
    restoring_devices=False
def prepare_devices():
    load_devices()
    wm=bpy.context.window_manager
    if wm:restore_choices(wm)
    return None
def inches_per_unit():
    return bpy.context.scene.unit_settings.scale_length / .0254
def count(v):
    v=float(v)
    if not math.isfinite(v) or abs(v)>100000: raise ValueError("Invalid number")
    return v
def selected():
    a=bpy.context.view_layer.objects.active
    if not a or a not in bpy.context.selected_objects: raise ValueError("Select a single object first")
    if len(bpy.context.selected_objects)!=1: raise ValueError("Select exactly one object")
    if a.mode!='OBJECT': raise ValueError("Switch to Object Mode first")
    return a
def info(o):
    return {"object":o.name,"type":o.type,"dimensions_inches":[round(v*inches_per_unit(),6) for v in o.dimensions],"location_inches":[round(v*inches_per_unit(),6) for v in o.matrix_world.translation]}
def execute(data):
    op=data.get("action"); args=data.get("args",{})
    if op in st.NAMES:return st.run(op,args)
    if op=="inspect":
        a=bpy.context.view_layer.objects.active
        return {"active":st.details(a) if a else None,"selected":[o.name for o in bpy.context.selected_objects],"scene":bpy.context.scene.name,"unit_scale_meters":bpy.context.scene.unit_settings.scale_length}
    o=selected()
    if args.get("object")!=o.name: raise ValueError("Selection changed or object name omitted. Inspect first.")
    st.edit_guard()
    if bpy.context.window_manager.is_interface_locked: raise ValueError("Blender is busy")
    if op=="move":
        delta=Vector([count(args.get(k,0))/inches_per_unit() for k in ("x","y","z")]); old=o.matrix_world.copy()
        mat=old.copy();mat.translation+=delta
        def change(): o.matrix_world=mat
    elif op=="resize":
        axis="xyz".index(args["axis"].lower()); target=count(args["inches"])/inches_per_unit()
        if target<=0 or o.dimensions[axis]<=1e-9: raise ValueError("Dimension must be positive")
        if o.parent or any(abs(x)>1e-5 for x in o.rotation_euler): raise ValueError("Resize currently supports unrotated, unparented objects only")
        def change(): o.dimensions[axis]=target
    elif op=="rotate":
        axis="xyz".index(args["axis"].lower()); r=math.radians(count(args["degrees"]))
        if o.parent or o.rotation_mode not in {"XYZ","XZY","YXZ","YZX","ZXY","ZYX"}: raise ValueError("Euler rotation on unparented objects only")
        def change(): o.rotation_euler[axis]+=r
    elif op=="bevel":
        if o.type!="MESH": raise ValueError("Bevel requires a mesh")
        width=count(args["inches"])/inches_per_unit()
        if not 0<width<min(o.dimensions)/2: raise ValueError("Bevel width outside safe bound")
        if any(abs(v-1)>1e-5 for v in o.scale): raise ValueError("Apply object scale before bevel")
        def change():
            m=o.modifiers.new("Hal • reversible bevel","BEVEL");m.width=width;m.segments=3
    else: raise ValueError("Unsupported action")
    bpy.ops.ed.undo_push(message="Before Hal "+op)
    change();bpy.context.view_layer.update()
    bpy.ops.ed.undo_push(message="Hal "+op)
    return {"success":True,"action":op,**info(o)}
def tool(name,description,properties,required):
    return {"type":"function","name":name,"description":description,"parameters":{"type":"object","properties":properties,"required":required,"additionalProperties":False}}
OBJ={"type":"string","description":"Exact name from fresh inspect result"}
NUM={"type":"number"}
AXIS={"type":"string","enum":["x","y","z"]}
TOOLS=[tool("inspect","Inspect current selection including dimensions in inches",{},[]),
       tool("move","Move selected object in world axes, inches",{"object":OBJ,"x":NUM,"y":NUM,"z":NUM},["object","x","y","z"]),
       tool("resize","Set unrotated selected object dimension in inches",{"object":OBJ,"axis":AXIS,"inches":NUM},["object","axis","inches"]),
       tool("rotate","Rotate unparented selected object in degrees",{"object":OBJ,"axis":AXIS,"degrees":NUM},["object","axis","degrees"]),
       tool("bevel","Add reversible bevel modifier, inches",{"object":OBJ,"inches":NUM},["object","inches"])]
TOOLS.extend(st.TOOLS)
PCM={"type":"audio/pcm","rate":24000}
CONFIG={"type":"realtime","output_modalities":["audio"],"audio":{"input":{"format":PCM,"turn_detection":{"type":"semantic_vad"}},"output":{"format":PCM,"voice":"marin"}},"tools":TOOLS,"tool_choice":"auto","instructions":"You are Hal, a concise conversational Blender scene assistant and mechanical design collaborator. Start with scene_overview or inspect for context and use find_objects to locate named components. You can inspect the current scene, material assignments, shader nodes, mesh topology, dimensions, animation, camera, lights and render settings. Read the actual scene; never infer a material from an object label. Blender shader settings are appearance, not a physical material certificate. Inspect exact named objects before each edit. For user requests involving multiple components, identify exact objects and use the appropriate tools. Convert millimeters to inches by dividing by 25.4. Do not treat AABB clearance as actual mesh interference. Ask if direction, measurement, or target is ambiguous. Only make edits clearly requested by the user; never modify a protected source file. If protected, explain the Create working copy button in the Hal sidebar. Selection, viewport and timeline inspection are allowed in the source. Keep detailed technical answers concise and give actual results. Do not automatically change a shared material unless explicitly requested; use a unique visual finish for one object. All edits on a working copy are undoable, Cmd-Z. No arbitrary code, file access, deletion, or external actions. If a function is unavailable, say so and suggest an alternative. Do not imply production or engineering validation. Speak short replies by default."}
def send_event(value):
    if proc and proc.poll() is None:proc.stdin.write((json.dumps(value)+"\n").encode());proc.stdin.flush()
def redraw():
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type=="VIEW_3D":area.tag_redraw()
def native_poll():
    global proc,status,last_message,stream,mic_peak,mic_packets,output_frames,played_frames,native_db
    if not proc:return None
    if bpy.context.window_manager.is_interface_locked:return .15
    changed=False
    try:
        chunk=os.read(proc.stdout.fileno(),65536)
        if chunk:stream+=chunk
    except BlockingIOError:pass
    except OSError:pass
    while b"\n" in stream:
        data,stream=stream.split(b"\n",1)
        try:v=json.loads(data)
        except Exception:continue
        kind=v.get("type")
        if kind=="status":status=v.get("message","Voice status");changed=True
        elif kind=="meter":mic_peak=float(v.get("peak",0));mic_packets=int(v.get("packets",0));native_db=float(v.get("native_db",-160));changed=True
        elif kind=="played_audio":played_frames=int(v.get("frames",0));changed=True
        elif kind=="output_audio":output_frames=int(v.get("frames",0));changed=True
        elif kind=="transcript":last_message=v.get("message","");changed=True
        elif kind=="tool":
            try:out=execute(v["data"])
            except Exception as e:out={"error":str(e)}
            try:send_event({"type":"result","id":v["id"],"result":out})
            except Exception:pass
            last_message=json.dumps(out,ensure_ascii=False);changed=True
    if proc.poll() is not None:
        proc=None
        if status in {"Connecting to OpenAI","Listening","Hearing you","Thinking"}:status="Voice stopped."
        redraw();return None
    if changed:redraw()
    return .1
def stop_native():
    global proc,status,stream
    if proc and proc.poll() is None:
        try:send_event({"type":"stop"})
        except Exception:pass
        try:proc.terminate()
        except Exception:pass
    proc=None;stream=b"";status="Stopped • microphone off";redraw()
def keychain(action, key=None):
    # Use the native Security framework helper; secrets are never command-line args or logs.
    try:
        result=subprocess.run([native_helper("hal_keychain"),action],input=key.encode() if key is not None else b"",stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=20,check=False)
        if result.returncode != 0: return None
        return result.stdout.decode() if action=="read" else True
    except (OSError,subprocess.TimeoutExpired,UnicodeError):return None

class HALN_OT_start(bpy.types.Operator):
    bl_idname="haln.start_voice";bl_label="Start conversation"
    key:bpy.props.StringProperty(name="OpenAI project API key",subtype="PASSWORD",options={"SKIP_SAVE"})
    remember:bpy.props.BoolProperty(name="Remember securely in macOS Keychain",default=False,options={"SKIP_SAVE"})
    def invoke(self,ctx,event):
        global api_key
        if not api_key:api_key=keychain("read") or ""
        if api_key:return self.execute(ctx)
        return ctx.window_manager.invoke_props_dialog(self,width=450)
    def draw(self,ctx):
        self.layout.label(text="Your API key is never saved in the Blender file.")
        self.layout.prop(self,"key")
        self.layout.prop(self,"remember")
        self.layout.label(text="OpenAI API voice usage is billed separately.")
    def execute(self,ctx):
        global proc,status,stream,api_key,mic_peak,mic_packets,output_frames,played_frames,native_db
        if proc and proc.poll() is None:return {'CANCELLED'}
        k=self.key.strip() or api_key
        self.key=""
        if not k:self.report({'ERROR'},"Enter your OpenAI project API key.");return {'CANCELLED'}
        if self.remember:
            if not keychain("save",k):self.report({'WARNING'},"Keychain save failed; key will be held only for this session.")
        self.remember=False
        try:
            proc=subprocess.Popen([native_helper("hal_native")],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
            os.set_blocking(proc.stdout.fileno(),False)
            stream=b"";status="Connecting to OpenAI";mic_peak=0.;mic_packets=0;output_frames=0;played_frames=0;native_db=-160.
            send_event({"key":k,"config":CONFIG,"input_device":ctx.window_manager.hal_input_device,"output_device":ctx.window_manager.hal_output_device});api_key=k
            if not bpy.app.timers.is_registered(native_poll):bpy.app.timers.register(native_poll,first_interval=.1)
            redraw();return {'FINISHED'}
        except Exception as e:
            status="Could not start native voice helper"
            self.report({'ERROR'},status);return {'CANCELLED'}
class HALN_OT_stop(bpy.types.Operator):
    bl_idname="haln.stop_voice";bl_label="Stop microphone"
    def execute(self,ctx):stop_native();return {'FINISHED'}
class HALN_OT_forget(bpy.types.Operator):
    bl_idname="haln.forget_key";bl_label="Forget key"
    def execute(self,ctx):
        global api_key
        stop_native();api_key=""
        if not keychain("forget"):self.report({'WARNING'},"Could not remove the Keychain entry.")
        return {'FINISHED'}
class HALN_OT_inspect(bpy.types.Operator):
    bl_idname="haln.inspect";bl_label="Inspect selection"
    def execute(self,ctx):
        global last_message
        try:last_message=json.dumps(execute({"action":"inspect"}),ensure_ascii=False)
        except Exception as e:last_message=str(e)
        redraw();return {'FINISHED'}
class HALN_OT_interrupt(bpy.types.Operator):
    bl_idname="haln.interrupt";bl_label="Interrupt response"
    def execute(self,ctx):
        try:send_event({"type":"interrupt"})
        except Exception:pass
        return {'FINISHED'}
class HALN_OT_test_reply(bpy.types.Operator):
    bl_idname="haln.test_reply";bl_label="Test spoken reply"
    def execute(self,ctx):
        try:send_event({"type":"test_reply"})
        except Exception:pass
        return {'FINISHED'}

class HALN_OT_local_test(bpy.types.Operator):
    bl_idname="haln.local_test";bl_label="Test audio locally (no API)"
    def execute(self,ctx):
        global proc,status,stream,mic_peak,mic_packets,output_frames,played_frames,native_db
        if proc and proc.poll() is None:return {'CANCELLED'}
        try:
            proc=subprocess.Popen([native_helper("hal_native")],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
            os.set_blocking(proc.stdout.fileno(),False)
            stream=b"";status="Preparing local hardware test";mic_peak=0.;mic_packets=0;output_frames=0;played_frames=0;native_db=-160.
            send_event({"local_test":True,"input_device":ctx.window_manager.hal_input_device,"output_device":ctx.window_manager.hal_output_device})
            if not bpy.app.timers.is_registered(native_poll):bpy.app.timers.register(native_poll,first_interval=.1)
            redraw();return {'FINISHED'}
        except Exception:
            self.report({'ERROR'},"Local test could not start.");return {'CANCELLED'}

class HALN_OT_refresh_devices(bpy.types.Operator):
    bl_idname="haln.refresh_devices";bl_label="Refresh audio devices"
    def execute(self,ctx):
        if load_devices():restore_choices(ctx.window_manager)
        else:self.report({'WARNING'},"Could not list audio devices")
        redraw();return {'FINISHED'}

class HALN_OT_working_copy(bpy.types.Operator):
    bl_idname="haln.working_copy";bl_label="Create working copy"
    bl_description="Save the current scene into Voice Playground and switch to it; original is never overwritten"
    def invoke(self,ctx,event):
        return ctx.window_manager.invoke_confirm(self,event)
    def execute(self,ctx):
        if not st.protected():self.report({'INFO'},"Already in a working copy");return {'CANCELLED'}
        try:
            root=pathlib.Path.home()/"Desktop"/"Voice Playground";root.mkdir(exist_ok=True)
            stem=pathlib.Path(bpy.data.filepath).stem or "Untitled"
            path=root/(stem+" - Hal Working Copy "+time.strftime("%Y%m%d-%H%M%S")+".blend")
            if path.exists():raise ValueError("Choose a new working copy name")
            bpy.ops.wm.save_as_mainfile(filepath=str(path),copy=False)
            self.report({'INFO'},"Working copy created; source file untouched")
            return {'FINISHED'}
        except Exception as e:self.report({'ERROR'},str(e));return {'CANCELLED'}

class HALN_PT_panel(bpy.types.Panel):
    bl_label="Hal • Voice Studio";bl_idname="HALN_PT_voice";bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Hal'
    def draw(self,ctx):
        l=self.layout
        active=proc is not None and proc.poll() is None
        box=l.box();box.label(text=status[:48],icon='SPEAKER' if active else 'INFO')
        devices=l.column();devices.enabled=not active
        devices.prop(ctx.window_manager,"hal_input_device",text="Microphone")
        devices.prop(ctx.window_manager,"hal_output_device",text="Speaker")
        devices.operator("haln.refresh_devices",icon="FILE_REFRESH")
        if active:
            box.operator("haln.stop_voice",icon='CANCEL')
            box.operator("haln.interrupt",icon='PAUSE')
            box.operator("haln.test_reply",icon='SPEAKER')
            box.label(text=f"Microphone: {20*math.log10(max(mic_peak,1e-8)):.1f} dBFS")
            box.label(text=f"Hardware level: {native_db:.1f} dB")
            box.label(text=f"Input: {mic_packets} packets")
            box.label(text=f"Queued {output_frames/24000:.1f}s / played {played_frames/24000:.1f}s")
            box.label(text="Change device after stopping")
        else:
            box.operator("haln.start_voice",icon='PLAY')
            box.operator("haln.local_test",icon='SPEAKER')
        if not active and mic_packets: l.label(text=f"Last test: {mic_packets} packets, {played_frames/24000:.1f}s played")
        l.label(text="No browser • 10-minute trial session")
        l.label(text="Scene assistant • 32 tools")
        l.label(text="Protected source • read-only" if st.protected() else "Working copy • edits enabled")
        if st.protected():l.operator("haln.working_copy",icon="DUPLICATE")
        l.operator("haln.inspect",icon='VIEWZOOM')
        l.operator("haln.forget_key",icon='X')
        o=ctx.view_layer.objects.active
        if o and o in ctx.selected_objects:
            b=l.box();b.label(text=o.name[:38])
            d=info(o)["dimensions_inches"];b.label(text=f"X {d[0]:.4f}  Y {d[1]:.4f}  Z {d[2]:.4f} in")
        if last_message:
            b=l.box();b.label(text="Last response")
            import textwrap
            for row in textwrap.wrap(last_message, width=38)[:8]:b.label(text=row)
        l.label(text="Undo: Cmd-Z • copy only")
CLASSES=(HALN_OT_start,HALN_OT_stop,HALN_OT_forget,HALN_OT_inspect,HALN_OT_interrupt,HALN_OT_test_reply,HALN_OT_local_test,HALN_OT_refresh_devices,HALN_OT_working_copy,HALN_PT_panel)
def register():
    for cls in CLASSES:bpy.utils.register_class(cls)
    bpy.types.WindowManager.hal_input_device=bpy.props.EnumProperty(name="Microphone",items=mic_items,update=persist_devices,options={"SKIP_SAVE"})
    bpy.types.WindowManager.hal_output_device=bpy.props.EnumProperty(name="Speaker",items=speaker_items,update=persist_devices,options={"SKIP_SAVE"})
    bpy.app.timers.register(prepare_devices,first_interval=.8,persistent=True)
def unregister():
    global api_key
    stop_native();api_key=""
    if bpy.app.timers.is_registered(native_poll):bpy.app.timers.unregister(native_poll)
    if bpy.app.timers.is_registered(prepare_devices):bpy.app.timers.unregister(prepare_devices)
    del bpy.types.WindowManager.hal_input_device
    del bpy.types.WindowManager.hal_output_device
    for cls in reversed(CLASSES):bpy.utils.unregister_class(cls)
