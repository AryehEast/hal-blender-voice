# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded, scene-local Blender tools for Hal. No Python execution or filesystem access."""
import bpy
import math
from collections import Counter
from pathlib import Path
from mathutils import Vector

def inch():
    return bpy.context.scene.unit_settings.scale_length / .0254

def num(v, low=-100000, high=100000):
    if isinstance(v,bool): raise ValueError("Expected a number")
    v=float(v)
    if not math.isfinite(v) or not low<=v<=high: raise ValueError(f"Number outside range {low} to {high}")
    return v

def triple(v,lo=-100000,hi=100000):
    if not isinstance(v,list) or len(v)!=3: raise ValueError("Expected exactly three numbers")
    return [num(n,lo,hi) for n in v]

def vec(v,scale=1): return [round(float(n)*scale,6) for n in v]

def obj(name=None):
    o=bpy.context.scene.objects.get(name) if name else bpy.context.view_layer.objects.active
    if not o: raise ValueError("Object not found in current scene; use find_objects first")
    return o

def scene_objects():
    return list(bpy.context.scene.objects)

def mats():
    return {m.name:m for o in scene_objects() for m in [s.material for s in o.material_slots] if m}

def material(name):
    m=mats().get(name)
    if not m: raise ValueError("Material not assigned in this scene; inspect object or list materials first")
    return m

def simple(v):
    if isinstance(v,(bool,int,str)): return v
    if isinstance(v,float):return round(v,6) if math.isfinite(v) else None
    if isinstance(v,bpy.types.ID): return {"name":v.name,"type":v.bl_rna.identifier}
    if hasattr(v,'__iter__'):
        try:return [simple(x) for x in list(v)[:16]]
        except Exception:pass
    return None

def summary(o):
    return {"object":o.name,"type":o.type,"dimensions_inches":vec(o.dimensions,inch()),"location_inches":vec(o.matrix_world.translation,inch()),"materials":[s.material.name if s.material else None for s in o.material_slots],"collections":[c.name for c in o.users_collection],"hidden":o.hide_get(),"selected":o.select_get()}

def modifier_details(m):
    props={}
    for p in m.bl_rna.properties:
        if p.identifier in {"rna_type","name","type","execution_time","persistent_uid"}:continue
        if p.type not in {"BOOLEAN","INT","FLOAT","ENUM","POINTER"}:continue
        try:
            val=simple(getattr(m,p.identifier))
            if val is not None:props[p.identifier]=val
        except Exception:pass
    return {"name":m.name,"type":m.type,"properties_blender_units":props}

def action_summary(o):
    ad=o.animation_data
    if not ad:return None
    ac=ad.action
    return {"action":ac.name if ac else None,"frame_range":vec(ac.frame_range) if ac else None,"nla_tracks":[{"name":t.name,"strips":[{"name":s.name,"start":s.frame_start,"end":s.frame_end} for s in list(t.strips)[:20]]} for t in list(ad.nla_tracks)[:12]],"drivers":[{"path":f.data_path,"index":f.array_index} for f in list(ad.drivers)[:25]]}

def details(o):
    d=summary(o);d.update({"rotation_degrees":vec(o.rotation_euler,180/math.pi),"scale":vec(o.scale),"parent":o.parent.name if o.parent else None,"children":[x.name for x in o.children][:50],"mode":o.mode,"display_type":o.display_type,"hide_render":o.hide_render,"modifiers":[modifier_details(m) for m in list(o.modifiers)[:20]],"constraints":[{"name":c.name,"type":c.type} for c in list(o.constraints)[:20]],"animation":action_summary(o)})
    if o.type=="MESH":
        me=o.data;d["mesh"]={"vertices":len(me.vertices),"edges":len(me.edges),"faces":len(me.polygons),"uv_maps":[x.name for x in me.uv_layers],"shape_keys":[k.name for k in me.shape_keys.key_blocks][:30] if me.shape_keys else [],"smooth_faces":sum(1 for f in me.polygons if f.use_smooth)}
    if o.type=="LIGHT":d["light"]={"type":o.data.type,"power":o.data.energy,"color":vec(o.data.color)}
    if o.type=="CAMERA":d["camera"]={"type":o.data.type,"lens_mm":o.data.lens,"ortho_scale":o.data.ortho_scale,"clip_start":o.data.clip_start,"clip_end":o.data.clip_end}
    if o.type=="CURVE":d["curve"]={"splines":len(o.data.splines),"bevel_depth_inches":o.data.bevel_depth*inch(),"resolution":o.data.resolution_u}
    return d

