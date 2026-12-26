"""bvhcheck 的零依赖 unittest 测试集。

所有内联 BVH 文本与 examples/synthetic_reach.bvh 都是为测试原创构造的合成数据，
不是真实动捕，也不来自任何真实人物。
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bvhcheck import (  # noqa: E402
    DEFAULT_MAX_ROOT_STEP,
    __version__,
    check_file,
    check_text,
    render_json,
    render_text,
)

ROOT6 = "CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation"
ROOT3 = "CHANNELS 3 Zrotation Xrotation Yrotation"


def bvh_text(
    *,
    children: str = "",
    rows: list[str] | None = None,
    frames: int | str | None = None,
    frame_time: str = "0.1",
    root_channels: str = ROOT6,
    offset: str = "0 0 0",
    root_name: str = "Hips",
) -> str:
    """构造一段合法的 ROOT 骨架外壳；测试再按需定向破坏。"""

    if rows is None:
        rows = ["0 0 0 0 0 0"]
    if frames is None:
        frames = len(rows)
    lines = [
        "HIERARCHY",
        f"ROOT {root_name}",
        "{",
        f"  OFFSET {offset}",
        f"  {root_channels}",
    ]
    if children.strip():
        lines.append(children.rstrip("\n"))
    lines += ["}", "MOTION", f"Frames: {frames}", f"Frame Time: {frame_time}"]
    lines += list(rows)
    return "\n".join(lines) + "\n"


def codes(result) -> list[str]:
    return [finding.code for finding in result.findings]


def findings_for(result, code: str):
    return [finding for finding in result.findings if finding.code == code]


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        [sys.executable, "-m", "bvhcheck", *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )


MULTILEVEL = """HIERARCHY
ROOT Hips
{
  OFFSET 0 0 0
  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
  JOINT Spine
  {
    OFFSET 0 10 0
    CHANNELS 3 Zrotation Xrotation Yrotation
    JOINT Neck
    {
      OFFSET 0 20 0
      CHANNELS 3 Zrotation Xrotation Yrotation
      End Site
      {
        OFFSET 0 10 0
      }
    }
    End Site
    {
      OFFSET 0 5 0
    }
  }
  JOINT LeftArm
  {
    OFFSET 10 5 0
    CHANNELS 3 Zrotation Xrotation Yrotation
    End Site
    {
      OFFSET 15 0 0
    }
  }
}
MOTION
Frames: 2
Frame Time: 0.5
0 0 0 0 0 0   0 0 0   0 0 0   0 0 0
1 2 3 10 20 30   1 2 3   4 5 6   7 8 9
"""


class BvhCheckTests(unittest.TestCase):
    # ---- 合法输入与格式容忍 ------------------------------------------------
    def test_minimal_valid_root(self) -> None:
        text = """HIERARCHY
ROOT Hips
{
  OFFSET 0 0 0
  CHANNELS 3 Zrotation Xrotation Yrotation
}
MOTION
Frames: 1
Frame Time: 0.0333333
0 0 0
"""
        result = check_text(text)
        self.assertTrue(result.ok)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.summary.joints, 1)
        self.assertEqual(result.summary.end_sites, 0)
        self.assertEqual(result.summary.channels, 3)
        self.assertEqual(result.summary.frames, 1)
        self.assertEqual(result.summary.data_rows, 1)
        self.assertAlmostEqual(result.summary.frame_time, 0.0333333)
        self.assertAlmostEqual(result.summary.fps, 1.0 / 0.0333333, places=6)
        self.assertAlmostEqual(result.summary.duration_seconds, 0.0333333)
        self.assertEqual(result.summary.root_motion.root_name, "Hips")
        self.assertEqual(result.summary.root_motion.axes, ())
        self.assertEqual(result.summary.root_motion.minimum, {})
        self.assertEqual(result.summary.root_motion.maximum, {})
        self.assertIsNone(result.summary.root_motion.max_step)
        self.assertIsNone(result.summary.root_motion.max_step_at_frame)
        # 旋转-only 根节点合法：只给 low 提示，不影响通过。
        self.assertEqual(codes(result), ["ROOT_NO_TRANSLATION"])
        self.assertEqual(result.findings[0].severity, "low")
        self.assertEqual(result.counts(), {"high": 0, "medium": 0, "low": 1})
        self.assertEqual(DEFAULT_MAX_ROOT_STEP, 25.0)

    def test_multilevel_joints_and_end_sites(self) -> None:
        result = check_text(MULTILEVEL)
        self.assertTrue(result.ok)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(codes(result), [])
        summary = result.summary
        self.assertEqual(summary.joints, 4)  # Hips + Spine + Neck + LeftArm
        self.assertEqual(summary.end_sites, 3)
        self.assertEqual(summary.channels, 15)  # 6 + 3 + 3 + 3
        self.assertEqual(summary.frames, 2)
        self.assertEqual(summary.data_rows, 2)
        self.assertAlmostEqual(summary.frame_time, 0.5)
        self.assertAlmostEqual(summary.fps, 2.0)
        self.assertAlmostEqual(summary.duration_seconds, 1.0)
        motion = summary.root_motion
        self.assertEqual(motion.root_name, "Hips")
        self.assertEqual(motion.axes, ("X", "Y", "Z"))
        self.assertEqual(motion.minimum, {"X": 0.0, "Y": 0.0, "Z": 0.0})
        self.assertEqual(motion.maximum, {"X": 1.0, "Y": 2.0, "Z": 3.0})
        self.assertAlmostEqual(motion.max_step, math.sqrt(14.0))
        self.assertEqual(motion.max_step_at_frame, 2)

    def test_bom_crlf_and_whitespace_tolerance(self) -> None:
        base = bvh_text(
            rows=["0 0 0 0 0 0", "1 0 0 0 0 0"],
            frames=2,
            frame_time="0.5",
        )
        weird = "\ufeff" + base.replace("\n", "\r\n")
        weird = weird.replace("  OFFSET 0 0 0", "\t  OFFSET   0   0   0")
        weird = weird.replace("Frames: 2", "Frames:    2")
        weird = weird.replace("Frame Time: 0.5", "Frame Time:     0.5")
        weird = weird.replace("1 0 0 0 0 0\r\n", "  1\t0   0  0 0 0   \r\n")
        result = check_text(weird)
        self.assertTrue(result.ok, codes(result))
        self.assertEqual(codes(result), [])
        self.assertEqual(result.summary.frames, 2)
        self.assertAlmostEqual(result.summary.fps, 2.0)
        self.assertAlmostEqual(result.summary.duration_seconds, 1.0)
        self.assertAlmostEqual(result.summary.root_motion.max_step, 1.0)
        self.assertEqual(result.summary.root_motion.max_step_at_frame, 2)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bom_crlf.bvh"
            path.write_bytes(("\ufeff" + base.replace("\n", "\r\n")).encode("utf-8"))
            from_file = check_file(path)
            self.assertTrue(from_file.ok)
            self.assertEqual(from_file.file, str(path))
            self.assertEqual(from_file.summary.data_rows, 2)

    # ---- 结构错误 ----------------------------------------------------------
    def test_missing_motion(self) -> None:
        text = bvh_text(rows=["0 0 0 0 0 0"]).split("MOTION")[0]
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertIn("MISSING_MOTION", codes(result))
        self.assertEqual(findings_for(result, "MISSING_MOTION")[0].severity, "high")
        self.assertIsNone(result.summary.frames)
        self.assertEqual(result.summary.data_rows, 0)
        self.assertIsNone(result.summary.duration_seconds)

    def test_unclosed_brace(self) -> None:
        text = """HIERARCHY
