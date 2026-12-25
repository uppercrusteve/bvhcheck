# bvhcheck

[![CI](https://github.com/uppercrusteve/bvhcheck/actions/workflows/ci.yml/badge.svg)](https://github.com/uppercrusteve/bvhcheck/actions/workflows/ci.yml)

> **English TLDR:** bvhcheck is a zero-dependency Python 3.10+ CLI/library that parses text Biovision Hierarchy (`.bvh`) files and runs deterministic, offline pre-import health checks on skeleton structure, channel layout, motion headers, row widths and finite numeric data. It reports joint/end-site/channel counts, frames, duration, FPS, root-translation ranges and the largest single-frame root step, in Chinese text or JSON. It does not retarget, edit, render, diagnose or judge motion quality. Every bundled example is synthetic, not real motion capture.

## 做什么

`bvhcheck` 面向**把 BVH 动捕资产导入 Blender / Unity 等工具之前**的质量校验场景：先把“结构是否完整、通道与数据是否对得上、有没有 NaN/Inf、根节点位移是否出现可疑突跳”查清楚，再决定是否导入。它是纯文本、只读、确定性的离线工具，不联网、不写入或修改输入的 `.bvh`。

一次体检覆盖：

1. **骨架结构**：`HIERARCHY`、`ROOT` 唯一性、`JOINT` / `End Site` 层级、花括号配对、每个节点的 `OFFSET`（恰好 3 个有限数值）与 `CHANNELS`。
2. **通道声明**：`CHANNELS` 数量为非负整数、声明数等于列出的名称数、名称仅限 `Xposition` / `Yposition` / `Zposition` / `Xrotation` / `Yrotation` / `Zrotation`，并检查重复通道。
3. **MOTION 头与数据**：`Frames` 非负整数、`Frame Time` 有限正数、数据行数等于 `Frames`、每行数值个数等于总通道数、所有数值合法且有限（拒绝 `NaN`、`inf` 与溢出为无穷的写法）。
4. **摘要**：JOINT（含 ROOT）数量、End Site 数量、通道总数、声明帧数与实际数据行数、Frame Time、FPS、按声明帧数计算的时长、root 各位置轴 min/max、最大单帧 root 位移（步长）及其到达帧号。
5. **发现 findings**：结构/数据错误（high）、影响导入或需复核的警告（medium）、提示性建议（low）。root 位移突跳只按可调阈值做**启发式提示**，不是对动作好坏的判断。
6. **输出**：默认中文文本报告；`--json` 输出稳定 schema 的 UTF-8 JSON。

**它不是**：动捕修复器、动作重定向器、骨骼重定向/编辑/渲染工具、动作相似度或质量评分器、医学/生物力学/人体测量评估工具、与 Blender 或 Unity 的导入器集成、对任意厂商方言的完整 BVH 标准认证器。

## 怎么跑

要求 Python 3.10 及以上；**运行时零第三方依赖**，不需要安装即可在仓库根目录运行：

```bash
python -m bvhcheck examples/synthetic_reach.bvh
python -m bvhcheck examples/synthetic_reach.bvh --json
python -m bvhcheck examples/synthetic_reach.bvh --max-root-step 2.0
python -m bvhcheck examples/synthetic_reach.bvh --no-root-step-check
python -m bvhcheck --version
```

可选安装一个 `bvhcheck` 命令（构建依赖 setuptools；包本身无运行时依赖）：

```bash
python -m pip install -e .
bvhcheck examples/synthetic_reach.bvh --json
```

命令行参数：

| 参数 | 含义 |
| --- | --- |
| `FILE` | 待检查的 `.bvh` 文本文件，按 UTF-8 解码（可带 BOM） |
| `--json` | 输出 JSON 而非中文文本报告 |
| `--max-root-step VALUE` | root 相邻帧位移的启发式提示阈值，默认 `25.0`；单位沿用文件本身；`0` 表示任何非零步长都提示 |
| `--no-root-step-check` | 关闭阈值提示；摘要中仍统计最大步长 |
| `--version` | 打印 `bvhcheck 0.1.0` |

退出码：

| 退出码 | 条件 |
| --- | --- |
| `0` | 通过：没有 high 或 medium finding（可以有 low 提示） |
| `1` | 未通过：存在至少一个 high 或 medium finding（包括 `ZERO_FRAMES` 与超过阈值的 root 步长提示） |
| `2` | 文件不存在/不可读/不是有效 UTF-8、或参数非法（如负阈值、`nan`、非数字） |

示例输出（对合成的 `examples/synthetic_reach.bvh`，节选）：

```text
bvhcheck 0.1.0 · BVH 导入前体检
结论: 通过（无 high/medium 发现）；退出码 0

摘要
  ROOT 名称: Synthetic_Hips
  JOINT（含 ROOT）: 8    End Site: 3    通道总数: 27
  帧: 声明 36，数据行 36    Frame Time: 0.0333333 s    FPS: 30.000    时长: 1.200 s
  Root 平移轴: X, Y, Z
  Root 各轴范围: X [-1.9994, 1.9957]；Y [-0.5994, 0.5994]；Z [-0.4995, 0.4995]
  Root 最大单帧位移（步长）: 0.42351（到达第 36 帧）
  Root 步长阈值: 25（启发式；仅当最大步长严格大于阈值时提示）

发现（high=0，medium=0，low=0）
  无
```

把阈值收紧即可看到启发式提示与退出码 1：

```bash
python -m bvhcheck examples/synthetic_reach.bvh --max-root-step 0.1
```

> **示例数据诚实声明**：`examples/synthetic_reach.bvh` 是为本工具原创编写的**合成数据**，由正弦/余弦曲线生成，**不是真实动捕**，不来自任何真实人物或数据集；详见 [`examples/README.md`](examples/README.md)。

运行测试（零测试依赖，仅标准库 `unittest`，共 45 个用例）：

```bash
python -m unittest discover -s tests -v
```

## 检查项与发现代码

严重级别：`high` = 结构或数据完整性错误；`medium` = 影响“可作为动画导入”的警告或启发式突跳提示；`low` = 仅提示、不影响退出码。

| 范围 | 检查内容 | finding code（默认级别） |
| --- | --- | --- |
| 文件/顶层 | 空文件或仅空白 | `EMPTY_FILE` (high) |
| 顶层结构 | 应以 `HIERARCHY` 开头（可容错继续解析） | `MISSING_HIERARCHY` (high) |
| ROOT | 至少一个可用 ROOT；仅允许一个 ROOT | `MISSING_ROOT`、`MULTIPLE_ROOTS` (high) |
| 节点 | ROOT/JOINT 缺少名称；嵌套 ROOT；块内未知/错位标记 | `MISSING_NODE_NAME`、`UNEXPECTED_ROOT`、`UNEXPECTED_TOKEN` (high) |
| 花括号 | 缺少左花括号、未闭合、顶层多余右括号、块内多余左括号 | `MISSING_OPEN_BRACE`、`UNCLOSED_BRACE`、`UNEXPECTED_CLOSE_BRACE`、`UNEXPECTED_OPEN_BRACE` (high) |
| OFFSET | 需要恰好 3 个合法有限数值；缺失或重复 | `BAD_OFFSET`、`MISSING_OFFSET`、`DUPLICATE_OFFSET` (high) |
| CHANNELS | 缺失、数量非整数、声明数与名称数不符、未知/重复名称、重复声明 | `MISSING_CHANNELS`、`BAD_CHANNELS`、`CHANNEL_COUNT_MISMATCH`、`UNKNOWN_CHANNEL`、`DUPLICATE_CHANNEL`、`DUPLICATE_CHANNELS` (high) |
| End Site | 不允许声明 CHANNELS；缺 OFFSET 同样报错 | `CHANNELS_ON_END_SITE`、`MISSING_OFFSET` (high) |
| MOTION | 缺少 `MOTION` 段、缺少 `Frames:` / `Frame Time:` 头 | `MISSING_MOTION`、`MISSING_FRAMES_HEADER`、`MISSING_FRAME_TIME` (high) |
| 头数值 | `Frames` 必须非负整数；`Frame Time` 必须有限且大于 0 | `BAD_FRAMES`、`BAD_FRAME_TIME` (high) |
| 行/列 | 数据行数必须等于 `Frames`；每行值个数必须等于总通道数 | `ROW_COUNT_MISMATCH`、`COLUMN_COUNT_MISMATCH` (high) |
| 数据值 | 每个值须为合法十进制/科学计数法数值且有限 | `NON_FINITE_VALUE`、`BAD_DATA_VALUE` (high) |
| 空动作 | `Frames: 0`：结构可读，但没有可播放动作帧 | `ZERO_FRAMES` (medium) |
| root 步长 | 最大相邻帧位移严格大于可调阈值（默认 25.0，启发式） | `ROOT_STEP_EXCEEDS_THRESHOLD` (medium) |
| root 平移缺失/不完整 | 根节点没有位置通道，或只声明了部分位置轴 | `ROOT_NO_TRANSLATION`、`ROOT_TRANSLATION_PARTIAL` (low) |
| 极端数值 | root 相邻帧差值平方/欧氏距离溢出为无穷（如 `1e308` 量级） | `ROOT_STEP_OVERFLOW` (high) |

明确**不算错误**的情况：

- **End Site 的可选标签重复或从未被引用**：`End Site` 后可跟一个可选名称标签（如 `End Site Tip`），重复与“未使用”都不产生 finding，也不需要任何引用表。
- **根节点只有旋转通道、没有位置通道**：合法，只给 `ROOT_NO_TRANSLATION`（low），退出码仍为 0。
- **只有一个数据行、没有相邻帧**：`max_step` 为 `null`，不产生步长提示。
- **`CHANNELS 0`**：显式声明 0 个通道本身合法；若根节点因此没有位置通道，只给 low 提示。
- **非根关节带位置通道**：解析器按声明列名计数，不强制位置通道只能出现在 ROOT。

容错说明：解析器在发现错误后尽量继续，因此一个坏文件可能同时报告多条相关 finding。若 `CHANNELS` 的数量/声明本身不可靠（`BAD_CHANNELS`、`CHANNEL_COUNT_MISMATCH`、`MISSING_CHANNELS`、`DUPLICATE_CHANNELS`），列映射无法确定，此时跳过“每行列数”比较，但仍检查数值合法性与总行数，避免产生大量误导性的列数报错。

## 格式与阈值

### 支持的文本形态

- 只接受 UTF-8 文本（解码时可带 BOM）；UTF-16、二进制或非文本内容按读取/解码错误处理，CLI 退出码 2。
- 输入中的 `CRLF`、`CR`、`LF` 换行以及制表符、多空格、行首行尾空白均可解析；BOM 与空白规范化只发生在内存中，不改写原文件。
- 关键字（`HIERARCHY`、`ROOT`、`JOINT`、`End Site`、`OFFSET`、`CHANNELS`、`MOTION`、`Frames:`、`Frame Time:`）大小写不敏感；`End Site` 之间允许多个空白；`Frames :`、`Frame Time :` 冒号前后允许空白。
- 六个通道名区分大小写，必须是 `Xposition`、`Yposition`、`Zposition`、`Xrotation`、`Yrotation`、`Zrotation`。每行通道按各节点 `CHANNELS` 中列出的顺序拼接；root 位置轴按名称识别，不要求它们排在固定列位。
- 允许花括号与关键字/名称在不同行或同一行（按记号解析，不依赖缩进）。节点名取关键字之后、`{` 之前的非保留词元（可含空格）；`End Site` 后可选标签同理。
- MOTION 数据区为 `MOTION` 行之后的内容：忽略纯空白行；每个非空行视为一行数据。`MOTION` 头之后按顺序期待 `Frames:` 与 `Frame Time:` 两行。不支持 `#` / `//` 注释、行内注释、尾随注释或额外自定义头，这类内容会被当作未知结构或数据行报告。
- 数字接受十进制与科学计数法（如 `-1.5`、`.5`、`1.`、`+2e-3`）；拒绝 `NaN`、`nan`、`inf`、`-Infinity` 等非有限写法，以及溢出为无穷的数值、下划线分隔（`1_000`）和任意非数值文本。

### 摘要口径

- `joints`：ROOT 与所有 JOINT 的总数（**包含 root**）；`end_sites`：End Site 总数。
- `channels`：所选 ROOT 树中所有 ROOT/JOINT 的 `CHANNELS` 实际列出的名称总数。合法文件中它与声明数之和一致。
- `frames`：`Frames:` 声明的帧数；头部非法/缺失时为 `null`。`data_rows`：MOTION 数据区实际非空行数（即使某行数值非法也计数，便于对照）。
- `fps = 1 / Frame Time`；`duration_seconds = Frames × Frame Time`（按**声明的**帧数计算；若帧数或 Frame Time 非法则为 `null`，若结果溢出也为 `null`）。
- root 各轴 `min` / `max`：只统计**列数正确且全部数值有限**的数据行；不完整/无效行不参与。`axes` 只列出 ROOT 实际声明的位置轴；缺失轴不出现在 `min` / `max` 中，也不代表其值为 0。
- `max_step`：相邻两条有效数据行之间，root 位置向量（仅已声明位置轴）的欧氏距离最大值；`max_step_at_frame` 是**后一帧**的 1 起始帧号（例如第 2 帧相对第 1 帧的位移记为到达第 2 帧）。并列最大值取最早出现的帧。若某行无效，则不会跨过它比较前后两行；有效且相邻的样本不足 2 个时为 `null`。

### root 位移阈值：只是启发式

- 默认阈值 **25.0**，单位完全沿用 BVH 文件自身的坐标单位（常见导出以厘米计，但该工具不做单位换算，也不假设一定是厘米）。
- 判定规则：`max_step > threshold` 才产生 `ROOT_STEP_EXCEEDS_THRESHOLD`（medium，退出码 1）；等于阈值不提示；阈值为 `0` 时任何非零步长都会提示。
- 调整：CLI 用 `--max-root-step VALUE`（非负有限数）或 `--no-root-step-check`；库用 `max_root_step=...`（`None` 关闭阈值提示，非法值抛 `ValueError`）。
- 为什么只是启发式：步长受帧率、单位、动作类型（跳跃、传送、剪辑拼接、相机空间切换）影响。它只说明“相邻帧 root 位置变化较大，值得结合单位和动作内容复核”，**不能单独证明**数据损坏、动作错误或任何医学/生物力学问题；本工具也不会因为旋转通道变化大或关节速度大而提示。

### JSON 输出

`--json` 或 `CheckResult.to_json()` 的顶层字段：

```json
{
  "file": "examples/synthetic_reach.bvh",
  "ok": true,
  "exit_code": 0,
  "settings": {"max_root_step": 25.0},
  "summary": {
    "joints": 8,
    "end_sites": 3,
    "channels": 27,
    "frames": 36,
    "data_rows": 36,
    "frame_time": 0.0333333,
    "fps": 30.000030000029998,
    "duration_seconds": 1.1999988000000001,
    "root_motion": {
      "root_name": "Synthetic_Hips",
      "axes": ["X", "Y", "Z"],
      "min": {"X": -1.9994, "Y": -0.5994, "Z": -0.4995},
      "max": {"X": 1.9957, "Y": 0.5994, "Z": 0.4995},
      "max_step": 0.4235101179428893,
      "max_step_at_frame": 36
    }
  },
  "findings": [],
  "counts": {"high": 0, "medium": 0, "low": 0}
}
```

有发现时，`findings` 中每个元素的字段形状如下（对应 `--max-root-step 3.9` 检查一段最大步长为 4.0 的三帧合成文本）：

```json
{
  "code": "ROOT_STEP_EXCEEDS_THRESHOLD",
  "severity": "medium",
  "message": "……中文说明……",
  "line": null,
  "details": {"max_step": 4.0, "threshold": 3.9, "frame": 3}
}
```

`line` 为规范化后的 1 起始物理行号（无对应行时为 `null`）；`details` 提供结构化上下文（如 `row`、`column`、`value`、`expected`、`actual`、`threshold`、`frame`）。`--json` 模式下文件读取/解码/参数错误走 stderr 与退出码 2，stdout 为空；不会输出半截 JSON。

## 作为库使用

```python
from bvhcheck import check_file, check_text

result = check_file("examples/synthetic_reach.bvh")          # 默认 max_root_step=25.0
print(result.ok, result.exit_code)                          # True 0
print(result.summary.joints, result.summary.channels)       # 8 27
print(result.summary.root_motion.max_step)                  # 0.42351...

strict = check_text(text, max_root_step=3.5)                # 文本输入；阈值可调
for finding in strict.findings:
    print(finding.severity, finding.code, finding.line, finding.details)

payload = result.to_dict()                                  # JSON 友好字典
print(result.to_json())                                     # UTF-8 JSON 字符串
print(result.render_text())                                 # 中文文本报告
```

- `check_text(text, *, max_root_step=25.0) -> CheckResult`：任何格式错误都进入 `findings`，不抛格式异常；仅当 `max_root_step` 非法（负数、非有限、非数值或 bool）时抛 `ValueError`（`None` 表示关闭阈值提示）。
- `check_file(path, *, max_root_step=25.0) -> CheckResult`：读取字节并以 UTF-8（可带 BOM）解码；文件读取错误抛 `OSError`，解码错误抛 `UnicodeDecodeError`，结果对象的 `file` 字段为传入路径的字符串形式。
- 公开对象：`CheckResult`、`Summary`、`RootMotion`、`Finding` 以及 `render_text` / `render_json`，均从 `bvhcheck` 顶层导出。结果为普通 dataclass，不持有文件句柄、不发起网络请求、不修改输入。

## 上游

- 来源仓库：[`Ajian-Motion/ajian-motion`](https://github.com/Ajian-Motion/ajian-motion)，上游许可 **MIT**。
- 当日候选雷达元数据（`scored.json` 快照）：B 档、score 48.7、★283、`new1d`（`createdDays: 1`、`pushedDays: 0`）；上游自述为 “Procedural human animation with editable gestures, pose reconstruction, an offline viewer and a Codex Skill.”。这只是雷达记录，本仓库未另行核验上游最新状态。
- 借用范围：**仅借用“人体动画资产导入前做质量校验”这一问题域**。`bvhcheck` 是独立实现的文本 BVH 体检工具，与上游的程序化动画、手势编辑、姿态重建、离线 viewer 或 Codex Skill 无集成、无调用、无派生关系。
- 未复制上游的任何代码、格式规范文本、提示词、文档、模型、示例资源或素材；详见 [`upstream.md`](upstream.md)。上游名称与许可记录仅用于来源致谢与边界说明，不表示上游对本项目背书。

## 许可

本项目以 **MIT License** 发布，版权归 `uppercrusteve`（2026）。完整条款见 [`LICENSE`](LICENSE)。你可以自由使用、修改、分发与再许可，但须保留版权声明与许可声明；软件按“原样”提供，不附带任何明示或默示担保。

## 原创

- `bvhcheck/` 下的词法记号流、层级递归下降解析、容错恢复、数值分类、汇总统计、启发式提示、中文报告与 JSON schema 均为本项目从零编写，只依赖 Python 标准库；没有引入任何第三方解析器、模板或格式化库。
- `tests/test_bvhcheck.py` 的 45 个 `unittest` 用例（含 `subTest` 参数化场景）覆盖最小合法 ROOT、多层 JOINT + End Site、BOM/CRLF/多空格、缺 MOTION、各类括号错误、坏 OFFSET、未知/重复通道、坏 Frame Time、负 Frames、行数多/少、列数多/少、NaN/Inf、root 位移阈值、空文件、JSON 与 CLI 退出码等。
- `examples/synthetic_reach.bvh` 由本项目按公开的解析公式现场生成的合成正弦/余弦曲线构成，**不是真实动捕**，不来自任何演员、数据集、客户端或设备；`Synthetic_` 前缀、随附的示例说明与测试都明确标注这一点。数值只有演示和回归意义，不代表真实骨骼比例或动作质量。
- 本工具只使用公开的文本 BVH 结构常识（`HIERARCHY` / `ROOT` / `JOINT` / `End Site` / `OFFSET` / `CHANNELS` / `MOTION` / `Frames` / `Frame Time` 等字段名与六个通道名），未搬运任何上游或其他项目的实现代码或规范正文。

## 诚实边界

- **不做动作理解**：不重定向、不插帧、不修复、不编辑、不渲染、不生成动作，也不评价动作自然度、风格、相似度或可用性。数值通过检查只代表结构和数据形态合格，不代表动作在艺术或物理上正确。
- **不做医学/人体测量评估**：不检查骨长比例、关节角度限制、生物力学合理性、疲劳/损伤风险或任何健康结论；`OFFSET` 只验证是 3 个有限数，root 位移只做统计与阈值提示。
- **不是完整 BVH 标准认证器**：只支持 UTF-8 文本与常见结构。部分 DCC/厂商的自定义扩展、注释、多 `MOTION` 块、二元/压缩格式、UTF-16 编码、非标准通道名、`Frames:`/`Frame Time:` 之外的头部写法不在支持范围，会被报为错误或解析失败；不保证与 Blender/Unity 的具体导入行为逐项一致，也没有在这两个软件里做端到端导入测试。
- **数值检查是语法与有限性层面**：不验证旋转单位（度/弧度）、角度范围、四元数、父子轴约定或左右手坐标系；不对旋转/其他关节做速度、突跳或平滑度检测。`ROOT_STEP_EXCEEDS_THRESHOLD` 与 `ROOT_NO_TRANSLATION` / `ROOT_TRANSLATION_PARTIAL` 都是文档化的启发式/提示，其中仅 medium 的阈值提示影响退出码。
- **口径限制**：时长按声明帧数 × Frame Time；不自动推断实际帧率、单位或丢帧原因。对各轴的 min/max 只基于有效且完整的数据行；不完整行不会进入 root 统计。不能解析的行/文件不会猜测修复。
- **示例是合成数据**：`examples/synthetic_reach.bvh` 不是真实动捕，不应当作动作数据集、训练语料或真实人体运动证据引用。
- **CI 徽章**：徽章指向预期发布位置 `github.com/uppercrusteve/bvhcheck` 的 GitHub Actions 工作流；在仓库实际推送并由 Actions 运行之前，徽章可能显示为不可用或未知，这不代表本地测试结果。本地验证以 `python -m unittest discover -s tests -v` 为准。

## 开发与 CI

```bash
python -m unittest discover -s tests -v
python -m bvhcheck examples/synthetic_reach.bvh --json
```

- 测试框架：标准库 `unittest`，零测试依赖；本地 45 个用例全部通过（Python 3.11 实测）。
- CI：[`.github/workflows/ci.yml`](.github/workflows/ci.yml) 在 Python 3.10、3.12、3.13 上运行完整单元测试、示例 CLI 冒烟与 `--version`；工作流权限仅 `contents: read`，设置 `timeout-minutes` 与 `concurrency`，无 secrets、无发布步骤。
