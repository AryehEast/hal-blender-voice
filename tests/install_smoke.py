# SPDX-License-Identifier: GPL-3.0-or-later
"""Install the release ZIP into a temporary, isolated Blender script directory."""
import bpy, os, pathlib, importlib, subprocess
target=pathlib.Path(os.environ["BLENDER_USER_SCRIPTS"]).resolve()
archive=pathlib.Path(os.environ["HAL_TEST_ZIP"])
assert bpy.ops.preferences.addon_install(filepath=str(archive), overwrite=False) == {'FINISHED'}
assert bpy.ops.preferences.addon_enable(module='hal_voice_native') == {'FINISHED'}
mod=importlib.import_module('hal_voice_native')
assert target in pathlib.Path(mod.__file__).resolve().parents, mod.__file__
assert mod.bl_info["version"] == (0,5,1)
assert len(mod.TOOLS) == 32
assert mod.st.protected()
folder=pathlib.Path(mod.__file__).parent
assert (folder / "LICENSE").exists()
assert "v0.5.1" in (folder / "SOURCE.txt").read_text()
assert mod.load_devices(), "Installed native helper could not list audio devices"
subprocess.run([mod.native_helper("hal_native"),"--self-test"],check=True)
assert os.access(mod.native_helper("hal_keychain"), os.X_OK)
print("ISOLATED INSTALL PASS",mod.bl_info["version"],len(mod.TOOLS))
