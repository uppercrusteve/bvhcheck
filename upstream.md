# 上游来源与借用边界记录

## 来源元数据（只读自当日候选雷达 `scored.json` 快照，2026-12-26）

| 字段 | 值 |
| --- | --- |
| fullName | `Ajian-Motion/ajian-motion` |
| URL | https://github.com/Ajian-Motion/ajian-motion |
| tier / score | B / 48.7 |
| reasons | `push<=3d`、`new`、`kw2`、`permissive`、`regrow89->283` |
| stars | 283 |
| license | `mit` |
| createdDays / pushedDays | 1 / 0（对应 reasons 中的 `new`、`push<=3d`） |
| language | HTML |
| description | Procedural human animation with editable gestures, pose reconstruction, an offline viewer and a Codex Skill. |

以上仅为本项目在候选雷达数据中的记录，未在本仓库构建时重新抓取或审计上游仓库内容；上游后续变化不代表本仓库派生其变更。slug `bvhcheck` 的命名与可用性由任务侧另行查重确认，与本上游元数据无关。

## 借用了什么

- **仅借用问题域**：人体动画资产在导入下游工具（如 Blender / Unity）之前，对骨架结构、通道声明、数据行与数值质量做“导入前体检”的需求。
- 借用的是抽象场景，不涉及上游的具体实现、算法、协议、词汇表、界面或品牌。

## 没有借用/复制什么

- 上游或其他第三方的源代码、脚本、库、解析器实现；
- 上游的格式规范正文、README/文档/提示词/Codex Skill 文本；
- 上游的模型、权重、贴图、渲染、示例 BVH 或其他任何资源、素材、数据集；
- 上游的仓库历史、测试或提交。

本仓库的 `bvhcheck` 代码、测试（45 个 `unittest` 用例）、中文文档与 `examples/synthetic_reach.bvh` 全部为从零原创编写。`examples/synthetic_reach.bvh` 是由正弦/余弦曲线生成的合成 fixture，**不是真实动捕**，也不来自上游或任何数据集。

## 许可与关系

- 上游许可：**MIT**（沿用自雷达元数据记录）。
- 本项目许可：**MIT**，版权归 `uppercrusteve`（2026），见 `LICENSE`。本项目不包含上游代码或素材，因此不受上游版权条款约束；此处记录上游名称与许可仅作出处致谢与依赖边界说明。
- 本项目与 `Ajian-Motion/ajian-motion` 及其维护者**没有隶属、合作、赞助或背书关系**，也不调用、不集成上游的程序化动画、姿态重建、离线 viewer 或 Codex Skill。
- 运行时不访问网络、不读取上游仓库、不下载任何第三方内容。
