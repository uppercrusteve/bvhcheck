# 示例文件说明

`synthetic_reach.bvh` 是 **为 bvhcheck 从零构造的合成数据**，仅用于演示与回归测试。

- **不是真实动捕**：不来自任何演员、志愿者、公开数据集、客户端或录制设备。
- 骨架名称统一带 `Synthetic_` 前缀；36 帧数据全部由若干正弦/余弦曲线按解析公式生成并四舍五入到 4 位小数。
- 数值没有物理单位含义，也不代表任何真实人体比例、姿态、动作质量或医学结论。
- 它唯一想表达的是：一个包含多层 JOINT、End Site、ROOT 六通道、30 FPS 头与 36 行数据的文本 BVH，在 bvhcheck 默认设置下应得到零发现、退出码 0 的通过结果。

运行：

```bash
python -m bvhcheck examples/synthetic_reach.bvh
python -m bvhcheck examples/synthetic_reach.bvh --json
```
