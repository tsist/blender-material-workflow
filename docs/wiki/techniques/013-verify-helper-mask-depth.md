# 验证辅助遮罩的实际位深

<!-- wiki-index: {"id":"MW-013","title":"验证辅助遮罩的实际位深","stage":"bake","material":"喷漆金属","effect":"层遮罩量化和阈值跳变","channel":"Edge、Cavity、Roughness","symptom":"16 位导出后遮罩仍有阶梯或跳变","evidence":"independent","applies":"Blender 5.3.0；材质 PR #3 0f39fcf 加隔离实验补丁；Cycles CPU"} -->

## 任务

找出精度是丢在烘焙缓冲、PNG 写盘还是下游采样。最终 PBR 贴图写成 16 位，不会补回辅助图已丢掉的精度。

## 输入

同一白模、UV、配方、尺寸、采样和扩边。准备现有 8 位路线与原生浮点缓冲、16 位 PNG 路线。记录 Blender 构建号和实际目标镜头。

## 执行

1. 重烘两档辅助图。按 PNG 的 IHDR 看每通道位深，按 Non-Color 重载，比对磁盘值和烘焙缓冲。读取 16 位像素时避免先转 RGB8。
2. 检查 16 位图是否仍只在 8 位网格上取值：8 位整数放到 16 位是乘 257。超出该网格说明保住了额外数值；同画像素重新另存 16 位不算重烘。
3. 比较程序层阈值附近、最终粗糙度和目标镜头。同机位看柔光与掠射光，放大图集仅用于定位。没有镜头收益时，保留 8 位工作档；必要时只升级受影响的辅助图。

## 通过条件

输入指纹一致，PNG 的位深和数值对得上，16 位磁盘重读与浮点缓冲最大误差不超过一个 16 位码值。画质升级另用目标镜头证明，不能用更多码值代替。

## 失败处理

缓冲已是 8 位重烘；重载数值偏移先查 Non-Color、写盘变换和抖动；同设置仍有较大随机差异先锁采样。硬切遮罩翻转多时，先检查临界输入与过渡宽度，再决定是否值得升位深。PNG 位深、采样噪点、UV 边距和贴图分辨率分别控制。

## 证据

[双工具箱原生对照、命令和截图](../labs/helper-mask-depth-native.md)。[PNG 规范](https://www.w3.org/TR/png-3/)定义容器位深；[Blender PNG 支持](https://docs.blender.org/manual/en/5.1/files/media/image_formats.html)与[Adobe 纹理集设置](https://experienceleague.adobe.com/en/docs/substance-3d-painter/using/interface/texture-set/texture-set-settings)分别说明格式能力与原始数据通道。 [下一步：追踪真实的窄阈值与接缝](014-trace-narrow-mask-remap.md)。

### 预览缓存：检查恒值页与变化页的边界

**固定源码＋独立数学复现，2026-12-08。** TextureCraft v0.7.1 的[缓存页宽](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/render/src/gpu_composite/below_cache.rs#L15)为 128；[按通道选择允许的编码](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/render/src/gpu_composite/below_cache/page_storage.rs#L38-L49)时，Roughness 和 Metallic 可用 UNORM8。[页着色器](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/render/src/shaders/material_cache_storage.wgsl#L89-L119)保留完全相同的恒值页原值；对 0–1 内的变化页按通道选 UNORM8 或 UNORM16。[原测试](https://github.com/storytold/texturecraft/blob/f245cab2aa6789dc4fa0f0dc7d236ef9b1b68261/crates/render/src/gpu_composite/below_cache/page_storage.rs#L156-L183)对 Roughness 和 Metallic 容许约半个 8 位码值误差。这里核对的是编辑缓存编码，不是最终导出的 PNG 位深。

取左右两个 128×128 页，让两侧缝口原值都为 0.5009，仅把右页最远像素改成 0.5010。独立算例使用 0.5015 作检测阈值，源值均未跨过它。按源规则模拟读回：

| 页编码 | 缝左／缝右 | 是否出现阈值侧差 |
| --- | --- | --- |
| 两页恒值 | 0.500900／0.500900 | 否 |
| Roughness：恒值／UNORM8 | 0.500900／0.501961 | 是；相差约 0.001061，仍在半码值容差内 |
| AO：恒值／UNORM16 | 0.500900／0.500893 | 否 |
| 两页均变化，均为 UNORM8 | 0.501961／0.501961 | 两侧无接缝差，但与原值都跨到了阈值另一边 |

```js
const n=128, d=Math.fround(0.5009), p2=Math.fround(0.5010), threshold=0.5015;
const constant=new Float32Array(n*n).fill(d);
const varying=constant.slice(); varying[n*n-1]=p2;
function page(sample, allow8) {
  let lo=Infinity, hi=-Infinity;
  for(const v of sample){ lo=Math.min(lo,v); hi=Math.max(hi,v); }
  const cap=lo===hi?null:allow8?255:65535;
  return {route:cap??"constant",data:Float32Array.from(sample,v=>cap?Math.round(v*cap)/cap:v)};
}
const cases=[
 ["constant both",page(constant,true),page(constant,true),false,0],
 ["roughness",page(constant,true),page(varying,true),true,0.001061],
 ["AO",page(constant,false),page(varying,false),false,0.0000079],
 ["varying both",page(varying,true),page(varying,true),false,0]
];
for(const [name,l,r,flip,max] of cases){
  const a=l.data[n-1], b=r.data[0], delta=Math.abs(b-a);
  if((Math.min(a,b)<threshold && Math.max(a,b)>=threshold)!==flip || delta>max)
    throw Error(name+" mismatch "+delta);
  console.log(name,l.route,r.route,a,b,delta,flip);
}
if(constant[n-1]!==varying[0])throw Error("source boundary differs");
if((d>=threshold) || (p2>=threshold))throw Error("source threshold unexpectedly crossed");
```

**自研验收。** 冻结输入，分别比较缓存命中、关闭缓存全量算、实际导出的数据；至少查页边、恒值区和窄阈值区域。允许预览近似时也要明确误差范围；若后续层用它做硬判定或生成正式贴图，则按最终结果验证，不能只凭半码值容差放行。本次没有运行 TextureCraft、Blender 或 GPU，不能据此声称上游已经出现可见接缝、导出错误或项目已有同样路径。
