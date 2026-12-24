# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent read-only verification of the generated grayscale overlay test fixture.

No plugin helper, source image, or authored request is read. Inspect the RNA
graph and decode the mask already embedded in the final Blender candidate.
"""
from array import array
from hashlib import sha256
import json
import math
from pathlib import Path
import struct
import sys
import zlib
import bpy

def need_close(a,b,tol=1e-5):
    assert abs(a-b)<=tol,(a,b,tol)

def node(tree,key,kind):
    items=[n for n in tree.nodes if n.get('sl_key')==key]
    assert len(items)==1 and items[0].bl_idname==kind and not items[0].mute,(key,kind)
    return items[0]

def wired(a,b):
    assert len(b.links)==1,(a.node.name,a.name,b.node.name,b.name)
    link=b.links[0]
    assert link.from_socket==a and link.to_socket==b and link.is_valid and not link.is_muted,(a.node.name,b.node.name)

def mul(tree,key):
    n=node(tree,key,'ShaderNodeMath')
    assert n.operation=='MULTIPLY',key
    return n

def png_mask(raw,expected_bits):
    """Independently decode the fixture's standard filter-zero PNG bytes."""
    assert raw[:8]==b'\x89PNG\r\n\x1a\n'
    off=8; headers=[]; chunks=[]
    while off<len(raw):
        size,tag=struct.unpack_from('>I4s',raw,off)
        body=raw[off+8:off+8+size]
        assert zlib.crc32(tag+body)==struct.unpack_from('>I',raw,off+8+size)[0]
        headers.append(tag)
        if tag==b'IHDR':
            assert struct.unpack('>IIBBBBB',body)==(64,32,expected_bits,0,0,0,0)
        elif tag==b'IDAT':chunks.append(body)
        elif tag==b'IEND':assert size==0
        else:raise AssertionError(tag)
        off+=size+12
    assert headers[0]==b'IHDR' and headers[-1]==b'IEND' and set(headers[1:-1])=={b'IDAT'}
    data=zlib.decompress(b''.join(chunks));w=64;h=32;s=expected_bits//8;stride=1+w*s
    assert len(data)==h*stride
    rows=[]
    for y in range(h):
        row=data[(h-y-1)*stride:(h-y)*stride];assert row[0]==0
        rows.append([int.from_bytes(row[1+x*s:1+(x+1)*s],'big') for x in range(w)])
    return rows

def expected(x,y,bits):
    u,v=(x+.5)/64,(y+.5)/32
    value=.96 if .18<=u<.23 and .27<=v<.87 else ([.12,.82,.38,.62][(u>=.5)+2*(v>=.5)])
    return round(value*((1<<bits)-1))

