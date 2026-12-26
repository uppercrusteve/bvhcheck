"""bvhcheck 对外结果模型：Finding / Summary / CheckResult。

这些 dataclass 只承载确定性检查结果，不做任何 I/O 或格式解析。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

SEVERITY_ORDER = ("high", "medium", "low")


@dataclass(frozen=True)
class Finding:
    """一条体检发现。

    severity: high = 结构/数据完整性错误；medium = 影响导入或需复核的警告；
    low = 提示性建议，不影响通过状态。
    """

    code: str
    severity: str
    message: str
    line: int | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.severity not in SEVERITY_ORDER:
            raise ValueError(f"未知 severity: {self.severity!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "line": self.line,
            "details": dict(self.details),
        }


@dataclass(frozen=True)
class RootMotion:
    """root 平移统计。

    axes 只包含根节点实际声明的位置轴（按 X、Y、Z 规范顺序）。
    min/max 仅统计有效数据行；max_step 为相邻有效数据行之间 root 位置向量的
    欧氏距离最大值，max_step_at_frame 为后一帧的 1 起始帧号。
    """

    root_name: str | None = None
    axes: tuple[str, ...] = ()
    minimum: dict[str, float] = field(default_factory=dict)
    maximum: dict[str, float] = field(default_factory=dict)
    max_step: float | None = None
    max_step_at_frame: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "root_name": self.root_name,
            "axes": list(self.axes),
            "min": {a: self.minimum[a] for a in self.axes if a in self.minimum},
            "max": {a: self.maximum[a] for a in self.axes if a in self.maximum},
            "max_step": self.max_step,
            "max_step_at_frame": self.max_step_at_frame,
        }


@dataclass(frozen=True)
class Summary:
    joints: int = 0
    """ROOT + JOINT 节点总数（含根节点）。"""

    end_sites: int = 0
    channels: int = 0
    """所有 ROOT/JOINT 的 CHANNELS 中实际列出的名称总数。"""

    frames: int | None = None
    """Frames 头声明的帧数；头部非法或缺失时为 None。"""

    data_rows: int = 0
    """MOTION 数据区中的非空行数。"""

    frame_time: float | None = None
    fps: float | None = None
    duration_seconds: float | None = None
    root_motion: RootMotion = field(default_factory=RootMotion)

    def to_dict(self) -> dict[str, Any]:
        return {
            "joints": self.joints,
            "end_sites": self.end_sites,
            "channels": self.channels,
            "frames": self.frames,
            "data_rows": self.data_rows,
            "frame_time": self.frame_time,
            "fps": self.fps,
            "duration_seconds": self.duration_seconds,
            "root_motion": self.root_motion.to_dict(),
        }


@dataclass
class CheckResult:
    ok: bool
    exit_code: int
    summary: Summary
    findings: tuple[Finding, ...] = ()
    file: str | None = None
    max_root_step: float | None = None

    def counts(self) -> dict[str, int]:
        counts = {severity: 0 for severity in SEVERITY_ORDER}
        for finding in self.findings:
            counts[finding.severity] += 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "ok": self.ok,
            "exit_code": self.exit_code,
            "settings": {"max_root_step": self.max_root_step},
            "summary": self.summary.to_dict(),
            "findings": [finding.to_dict() for finding in self.findings],
            "counts": self.counts(),
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(
            self.to_dict(), ensure_ascii=False, indent=indent, allow_nan=False
        )

    def render_text(self) -> str:
        from .report import render_text

        return render_text(self)