def socket_value(s):
    if s.is_linked:return None
    try:return simple(s.default_value)
    except Exception:return None

def tree_details(tree,offset=0,limit=20):
    if not tree:return {"nodes":[],"links":[]}
    nodes=list(tree.nodes);chosen=nodes[offset:offset+limit];names={n.name for n in chosen}
    return {"total_nodes":len(nodes),"next_offset": offset+len(chosen) if offset+len(chosen)<len(nodes) else None,"nodes":[{"name":n.name,"type":n.bl_idname,"label":n.label,"inputs":[{"name":s.name,"identifier":s.identifier,"linked":s.is_linked,"value":socket_value(s)} for s in list(n.inputs)[:28]],"outputs":[s.name for s in list(n.outputs)[:20]],"image":n.image.name if hasattr(n,"image") and n.image else None,"group":n.node_tree.name if n.type=="GROUP" and n.node_tree else None} for n in chosen],"links":[{"from_node":l.from_node.name,"from_socket":l.from_socket.name,"to_node":l.to_node.name,"to_socket":l.to_socket.name} for l in tree.links if l.from_node.name in names or l.to_node.name in names][:100]}

def page(args,cap=30):
    return int(num(args.get("offset",0),0,100000)),int(num(args.get("limit",cap),1,cap))

def protected():
    p=Path(bpy.data.filepath).resolve() if bpy.data.filepath else None
    root=(Path.home()/"Desktop"/"Voice Playground").resolve()
    return not(p and root in p.parents and p.suffix.lower()==".blend")

def edit_guard():
    if protected():raise ValueError("Current document is protected. Use Hal's Create working copy button first.")
    if bpy.context.window_manager.is_interface_locked:raise ValueError("Blender is busy")
    if bpy.context.mode!="OBJECT":raise ValueError("Switch to Object Mode before editing")
    if not bpy.context.preferences.edit.use_global_undo:raise ValueError("Enable Global Undo before editing")

def checkpoint(label,fn):
    edit_guard()
    bpy.ops.ed.undo_push(message="Before Hal "+label)
    result=fn()
    bpy.context.view_layer.update()
    bpy.ops.ed.undo_push(message="Hal "+label)
    return {"success":True,"action":label,**(result or {})}

def select_objects(names):
    if not names or len(names)>50:raise ValueError("Select between one and fifty named objects")
    obs=[obj(n) for n in names]
    if any(o.name not in bpy.context.view_layer.objects or o.hide_get() for o in obs):raise ValueError("One or more objects are hidden or outside this view layer")
    if bpy.context.mode!="OBJECT":raise ValueError("Switch to Object Mode first")
    for o in bpy.context.selected_objects:o.select_set(False)
    for o in obs:o.select_set(True)
    bpy.context.view_layer.objects.active=obs[-1]
    return {"selected":[o.name for o in obs],"active":obs[-1].name}

SAFE_MODIFIERS={
    "BEVEL":{"width":("length",0,1000),"segments":("int",1,12),"angle_limit":("degrees",0,180)},
    "SOLIDIFY":{"thickness":("length",-1000,1000),"offset":("float",-1,1)},
    "ARRAY":{"count":("int",1,100),"relative_offset_displace":("vector",-100,100),"constant_offset_displace":("length_vector",-1000,1000),"use_relative_offset":("bool",0,1),"use_constant_offset":("bool",0,1)},
    "MIRROR":{"use_axis":("bool_vector",0,1),"use_clip":("bool",0,1),"merge_threshold":("length",0,100)},
    "SUBSURF":{"levels":("int",0,3),"render_levels":("int",0,4)},
    "BOOLEAN":{"operation":("enum",["UNION","DIFFERENCE","INTERSECT"],None),"object":("object",None,None)},
    "WEIGHTED_NORMAL":{"keep_sharp":("bool",0,1),"weight":("int",1,100)},
    "DECIMATE":{"ratio":("float",0.01,1)},
}