if __name__=='__main__':
    args=sys.argv[sys.argv.index('--')+1:]; assert len(args)==2
    candidate=Path(args[0]).resolve(strict=True); bits=int(args[1]); assert bits in (8,16)
    digest=sha256(candidate.read_bytes()).hexdigest()
    assert bpy.app.background and bpy.app.version==(5,3,0) and bpy.app.build_hash==b'02f0899d78e3'
    assert not bpy.app.online_access and not bpy.context.preferences.filepaths.use_scripts_auto_execute
    assert bpy.ops.wm.open_mainfile(filepath=str(candidate),load_ui=False,use_scripts=False)=={'FINISHED'}
    obj=bpy.data.objects['Review Sphere']
    mat=obj.material_slots[0].material; assert mat and mat.name=='Review Paint'
    studio=json.loads(mat['surface_studio_edit'].as_string())
    spec=studio['base']; base,coat=spec['layers']
    assert (base['kind'],coat['kind'],coat['id'],coat['enabled'])==('base','over','weathered',True)
    assert spec['uv']=='CoatingUV' and len(spec['images'])==1
    row=spec['images'][0]; key=row['id']
    assert row['role']=='Non-Color' and row['bits']==bits and row['size_px']==[64,32]
    assert row['bindings']==[dict(port='weathered.coverage',component='R')]
    assert [p['source'] for p in coat['inputs'] if p['channel']=='coverage']==[dict(kind='image',image=key,component='R')]

    top=mat.node_tree; group=node(top,'stack','ShaderNodeGroup')
    shader=node(top,'shader','ShaderNodeBsdfPrincipled')
    output=node(top,'output','ShaderNodeOutputMaterial')
    wired(shader.outputs['BSDF'],output.inputs['Surface']);assert output.is_active_output
    tree=group.node_tree;out=node(tree,'out','NodeGroupOutput');assert out.is_active_output
    controls=node(tree,'controls','NodeGroupInput')
    uv=node(tree,'uv','ShaderNodeUVMap');assert uv.uv_map=='CoatingUV' and uv.uv_map in obj.data.uv_layers
    tex=node(tree,'tex:'+key,'ShaderNodeTexImage');wired(uv.outputs['UV'],tex.inputs['Vector'])
    assert tex.extension=='EXTEND' and tex.interpolation=='Linear' and tex.projection=='FLAT'
    im=tex.image
    assert im is not None and im.source=='FILE' and not im.is_dirty and not im.library and im.users==1
    assert im.colorspace_settings.name=='Non-Color' and im.alpha_mode=='CHANNEL_PACKED' and tuple(im.size)==(64,32)
    assert len(im.packed_files)==1 and im.packed_file and im.packed_file.size>0
    assert im.filepath.startswith('//layers/') and im.filepath.endswith('/source.png')
    assert not Path(bpy.path.abspath(im.filepath)).exists(), 'Packed material did not reopen independently of loose source.'
    raw=bytes(im.packed_file.data);assert sha256(raw).hexdigest()==row['sha256']
    mask=png_mask(raw,bits)
    assert all(mask[y][x]==expected(x,y,bits) for y in range(32) for x in range(64))
    pixels=array('f',[0])*(64*32*4);im.pixels.foreach_get(pixels)
    denom=(1<<bits)-1; max_error=0.
    for y in range(32):
        for x in range(64):
            i=4*(y*64+x);v=mask[y][x]/denom
            for ch in range(3):
                err=abs(pixels[i+ch]-v)*denom
                max_error=max(max_error,err)
                assert err<.51,(bits,x,y,ch,v,pixels[i+ch],err)
            need_close(pixels[i+3],1.)
    marks=[(1,1),(58,2),(2,24),(52,27),(13,17)]
    assert row['landmarks']==[dict(x=x,y=y,codes=[expected(x,y,bits)]) for x,y in marks]
    split=node(tree,'split:'+key,'ShaderNodeSeparateColor');assert split.mode=='RGB'
    wired(tex.outputs['Color'],split.inputs[0])
    pin=mul(tree,'port:weathered.coverage');wired(split.outputs['Red'],pin.inputs[0]);need_close(pin.inputs[1].default_value,1.)
    gain=mul(tree,'gain:weathered');wired(pin.outputs[0],gain.inputs[0]);wired(controls.outputs['weathered'],gain.inputs[1])
    assert not group.inputs['weathered'].is_linked;need_close(group.inputs['weathered'].default_value,.8)
    weight=mul(tree,'weight:weathered');wired(gain.outputs[0],weight.inputs[0]);need_close(weight.inputs[1].default_value,1.)
    wired(weight.outputs[0],out.inputs['W:weathered'])
    for ch,label,dtype,index in [('roughness','Roughness','FLOAT',(2,3,0)),('base_color','Base Color','RGBA',(6,7,2))]:
        blend=node(tree,'mix:weathered:'+ch,'ShaderNodeMix')
        assert blend.data_type==dtype and blend.clamp_factor
        wired(weight.outputs[0],blend.inputs[0])
        wired(blend.outputs[index[2]],out.inputs[label]);wired(group.outputs[label],shader.inputs[label])
        for j,layer in enumerate((base,coat)):
            p=next(p for p in layer['inputs'] if p['channel']==ch)
            assert p['source']['kind']=='constant'
            if dtype=='FLOAT':
                value=node(tree,'src:'+p['port'],'ShaderNodeValue')
                route=mul(tree,'port:'+p['port'])
                wired(value.outputs[0],route.inputs[0]);need_close(route.inputs[1].default_value,1.)
                need_close(value.outputs[0].default_value,(.34,.84)[j])
            else:
                value=node(tree,'src:'+p['port'],'ShaderNodeRGB')
                route=node(tree,'port:'+p['port'],'ShaderNodeMixRGB')
                assert route.blend_type=='MIX';need_close(route.inputs[0].default_value,0.)
                wired(value.outputs[0],route.inputs[1])
                for a,b in zip(value.outputs[0].default_value[:3],p['source']['value'],strict=True):need_close(a,b)
            wired(route.outputs[0],blend.inputs[index[j]])
    assert sha256(candidate.read_bytes()).hexdigest()==digest
    print('NONAUTHOR_PACKED_MASK',json.dumps(dict(bits=bits,size=[64,32],pixel_count=2048,max_quantization_error_codes=max_error,
          landmarks=[dict(x=x,y=y,code=mask[y][x]) for x,y in marks],colorspace='Non-Color',
          component='R',loose_image_absent=True,same_weight_drives_roughness_and_base_color=True,candidate_unchanged=True)))
