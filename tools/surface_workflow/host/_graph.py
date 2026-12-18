"""Native Blender 5.3 shader graph. No drivers, scripted nodes or scene dependency."""
import bpy

KEY = "surface_key"
IMAGE = "surface_image"
EDIT = "surface_edit"
MASK = "surface_mask"

# Blender 5.3 ShaderNodeMix input A, input B and result indices.
MIX = {"FLOAT": (2, 3, 0), "VECTOR": (4, 5, 1), "RGBA": (6, 7, 2)}
LAYER = {"Base Color": "Color", "Roughness": "Float", "Metallic": "Float",
         "Normal": "Vector", "AO": "Float"}
STRENGTH = "Strength"


def _node(tree, kind, key, x, y, label):
    node = tree.nodes.new(kind)
    node[KEY] = key
    node.name = key
    node.label = label
    node.location = x, y
    node.width = 185
    return node


def _group(parent, key, x, y, label, ports, strength=False):
    tree = bpy.data.node_groups.new(label, "ShaderNodeTree")
    for port, kind in ports.items():
        tree.interface.new_socket(name=port, in_out='OUTPUT', socket_type="NodeSocket" + kind)
    if strength:
        socket = tree.interface.new_socket(name=STRENGTH, in_out="INPUT", socket_type="NodeSocketFloat")
        socket.min_value, socket.max_value, socket.default_value = 0.0, 1.0, 0.0
    node = _node(parent, "ShaderNodeGroup", key, x, y, label)
    node.node_tree = tree
    node.width = 215
    return node, tree


def _uv(tree, uv, x):
    node = _node(tree, "ShaderNodeUVMap", "uv", x, 60, "采样 UV")
    node.uv_map = uv
    return node.outputs[0]


def _texture(tree, uv, image, x, y, label, split=True):
    key = image[IMAGE]
    node = _node(tree, "ShaderNodeTexImage", key, x, y, label)
    node.image = image
    node.extension = 'EXTEND'
    node.interpolation = 'Linear'
    node.width = 232
    tree.links.new(uv, node.inputs[0])
    if not split:
        return node.outputs[0]
    channels = _node(tree, "ShaderNodeSeparateColor", key + ".rgb", x+280, y, label + " · 分量")
    channels.mode = "RGB"
    tree.links.new(node.outputs[0], channels.inputs[0])
    return channels.outputs


def _layer(stack, images, uv_name, paint):
    key, prefix, y, label = ("paint", "p", 960, "02 · 喷漆") if paint else ("steel", "s", 640, "01 · 底钢")
    group, tree = _group(stack, key, -770, y, label, LAYER)
    uv = _uv(tree, uv_name, -1150)
    out = _node(tree, "NodeGroupOutput", "out", 350, 100, "物性")
    link = tree.links.new
    base = _texture(tree, uv, images[prefix+"C"], -850, 620, "基础色 · sRGB", False)
    orm = _texture(tree, uv, images[prefix+"O"], -850, 280, "AO / 粗糙度 / 金属度")
    vector = _texture(tree, uv, images[prefix+"N"], -850, -60, "切线法线 · +Y", False)
    link(base, out.inputs["Base Color"])
    for signal, port in zip(orm, ("AO", "Roughness", "Metallic")):
        link(signal, out.inputs[port])
    normal = _node(tree, "ShaderNodeNormalMap", "normal", -560, -60, "切线空间 → 着色法线")
    normal.space, normal.convention, normal.uv_map = 'TANGENT', 'OPENGL', uv_name
    link(vector, normal.inputs["Color"])
    surface = normal.outputs[0]
    if paint:
        height = _texture(tree, uv, images["pH"], -850, -420, "漆层高度 · 16 位")
        center = _node(tree, "ShaderNodeMath", "height.zero", -330, -420, "中性高度 0.5")
        center.operation = "SUBTRACT"
        center.inputs[1].default_value = 0.5
        link(height[0], center.inputs[0])
        bump = _node(tree, "ShaderNodeBump", "bump", -60, -60, "高度叠加一次 · 0.4 mm")
        bump.inputs["Distance"].default_value = 0.0004
        link(center.outputs[0], bump.inputs["Height"])
        link(surface, bump.inputs["Normal"])
        surface = bump.outputs[0]
    link(surface, out.inputs["Normal"])
    return group


