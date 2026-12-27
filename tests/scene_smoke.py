# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the scene assistant on a generated, disposable file only."""
import bpy, sys, pathlib, json, tempfile
from unittest.mock import patch
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import hal_voice_native as h
from hal_voice_native import studio_tools as st

def call(op, **args):
    result = h.execute({"action": op, "args": args})
    json.dumps(result)
    return result

h.register()
assert len(h.TOOLS) == 32
assert len({t["name"] for t in h.TOOLS}) == 32
assert st.protected()
try:
    call("create_primitive", primitive="CUBE", name="Should not exist", dimensions_inches=[1, 1, 1], location_inches=[0, 0, 0])
    raise AssertionError("Protected source edit was accepted")
except ValueError as e:
    assert "protected" in str(e)
assert "Should not exist" not in bpy.data.objects
with tempfile.TemporaryDirectory(prefix="hal-voice-smoke-") as tmp:
    with patch.object(st.Path, "home", return_value=pathlib.Path(tmp)):
        folder = pathlib.Path(tmp) / "Desktop" / "Voice Playground"
        folder.mkdir(parents=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(folder / "synthetic.blend"))
        assert not st.protected()
        assert call("scene_overview")["working_copy"]
        call("create_primitive", primitive="CUBE", name="Hal Test Cube", dimensions_inches=[1, .5, .25], location_inches=[0, 0, 0])
        o = bpy.data.objects["Hal Test Cube"]
        assert abs(o.dimensions.x * st.inch() - 1) < 1e-5
        call("set_object_transform", object=o.name, location_inches=[1, 2, 3])
        assert abs(o.matrix_world.translation.x * st.inch() - 1) < 1e-5
        assert call("inspect_mesh", object=o.name, limit=3)["vertex_count"] > 0
        assert call("find_objects", query="Hal Test Cube")["objects"]
        call("assign_material", object=o.name, material="Test Steel", color_rgb=[.4,.4,.4], roughness=.25, metallic=.9)
        m = call("inspect_material", material="Test Steel")
        bsdf = next(n for n in m["node_tree"]["nodes"] if n["type"] == "ShaderNodeBsdfPrincipled")
        call("set_shader_input", material="Test Steel", node=bsdf["name"], socket="Roughness", value=.42)
        call("add_modifier", object=o.name, modifier_type="BEVEL", name="Test Bevel", parameters={"width":.01,"segments":3})
        assert abs(o.modifiers["Test Bevel"].width * st.inch() - .01) < 1e-5
        call("set_modifier", object=o.name, modifier="Test Bevel", parameters={"segments":5})
        assert o.modifiers["Test Bevel"].segments == 5
        call("duplicate_object", object=o.name, name="Test Duplicate", offset_inches=[0,1,0])
        call("rename_object", object="Test Duplicate", name="Test Renamed")
        call("keyframe_transform", object=o.name, property="location", frame=12)
        assert o.animation_data.action
        call("set_frame", frame=12)
        call("set_render_settings", resolution_x=1000, resolution_y=600)
        assert bpy.context.scene.render.resolution_x == 1000
        call("set_visibility", object="Test Renamed", viewport_hidden=True)
        assert bpy.data.objects["Test Renamed"].hide_get()
h.unregister()
print("PASS: 32 tools, source guard, geometry, materials, modifiers, animation, rendering; synthetic files only")
