"""One optional scalar height field, added after the existing normal paths."""
from struct import pack, unpack

from ..jobs import require

PREFIX = "Micro | "


class Grain:
    """Declare the same nodes, sockets and values for creation and cold inspection."""
    def __init__(self, tree, recipe, mapping, ends, shader, verify=None):
        self.tree, self.verify, self.nodes = tree, verify, set()
        self.spec = recipe["micro"]
        self.units = recipe["relief"].get("units_per_metre", 1.)
        side = tree.nodes["microheight"]
        x, y = side.location
        self._sample("UV", x, y, mapping.outputs[0], side)
        self.height = side.outputs[0]
        if ends:
            # Resolve the shared displacement weight even when inspecting normals first.
            if ends.priority:
                ends.relief_weight()
            end = self._node("TexImage", "End height", x + 710, y, image=side.image,
                             projection="FLAT", extension="REPEAT", interpolation="Linear")
            self._sample("End", x + 710, y, ends.vector, end)
            mix = self._node("MixRGB", "Height", x + 1060, y, blend_type="MIX",
                             use_clamp=False, use_alpha=False)
            self._bind(mix.inputs[0], ends.weight)
            self._bind(mix.inputs[1], self.height)
            self._bind(mix.inputs[2], end.outputs[0])
            self.height = mix.outputs[0]
        # The regular map pass independently proves the roughness source and its link.
        rough = shader.inputs["Roughness"]
        require(len(rough.links) == 1, "micro requires mapped roughness")
        gate = self._node("MapRange", "Roughness", -945, 1470, data_type="FLOAT",
                          interpolation_type="SMOOTHSTEP", clamp=True)
        self._bind(gate.inputs["Value"], rough.links[0].from_socket)
        lo, hi = self.spec["roughness"]
        for name, value in (("From Min", lo), ("From Max", hi), ("To Min", self.spec["minimum"]), ("To Max", 1.)):
            self._constant(gate.inputs[name], value)
        self.strength = gate.outputs[0]

    def target(self, shader, pin):
        """Route the unaltered tangent or projected direction through one final Bump."""
        coat = pin == "Coat Normal"
        depth = self.spec["coat_depth_m" if coat else "depth_m"]
        target = shader.inputs[pin]
        if not depth:
            return target
        bump = self._node("Bump", pin, -305, 1430 if coat else 1040, invert=False)
        self._constant(bump.inputs["Distance"], depth * self.units)
        self._constant(bump.inputs["Filter Width"], .1)
        self._bind(bump.inputs["Strength"], self.strength)
        self._bind(bump.inputs["Height"], self.height)
        self._bind(target, bump.outputs[0])
        return bump.inputs["Normal"]

    def _sample(self, name, x, y, vector, tex):
        scale = self._node("VectorMath", name + " repeat", x - 245, y, operation="SCALE")
        self._constant(scale.inputs["Scale"], self.spec["repeat"])
        self._bind(scale.inputs[0], vector)
        self._bind(tex.inputs[0], scale.outputs[0])

    def _node(self, kind, name, x, y, **fields):
        label = PREFIX + name
        typename = "ShaderNode" + kind
        if self.verify:
            node = self.tree.nodes.get(label)
            require(node and node.bl_idname == typename and not node.mute, "missing or muted " + label)
            for key, value in fields.items():
                require(getattr(node, key) == value, "invalid " + label + "." + key)
        else:
            node = self.tree.nodes.new(typename)
            node.name = node.label = label
            node.location = x, y
            for key, value in fields.items():
                setattr(node, key, value)
        self.nodes.add(node)
        return node

    def _bind(self, target, source):
        if self.verify:
            self.verify(target, source)
        else:
            self.tree.links.new(source, target)

    def _constant(self, pin, value):
        if self.verify:
            require(not pin.is_linked and pin.default_value == unpack("f", pack("f", value))[0],
                    "invalid " + pin.node.name + "." + pin.name)
        else:
            pin.default_value = value
