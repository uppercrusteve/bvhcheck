"""bvhcheck：离线、确定性、零第三方依赖的 BVH 导入前体检工具。"""

from .analyzer import DEFAULT_MAX_ROOT_STEP, check_file, check_text
from .model import CheckResult, Finding, RootMotion, Summary
from .report import render_json, render_text
from .version import __version__

__all__ = [
    "__version__",
    "DEFAULT_MAX_ROOT_STEP",
    "CheckResult",
    "Finding",
    "RootMotion",
    "Summary",
    "check_file",
    "check_text",
    "render_json",
    "render_text",
]