ROOT Hips
{
  OFFSET 0 0 0
  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
MOTION
Frames: 1
Frame Time: 0.1
0 0 0 0 0 0
"""
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["UNCLOSED_BRACE"])
        finding = result.findings[0]
        self.assertEqual(finding.severity, "high")
        self.assertEqual(finding.line, 3)
        # 仍然继续解析 MOTION，给出可用摘要。
        self.assertEqual(result.summary.frames, 1)
        self.assertEqual(result.summary.data_rows, 1)
        self.assertEqual(result.summary.channels, 6)

    def test_unexpected_close_brace(self) -> None:
        valid = bvh_text(rows=["0 0 0 0 0 0"])
        text = valid.replace("\nMOTION\n", "\n}\nMOTION\n")
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["UNEXPECTED_CLOSE_BRACE"])
        self.assertEqual(result.findings[0].severity, "high")
        self.assertEqual(result.findings[0].line, 7)

    def test_unexpected_open_brace(self) -> None:
        text = """HIERARCHY
ROOT Hips
{
  {
  OFFSET 0 0 0
  CHANNELS 3 Zrotation Xrotation Yrotation
}
MOTION
Frames: 1
Frame Time: 0.1
0 0 0
"""
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertIn("UNEXPECTED_OPEN_BRACE", codes(result))
        finding = findings_for(result, "UNEXPECTED_OPEN_BRACE")[0]
        self.assertEqual(finding.line, 4)
        self.assertEqual(result.summary.channels, 3)
        self.assertEqual(result.summary.joints, 1)

    def test_missing_open_brace_is_recovered(self) -> None:
        text = """HIERARCHY
ROOT Hips
OFFSET 0 0 0
CHANNELS 3 Zrotation Xrotation Yrotation
}
MOTION
Frames: 1
Frame Time: 0.1
0 0 0
"""
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertIn("MISSING_OPEN_BRACE", codes(result))
        self.assertEqual(findings_for(result, "MISSING_OPEN_BRACE")[0].line, 3)
        # 即便缺了左花括号，仍容错读取紧随其后的 OFFSET/CHANNELS。
        self.assertEqual(result.summary.joints, 1)
        self.assertEqual(result.summary.channels, 3)
        self.assertEqual(result.summary.frames, 1)
        self.assertEqual(result.summary.root_motion.root_name, "Hips")

    def test_missing_hierarchy_is_recoverable(self) -> None:
        text = """ROOT Hips
{
  OFFSET 0 0 0
  CHANNELS 3 Zrotation Xrotation Yrotation
}
MOTION
Frames: 1
Frame Time: 0.1
0 0 0
"""
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["MISSING_HIERARCHY", "ROOT_NO_TRANSLATION"])
        self.assertEqual(result.findings[0].line, 1)
        self.assertEqual(result.summary.joints, 1)
        self.assertEqual(result.summary.channels, 3)
        self.assertEqual(result.summary.frames, 1)

    def test_missing_root_and_garbage(self) -> None:
        result = check_text("HIERARCHY\nMOTION\nFrames: 0\nFrame Time: 0.1\n")
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["MISSING_ROOT", "ZERO_FRAMES"])
        self.assertEqual(result.summary.joints, 0)
        self.assertEqual(result.summary.frames, 0)
        self.assertIsNone(result.summary.root_motion.root_name)

        garbage = check_text("hello world\nnot a bvh\n")
        self.assertFalse(garbage.ok)
        self.assertEqual(garbage.exit_code, 1)
        self.assertIn("MISSING_HIERARCHY", codes(garbage))
        self.assertIn("MISSING_ROOT", codes(garbage))
        self.assertIn("MISSING_MOTION", codes(garbage))

    def test_multiple_roots(self) -> None:
        base = bvh_text(rows=["0 0 0 0 0 0"], frames=1)
        second = "\nROOT Second\n{\n  OFFSET 0 0 0\n  CHANNELS 3 Zrotation Xrotation Yrotation\n}\n"
        text = base.replace("\nMOTION\n", second + "MOTION\n")
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["MULTIPLE_ROOTS"])
        finding = result.findings[0]
        self.assertEqual(finding.severity, "high")
        self.assertEqual(finding.details["root_index"], 2)
        # 摘要只取第一个 ROOT 的骨架。
        self.assertEqual(result.summary.joints, 1)
        self.assertEqual(result.summary.channels, 6)

    # ---- OFFSET / CHANNELS -------------------------------------------------
    def test_bad_offset_variants(self) -> None:
        candidates = [
            "OFFSET 1 2",
            "OFFSET 1 2 3 4",
            "OFFSET 1 two 3",
            "OFFSET 1 NaN 3",
            "OFFSET 1 inf 3",
            "OFFSET 1 2 abc",
        ]
        for offset in candidates:
            with self.subTest(offset=offset):
                text = bvh_text(rows=["0 0 0 0 0 0"], frames=1).replace(
                    "OFFSET 0 0 0", offset
                )
                result = check_text(text)
                self.assertFalse(result.ok)
                self.assertEqual(result.exit_code, 1)
                bad = findings_for(result, "BAD_OFFSET")
                self.assertTrue(bad, codes(result))
                self.assertTrue(all(f.severity == "high" for f in bad))
                self.assertEqual(result.summary.joints, 1)
                self.assertEqual(result.summary.frames, 1)

    def test_bad_offset_details(self) -> None:
        text = bvh_text(rows=["0 0 0 0 0 0"], frames=1).replace(
            "OFFSET 0 0 0", "OFFSET 1 two 3"
        )
        result = check_text(text)
        finding = findings_for(result, "BAD_OFFSET")[0]
        self.assertEqual(finding.line, 4)
        self.assertEqual(finding.details["index"], 2)
        self.assertEqual(finding.details["value"], "two")

        arity = check_text(
            bvh_text(rows=["0 0 0 0 0 0"], frames=1).replace(
                "OFFSET 0 0 0", "OFFSET 1 2"
            )
        )
        finding = findings_for(arity, "BAD_OFFSET")[0]
        self.assertEqual(finding.details["values"], ["1", "2"])

    def test_missing_offset(self) -> None:
        text = bvh_text(rows=["0 0 0 0 0 0"], frames=1).replace("  OFFSET 0 0 0\n", "")
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["MISSING_OFFSET"])
        self.assertEqual(result.findings[0].line, 2)

    def test_duplicate_offset_and_channels(self) -> None:
        text = """HIERARCHY
ROOT Hips
{
  OFFSET 0 0 0
  OFFSET 1 1 1
  CHANNELS 3 Zrotation Xrotation Yrotation
  CHANNELS 3 Zrotation Xrotation Yrotation
}
MOTION
Frames: 1
Frame Time: 0.1
0 0 0
"""
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertIn("DUPLICATE_OFFSET", codes(result))
        self.assertIn("DUPLICATE_CHANNELS", codes(result))
        self.assertEqual(findings_for(result, "DUPLICATE_OFFSET")[0].line, 5)
        self.assertEqual(findings_for(result, "DUPLICATE_CHANNELS")[0].line, 7)

    def test_unknown_channel(self) -> None:
        text = bvh_text(
            root_channels="CHANNELS 3 Zrotation Xrotation Wobble",
            rows=["0 0 0"],
            frames=1,
        )
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        unknown = findings_for(result, "UNKNOWN_CHANNEL")
        self.assertEqual(len(unknown), 1)
        self.assertEqual(unknown[0].severity, "high")
        self.assertEqual(unknown[0].details["channel"], "Wobble")
        self.assertEqual(unknown[0].line, 5)
        self.assertEqual(result.summary.channels, 3)

    def test_channel_count_mismatch(self) -> None:
        text = bvh_text(
            root_channels="CHANNELS 4 Zrotation Xrotation Yrotation",
            rows=["0 0 0"],
            frames=1,
        )
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        finding = findings_for(result, "CHANNEL_COUNT_MISMATCH")[0]
        self.assertEqual(finding.severity, "high")
        self.assertEqual(finding.details["declared"], 4)
        self.assertEqual(finding.details["listed"], 3)
        # 列映射不可靠时不再追加列数不匹配的级联噪声。
        self.assertNotIn("COLUMN_COUNT_MISMATCH", codes(result))
        self.assertEqual(result.summary.channels, 3)

    def test_bad_channels_declaration(self) -> None:
        text = bvh_text(
            root_channels="CHANNELS six Zrotation Xrotation Yrotation",
            rows=["0 0 0"],
            frames=1,
        )
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertIn("BAD_CHANNELS", codes(result))
        self.assertNotIn("COLUMN_COUNT_MISMATCH", codes(result))

        empty = check_text(bvh_text(root_channels="CHANNELS", rows=["0 0 0"], frames=1))
        self.assertFalse(empty.ok)
        self.assertIn("BAD_CHANNELS", codes(empty))

    def test_duplicate_channel(self) -> None:
        text = bvh_text(
            root_channels="CHANNELS 3 Zrotation Zrotation Yrotation",
            rows=["0 0 0"],
            frames=1,
        )
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        duplicate = findings_for(result, "DUPLICATE_CHANNEL")
        self.assertEqual(len(duplicate), 1)
        self.assertEqual(duplicate[0].details["channel"], "Zrotation")
        self.assertEqual(duplicate[0].severity, "high")

    def test_missing_channels(self) -> None:
        text = bvh_text(rows=["0 0 0"], frames=1).replace(f"  {ROOT6}\n", "")
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertIn("MISSING_CHANNELS", codes(result))
        self.assertEqual(result.summary.channels, 0)
        self.assertNotIn("COLUMN_COUNT_MISMATCH", codes(result))

    def test_missing_node_name(self) -> None:
        text = bvh_text(rows=["0 0 0 0 0 0"], frames=1).replace("ROOT Hips\n", "ROOT\n")
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        missing = findings_for(result, "MISSING_NODE_NAME")
        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0].line, 2)
        self.assertIsNone(result.summary.root_motion.root_name)
        self.assertEqual(result.summary.joints, 1)

    def test_channels_on_end_site(self) -> None:
        children = """  End Site
  {
    OFFSET 0 1 0
    CHANNELS 3 Zrotation Xrotation Yrotation
  }"""
        text = bvh_text(children=children, rows=["0 0 0 0 0 0"], frames=1)
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["CHANNELS_ON_END_SITE"])
        self.assertEqual(result.summary.end_sites, 1)
        self.assertEqual(result.summary.channels, 6)

    # ---- MOTION 头 ---------------------------------------------------------
    def test_bad_frame_time_values(self) -> None:
        for raw in ("0", "-0.1", "NaN", "inf", "abc", ""):
            with self.subTest(frame_time=raw):
                text = bvh_text(rows=["0 0 0 0 0 0"], frames=1, frame_time=raw)
                result = check_text(text)
                self.assertFalse(result.ok)
                self.assertEqual(result.exit_code, 1)
                self.assertEqual(codes(result), ["BAD_FRAME_TIME"])
                self.assertEqual(result.findings[0].severity, "high")
                self.assertEqual(result.findings[0].line, 9)
                self.assertIsNone(result.summary.frame_time)
                self.assertIsNone(result.summary.fps)
                self.assertIsNone(result.summary.duration_seconds)

    def test_missing_frame_time_header(self) -> None:
        text = bvh_text(rows=["0 0 0 0 0 0"], frames=1).replace("Frame Time: 0.1\n", "")
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["MISSING_FRAME_TIME"])
        self.assertIsNone(result.summary.frame_time)
        self.assertEqual(result.summary.frames, 1)
        self.assertEqual(result.summary.data_rows, 1)

    def test_bad_frames_values(self) -> None:
        for raw in ("-1", "2.5", "abc", ""):
            with self.subTest(frames=raw):
                text = bvh_text(rows=["0 0 0 0 0 0"], frames=raw)
                result = check_text(text)
                self.assertFalse(result.ok)
                self.assertEqual(result.exit_code, 1)
                self.assertEqual(codes(result), ["BAD_FRAMES"])
                self.assertEqual(result.findings[0].severity, "high")
                self.assertEqual(result.findings[0].line, 8)
                self.assertIsNone(result.summary.frames)
                self.assertEqual(result.summary.data_rows, 1)

    def test_missing_frames_header(self) -> None:
        text = bvh_text(rows=["0 0 0 0 0 0"], frames=1).replace("Frames: 1\n", "")
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["MISSING_FRAMES_HEADER"])
        self.assertIsNone(result.summary.frames)
        self.assertEqual(result.summary.data_rows, 1)
        self.assertAlmostEqual(result.summary.frame_time, 0.1)

    def test_zero_frames_warning_exit_one(self) -> None:
        text = bvh_text(rows=[], frames=0, frame_time="0.1")
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["ZERO_FRAMES"])
        finding = result.findings[0]
        self.assertEqual(finding.severity, "medium")
        self.assertEqual(finding.details["frames"], 0)
        self.assertEqual(result.summary.frames, 0)
        self.assertEqual(result.summary.data_rows, 0)
        self.assertEqual(result.summary.duration_seconds, 0.0)
        self.assertAlmostEqual(result.summary.fps, 10.0)
        self.assertIsNone(result.summary.root_motion.max_step)

    def test_fewer_rows_than_frames(self) -> None:
        text = bvh_text(rows=["0 0 0 0 0 0"] * 2, frames=3)
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["ROW_COUNT_MISMATCH"])
        finding = result.findings[0]
        self.assertEqual(finding.severity, "high")
        self.assertEqual(finding.line, 8)
        self.assertEqual(
            finding.details, {"expected": 3, "actual": 2, "difference": -1}
        )
        self.assertEqual(result.summary.frames, 3)
        self.assertEqual(result.summary.data_rows, 2)

    def test_more_rows_than_frames(self) -> None:
        text = bvh_text(rows=["0 0 0 0 0 0", "1 0 0 0 0 0"], frames=1)
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["ROW_COUNT_MISMATCH"])
        self.assertEqual(
            result.findings[0].details, {"expected": 1, "actual": 2, "difference": 1}
        )
        self.assertEqual(result.summary.frames, 1)
        self.assertEqual(result.summary.data_rows, 2)

    # ---- 数据区数值与列数 --------------------------------------------------
    def test_extra_columns(self) -> None:
        text = bvh_text(rows=["0 0 0 0 0 0", "1 0 0 0 0 0 99"], frames=2)
        result = check_text(text, max_root_step=None)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["COLUMN_COUNT_MISMATCH"])
        finding = result.findings[0]
        self.assertEqual(finding.severity, "high")
        self.assertEqual(finding.line, 11)
        self.assertEqual(finding.details, {"row": 2, "expected": 6, "actual": 7})
        # 列数不对的行不参与 root 统计；只有 1 行有效，无法算相邻步长。
        self.assertIsNone(result.summary.root_motion.max_step)
        self.assertEqual(result.summary.root_motion.maximum["X"], 0.0)

    def test_fewer_columns(self) -> None:
        text = bvh_text(rows=["0 0 0 0 0 0", "1 2 3 4 5"], frames=2)
        result = check_text(text)
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(codes(result), ["COLUMN_COUNT_MISMATCH"])
        finding = result.findings[0]
        self.assertEqual(finding.line, 11)
        self.assertEqual(finding.details, {"row": 2, "expected": 6, "actual": 5})

    def test_nonfinite_data_values(self) -> None:
        for token in ("NaN", "nan", "inf", "-Infinity", "1e999"):
            with self.subTest(token=token):
                text = bvh_text(rows=["0 0 0 0 0 0", f"1 {token} 0 0 0 0"], frames=2)
                result = check_text(text, max_root_step=None)
                self.assertFalse(result.ok)
                self.assertEqual(result.exit_code, 1)
                self.assertEqual(codes(result), ["NON_FINITE_VALUE"])
                finding = result.findings[0]
                self.assertEqual(finding.severity, "high")
                self.assertEqual(finding.line, 11)
                self.assertEqual(
                    finding.details, {"row": 2, "column": 2, "value": token}
                )
                self.assertIsNone(result.summary.root_motion.max_step)
                self.assertNotIn("BAD_DATA_VALUE", codes(result))

    def test_bad_data_values(self) -> None:
        for token in ("abc", "1_000"):
            with self.subTest(token=token):
                text = bvh_text(rows=["0 0 0 0 0 0", f"1 {token} 0 0 0 0"], frames=2)
                result = check_text(text, max_root_step=None)
                self.assertFalse(result.ok)
                self.assertEqual(result.exit_code, 1)
                self.assertEqual(codes(result), ["BAD_DATA_VALUE"])
                finding = result.findings[0]
                self.assertEqual(
                    finding.details, {"row": 2, "column": 2, "value": token}
                )

    # ---- root 平移摘要与启发式 --------------------------------------------
    def test_root_step_threshold_is_adjustable(self) -> None:
        text = bvh_text(
            rows=["0 0 0 0 0 0", "1 0 0 0 0 0", "5 0 0 0 0 0"],
            frames=3,
            frame_time="0.1",
        )
        default = check_text(text)
        self.assertTrue(default.ok)
        self.assertEqual(default.exit_code, 0)
        self.assertEqual(default.findings, ())
        self.assertEqual(default.max_root_step, 25.0)
        self.assertAlmostEqual(default.summary.root_motion.max_step, 4.0)
        self.assertEqual(default.summary.root_motion.max_step_at_frame, 3)

        strict = check_text(text, max_root_step=3.9)
        self.assertFalse(strict.ok)
        self.assertEqual(strict.exit_code, 1)
        self.assertEqual(codes(strict), ["ROOT_STEP_EXCEEDS_THRESHOLD"])
        finding = strict.findings[0]
        self.assertEqual(finding.severity, "medium")
        self.assertEqual(finding.details["max_step"], 4.0)
        self.assertEqual(finding.details["threshold"], 3.9)
        self.assertEqual(finding.details["frame"], 3)
        # 摘要中的运动数据不受阈值影响。
        self.assertAlmostEqual(strict.summary.root_motion.max_step, 4.0)
        self.assertEqual(strict.max_root_step, 3.9)

        boundary = check_text(text, max_root_step=4.0)
        self.assertTrue(boundary.ok)  # 严格大于才提示
        self.assertEqual(boundary.findings, ())

        disabled = check_text(text, max_root_step=None)
        self.assertTrue(disabled.ok)
        self.assertEqual(disabled.findings, ())
        self.assertIsNone(disabled.max_root_step)
        self.assertAlmostEqual(disabled.summary.root_motion.max_step, 4.0)
        self.assertIn("已关闭", disabled.render_text())

        zero = check_text(text, max_root_step=0)
        self.assertFalse(zero.ok)
        self.assertEqual(codes(zero), ["ROOT_STEP_EXCEEDS_THRESHOLD"])
        self.assertEqual(zero.findings[0].details["threshold"], 0.0)

        still = check_text(
            bvh_text(rows=["0 0 0 0 0 0"] * 2, frames=2), max_root_step=0
        )
        self.assertTrue(still.ok)  # 零位移不超过零阈值
        self.assertAlmostEqual(still.summary.root_motion.max_step, 0.0)
        self.assertEqual(still.summary.root_motion.max_step_at_frame, 2)

    def test_root_step_is_euclidean_and_ranges_are_per_axis(self) -> None:
        rows = [
            "-1 0 2 0 0 0",
            "2 4 2 0 0 0",
            "2 4 14 0 0 0",
        ]
        result = check_text(bvh_text(rows=rows, frames=3, frame_time="0.1"))
        self.assertTrue(result.ok, codes(result))
        motion = result.summary.root_motion
        self.assertEqual(motion.minimum, {"X": -1.0, "Y": 0.0, "Z": 2.0})
        self.assertEqual(motion.maximum, {"X": 2.0, "Y": 4.0, "Z": 14.0})
        self.assertAlmostEqual(motion.max_step, 12.0)
        self.assertEqual(motion.max_step_at_frame, 3)

        two_frame = check_text(bvh_text(rows=rows[:2], frames=2))
        self.assertAlmostEqual(two_frame.summary.root_motion.max_step, 5.0)
        self.assertEqual(two_frame.summary.root_motion.max_step_at_frame, 2)

    def test_invalid_row_breaks_step_adjacency(self) -> None:
        rows = ["0 0 0 0 0 0", "1 NaN 0 0 0 0", "100 0 0 0 0 0"]
        result = check_text(bvh_text(rows=rows, frames=3), max_root_step=5)
        self.assertFalse(result.ok)
        self.assertEqual(codes(result), ["NON_FINITE_VALUE"])
        # 不跨过无效行比较位移，因此没有 100 的突跳提示，也没有可用相邻步长。
        self.assertNotIn("ROOT_STEP_EXCEEDS_THRESHOLD", codes(result))
        motion = result.summary.root_motion
        self.assertIsNone(motion.max_step)
        self.assertIsNone(motion.max_step_at_frame)
        self.assertEqual(motion.minimum, {"X": 0.0, "Y": 0.0, "Z": 0.0})
        self.assertEqual(motion.maximum, {"X": 100.0, "Y": 0.0, "Z": 0.0})

    def test_partial_root_translation_low_warning(self) -> None:
        partial = "CHANNELS 5 Xposition Yposition Zrotation Xrotation Yrotation"
        rows = ["0 0 0 0 0", "3 4 0 0 0"]
        result = check_text(bvh_text(root_channels=partial, rows=rows, frames=2))
        self.assertTrue(result.ok)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(codes(result), ["ROOT_TRANSLATION_PARTIAL"])
        self.assertEqual(result.findings[0].severity, "low")
        self.assertEqual(result.findings[0].details["axes"], ["X", "Y"])
        motion = result.summary.root_motion
        self.assertEqual(motion.axes, ("X", "Y"))
        self.assertEqual(motion.minimum, {"X": 0.0, "Y": 0.0})
        self.assertEqual(motion.maximum, {"X": 3.0, "Y": 4.0})
        self.assertNotIn("Z", motion.minimum)
        self.assertAlmostEqual(motion.max_step, 5.0)
        self.assertEqual(motion.max_step_at_frame, 2)

    def test_duplicate_end_site_labels_are_not_findings(self) -> None:
        children = """  End Site Tip
  {
    OFFSET 0 1 0
  }
  End Site Tip
  {
    OFFSET 0 2 0
  }"""
        text = bvh_text(children=children, rows=["0 0 0 0 0 0"], frames=1)
        result = check_text(text)
        self.assertTrue(result.ok)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.findings, ())
        self.assertEqual(result.summary.joints, 1)
        self.assertEqual(result.summary.end_sites, 2)

    # ---- 空输入 / 结果契约 -------------------------------------------------
    def test_empty_inputs(self) -> None:
        for raw in ("", "   \n\t\r\n", "\ufeff"):
            with self.subTest(raw=repr(raw)):
                result = check_text(raw)
                self.assertFalse(result.ok)
                self.assertEqual(result.exit_code, 1)
                self.assertEqual(codes(result), ["EMPTY_FILE"])
                self.assertEqual(result.findings[0].severity, "high")
                self.assertIsNone(result.findings[0].line)
                self.assertEqual(result.summary.joints, 0)
                self.assertEqual(result.summary.end_sites, 0)
                self.assertEqual(result.summary.channels, 0)
                self.assertIsNone(result.summary.frames)
                self.assertEqual(result.summary.data_rows, 0)
                self.assertIsNone(result.summary.fps)
                self.assertIsNone(result.summary.duration_seconds)
                self.assertEqual(result.summary.root_motion.axes, ())

    def test_invalid_threshold_raises_in_library(self) -> None:
        valid = bvh_text()
        for bad in (-1, -0.1, float("nan"), float("inf"), float("-inf"), True, "5"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    check_text(valid, max_root_step=bad)  # type: ignore[arg-type]
        self.assertTrue(check_text(valid, max_root_step=0).ok)
        self.assertTrue(check_text(valid, max_root_step=25).ok)
        self.assertTrue(check_text(valid, max_root_step=None).ok)

    def test_json_and_text_report_contract(self) -> None:
        text = bvh_text(rows=["0 0 0 0 0 0", "1 0 0 0 0 0", "5 0 0 0 0 0"], frames=3)
        result = check_text(text, max_root_step=3.9)
        payload = json.loads(result.to_json())
        self.assertEqual(payload, result.to_dict())
        self.assertEqual(
            set(payload),
            {"file", "ok", "exit_code", "settings", "summary", "findings", "counts"},
        )
        self.assertIsNone(payload["file"])
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["exit_code"], 1)
        self.assertEqual(payload["settings"], {"max_root_step": 3.9})
        self.assertEqual(payload["counts"], {"high": 0, "medium": 1, "low": 0})
        self.assertEqual(
            set(payload["summary"]),
            {
                "joints",
                "end_sites",
                "channels",
                "frames",
                "data_rows",
                "frame_time",
                "fps",
                "duration_seconds",
                "root_motion",
            },
        )
        self.assertEqual(
            set(payload["summary"]["root_motion"]),
            {"root_name", "axes", "min", "max", "max_step", "max_step_at_frame"},
        )
        self.assertEqual(len(payload["findings"]), 1)
        finding = payload["findings"][0]
        self.assertEqual(
            set(finding), {"code", "severity", "message", "line", "details"}
        )
        self.assertEqual(finding["code"], "ROOT_STEP_EXCEEDS_THRESHOLD")
        self.assertEqual(finding["severity"], "medium")
        self.assertEqual(
            finding["details"], {"max_step": 4.0, "threshold": 3.9, "frame": 3}
        )
        self.assertEqual(json.loads(render_json(result)), payload)

        report = result.render_text()
        self.assertEqual(report, render_text(result))
        for needle in (
            "bvhcheck",
            "摘要",
            "未通过",
            "发现",
            "[medium]",
            "ROOT_STEP_EXCEEDS_THRESHOLD",
            "最大单帧位移",
        ):
            self.assertIn(needle, report)

        passing = check_text(bvh_text(rows=["0 0 0 0 0 0"], frames=1))
        passing_payload = json.loads(passing.to_json())
        self.assertTrue(passing_payload["ok"])
        self.assertEqual(passing_payload["exit_code"], 0)
        self.assertEqual(passing_payload["findings"], [])
        self.assertEqual(passing_payload["counts"], {"high": 0, "medium": 0, "low": 0})
        passing_report = passing.render_text()
        self.assertIn("通过（无 high/medium 发现）", passing_report)
        self.assertIn("发现（high=0，medium=0，low=0）\n  无", passing_report)

    def test_check_file_bom_and_io_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            good = directory / "good.bvh"
            good.write_bytes(
                ("\ufeff" + bvh_text(rows=["0 0 0 0 0 0"], frames=1))
                .replace("\n", "\r\n")
                .encode("utf-8")
            )
            result = check_file(good)
            self.assertTrue(result.ok)
            self.assertEqual(result.file, str(good))

            empty = directory / "empty.bvh"
            empty.write_bytes(b"")
            empty_result = check_file(empty)
            self.assertFalse(empty_result.ok)
            self.assertEqual(empty_result.exit_code, 1)
            self.assertEqual(codes(empty_result), ["EMPTY_FILE"])

            with self.assertRaises(FileNotFoundError):
                check_file(directory / "missing.bvh")
            with self.assertRaises(OSError):
                check_file(directory)
            bad_encoding = directory / "bad_encoding.bvh"
            bad_encoding.write_bytes(b"\xff\xfe\x00\x00\x81")
            with self.assertRaises(UnicodeDecodeError):
                check_file(bad_encoding)

    # ---- CLI ---------------------------------------------------------------
    def test_cli_exit_codes_json_and_text(self) -> None:
        fixture = ROOT / "examples" / "synthetic_reach.bvh"
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            broken = directory / "broken.bvh"
            broken.write_text(
                bvh_text(rows=["0 0 0 0 0 0", "1 NaN 0 0 0 0"], frames=2),
                encoding="utf-8",
            )

            ok_run = run_cli(str(fixture), "--json")
            self.assertEqual(ok_run.returncode, 0, ok_run.stderr)
            payload = json.loads(ok_run.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["exit_code"], 0)
            self.assertEqual(payload["file"], str(fixture))
            self.assertEqual(payload["summary"]["joints"], 8)
            self.assertEqual(payload["summary"]["end_sites"], 3)
            self.assertEqual(payload["summary"]["channels"], 27)
            self.assertEqual(payload["summary"]["frames"], 36)
            self.assertEqual(payload["summary"]["data_rows"], 36)
            self.assertEqual(payload["findings"], [])
            self.assertEqual(payload["counts"], {"high": 0, "medium": 0, "low": 0})

            text_run = run_cli(str(fixture))
            self.assertEqual(text_run.returncode, 0, text_run.stderr)
            self.assertIn("通过（无 high/medium 发现）", text_run.stdout)
            self.assertIn("摘要", text_run.stdout)
            self.assertIn("Synthetic_Hips", text_run.stdout)

            bad_run = run_cli(str(broken), "--json")
            self.assertEqual(bad_run.returncode, 1, bad_run.stderr)
            bad_payload = json.loads(bad_run.stdout)
            self.assertFalse(bad_payload["ok"])
            self.assertEqual(bad_payload["exit_code"], 1)
            self.assertEqual(codes_from_payload(bad_payload), ["NON_FINITE_VALUE"])

            missing = run_cli(str(directory / "does_not_exist.bvh"))
            self.assertEqual(missing.returncode, 2)
            self.assertEqual(missing.stdout, "")
            self.assertIn("无法读取", missing.stderr)

            bad_encoding = directory / "binary.bvh"
            bad_encoding.write_bytes(b"\xff\xfe\x00\x00\x81")
            decode_run = run_cli(str(bad_encoding))
            self.assertEqual(decode_run.returncode, 2)
            self.assertIn("无法读取或解码", decode_run.stderr)

            bad_arg = run_cli(str(fixture), "--max-root-step", "abc")
            self.assertEqual(bad_arg.returncode, 2)
            negative = run_cli(str(fixture), "--max-root-step", "-1")
            self.assertEqual(negative.returncode, 2)
            self.assertIn("--max-root-step", negative.stderr)
            nan_arg = run_cli(str(fixture), "--max-root-step", "nan")
            self.assertEqual(nan_arg.returncode, 2)
            no_file = run_cli()
            self.assertEqual(no_file.returncode, 2)

            version = run_cli("--version")
            self.assertEqual(version.returncode, 0)
            self.assertEqual(version.stdout.strip(), f"bvhcheck {__version__}")

    def test_cli_root_step_threshold_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jump.bvh"
            path.write_text(
                bvh_text(rows=["0 0 0 0 0 0", "1 0 0 0 0 0", "5 0 0 0 0 0"], frames=3),
                encoding="utf-8",
            )

            default_run = run_cli(str(path), "--json")
            self.assertEqual(default_run.returncode, 0, default_run.stderr)
            self.assertEqual(json.loads(default_run.stdout)["findings"], [])

            strict_run = run_cli(str(path), "--json", "--max-root-step", "3.9")
            self.assertEqual(strict_run.returncode, 1, strict_run.stderr)
            strict_payload = json.loads(strict_run.stdout)
            self.assertEqual(strict_payload["settings"], {"max_root_step": 3.9})
            self.assertEqual(
                codes_from_payload(strict_payload), ["ROOT_STEP_EXCEEDS_THRESHOLD"]
            )
            self.assertEqual(
                strict_payload["counts"], {"high": 0, "medium": 1, "low": 0}
            )
            finding = strict_payload["findings"][0]
            self.assertEqual(
                finding["details"], {"max_step": 4.0, "threshold": 3.9, "frame": 3}
            )

            strict_text = run_cli(str(path), "--max-root-step", "3.9")
            self.assertEqual(strict_text.returncode, 1, strict_text.stderr)
            self.assertIn("未通过", strict_text.stdout)
            self.assertIn("ROOT_STEP_EXCEEDS_THRESHOLD", strict_text.stdout)

            disabled_run = run_cli(str(path), "--json", "--no-root-step-check")
            self.assertEqual(disabled_run.returncode, 0, disabled_run.stderr)
            disabled_payload = json.loads(disabled_run.stdout)
            self.assertEqual(disabled_payload["settings"], {"max_root_step": None})
            self.assertEqual(disabled_payload["findings"], [])
            self.assertAlmostEqual(
                disabled_payload["summary"]["root_motion"]["max_step"], 4.0
            )

    # ---- 合成示例 fixture --------------------------------------------------
    def test_synthetic_example_fixture(self) -> None:
        fixture = ROOT / "examples" / "synthetic_reach.bvh"
        raw = fixture.read_text(encoding="utf-8")
        self.assertIn("ROOT Synthetic_Hips", raw)
        # 文件本身与随附说明都必须明确：这是合成数据，不是真实动捕。
        example_readme = (ROOT / "examples" / "README.md").read_text(encoding="utf-8")
        self.assertIn("合成", example_readme)
        self.assertIn("不是真实动捕", example_readme)

        result = check_file(fixture)
        self.assertTrue(result.ok, codes(result))
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.findings, ())
        summary = result.summary
        self.assertEqual(summary.joints, 8)
        self.assertEqual(summary.end_sites, 3)
        self.assertEqual(summary.channels, 27)
        self.assertEqual(summary.frames, 36)
        self.assertEqual(summary.data_rows, 36)
        self.assertAlmostEqual(summary.frame_time, 0.0333333)
        self.assertAlmostEqual(summary.fps, 1.0 / 0.0333333, places=4)
        self.assertAlmostEqual(summary.duration_seconds, 36 * 0.0333333, places=6)
        motion = summary.root_motion
        self.assertEqual(motion.root_name, "Synthetic_Hips")
        self.assertEqual(motion.axes, ("X", "Y", "Z"))
        self.assertAlmostEqual(motion.minimum["X"], -1.9994, delta=2e-4)
        self.assertAlmostEqual(motion.maximum["X"], 1.9957, delta=2e-4)
        self.assertAlmostEqual(motion.minimum["Y"], -0.5994, delta=2e-4)
        self.assertAlmostEqual(motion.maximum["Y"], 0.5994, delta=2e-4)
        self.assertAlmostEqual(motion.minimum["Z"], -0.4995, delta=2e-4)
        self.assertAlmostEqual(motion.maximum["Z"], 0.4995, delta=2e-4)
        self.assertAlmostEqual(motion.max_step, 0.42351, delta=2e-4)
        self.assertEqual(motion.max_step_at_frame, 36)
        # 默认阈值下平稳通过；把阈值收紧后同一文件应产生启发式提示。
        strict = check_file(fixture, max_root_step=0.1)
        self.assertFalse(strict.ok)
        self.assertEqual(codes(strict), ["ROOT_STEP_EXCEEDS_THRESHOLD"])


def codes_from_payload(payload: dict) -> list[str]:
    return [finding["code"] for finding in payload["findings"]]


if __name__ == "__main__":
    unittest.main(verbosity=2)
