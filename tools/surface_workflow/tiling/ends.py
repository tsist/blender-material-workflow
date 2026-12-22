"""Optional planar ends for rounded or capped carriers with UV-mapped sides.

Generated coordinates are undeformed bounding-box coordinates. No object
references, named UVs, extra meshes, baked lighting or scene dependencies.
Both the geometry and the shading use the very same continuous blend field.
"""
import numpy as np

from ..jobs import require

PREFIX = "End | "


def normal_affine(strength):
    """Compute (1 - s) * (0, 0, 1) + s * (2 * encoded_rgb - 1)."""
    return (2. * strength,) * 3, (-strength, -strength, 1. - 2. * strength)


class EndProjection:
    """Declare nodes once. On readback, check the complete topology and constants."""
    def __init__(self, tree, coord, spec, verify=None, recipe=None):
        self.tree, self.verify = tree, verify
        self.samples = {}
        self.dual = spec.get("turn_sampling") == "DUAL"
        self.nodes = set()
        self.index = 0
        # The artist can always switch the entire material to pure active UV.
        strength = self.node("Value","Blend (0 = UV)",-630,1120)
        self.constant(strength.outputs[0], 1.)
        self.enabled = strength.outputs[0]
        split = self.node("SeparateXYZ","Local axes",-1900,680)
        self.bind(split.inputs[0], coord.outputs["Generated"])
        z = self.node("Math","Centred Z",-1710,680,operation="MULTIPLY_ADD")
        self.bind(z.inputs[0],split.outputs["Z"])
        self.constant(z.inputs[1],2.)
        self.constant(z.inputs[2],-1.)
        a = self.node("Math","End distance",-1500,820,operation="ABSOLUTE")
        self.bind(a.inputs[0],z.outputs[0])
        ramp = self.node("MapRange","End transition",-1270,830,interpolation_type="SMOOTHSTEP",clamp=True)
        reach = a.outputs[0]
        if spec.get("corner_bias"):
            reach = self._corners(split, reach, spec["corner_bias"])
        self.bind(ramp.inputs["Value"],reach)
        for k,v in [("From Min",spec["start"]),("From Max",spec["end"]),("To Min",0.),("To Max",1.)]:
            self.constant(ramp.inputs[k],v)
        w = self.node("Math","End weight",-640,830,operation="MULTIPLY",use_clamp=True)
        self.bind(w.inputs[0],ramp.outputs[0])
        self.bind(w.inputs[1],strength.outputs[0])
        self.weight = w.outputs[0]
        self.priority = spec.get("height_priority", 0.)
        uv = self.node("VectorMath","Planar XY",-1280,360,operation="MULTIPLY_ADD")
        self.bind(uv.inputs[0],coord.outputs["Generated"])
        sx,sy=spec["scale"]
        u,v=spec["centre"]
        ux=0. if self.dual else sx
        self.constant(uv.inputs[1],(ux,sy,0.))
        self.constant(uv.inputs[2],(u-ux/2,v-sy/2,0.))
        self.vector=uv.outputs[0]
        if "bottom_centre" in spec:
            lower = self.node("Math","Lower half",-1495,365,operation="LESS_THAN")
            self.bind(lower.inputs[0],z.outputs[0])
            self.constant(lower.inputs[1],0.)
            x,y=spec["bottom_centre"]
            delta=self.node("VectorMath","Lower offset",-1020,340,operation="SCALE")
            self.bind(delta.inputs["Scale"],lower.outputs[0])
            self.constant(delta.inputs[0],(x-u,y-v,0.))
            both=self.node("VectorMath","Offset XY",-780,350,operation="ADD")
            self.bind(both.inputs[0],uv.outputs[0])
            self.bind(both.inputs[1],delta.outputs[0])
            self.vector=both.outputs[0]
        geo=self.node("NewGeometry","Surface frame",85,1110).outputs["Normal"]
        orient=self.node("VectorTransform","Object normal",310,1110,vector_type="NORMAL",
                         convert_from="WORLD",convert_to="OBJECT")
        self.bind(orient.inputs["Vector"],geo)
        self.surface=orient.outputs[0]
        self.turned = "turn_radius" in spec
        self.guided = spec.get("turn_frame") == "TOOL"
        self.reference = self.surface
        self.core=spec.get("normal_core")
        if self.core:
            self.generated=coord.outputs["Generated"]
            self.z=z.outputs[0]
            size=recipe["resolution"]
            self.texels=(size,size) if isinstance(size,int) else tuple(size)
            self.period=recipe["size_m"]
            self.amplitude=recipe["relief"]["scale_m"]
            self.separate_core="coat_normal_full" in recipe["maps"]
        if self.turned:
            self._turn(spec,coord.outputs["Generated"],z.outputs[0])
            if self.guided:
                self._meridian_frame()

    def _meridian_frame(self):
        """Remove circumferential wobble on the turn, retaining the actual profile.

        Only the projected end's reference normal changes. Use the received
        normal to detect an axial flat and use UV on that flat as before.
        The coherence factor goes to zero smoothly on the axis.
        """
        angle=self.node("VectorMath","Circumferential error",105,-1560,operation="PROJECT")
        self.bind(angle.inputs[0],self.surface)
        self.bind(angle.inputs[1],self.tool_u)
        amount=self.node("VectorMath","Turn correction",325,-1560,operation="SCALE")
        self.bind(amount.inputs[0],angle.outputs[0])
        self.bind(amount.inputs["Scale"],self.coherence)
        profile=self.node("VectorMath","Meridian profile",544,-1560,operation="SUBTRACT")
        self.bind(profile.inputs[0],self.surface)
        self.bind(profile.inputs[1],amount.outputs[0])
        unit=self.node("VectorMath","Meridian unit",765,-1560,operation="NORMALIZE")
        self.bind(unit.inputs[0],profile.outputs[0])
        self.reference=unit.outputs[0]

    def _corners(self, split, reach, bias):
        """Round-square cap boundary. Keep the original planar image coordinates.

        The corner correction is zero on X and Y and scales with |Z|. It
        changes the common blend weight, never an individual map or normal.
        """
        def operation(label, x, y, op, *values):
            n = self.node("Math", "Corner " + label, x, y, operation=op)
            for pin, v in zip(n.inputs, values):
                if isinstance(v, (float, int)):
                    self.constant(pin, v)
                else:
                    self.bind(pin, v)
            return n.outputs[0]
        squares, powers = [], []
        for axis, y in (("X",2210), ("Y",1830)):
            v = operation(axis,-2090,y,"MULTIPLY_ADD",split.outputs[axis],2.,-1.)
            s = operation(axis+" squared",-1875,y,"MULTIPLY",v,v)
            squares.append(s)
            powers.append(operation(axis+" tenth",-1660,y,"POWER",s,5.))
        radial = operation("radius squared",-1430,2440,"ADD",*squares)
        total = operation("power sum",-1430,1980,"ADD",*powers)
        box = operation("L10 squared",-1215,1980,"POWER",total,.2)
        delta = operation("extension",-1000,2290,"SUBTRACT",radial,box)
        factor = operation("factor",-785,2290,"MULTIPLY_ADD",delta,bias,1.)
        return operation("distance",-570,2290,"MULTIPLY",reach,factor)

    def _turn(self,spec,generated,z):
        """Follow circular tooling through an axial end, without a polar UV fan.

        An actual cross-grain planar decal does not belong on a turned cap.
        Derive a meridian from the existing texture. A finite turning radius
        also integrates orientations at the spindle where no tangent exists.
        The periodic maps are not modified, masked, or prefiltered for a sphere.
        """
        core=spec["turn_radius"]
        sy=spec["scale"][1]
        axis=self.node("VectorMath","Local XY",-1870,-460,operation="MULTIPLY_ADD")
        self.bind(axis.inputs[0],generated)
        self.constant(axis.inputs[1],(1.,1.,0.))
        self.constant(axis.inputs[2],(-.5,-.5,0.))
        sq=self.node("VectorMath","Distance squared",-1650,-458,operation="DOT_PRODUCT")
        self.bind(sq.inputs[0],axis.outputs[0])
        self.bind(sq.inputs[1],axis.outputs[0])
        soft=self.node("Math","Turn radius squared",-1440,-458,operation="ADD")
        self.bind(soft.inputs[0],sq.outputs["Value"])
        self.constant(soft.inputs[1],core*core)
        radius=self.node("Math","Axial radius",-1235,-462,operation="SQRT")
        self.bind(radius.inputs[0],soft.outputs[0])
        depth=self.node("Math","Meridian",-1015,-465,operation="SUBTRACT")
        self.bind(depth.inputs[0],radius.outputs[0])
        self.constant(depth.inputs[1],core)
        sign=self.node("Math","Axial sign",-1235,-690,operation="SIGN")
        self.bind(sign.inputs[0],z)
        signed=self.node("Math","Signed arc",-813,-466,operation="MULTIPLY")
        self.bind(signed.inputs[0],depth.outputs[0])
        self.bind(signed.inputs[1],sign.outputs[0])
        point=self.node("CombineXYZ","Meridian coordinates",-605,-465)
        self.bind(point.inputs["Y"],signed.outputs[0])
        shift=self.node("VectorMath","Remove planar V",-589,-210,operation="ADD")
        self.bind(shift.inputs[0],axis.outputs[0])
        self.bind(shift.inputs[1],point.outputs[0])
        place=self.node("VectorMath","Cut direction",-362,79,operation="MULTIPLY_ADD")
        self.bind(place.inputs[0],shift.outputs[0])
        self.constant(place.inputs[1],(0.,-sy,0.))
        self.bind(place.inputs[2],self.vector)
        self.vector=place.outputs[0]
        if self.dual:
            self._crossed(axis.outputs[0],sq.outputs["Value"],spec["scale"][0])
        coherence=self.node("Math","Directional coherence",-1010,-928,operation="DIVIDE")
        self.bind(coherence.inputs[0],sq.outputs["Value"])
        self.bind(coherence.inputs[1],soft.outputs[0])
        self.coherence=coherence.outputs[0]
        inv=self.node("Math","Normalized radius",-810,-865,operation="DIVIDE")
        self.constant(inv.inputs[0],1.)
        self.bind(inv.inputs[1],radius.outputs[0])
        radial=self.node("VectorMath","Radial XY",-592,-737,operation="SCALE")
        self.bind(radial.inputs[0],axis.outputs[0])
        self.bind(radial.inputs["Scale"],inv.outputs[0])
        along=self.node("VectorMath","Tool tangent",-358,-705,operation="CROSS_PRODUCT")
        self.constant(along.inputs[0],(0.,0.,1.))
        self.bind(along.inputs[1],radial.outputs[0])
        self.tool_u=along.outputs[0]
        across=self.node("VectorMath","Tool latitude",-330,-1010,operation="SCALE")
        self.bind(across.inputs[0],radial.outputs[0])
        self.bind(across.inputs["Scale"],sign.outputs[0])
        self.tool_minus_v=across.outputs[0]

    def _crossed(self,axis,squared,sx):
        """Preserve finite pore length at both turning points of each axis.

        Each orthogonal sample has vanishing weight at its own sign change.
        A small transverse offset separates the stations of identical pores.
        V, the tool frame and the scalar weight are common to every channel.
        """
        def scalar(label,op,x,y,*pins):
            m=self.node("Math",label,x,y,operation=op)
            for socket,value in zip(m.inputs,pins):
                if isinstance(value,(float,int)):
                    self.constant(socket,value)
                else:
                    self.bind(socket,value)
            return m.outputs[0]
        components=self.node("SeparateXYZ","Spindle XY",-1950,-1490)
        self.bind(components.inputs[0],axis)
        x,y=components.outputs["X"],components.outputs["Y"]
        xx=scalar("Distance X","MULTIPLY",-1710,-2150,x,x)
        denom=scalar("Safe centre","MAXIMUM",-1710,-2400,squared,1.e-9)
        cross=scalar("Axis ratio","DIVIDE",-1470,-2160,xx,denom)
        w=self.node("MapRange","Sector blend",-1210,-2180,interpolation_type="SMOOTHSTEP",clamp=True)
        self.bind(w.inputs["Value"],cross)
        for k,value in [("From Min",.158),("From Max",.842),("To Min",0.),("To Max",1.)]:
            self.constant(w.inputs[k],value)
        self.sector=w.outputs[0]
        def chart(key,row,tangent,across,pitch,drift):
            side=scalar(key+" side","SIGN",-1720,row,across)
            span=scalar(key+" tangent","MULTIPLY",-1490,row,tangent,side)
            offset=scalar(key+" shift","MULTIPLY",-1490,row-228,across,drift)
            u=scalar(key+" U","MULTIPLY_ADD",-1260,row,span,pitch,offset)
            point=self.node("CombineXYZ",key+" offset",-1020,row)
            self.bind(point.inputs["X"],u)
            placed=self.node("VectorMath",key+" sample",-800,row,operation="ADD")
            self.bind(placed.inputs[0],self.vector)
            self.bind(placed.inputs[1],point.outputs[0])
            return placed.outputs[0]
        first=chart("Across X",-1210,x,y,-sx,.26*sx)
        self.other=chart("Across Y",-1675,y,x,sx,.1664*sx)
        self.vector=first

    def tangent(self,straight):
        # Use the same axis on curved stock. On an axial flat the cross
        # vanishes, so fall back to the receiving surface's active U tangent.
        lathe=self.node("VectorMath","Axial tangent",565,1410,operation="CROSS_PRODUCT")
        self.constant(lathe.inputs[0],(0.,0.,1.))
        self.bind(lathe.inputs[1],self.surface)
        norm=self.node("VectorMath","Axis support",776,1410,operation="LENGTH")
        self.bind(norm.inputs[0],lathe.outputs[0])
        use=self.node("Math","Curved stock",989,1410,operation="GREATER_THAN")
        self.bind(use.inputs[0],norm.outputs["Value"])
        self.constant(use.inputs[1],.0005)
        switch=self.node("Math","Enable turning",1182,1410,operation="MULTIPLY")
        self.bind(switch.inputs[0],use.outputs[0])
        self.bind(switch.inputs[1],self.enabled)
        world=self.node("VectorTransform","Axis world",1000,1120,vector_type="VECTOR",
                        convert_from="OBJECT",convert_to="WORLD")
        self.bind(world.inputs["Vector"],self.tool_u if self.guided else lathe.outputs[0])
        mix=self.node("MixRGB","Axial or UV",1410,1460,blend_type="MIX",use_clamp=False,use_alpha=False)
        self.bind(mix.inputs[0],switch.outputs[0])
        self.bind(mix.inputs[1],straight)
        self.bind(mix.inputs[2],world.outputs[0])
        direction=self.node("VectorMath","Axial unit",1640,1450,operation="NORMALIZE")
        self.bind(direction.inputs[0],mix.outputs[0])
        return direction.outputs[0]

    def node(self,kind,name,x,y,**fields):
        label=PREFIX+name
        typename="ShaderNode"+kind
        if self.verify:
            n=self.tree.nodes.get(label)
            require(n and n.bl_idname==typename and not n.mute, "missing projection node "+label)
            for k,v in fields.items():
                require(getattr(n,k)==v,"invalid projection attribute "+label+"."+k)
        else:
            n=self.tree.nodes.new(typename)
            n.name=n.label=label
            n.location=(x-2100,y)
            if kind=="Value":
                n.width=225
                n.use_custom_color=True
                n.color=(.08,.37,.34)
            for k,v in fields.items():
                setattr(n,k,v)
        self.nodes.add(n)
        return n

    def bind(self, target, source):
        if self.verify:
            self.verify(target,source)
        else:
            self.tree.links.new(source,target)

    def constant(self,pin,value):
        if self.verify:
            require(np.allclose(pin.default_value,value,rtol=1e-6,atol=1e-7),"projection value mismatch")
        else:
            pin.default_value=value

    def sample(self,key):
        if key not in self.samples:
            src=self.tree.nodes[key]
            n=self.node("TexImage",key,-350 if not self.dual else -940,src.location.y,image=src.image,
                        projection="FLAT",extension="REPEAT",interpolation="Linear")
            self.bind(n.inputs[0],self.vector)
            self.samples[key]=n.outputs[0]
            if self.dual:
                other=self.node("TexImage","Cross "+key,-644,src.location.y,image=src.image,
                                projection="FLAT",extension="REPEAT",interpolation="Linear")
                self.bind(other.inputs[0],self.other)
                combine=self.node("MixRGB","Sector "+key,-350,src.location.y,
                                  blend_type="MIX",use_clamp=False,use_alpha=False)
                self.bind(combine.inputs[0],self.sector)
                self.bind(combine.inputs[1],n.outputs[0])
                self.bind(combine.inputs[2],other.outputs[0])
                self.samples[key]=combine.outputs[0]
        return self.samples[key]

    def mix(self,name,x,y,side,end):
        if self.priority:
            self.relief_weight()
        m=self.node("MixRGB",name,x,y,blend_type="MIX",use_clamp=False,use_alpha=False)
        self.bind(m.inputs[0],self.weight)
        self.bind(m.inputs[1],side)
        self.bind(m.inputs[2],end)
        return m.outputs[0]

    def relief_weight(self):
        """One height-aware weight for every channel. The end points stay exact."""
        k=self.priority
        self.priority=0.
        diff=self.node("Math","Relief difference",18,490,operation="SUBTRACT")
        self.bind(diff.inputs[0],self.sample("displacement"))
        self.bind(diff.inputs[1],self.tree.nodes["displacement"].outputs[0])
        centred=self.node("Math","Side to end",320,590,operation="MULTIPLY_ADD")
        self.bind(centred.inputs[0],self.weight)
        self.constant(centred.inputs[1],2.)
        self.constant(centred.inputs[2],-1.)
        gate=self.node("Math","Prefer high layer",554,565,operation="MULTIPLY_ADD")
        self.bind(gate.inputs[0],diff.outputs[0])
        self.constant(gate.inputs[1],k)
        self.bind(gate.inputs[2],centred.outputs[0])
        ramp=self.node("MapRange","Height transition",773,625,interpolation_type="SMOOTHSTEP",clamp=True)
        self.bind(ramp.inputs["Value"],gate.outputs[0])
        for socket,value in [("From Min",k-1.),("From Max",1.-k),("To Min",0.),("To Max",1.)]:
            self.constant(ramp.inputs[socket],value)
        self.weight=ramp.outputs[0]

    def channel(self,key):
        self.index+=1
        end=self.sample(key)
        if self.turned and key=="anisotropy":
            fade=self.node("Math","Anisotropy on the axis",-100,self.tree.nodes[key].location.y,operation="MULTIPLY")
            self.bind(fade.inputs[0],end)
            self.bind(fade.inputs[1],self.coherence)
            end=fade.outputs[0]
        return self.mix("Blend "+key,120,self.tree.nodes[key].location.y,self.tree.nodes[key].outputs[0],end)

    def normal(self,key,pin,gain,side):
        # Reorient the additional XY slope in object space. Do not carry the
        # polar singularity of the side's UV tangents onto the planar patch.
        y=1910 if pin=="Normal" else 2620
        # Decode in object space. Preserve Z so steep relief does not collapse
        # towards a 45-degree slope. Uniform object scale must not amplify XY.
        decoded=self.node("VectorMath",pin+" decode",10,y,operation="MULTIPLY_ADD")
        self.bind(decoded.inputs[0],self.sample(key))
        factor,bias=normal_affine(gain)
        self.constant(decoded.inputs[1],factor)
        self.constant(decoded.inputs[2],bias)
        split=self.node("SeparateXYZ",pin+" Z",228,y-330)
        self.bind(split.inputs[0],decoded.outputs[0])
        if self.turned:
            first=self.node("VectorMath",pin+" tool U",-230,y,operation="SCALE")
            self.bind(first.inputs[0],self.tool_u)
            self.bind(first.inputs["Scale"],split.outputs["X"])
            second=self.node("VectorMath",pin+" tool V",-230,y-274,operation="SCALE")
            self.bind(second.inputs[0],self.tool_minus_v)
            self.bind(second.inputs["Scale"],split.outputs["Y"])
            xy=self.node("VectorMath",pin+" XY",226,y,operation="SUBTRACT")
            self.bind(xy.inputs[0],first.outputs[0])
            self.bind(xy.inputs[1],second.outputs[0])
        else:
            xy=self.node("VectorMath",pin+" XY",226,y,operation="MULTIPLY")
            self.bind(xy.inputs[0],decoded.outputs[0])
            self.constant(xy.inputs[1],(1.,1.,0.))
        forward=self.node("Math",pin+" forward",433,y-332,operation="MAXIMUM")
        self.bind(forward.inputs[0],split.outputs["Z"])
        self.constant(forward.inputs[1],.001)
        height=self.node("VectorMath",pin+" vertical",645,y-335,operation="SCALE")
        self.bind(height.inputs[0],self.reference)
        self.bind(height.inputs["Scale"],forward.outputs[0])
        along=self.node("VectorMath",pin+" parallel",440,y,operation="PROJECT")
        self.bind(along.inputs[0],xy.outputs[0])
        self.bind(along.inputs[1],self.reference)
        perp=self.node("VectorMath",pin+" detail",645,y,operation="SUBTRACT")
        self.bind(perp.inputs[0],xy.outputs[0])
        self.bind(perp.inputs[1],along.outputs[0])
        plus=self.node("VectorMath",pin+" compose",852,y,operation="ADD")
        self.bind(plus.inputs[0],height.outputs[0])
        self.bind(plus.inputs[1],perp.outputs[0])
        world=self.node("VectorTransform",pin+" world",1060,y,vector_type="NORMAL",
                        convert_from="OBJECT",convert_to="WORLD")
        self.bind(world.inputs["Vector"],plus.outputs[0])
        mix=self.mix(pin+" blend",1270,y,side,world.outputs[0])
        out=self.node("VectorMath",pin+" unit",1475,y,operation="NORMALIZE")
        self.bind(out.inputs[0],mix)
        return self._core_normal(pin,gain,out.outputs[0]) if self.core else out.outputs[0]

    def _prepare_core(self):
        """Read a complete direction once on the almost planar end centre.

        The outer patch still follows the actual displaced receiver. In the
        small centre its interpolated frame can be ill-conditioned. Use the
        full normal instead of adding it to displacement a second time.
        """
        xy=self.node("VectorMath","Core offset",-2080,3580,operation="MULTIPLY_ADD")
        self.bind(xy.inputs[0],self.generated)
        self.constant(xy.inputs[1],(1.,1.,0.))
        self.constant(xy.inputs[2],(-.5,-.5,0.))
        radius=self.node("VectorMath","Core radius",-1840,3580,operation="LENGTH")
        self.bind(radius.inputs[0],xy.outputs[0])
        ramp=self.node("MapRange","Core amount",-1610,3580,interpolation_type="SMOOTHSTEP",clamp=True)
        self.bind(ramp.inputs["Value"],radius.outputs["Value"])
        for k,v in zip(("From Min","From Max","To Min","To Max"),(*self.core,1.,0.)):
            self.constant(ramp.inputs[k],v)
        amount=self.node("Math","Core weight",-1400,3590,operation="MULTIPLY")
        self.bind(amount.inputs[0],self.weight)
        self.bind(amount.inputs[1],ramp.outputs[0])
        self.core_weight=amount.outputs[0]
        direction=self.node("Math","Core sign",-1550,3190,operation="SIGN")
        self.bind(direction.inputs[0],self.z)
        self.core_sign=direction.outputs[0]
        face=self.node("CombineXYZ","Core face",-1260,3170)
        self.constant(face.inputs["X"],1.)
        self.constant(face.inputs["Y"],1.)
        self.bind(face.inputs["Z"],self.core_sign)
        self.core_full=self._core_direction("normal","Core",3520,face.outputs[0])
        self.core_coat=(self._core_direction("coat_normal_full","Coat core",5800,face.outputs[0])
                        if self.separate_core else self.core_full)
        self.core_macro=None

    def _core_direction(self,key,label,y,face):
        # Keep the legacy shared graph identical. An independent glaze needs
        # its own full direction even where the UV tangents are degenerate.
        dec=self.node("VectorMath",label+" decode",-1100,y,operation="MULTIPLY_ADD")
        self.bind(dec.inputs[0],self.sample(key))
        self.constant(dec.inputs[1],(2.,2.,2.))
        self.constant(dec.inputs[2],(-1.,-1.,-1.))
        both=self.node("VectorMath",label+" handedness",-855,y,operation="MULTIPLY")
        self.bind(both.inputs[0],dec.outputs[0])
        self.bind(both.inputs[1],face)
        full=self.node("VectorMath",label+" direction",-625,y,operation="NORMALIZE")
        self.bind(full.inputs[0],both.outputs[0])
        return full.outputs[0]

    def _core_slope(self):
        """Recover the macro direction at unit strength for a weaker coat."""
        w,h=self.texels
        macro=self.node("CombineXYZ","Core slope",100,4300)
        self.bind(macro.inputs[2],self.core_sign)
        for i,(dim,span) in enumerate(zip((w,h),self.period)):
            name="Core "+"UV"[i]
            position=[0.,0.,0.]
            position[i]=1./dim
            y=5280-1010*i
            samples=[]
            for j,(suffix,op) in enumerate(((" minus","SUBTRACT"),(" plus","ADD"))):
                shift=self.node("VectorMath",name+suffix,-1350,y-465*j,operation=op)
                self.bind(shift.inputs[0],self.vector)
                self.constant(shift.inputs[1],tuple(position))
                n=self.node("TexImage",name+suffix+" height",-1120,y-465*j,
                            image=self.tree.nodes["displacement"].image,
                            interpolation="Linear",extension="REPEAT",projection="FLAT")
                self.bind(n.inputs["Vector"],shift.outputs[0])
                samples.append(n.outputs["Color"])
            delta=self.node("Math",name+" delta",-740,y-80,operation="SUBTRACT")
            for j,socket in enumerate(samples):
                self.bind(delta.inputs[j],socket)
            slope=self.node("Math",name+" physical",-492,y-80,operation="MULTIPLY")
            self.bind(slope.inputs[0],delta.outputs[0])
            self.constant(slope.inputs[1],dim*self.amplitude/(2.*span))
            self.bind(macro.inputs[i],slope.outputs[0])
        n=self.node("VectorMath","Core slope unit",315,4300,operation="NORMALIZE")
        self.bind(n.inputs[0],macro.outputs[0])
        self.core_macro=n.outputs[0]

    def _core_normal(self,pin,gain,original):
        if not hasattr(self,"core_full"):
            self._prepare_core()
        y=3190 if pin=="Normal" else 3740
        direct=self.core_coat if pin=="Coat Normal" else self.core_full
        if gain!=1.:
            if self.core_macro is None:
                self._core_slope()
            gain_node=self.node("MixRGB",pin+" core strength",580,y,blend_type="MIX",
                                use_clamp=False,use_alpha=False)
            self.constant(gain_node.inputs[0],gain)
            self.bind(gain_node.inputs[1],self.core_macro)
            self.bind(gain_node.inputs[2],direct)
            direct=gain_node.outputs[0]
        transform=self.node("VectorTransform",pin+" core world",824,y,vector_type="NORMAL",
                            convert_from="OBJECT",convert_to="WORLD")
        self.bind(transform.inputs["Vector"],direct)
        mix=self.node("MixRGB",pin+" core blend",1080,y,blend_type="MIX",use_clamp=False,use_alpha=False)
        self.bind(mix.inputs[0],self.core_weight)
        self.bind(mix.inputs[1],original)
        self.bind(mix.inputs[2],transform.outputs["Vector"])
        unit=self.node("VectorMath",pin+" core result",1310,y,operation="NORMALIZE")
        self.bind(unit.inputs[0],mix.outputs[0])
        return unit.outputs[0]
