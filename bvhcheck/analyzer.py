"""确定性体检编排：解析 + 汇总 + root 平移启发式。"""

from __future__ import annotations

import math
import os
from pathlib import Path

from .model import CheckResult, Finding, RootMotion, Summary
from .parser import POSITION_AXIS, MotionData, Node, parse_bvh

DEFAULT_MAX_ROOT_STEP = 25.0
"""root 相邻帧位移启发式阈值的默认值；单位沿用 BVH 文件本身（常见为厘米，但不做假设）。"""


def _validate_threshold(max_root_step: float | None) -> float | None:
    if max_root_step is None:
        return None
    if isinstance(max_root_step, bool) or not isinstance(max_root_step, (int, float)):
        raise ValueError("max_root_step 必须是有限的非负数，或 None（关闭阈值提示）")
    value = float(max_root_step)
    if not math.isfinite(value) or value < 0:
        raise ValueError("max_root_step 必须是有限的非负数，或 None（关闭阈值提示）")
    return value


def _root_motion(
    root: Node,
    motion: MotionData | None,
    findings: list[Finding],
) -> RootMotion:
    axis_index: dict[str, int] = {}
    for index, channel in enumerate(root.channels):
        axis = POSITION_AXIS.get(channel)
        if axis is not None and axis not in axis_index:
            axis_index[axis] = index
    axes = tuple(axis for axis in ("X", "Y", "Z") if axis in axis_index)
    if not axes or motion is None or not motion.root_samples:
        return RootMotion(root_name=root.name, axes=axes)

    minimum = {axis: math.inf for axis in axes}
    maximum = {axis: -math.inf for axis in axes}
    max_step: float | None = None
    max_step_at_frame: int | None = None
    previous: tuple[float, ...] | None = None
    previous_index: int | None = None

    for index, sample in enumerate(motion.root_samples):
        if sample is None or len(sample) != len(axes):
            previous = None
            previous_index = None
            continue
        for axis, value in zip(axes, sample):
            if value < minimum[axis]:
                minimum[axis] = value
            if value > maximum[axis]:
                maximum[axis] = value
        if previous is not None and previous_index == index - 1:
            differences = [float(b) - float(a) for a, b in zip(previous, sample)]
            try:
                step = math.hypot(*differences)
            except OverflowError:
                step = math.inf
            if math.isfinite(step):
                if max_step is None or step > max_step:
                    max_step = step
                    max_step_at_frame = index + 1  # 后一帧的 1 起始帧号
            else:
                findings.append(
                    Finding(
                        code="ROOT_STEP_OVERFLOW",
                        severity="high",
                        message=f"第 {index + 1} 帧与上一帧之间的 root 位移超出浮点可表示范围，无法给出有限步长。",
                        line=None,
                        details={"frame": index + 1},
                    )
                )
        previous = sample
        previous_index = index

    finite_min = {axis: minimum[axis] for axis in axes if math.isfinite(minimum[axis])}
    finite_max = {axis: maximum[axis] for axis in axes if math.isfinite(maximum[axis])}
    return RootMotion(
        root_name=root.name,
        axes=axes,
        minimum=finite_min,
        maximum=finite_max,
        max_step=max_step,
        max_step_at_frame=max_step_at_frame,
    )