def mod_value(spec,value):
    typ,lo,hi=spec
    if typ=="enum":
        if value not in lo:raise ValueError("Unsupported enum")
        return value
    if typ=="object":return obj(value)
    if typ=="bool":
        if type(value)!=bool: raise ValueError("Use true or false")
        return value
    if typ=="bool_vector":
        if not isinstance(value,list) or len(value)!=3 or not all(type(v)==bool for v in value):raise ValueError("Three booleans required")
        return value
    if typ in {"vector","length_vector"}:
        v=triple(value,lo,hi);return [n/inch() for n in v] if typ=="length_vector" else v
    n=num(value,lo,hi)
    if typ=="length":return n/inch()
    if typ=="degrees":return math.radians(n)
    if typ=="int":
        if int(n)!=n: raise ValueError("Use whole number")
        return int(n)
    return n

def run(action,a):
    sc=bpy.context.scene
    if action=="scene_overview":
        counts=Counter(o.type for o in scene_objects())
        return {"scene":sc.name,"mode":bpy.context.mode,"objects":len(sc.objects),"object_types":dict(counts),"collections":[{"name":c.name,"objects":len(c.objects),"children":len(c.children)} for c in list(sc.collection.children)[:40]],"active":bpy.context.view_layer.objects.active.name if bpy.context.view_layer.objects.active else None,"selected":[o.name for o in bpy.context.selected_objects],"materials":len(mats()),"camera":sc.camera.name if sc.camera else None,"frame":sc.frame_current,"unit_system":sc.unit_settings.system,"inches_per_blender_unit":inch(),"working_copy":not protected(),"render_engine":sc.render.engine}
    if action=="find_objects":
        off,lim=page(a);q=a.get("query","").casefold();typ=a.get("type","ALL");col=a.get("collection","")
        matches=sorted([o for o in scene_objects() if (not q or q in o.name.casefold()) and (typ=="ALL" or o.type==typ) and (not col or any(c.name==col for c in o.users_collection))],key=lambda o:o.name)
        return {"total":len(matches),"next_offset":off+lim if off+lim<len(matches) else None,"objects":[summary(o) for o in matches[off:off+lim]]}
    if action=="inspect_object":return details(obj(a.get("object")))
    if action=="list_materials":
        off,lim=page(a);q=a.get("query","").casefold();ms=sorted([m for n,m in mats().items() if q in n.casefold()],key=lambda m:m.name)
        return {"total":len(ms),"next_offset":off+lim if off+lim<len(ms) else None,"materials":[{"name":m.name,"users_in_scene":[o.name for o in scene_objects() if any(s.material==m for s in o.material_slots)][:20],"use_nodes":m.use_nodes,"viewport_rgba":vec(m.diffuse_color)} for m in ms[off:off+lim]]}
    if action=="inspect_material":
        m=material(a["material"]);off,lim=page(a,12)
        return {"name":m.name,"use_nodes":m.use_nodes,"viewport_rgba":vec(m.diffuse_color),"metallic":m.metallic,"roughness":m.roughness,"node_tree":tree_details(m.node_tree,off,lim),"note":"Render appearance, not a physical material certificate."}
    if action=="inspect_mesh":
        o=obj(a.get("object"))
        if o.type!="MESH":raise ValueError("Mesh required")
        me=o.data;off,lim=page(a,40)
        # Return geometry in world coordinates for mechanical reasoning, not unbounded mesh dumps.
        vertices=[v for v in me.vertices if v.select] if a.get("selected_only",False) else list(me.vertices)
        return {"object":o.name,"vertex_count":len(me.vertices),"edge_count":len(me.edges),"face_count":len(me.polygons),"selected_only":a.get("selected_only",False),"matching_vertices":len(vertices),"next_offset":off+lim if off+lim<len(vertices) else None,"vertices":[{"index":v.index,"world_inches":vec(o.matrix_world@v.co,inch())} for v in vertices[off:off+lim]],"bounding_box_world_inches":[vec(o.matrix_world@Vector(p),inch()) for p in o.bound_box],"note":"Base mesh, not applied modifier geometry."}
    if action=="measure_objects":
        a1,b1=obj(a["object_a"]),obj(a["object_b"])
        def bounds(o):
            p=[o.matrix_world@Vector(c) for c in o.bound_box]
            return [min(v[i] for v in p)*inch() for i in range(3)],[max(v[i] for v in p)*inch() for i in range(3)]
        alo,ahi=bounds(a1);blo,bhi=bounds(b1)
        gaps=[max(0,blo[i]-ahi[i],alo[i]-bhi[i]) for i in range(3)]
        return {"a":a1.name,"b":b1.name,"a_bounds_inches":[alo,ahi],"b_bounds_inches":[blo,bhi],"axis_clearance_inches":gaps,"aabb_min_gap_inches":math.sqrt(sum(x*x for x in gaps)),"origin_distance_inches":(a1.matrix_world.translation-b1.matrix_world.translation).length*inch(),"note":"World-axis bounding box estimate, not a mesh collision or swept-volume check."}
    if action=="inspect_animation":
        if a.get("object"):return {"object":a["object"],"animation":action_summary(obj(a["object"]))}
        return {"frame_current":sc.frame_current,"frame_start":sc.frame_start,"frame_end":sc.frame_end,"fps":sc.render.fps/sc.render.fps_base,"animated_objects":[{"object":o.name,"animation":action_summary(o)} for o in scene_objects() if o.animation_data][:25]}
    if action=="inspect_scene_settings":
        r=sc.render
        return {"camera":sc.camera.name if sc.camera else None,"engine":r.engine,"resolution":[r.resolution_x,r.resolution_y],"resolution_percent":r.resolution_percentage,"fps":r.fps/r.fps_base,"film_transparent":r.film_transparent,"view_transform":sc.view_settings.view_transform,"look":sc.view_settings.look,"exposure":sc.view_settings.exposure,"gamma":sc.view_settings.gamma,"world":sc.world.name if sc.world else None,"lights":[summary(o)|{"power":o.data.energy,"light_type":o.data.type} for o in scene_objects() if o.type=="LIGHT"][:30]}
    if action=="select_objects":return select_objects(a["objects"])
    if action=="frame_selection":
        if a.get("objects"):select_objects(a["objects"])
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type=="VIEW_3D":
                    region=next(r for r in area.regions if r.type=="WINDOW")
                    with bpy.context.temp_override(window=win,area=area,region=region):
                        bpy.ops.view3d.view_selected(use_all_regions=False)
                    return {"success":True}
        raise ValueError("No 3D viewport")
    if action=="set_frame":
        frame=int(num(a["frame"],-100000,100000));sc.frame_set(frame)
        return {"frame":sc.frame_current}
    if action=="view_settings":
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type=="VIEW_3D":
                    v=area.spaces.active
                    if "shading" in a:v.shading.type=a["shading"]
                    if "overlays" in a:v.overlay.show_overlays=a["overlays"]
                    return {"shading":v.shading.type,"overlays":v.overlay.show_overlays}
        raise ValueError("No 3D viewport")
    if action=="set_object_transform":
        o=obj(a["object"]);loc=triple(a["location_inches"]) if "location_inches" in a else None;rot=triple(a["rotation_degrees"]) if "rotation_degrees" in a else None;scale=triple(a["scale"],.0001,1000) if "scale" in a else None
        if not any(v is not None for v in (loc,rot,scale)):raise ValueError("Provide at least one transform")
        def change():
            if loc is not None:
                mat=o.matrix_world.copy();mat.translation=Vector(loc)/inch();o.matrix_world=mat
            if rot is not None:o.rotation_mode="XYZ";o.rotation_euler=[math.radians(v) for v in rot]
            if scale is not None:o.scale=scale
            return summary(o)
        return checkpoint(action,change)
    if action=="set_visibility":
        o=obj(a["object"])
        def change():
            if "viewport_hidden" in a:o.hide_set(a["viewport_hidden"])
            if "render_hidden" in a:o.hide_render=a["render_hidden"]
            return summary(o)|{"hide_render":o.hide_render}
        return checkpoint(action,change)
    if action=="create_primitive":
        typ=a["primitive"];dims=triple(a["dimensions_inches"],0.0001,10000);loc=triple(a["location_inches"]);name=a["name"].strip()
        if not name or len(name)>120 or bpy.data.objects.get(name):raise ValueError("Choose a unique object name")
        ops={"CUBE":bpy.ops.mesh.primitive_cube_add,"CYLINDER":bpy.ops.mesh.primitive_cylinder_add,"UV_SPHERE":bpy.ops.mesh.primitive_uv_sphere_add,"CONE":bpy.ops.mesh.primitive_cone_add}
        if typ not in ops:raise ValueError("Unsupported primitive")
        def change():
            ops[typ](location=Vector(loc)/inch());o=bpy.context.object;o.name=name;o.dimensions=Vector(dims)/inch();bpy.context.view_layer.update()
            return summary(o)
        return checkpoint(action,change)
    if action=="duplicate_object":
        o=obj(a["object"]);name=a["name"].strip();offset=triple(a.get("offset_inches",[0,0,0]))
        if not name or len(name)>120 or bpy.data.objects.get(name):raise ValueError("Choose a unique object name")
        def change():
            n=o.copy()
            if o.data:n.data=o.data.copy()
            n.name=name
            (o.users_collection[0] if o.users_collection else sc.collection).objects.link(n)
            mat=o.matrix_world.copy();mat.translation+=Vector(offset)/inch();n.matrix_world=mat
            return summary(n)
        return checkpoint(action,change)
    if action=="rename_object":
        o=obj(a["object"]);name=a["name"].strip()
        if not name or len(name)>120 or bpy.data.objects.get(name):raise ValueError("Choose a unique name")
        def change():o.name=name;return summary(o)
        return checkpoint(action,change)
    if action=="assign_material":
        o=obj(a["object"]);name=a["material"].strip()
        if not hasattr(o.data,"materials"):raise ValueError("Object does not support materials")
        if not name or len(name)>120:raise ValueError("Invalid material name")
        existing=mats().get(name);rgb=triple(a["color_rgb"],0,1) if "color_rgb" in a else None
        rough=num(a["roughness"],0,1) if "roughness" in a else None;metal=num(a["metallic"],0,1) if "metallic" in a else None
        slot=int(num(a.get("slot",0),0,len(o.data.materials)))
        # Existing shader values are never changed globally by assignment.
        if existing and any(v is not None for v in (rgb,rough,metal)):raise ValueError("Use a new unique material name to create a distinct finish")
        if not existing and rgb is None:raise ValueError("Provide RGB for a new visual material")
        def change():
            m=existing
            if m is None:
                m=bpy.data.materials.new(name);m.use_nodes=True;m.diffuse_color=(*rgb,1);p=next(n for n in m.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
                p.inputs["Base Color"].default_value=(*rgb,1)
                if rough is not None:p.inputs["Roughness"].default_value=rough;m.roughness=rough
                if metal is not None:p.inputs["Metallic"].default_value=metal;m.metallic=metal
            if o.data.users>1:o.data=o.data.copy()
            if slot==len(o.data.materials):o.data.materials.append(m)
            else:o.data.materials[slot]=m
            return {"object":o.name,"material":m.name,"slot":slot,"note":"Visual Blender material only."}
        return checkpoint(action,change)
    if action=="set_shader_input":
        m=material(a["material"])
        if not m.node_tree:raise ValueError("Material has no nodes")
        n=m.node_tree.nodes.get(a["node"]);s=n.inputs.get(a["socket"]) if n else None
        if not s or s.is_linked or not hasattr(s,"default_value"):raise ValueError("Socket unavailable or linked; inspect material first")
        old=s.default_value;v=a["value"]
        if isinstance(old,float):v=num(v,-10000,10000)
        elif isinstance(old,int) and not isinstance(old,bool):v=int(num(v,-10000,10000))
        elif hasattr(old,"__len__"):
            if not isinstance(v,list) or len(v)!=len(old):raise ValueError("Socket vector length mismatch")
            v=[num(x,0,1) if s.type=="RGBA" else num(x,-10000,10000) for x in v]
        else:raise ValueError("Only numeric shader inputs supported")
        def change():s.default_value=v;return {"material":m.name,"node":n.name,"socket":s.name,"value":socket_value(s)}
        return checkpoint(action,change)
    if action in {"add_modifier","set_modifier"}:
        o=obj(a["object"])
        if o.type!="MESH":raise ValueError("Mesh required")
        typ=a.get("modifier_type");mod=None
        if action=="set_modifier":
            mod=o.modifiers.get(a["modifier"]);typ=mod.type if mod else None
        if typ not in SAFE_MODIFIERS:raise ValueError("Modifier type unsupported")
        params=a.get("parameters",{})
        if not isinstance(params,dict) or not set(params)<=set(SAFE_MODIFIERS[typ]):raise ValueError("Supported parameters: "+", ".join(SAFE_MODIFIERS[typ]))
        values={k:mod_value(SAFE_MODIFIERS[typ][k],v) for k,v in params.items()}
        if values.get("object")==o:raise ValueError("Cannot Boolean an object against itself")
        def change():
            m=mod or o.modifiers.new(a.get("name","Hal • "+typ.title()),typ)
            for k,v in values.items():setattr(m,k,v)
            return {"object":o.name,"modifier":modifier_details(m)}
        return checkpoint(action,change)
    if action=="set_modifier_enabled":
        o=obj(a["object"]);m=o.modifiers.get(a["modifier"])
        if not m:raise ValueError("Modifier not found")
        def change():m.show_viewport=a["enabled"];m.show_render=a["enabled"];return {"object":o.name,"modifier":modifier_details(m)}
        return checkpoint(action,change)
    if action=="keyframe_transform":
        o=obj(a["object"]);path=a["property"];frame=int(num(a["frame"],-100000,100000))
        if path not in {"location","rotation_euler","scale"}:raise ValueError("Unsupported keyframe property")
        def change():
            o.keyframe_insert(data_path=path,frame=frame)
            return {"object":o.name,"property":path,"frame":frame,"animation":action_summary(o)}
        return checkpoint(action,change)
    if action=="set_render_settings":
        vals={}
        if "resolution_x" in a:vals["resolution_x"]=int(num(a["resolution_x"],16,8192))
        if "resolution_y" in a:vals["resolution_y"]=int(num(a["resolution_y"],16,8192))
        if "percentage" in a:vals["resolution_percentage"]=int(num(a["percentage"],1,100))
        if "fps" in a:vals["fps"]=int(num(a["fps"],1,120))
        if "engine" in a:
            if a["engine"] not in {"BLENDER_EEVEE","CYCLES","BLENDER_WORKBENCH"}:raise ValueError("Unsupported render engine")
            vals["engine"]=a["engine"]
        def change():
            for k,v in vals.items():setattr(sc.render,k,v)
            return run("inspect_scene_settings",{})
        return checkpoint(action,change)
    if action=="set_camera":
        o=obj(a["object"])
        if o.type!="CAMERA":raise ValueError("Camera required")
        lens=num(a["lens_mm"],1,3000) if "lens_mm" in a else None
        def change():
            sc.camera=o
            if lens is not None:o.data.lens=lens
            return details(o)
        return checkpoint(action,change)
    if action=="set_light":
        o=obj(a["object"])
        if o.type!="LIGHT":raise ValueError("Light required")
        power=num(a["power"],0,100000) if "power" in a else None;rgb=triple(a["color_rgb"],0,1) if "color_rgb" in a else None
        def change():
            if power is not None:o.data.energy=power
            if rgb is not None:o.data.color=rgb
            return details(o)
        return checkpoint(action,change)
    raise ValueError("Unknown scene tool")

def tool(name,description,properties=None,required=None):
    return {"type":"function","name":name,"description":description,"parameters":{"type":"object","properties":properties or {},"required":required or [],"additionalProperties":False}}
S={"type":"string"}; O={"type":"string","description":"Exact scene object name from inspection"}; N={"type":"number"}; I={"type":"integer"}; B={"type":"boolean"}
V={"type":"array","items":N,"minItems":3,"maxItems":3}; NS={"type":"array","items":O,"maxItems":50}; PAG={"offset":I,"limit":I}; PARAM={"type":"object","description":"Modifier parameters from allowlist; widths/thicknesses are inches, angles are degrees.","additionalProperties":True}
def E(*values):return {"type":"string","enum":list(values)}
TOOLS=[
tool("scene_overview","Inspect entire current scene, object counts, collections, selection, units and edit permission."),
tool("find_objects","Search current scene by partial name, object type, or exact collection; paginated.",{"query":S,"type":S,"collection":S,**PAG}),
tool("inspect_object","Read exact object's geometry, transform, materials, modifiers, constraints, parenting and animation; omit name for active.",{"object":O}),
tool("list_materials","List actual assigned material names and users, paginated.",{"query":S,**PAG}),
tool("inspect_material","Read shader nodes, sockets, values and links of named material; appearance only.",{"material":S,**PAG},["material"]),
tool("inspect_mesh","Read mesh vertex world coordinates, topology counts and bounding box; paginated.",{"object":O,"selected_only":B,**PAG}),
tool("measure_objects","Approximate distance and clearance between two named objects using bounding boxes, not true collision.",{"object_a":O,"object_b":O},["object_a","object_b"]),
tool("inspect_animation","Inspect timeline and animated objects or one named object's animation.",{"object":O}),
tool("inspect_scene_settings","Read camera, lights, rendering, color management, resolution and FPS."),
tool("select_objects","Select exact named visible scene objects and activate the last.",{"objects":NS},["objects"]),
tool("frame_selection","Frame the selection in the Blender viewport; optional exact named objects.",{"objects":NS}),
tool("set_frame","Go to timeline frame.",{"frame":I},["frame"]),
tool("view_settings","Set viewport shading and overlays, without geometry edits.",{"shading":E("WIREFRAME","SOLID","MATERIAL","RENDERED"),"overlays":B}),
tool("set_object_transform","Set absolute world location inches, local Euler rotation degrees and/or scale on named object.",{"object":O,"location_inches":V,"rotation_degrees":V,"scale":V},["object"]),
tool("set_visibility","Hide/show object in viewport or render; working copy only.",{"object":O,"viewport_hidden":B,"render_hidden":B},["object"]),
tool("create_primitive","Create named cube, cylinder, sphere or cone with exact dimensions and location in inches.",{"primitive":E("CUBE","CYLINDER","UV_SPHERE","CONE"),"name":S,"dimensions_inches":V,"location_inches":V},["primitive","name","dimensions_inches","location_inches"]),
tool("duplicate_object","Duplicate named object and its data with unique name and world offset in inches.",{"object":O,"name":S,"offset_inches":V},["object","name"]),
tool("rename_object","Rename exact object in working copy.",{"object":O,"name":S},["object","name"]),
tool("assign_material","Assign existing material, or create new PBR finish with RGB, metallic and roughness. Appearance only.",{"object":O,"material":S,"slot":I,"color_rgb":V,"metallic":N,"roughness":N},["object","material"]),
tool("set_shader_input","Edit an unlinked numeric shader input in exact named material/node/socket. Affects all users of that material.",{"material":S,"node":S,"socket":S,"value":{"anyOf":[N,{"type":"array","items":N,"minItems":2,"maxItems":4}]}},["material","node","socket","value"]),
tool("add_modifier","Add non-destructive modifier with bounded parameters. Types: BEVEL width,segments,angle_limit; SOLIDIFY thickness,offset; ARRAY count,relative_offset_displace,constant_offset_displace,use_relative_offset,use_constant_offset; MIRROR use_axis,use_clip,merge_threshold; SUBSURF levels,render_levels; BOOLEAN operation,object; WEIGHTED_NORMAL keep_sharp,weight; DECIMATE ratio.",{"object":O,"modifier_type":E(*SAFE_MODIFIERS),"name":S,"parameters":PARAM},["object","modifier_type","parameters"]),
tool("set_modifier","Edit supported named modifier parameters. Inspect object first. Length parameters in inches.",{"object":O,"modifier":S,"parameters":PARAM},["object","modifier","parameters"]),
tool("set_modifier_enabled","Enable/disable named modifier in viewport and render.",{"object":O,"modifier":S,"enabled":B},["object","modifier","enabled"]),
tool("keyframe_transform","Insert keyframe of current location, rotation or scale at exact frame.",{"object":O,"property":E("location","rotation_euler","scale"),"frame":I},["object","property","frame"]),
tool("set_render_settings","Set engine, resolution, render percentage or FPS in working copy.",{"engine":E("BLENDER_EEVEE","CYCLES","BLENDER_WORKBENCH"),"resolution_x":I,"resolution_y":I,"percentage":I,"fps":I}),
tool("set_camera","Set existing camera as active and optionally lens focal length.",{"object":O,"lens_mm":N},["object"]),
tool("set_light","Set existing named light power and color in working copy.",{"object":O,"power":N,"color_rgb":V},["object"]),
]
NAMES={t["name"] for t in TOOLS}
