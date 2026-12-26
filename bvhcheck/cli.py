"""bvhcheck 命令行入口。"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Sequence

from .analyzer import DEFAULT_MAX_ROOT_STEP, check_file
from .report import render_json, render_text
from .version import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bvhcheck",
        description="BVH 导入前的离线结构与运动数据体检（只读、确定性、零第三方依赖）。",
        epilog="退出码: 0=通过（无 high/medium 发现）；1=存在 high/medium 发现；2=文件读取、解码或参数错误。",
    )
    parser.add_argument("file", help="待检查的 .bvh 文本文件（UTF-8，可带 BOM）")
    parser.add_argument(
        "--json", action="store_true", help="输出机器可读 JSON，而不是中文文本报告"
    )
    parser.add_argument(
        "--max-root-step",
        type=float,
        default=DEFAULT_MAX_ROOT_STEP,
        metavar="VALUE",
        help=(
            "root 相邻帧位移的启发式提示阈值（默认 25.0；单位沿用文件本身，"
            "通常为厘米但不做假设；0 表示任何非零位移都会提示）"
        ),
    )
    parser.add_argument(
        "--no-root-step-check",
        action="store_true",
        help="关闭 root 位移阈值提示（摘要中仍统计最大步长）",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass

    parser = build_parser()
    args = parser.parse_args(argv)
    threshold: float | None = None if args.no_root_step_check else args.max_root_step
    if threshold is not None and (not math.isfinite(threshold) or threshold < 0):
        parser.error(
            "--max-root-step 必须是有限的非负数；若要关闭阈值提示请使用 --no-root-step-check"
        )

    try:
        result = check_file(args.file, max_root_step=threshold)
    except (OSError, UnicodeError) as exc:
        print(f"bvhcheck: 无法读取或解码文件 '{args.file}': {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"bvhcheck: 参数错误: {exc}", file=sys.stderr)
        return 2

    output = render_json(result) if args.json else render_text(result)
    sys.stdout.write(output + "\n")
    return result.exit_code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
