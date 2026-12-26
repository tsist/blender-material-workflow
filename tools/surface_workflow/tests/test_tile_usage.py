"""The standalone panel must explain the actual v1 maps without depending on bpy or a worker."""
from copy import deepcopy
from unittest import TestCase

from ..tiling.usage import _instructions, finish_usage


class TestUsage(TestCase):
    def setUp(self):
        self.recipe=dict(size_m=[.48,.24],params={},
                         maps={k:dict(path="never-include-private-names.png")
                               for k in ("base_color","roughness","metallic","normal")})

    def test_finish_flat(self):
        before=deepcopy(self.recipe)
        text=finish_usage(self.recipe,"abc"*20)
        self.assertEqual(self.recipe,before)
        for phrase in ("abc"*20,"image.pack()", "image.packed_file.data","Non-Color",
                       "normal.png → Tangent Normal Map","不再乘原倍率","0.48 × 0.24"):
            self.assertIn(phrase,text)
        for phrase in ("never-include-private-names", "detail_normal.png", "→ Coat Normal", "displacement.png →"):
            self.assertNotIn(phrase,text)

    def test_relief_and_coat(self):
        self.recipe.update(relief=dict(scale_m=.03,zero=.35,units_per_metre=2),
                           params=dict(coat_normal_strength=.265,ior=1.435,coat_ior=1.531))
        self.recipe["maps"].update(displacement={},detail_normal={})
        text=finish_usage(self.recipe,"abc")
        self.assertEqual(text.count("detail_normal.png → Tangent Normal Map"),2)
        for phrase in ("强度 0.265 → Coat Normal","IOR = 1.435","Coat IOR = 1.531",
                       "中点 0.35，缩放 0.06","关闭 displacement.png","改接完整 normal.png"):
            self.assertIn(phrase,text)

    def test_independent_coat_and_legacy_bake(self):
        self.recipe["maps"].update(coat_normal={},ao={})
        text=_instructions(self.recipe,dict(subdivision=3))
        self.assertIn("coat_normal.png → Tangent Normal Map，强度 1 → Coat Normal",text)
        self.assertIn("image.pack()",text)
        self.assertIn("AO 供",text)
        self.assertNotIn("当前倍率已写入",text)
        self.assertIn("渲染级别 3",text)
