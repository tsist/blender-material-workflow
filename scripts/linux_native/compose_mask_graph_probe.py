# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only, independent verification of the actual two-layer checker's shader wiring."""
import json
import math
from pathlib import Path
import sys
import bpy

def near(a,b):
    assert abs(a-b)<1e-5, (a,b)
def wired(a,b):
    assert len(b.links)==1 and b.links[0].from_socket==a and b.links[0].to_socket==b,(
        a.node.name,a.name,b.node.name,b.name)
def keyed(tree,key,kind):
    hits=[n for n in tree.nodes if n.get('sl_key')==key]
    assert len(hits)==1 and hits[0].bl_idname==kind, (key,kind)
    assert not hits[0].mute, key
    return hits[0]
def operation(tree,key,op):
    n=keyed(tree,key,'ShaderNodeMath'); assert n.operation==op
    return n

assert bpy.app.background and bpy.app.version==(5,3,0) and bpy.app.build_hash==b'02f0899d78e3'
assert not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute
args=sys.argv[sys.argv.index('--')+1:]; assert len(args)==1
assert bpy.ops.wm.open_mainfile(filepath=str(Path(args[0]).resolve(strict=True)),load_ui=False,use_scripts=False)=={'FINISHED'}
obj=bpy.data.objects['Review Sphere']
mat=obj.material_slots[0].material
assert mat and mat.name=='Review Paint'
spec=json.loads(mat['surface_studio_edit'].as_string())['base']
assert [l['kind'] for l in spec['layers']]==['base','over']
base,coat=spec['layers']; assert coat['id']=='weathered' and coat['enabled']; near(coat['strength'],.8)
specs={item['channel']:item for item in coat['inputs']}
ma=specs['coverage']; loc=ma['port']; assert ma['source']['kind']=='checker'
top=mat.node_tree; group=keyed(top,'stack','ShaderNodeGroup'); shader=keyed(top,'shader','ShaderNodeBsdfPrincipled')
surface=keyed(top,'output','ShaderNodeOutputMaterial')
wired(shader.outputs['BSDF'],surface.inputs['Surface'])
assert surface.is_active_output
tree=group.node_tree; get=lambda k,t: keyed(tree,k,t)
out=get('out','NodeGroupOutput'); controls=get('controls','NodeGroupInput')
assert out.is_active_output
uv=get('uv','ShaderNodeUVMap'); assert uv.uv_map=='CoatingUV' and uv.uv_map in obj.data.uv_layers
checker=get('src:'+loc,'ShaderNodeTexChecker'); wired(uv.outputs['UV'],checker.inputs['Vector'])
near(checker.inputs['Scale'].default_value,ma['source']['scale']); assert ma['source']['scale']>1
ran=get('range:'+loc,'ShaderNodeMix'); assert ran.data_type=='FLOAT'
wired(checker.outputs['Fac'],ran.inputs[0]); near(ran.inputs[2].default_value,.1);near(ran.inputs[3].default_value,.9)
pin=operation(tree,'port:'+loc,'MULTIPLY');wired(ran.outputs[0],pin.inputs[0]); near(pin.inputs[1].default_value,1.)
gain=operation(tree,'gain:weathered','MULTIPLY'); wired(pin.outputs[0],gain.inputs[0]);wired(controls.outputs['weathered'],gain.inputs[1])
assert not group.inputs['weathered'].is_linked; near(group.inputs['weathered'].default_value,.8)
weight=operation(tree,'weight:weathered','MULTIPLY');wired(gain.outputs[0],weight.inputs[0]); near(weight.inputs[1].default_value,1.)
wired(weight.outputs[0],out.inputs['W:weathered'])
rgb=[]
for ch,lab,dtype,idx in [('roughness','Roughness','FLOAT',(2,3,0)),('base_color','Base Color','RGBA',(6,7,2))]:
    m=get('mix:weathered:'+ch,'ShaderNodeMix'); assert m.data_type==dtype and m.clamp_factor
    wired(weight.outputs[0],m.inputs[0]);wired(m.outputs[idx[2]],out.inputs[lab]);wired(group.outputs[lab],shader.inputs[lab])
    for n,ly in enumerate((base,coat)):
        entry=next(item for item in ly['inputs'] if item['channel']==ch);port=entry['port']; assert entry['source']['kind']=='constant'
        if dtype=='FLOAT':
            val=get('src:'+port,'ShaderNodeValue')
            pt=operation(tree,'port:'+port,'MULTIPLY')
            near(val.outputs[0].default_value,(.34,.84)[n]); near(pt.inputs[1].default_value,1)
            wired(val.outputs[0],pt.inputs[0])
        else:
            val=get('src:'+port,'ShaderNodeRGB');pt=get('port:'+port,'ShaderNodeMixRGB')
            near(pt.inputs[0].default_value,0)
            wired(val.outputs[0],pt.inputs[1]); color=list(val.outputs[0].default_value)[:3]
            for a,b in zip(color,entry['source']['value'],strict=True):near(a,b)
            rgb.append(color)
        wired(pt.outputs[0],m.inputs[idx[n]])
assert rgb[0][2]>rgb[0][0] and rgb[1][0]>rgb[1][2] and math.dist(*rgb)>.25
print('NONAUTHOR_LAYER_GRAPH',json.dumps(dict(uv=uv.uv_map,coverage='UV checker',strength=group.inputs['weathered'].default_value,
    controls_roughness_and_base_color=True,diagnostic_weight_same_socket=True,roughness_sources=[.34,.84],base_and_coat=rgb)))