def check_text(
    text: str, *, max_root_step: float | None = DEFAULT_MAX_ROOT_STEP
) -> CheckResult:
    """检查一段 BVH 文本。任何格式错误都进入 findings，不抛格式异常。

    max_root_step: root 相邻帧位移提示阈值；None 关闭阈值提示（摘要仍统计最大步长）。
    非法阈值抛 ValueError。返回结果的 exit_code 为 0（通过）或 1（存在 high/medium）。
    """

    threshold = _validate_threshold(max_root_step)
    findings: list[Finding] = []
    parsed = parse_bvh(text)
    parsed_findings = parsed[1]
    findings.extend(parsed_findings)
    bvh = parsed[0]
    root = bvh.root
    motion = bvh.motion

    frames = motion.declared_frames if motion is not None else None
    frame_time = motion.frame_time if motion is not None else None
    data_rows = motion.data_rows if motion is not None else 0

    fps: float | None = None
    duration: float | None = None
    if frame_time is not None and frame_time > 0:
        fps_candidate = 1.0 / frame_time
        if math.isfinite(fps_candidate):
            fps = fps_candidate
        if frames is not None:
            duration_candidate = frames * frame_time
            if math.isfinite(duration_candidate):
                duration = duration_candidate

    if motion is not None and frames == 0:
        findings.append(
            Finding(
                code="ZERO_FRAMES",
                severity="medium",
                message="Frames 为 0：结构头可解析，但没有可播放的动作帧，无法作为动画数据使用。",
                line=motion.frames_header_line,
                details={"frames": 0},
            )
        )

    root_motion = RootMotion(root_name=root.name if root is not None else None)
    if root is not None:
        root_motion = _root_motion(root, motion, findings)
        root_label = root.name or "(未命名)"
        if not root_motion.axes:
            findings.append(
                Finding(
                    code="ROOT_NO_TRANSLATION",
                    severity="low",
                    message=(
                        f"根节点 '{root_label}' 未声明位置通道（Xposition/Yposition/Zposition）；"
                        "这是允许的，但无法统计 root 平移范围与步长。"
                    ),
                    line=root.line,
                    details={"root": root.name},
                )
            )
        elif len(root_motion.axes) < 3:
            findings.append(
                Finding(
                    code="ROOT_TRANSLATION_PARTIAL",
                    severity="low",
                    message=(
                        f"根节点 '{root_label}' 仅声明位置轴 {'/'.join(root_motion.axes)}；"
                        "位移统计只覆盖已声明轴，缺失轴不参与计算（不代表其值为零）。"
                    ),
                    line=root.line,
                    details={"axes": list(root_motion.axes), "root": root.name},
                )
            )

    if (
        threshold is not None
        and root_motion.max_step is not None
        and root_motion.max_step > threshold
    ):
        findings.append(
            Finding(
                code="ROOT_STEP_EXCEEDS_THRESHOLD",
                severity="medium",
                message=(
                    f"最大单帧 root 位移 {root_motion.max_step:.6g} 超过阈值 {threshold:.6g}"
                    f"（到达第 {root_motion.max_step_at_frame} 帧）；该阈值仅为启发式，"
                    "请结合文件单位与动作内容复核。"
                ),
                line=None,
                details={
                    "max_step": root_motion.max_step,
                    "threshold": threshold,
                    "frame": root_motion.max_step_at_frame,
                },
            )
        )

    summary = Summary(
        joints=bvh.joints,
        end_sites=bvh.end_sites,
        channels=bvh.total_channels,
        frames=frames,
        data_rows=data_rows,
        frame_time=frame_time,
        fps=fps,
        duration_seconds=duration,
        root_motion=root_motion,
    )
    high = sum(1 for finding in findings if finding.severity == "high")
    medium = sum(1 for finding in findings if finding.severity == "medium")
    ok = high == 0 and medium == 0
    return CheckResult(
        ok=ok,
        exit_code=0 if ok else 1,
        summary=summary,
        findings=tuple(findings),
        file=None,
        max_root_step=threshold,
    )


def check_file(
    path: str | os.PathLike[str],
    *,
    max_root_step: float | None = DEFAULT_MAX_ROOT_STEP,
) -> CheckResult:
    """读取 UTF-8（可带 BOM）文本并检查；文件读取/解码错误向上抛出 OSError / UnicodeError。"""

    threshold = _validate_threshold(max_root_step)
    target = Path(path)
    data = target.read_bytes()
    text = data.decode("utf-8-sig")
    result = check_text(text, max_root_step=threshold)
    result.file = str(path)
    return result
