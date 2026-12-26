"""中文文本报告与 JSON 渲染。"""

from __future__ import annotations

import json

from .model import CheckResult
from .version import __version__


def render_json(result: CheckResult, *, indent: int = 2) -> str:
    return json.dumps(
        result.to_dict(), ensure_ascii=False, indent=indent, allow_nan=False
    )


def render_text(result: CheckResult) -> str:
    summary = result.summary
    motion = summary.root_motion
    counts = result.counts()
    verdict = (
        "通过（无 high/medium 发现）"
        if result.ok
        else "未通过（存在 high/medium 发现）"
    )

    lines: list[str] = [
        f"bvhcheck {__version__} · BVH 导入前体检",
        f"文件: {result.file if result.file is not None else '<内存文本>'}",
        f"结论: {verdict}；退出码 {result.exit_code}",
        "",
        "摘要",
        f"  ROOT 名称: {motion.root_name if motion.root_name else '（无可用根节点）'}",
        f"  JOINT（含 ROOT）: {summary.joints}    End Site: {summary.end_sites}    通道总数: {summary.channels}",
    ]

    frames_text = "不可用" if summary.frames is None else str(summary.frames)
    frame_time_text = (
        "不可用" if summary.frame_time is None else f"{summary.frame_time:.6g} s"
    )
    fps_text = "不可用" if summary.fps is None else f"{summary.fps:.3f}"
    duration_text = (
        "不可用"
        if summary.duration_seconds is None
        else f"{summary.duration_seconds:.3f} s"
    )
    lines.append(
        f"  帧: 声明 {frames_text}，数据行 {summary.data_rows}"
        f"    Frame Time: {frame_time_text}    FPS: {fps_text}    时长: {duration_text}"
    )

    if motion.axes:
        lines.append(f"  Root 平移轴: {', '.join(motion.axes)}")
        if motion.minimum:
            ranges = [
                f"{axis} [{motion.minimum[axis]:.6g}, {motion.maximum[axis]:.6g}]"
                for axis in motion.axes
                if axis in motion.minimum and axis in motion.maximum
            ]
            lines.append("  Root 各轴范围: " + "；".join(ranges))
        else:
            lines.append("  Root 各轴范围: 无有效数据行")
        if motion.max_step is not None and motion.max_step_at_frame is not None:
            lines.append(
                f"  Root 最大单帧位移（步长）: {motion.max_step:.6g}（到达第 {motion.max_step_at_frame} 帧）"
            )
        else:
            lines.append(
                "  Root 最大单帧位移（步长）: 不可用（有效且相邻的数据行不足 2 行）"
            )
    else:
        lines.append("  Root 各轴范围: 未声明位置通道，不适用")
        lines.append("  Root 最大单帧位移（步长）: 未声明位置通道，不适用")

    if result.max_root_step is None:
        lines.append("  Root 步长阈值: 已关闭（仅统计，不提示）")
    else:
        lines.append(
            f"  Root 步长阈值: {result.max_root_step:.6g}（启发式；仅当最大步长严格大于阈值时提示）"
        )

    lines.append("")
    lines.append(
        f"发现（high={counts['high']}，medium={counts['medium']}，low={counts['low']}）"
    )
    if not result.findings:
        lines.append("  无")
    else:
        for finding in result.findings:
            location = f"第 {finding.line} 行" if finding.line is not None else "无行号"
            lines.append(
                f"  [{finding.severity}] {finding.code} @ {location}: {finding.message}"
            )

    lines.extend(
        [
            "",
            "说明: 本工具只做导入前的结构与数值体检；不重定向、不编辑、不渲染、不做医学或生物力学评估。",
        ]
    )
    return "\n".join(lines)
