"""Technical fixtures only. No extension imports or external assets."""
from math import atan2, cos, pi, sin, radians
from pathlib import Path
import sys
import bpy

out = Path(sys.argv[-1])
assert bpy.app.background and not bpy.app.online_access and bpy.app.build_hash == b"02f0899d78e3"


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"


def save(stem):
    path = out/(stem+".blend")
    assert not path.exists()
    assert "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path),copy=True,compress=True)


def fields(obj):
    mesh = obj.data
    for name, test in {
        "Coatable": lambda a: abs(a) < 2.78,
        "Guard": lambda a: -.16 < a < .16,
        "Wipe": lambda a: -.82 < a < -.38,
        "Touch": lambda a: .4 < a < .9,
        "Patch": lambda a: -.1 < a < .56,
        "Mark": lambda a: 1.05 < a < 2.6,
    }.items():
        attr = mesh.attributes.new(name=name, type="FLOAT", domain="FACE")
        for f in mesh.polygons:
            attr.data[f.index].value = float(test(atan2(f.center.x,-f.center.y)))


reset()
# Turned coupling, built directly from a section in mm. There is never a UV layer.
profile = [(29,-11),(49,-11),(50,-10),(50,-7),(49,-6),(46,-6),(45,-5),
           (45,0),(46,1),(51,1),(52,2),(52,8),(51,9),(50,9.5),(48,10),
           (42,10),(41,9),(39,9),(38,10),(31,10),(30,9.5),(28,7),(28,-10)]
segments = 112
points = [(.001*r*cos(2*pi*i/segments),.001*r*sin(2*pi*i/segments),.001*z)
          for r,z in profile for i in range(segments)]
def v(i,j):
    return j%len(profile)*segments+i%segments
faces = [(v(i,j),v(i+1,j),v(i+1,j+1),v(i,j+1)) for j in range(len(profile)) for i in range(segments)]
mesh = bpy.data.meshes.new("Turned")
mesh.from_pydata(points,[],faces)
mesh.update()
a = bpy.data.objects.new("Coupling",mesh)
bpy.context.scene.collection.objects.link(a)
a.scale = (1.25,.82,1.15)
mesh.materials.append(None)
ring = bpy.data.materials.new("Machined accent")
shader = next(n for n in ring.node_tree.nodes if n.type=="BSDF_PRINCIPLED")
shader.inputs["Metallic"].default_value = 0.88
shader.inputs["Roughness"].default_value = 0.24
shader.inputs["Base Color"].default_value = (0.48,0.28,0.10,1)
mesh.materials.append(ring)
for f in mesh.polygons:
    f.material_index = int(f.index//segments in (5,6,7,16))
fields(a)
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2,radius=.009,location=(.17,.05,0))
other = bpy.context.object
other.name = "Unrelated"
other.data.materials.append(ring)
assert not mesh.uv_layers
save("A")
clone = a.copy()
bpy.context.scene.collection.objects.link(clone)
save("shared")
clone.data = mesh.copy()
mesh.attributes.remove(mesh.attributes["Guard"])
save("missing")
reset()
# Use the standard mesh's existing chart verbatim, including the native name.
bpy.ops.mesh.primitive_torus_add(major_segments=128,minor_segments=32,major_radius=.041,
                                minor_radius=.013,generate_uvs=True)
b = bpy.context.object
b.name = "Seal"
assert b.data.uv_layers.active.name == "UVMap"
for f in b.data.polygons:
    f.use_smooth=True
b.scale = (.93,1.08,.8)
b.rotation_euler = (radians(14),radians(-8),radians(-28))
fields(b)
save("B")