def _grip(stack, images, uv_name):
    node, tree = _group(stack, "grip", -340, -580, "04 · 提手抛光",
                        {"Weight": "Float", "Target": "Float"}, strength=True)
    uv = _uv(tree, uv_name, -1050)
    mask = _texture(tree, uv, images["gM"], -790, 280, "抛光覆盖率")
    target = _texture(tree, uv, images["gR"], -790, -90, "目标粗糙度")
    public = _node(tree, "NodeGroupInput", "in", -520, 500, "公开控制")
    weight = _node(tree, "ShaderNodeMath", "weight", -210, 280, "强度 × 覆盖率")
    weight.operation = 'MULTIPLY'
    weight.use_clamp = True
    out = _node(tree, "NodeGroupOutput", "out", 100, 100, "仅抛光")
    tree.links.new(mask[0], weight.inputs[0])
    tree.links.new(public.outputs[STRENGTH], weight.inputs[1])
    tree.links.new(weight.outputs[0], out.inputs["Weight"])
    tree.links.new(target[0], out.inputs["Target"])
    return node


def _mix(tree, key, x, y, label, kind, factor, a, b):
    node = _node(tree, "ShaderNodeMix", key, x, y, label)
    node.data_type = kind
    node.clamp_factor = True
    i, j, k = MIX[kind]
    tree.links.new(factor, node.inputs[0])
    tree.links.new(a, node.inputs[i])
    tree.links.new(b, node.inputs[j])
    return node.outputs[k]


def make_tree(mat, images, uv_name, strength):
    root = mat.node_tree
    root.nodes.clear()  # New material only.
    group, tree = _group(root, "stack", -540, 240, "分层材质 · 抛光强度",
                         {**LAYER, "Grip Weight": "Float"}, strength=True)
    group.inputs[STRENGTH].default_value = strength
    shader = _node(root, "ShaderNodeBsdfPrincipled", "shader", -130, 240, "原生 PBR")
    shader.width = 260
    for port in ("Base Color", "Metallic", "Roughness", "Normal"):
        root.links.new(group.outputs[port], shader.inputs[port])
    output = _node(root, "ShaderNodeOutputMaterial", "output", 250, 240, "材质输出")
    root.links.new(shader.outputs[0], output.inputs["Surface"])

    paint = _layer(tree, images, uv_name, True)
    steel = _layer(tree, images, uv_name, False)
    chip = _texture(tree, _uv(tree, uv_name, -1310), images["chip"], -1040, 160, "03 · 露钢比例")
    grip = _grip(tree, images, uv_name)
    control = _node(tree, "NodeGroupInput", "in", -770, -580, "抛光强度")
    tree.links.new(control.outputs[STRENGTH], grip.inputs[STRENGTH])
    out = _node(tree, "NodeGroupOutput", "out", 570, 260, "分层输出 · AO 独立")
    tree.links.new(grip.outputs["Weight"], out.inputs["Grip Weight"])
    for idx, (port, label) in enumerate(zip(LAYER, ("基础色", "粗糙度", "金属度", "法线", "环境遮蔽"))):
        kind = {"Normal": "VECTOR", "Base Color": "RGBA"}.get(port, "FLOAT")
        value = _mix(tree, "mix." + port, -340, 1020-idx*306, label + " · 露钢", kind,
                     chip[0], paint.outputs[port], steel.outputs[port])
        if port == "Normal":
            unit = _node(tree, "ShaderNodeVectorMath", "unit", 10, 102, "着色法线归一")
            unit.operation = 'NORMALIZE'
            tree.links.new(value, unit.inputs[0])
            value = unit.outputs[0]
        elif port == "Roughness":
            value = _mix(tree, "polish", 10, 714, "仅改变粗糙度", "FLOAT",
                         grip.outputs["Weight"], value, grip.outputs["Target"])
        tree.links.new(value, out.inputs[port])
