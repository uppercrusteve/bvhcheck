"""原创的文本 BVH 容错解析器。

只解析 Biovision Hierarchy 文本格式的结构与数值，不复制任何第三方实现。
解析过程不会因坏输入抛异常，而是尽量继续并记录 Finding。
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .model import Finding

VALID_CHANNELS = (
    "Xposition",
    "Yposition",
    "Zposition",
    "Xrotation",
    "Yrotation",
    "Zrotation",
)
VALID_CHANNEL_SET = frozenset(VALID_CHANNELS)
POSITION_AXIS = {"Xposition": "X", "Yposition": "Y", "Zposition": "Z"}

RESERVED_KEYWORDS = frozenset(
    {
        "HIERARCHY",
        "ROOT",
        "JOINT",
        "END",
        "SITE",
        "OFFSET",
        "CHANNELS",
        "MOTION",
        "FRAMES",
        "FRAME",
    }
)

_NUMBER_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_NONFINITE_RE = re.compile(r"[+-]?(?:nan|inf(?:inity)?)", re.IGNORECASE)
_FRAMES_RE = re.compile(r"^FRAMES\s*:\s*(.*?)\s*$", re.IGNORECASE)
_FRAME_TIME_RE = re.compile(r"^FRAME\s+TIME\s*:\s*(.*?)\s*$", re.IGNORECASE)
_UINT_RE = re.compile(r"\d+")


def normalize_text(text: str) -> str:
    """去掉开头的一个 BOM，并把 CRLF / CR 统一成 LF（仅用于解析，不写回文件）。"""

    if text.startswith("\ufeff"):
        text = text[1:]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _classify_number(token: str) -> tuple[float | None, str]:
    """返回 (有限浮点值或 None, 状态)。状态为 ok / non_finite / not_numeric。"""

    if _NONFINITE_RE.fullmatch(token):
        return None, "non_finite"
    if not _NUMBER_RE.fullmatch(token):
        return None, "not_numeric"
    try:
        value = float(token)
    except ValueError:  # 理论上不会发生，保留防御
        return None, "not_numeric"
    if not math.isfinite(value):
        return None, "non_finite"
    return value, "ok"


@dataclass(frozen=True)
class Token:
    text: str
    line: int
    start: int
    end: int


class _TokenStream:
    """按需惰性切词的字符流；不会把庞大的 MOTION 数据区预先切成 Token。"""

    def __init__(self, text: str) -> None:
        self.text = text
        self._pos = 0
        self._line = 1
        self._buf: list[Token] = []

    def _read(self) -> Token | None:
        text = self.text
        n = len(text)
        i = self._pos
        line = self._line
        while i < n and text[i].isspace():
            if text[i] == "\n":
                line += 1
            i += 1
        if i >= n:
            self._pos = i
            self._line = line
            return None
        ch = text[i]
        if ch == "{" or ch == "}":
            token = Token(ch, line, i, i + 1)
            self._pos = i + 1
            self._line = line
            return token
        j = i
        while j < n and not text[j].isspace() and text[j] not in "{}":
            j += 1
        token = Token(text[i:j], line, i, j)
        self._pos = j
        self._line = line
        return token

    def peek(self, k: int = 0) -> Token | None:
        while len(self._buf) <= k:
            token = self._read()
            if token is None:
                break
            self._buf.append(token)
        if k < len(self._buf):
            return self._buf[k]
        return None

    def next(self) -> Token | None:
        token = self.peek(0)
        if token is not None:
            self._buf.pop(0)
        return token


@dataclass
class Node:
    kind: str
    name: str | None
    line: int
    offset: tuple[float, float, float] | None = None
    channels: list[str] = field(default_factory=list)
    children: list["Node"] = field(default_factory=list)


@dataclass
class MotionData:
    declared_frames: int | None = None
    frames_header_line: int | None = None
    frame_time: float | None = None
    data_rows: int = 0
    root_axes: list[str] = field(default_factory=list)
    # 与 data_rows 对齐：每行有效时为 root 位置向量（仅含实际声明的轴），否则为 None。
    root_samples: list[tuple[float, ...] | None] = field(default_factory=list)


@dataclass
class ParsedBvh:
    root: Node | None = None
    root_count: int = 0
    motion: MotionData | None = None
    joints: int = 0
    end_sites: int = 0
    total_channels: int = 0
    channel_layout_reliable: bool = True


class _HierarchyParser:
    def __init__(self, text: str, findings: list[Finding]) -> None:
        self.text = text
        self.stream = _TokenStream(text)
        self.findings = findings
        self.layout_reliable = True

    # ---- 基础工具 -------------------------------------------------------
    def emit(
        self,
        code: str,
        severity: str,
        message: str,
        line: int | None = None,
        **details: object,
    ) -> None:
        self.findings.append(
            Finding(
                code=code,
                severity=severity,
                message=message,
                line=line,
                details=dict(details),
            )
        )

    def _read_name_parts(self) -> list[Token]:
        parts: list[Token] = []
        while True:
            token = self.stream.peek()
            if token is None:
                break
            if token.text in ("{", "}") or token.text.upper() in RESERVED_KEYWORDS:
                break
            parts.append(self.stream.next())  # type: ignore[arg-type]
        return parts

    def _read_clause_args(self) -> list[Token]:
        args: list[Token] = []
        while True:
            token = self.stream.peek()
            if token is None:
                break
            if token.text in ("{", "}"):
                break
            upper = token.text.upper()
            if upper == "MOTION" or upper in RESERVED_KEYWORDS:
                break
            args.append(self.stream.next())  # type: ignore[arg-type]
        return args

    def _skip_optional_block(self) -> None:
        token = self.stream.peek()
        if token is None or token.text != "{":
            return
        depth = 0
        while True:
            current = self.stream.peek()
            if current is None:
                return
            if current.text.upper() == "MOTION" and depth > 0:
                return
            self.stream.next()
            if current.text == "{":
                depth += 1
            elif current.text == "}":
                depth -= 1
                if depth == 0:
                    return

    # ---- 顶层 -----------------------------------------------------------
    def parse(self) -> ParsedBvh:
        first = self.stream.peek()
        if first is None:
            self.emit(
                "EMPTY_FILE", "high", "文件为空或只包含空白，没有可解析的 BVH 内容。"
            )
            return ParsedBvh(channel_layout_reliable=True)

        if first.text.upper() == "HIERARCHY":
            self.stream.next()
        else:
            self.emit(
                "MISSING_HIERARCHY",
                "high",
                f"文件开头应为 'HIERARCHY'，实际为 '{first.text}'。",
                first.line,
                found=first.text,
            )

        roots: list[Node] = []
        while True:
            token = self.stream.peek()
            if token is None or token.text.upper() == "MOTION":
                break
            if token.text.upper() == "ROOT":
                node = self._parse_node("root")
                if roots:
                    self.emit(
                        "MULTIPLE_ROOTS",
                        "high",
                        f"BVH 只允许一个 ROOT；第 {token.line} 行出现第 {len(roots) + 1} 个 ROOT。",
                        token.line,
                        root_index=len(roots) + 1,
                    )
                roots.append(node)
                continue
            if token.text.upper() == "JOINT":
                self.emit(
                    "UNEXPECTED_TOKEN",
                    "high",
                    f"ROOT 之外出现 JOINT '{token.text}'；该节点不计入摘要。",
                    token.line,
                    token=token.text,
                )
                self._parse_node("joint")  # 消费该块，尽量避免级联噪声
                continue
            if token.text == "{":
                self.emit(
                    "UNEXPECTED_OPEN_BRACE",
                    "high",
                    "顶层出现多余的左花括号 '{'。",
                    token.line,
                )
                self.stream.next()
                continue
            if token.text == "}":
                self.emit(
                    "UNEXPECTED_CLOSE_BRACE",
                    "high",
                    "顶层出现没有匹配左花括号的右花括号 '}'。",
                    token.line,
                )
                self.stream.next()
                continue
            self.emit(
                "UNEXPECTED_TOKEN",
                "high",
                f"顶层出现意外标记 '{token.text}'（应为 ROOT 或 MOTION）。",
                token.line,
                token=token.text,
            )
            self.stream.next()

        if not roots:
            self.emit(
                "MISSING_ROOT", "high", "HIERARCHY 中没有可用的 ROOT 节点。", first.line
            )

        selected = roots[0] if roots else None
        joints = end_sites = total_channels = 0
        if selected is not None:
            joints, end_sites, total_channels = self._tree_stats(selected)

        motion: MotionData | None = None
        token = self.stream.peek()
        if token is not None and token.text.upper() == "MOTION":
            axes: list[str] = []
            ordered_indices: list[int] = []
            if selected is not None:
                axis_index: dict[str, int] = {}
                for index, channel in enumerate(selected.channels):
                    axis = POSITION_AXIS.get(channel)
                    if axis is not None and axis not in axis_index:
                        axis_index[axis] = index
                axes = [axis for axis in ("X", "Y", "Z") if axis in axis_index]
                ordered_indices = [axis_index[axis] for axis in axes]
            expected = (
                total_channels
                if (selected is not None and self.layout_reliable)
                else None
            )
            motion = self._parse_motion(token, axes, ordered_indices, expected)
        else:
            self.emit("MISSING_MOTION", "high", "HIERARCHY 之后缺少 MOTION 段。")

        return ParsedBvh(
            root=selected,
            root_count=len(roots),
            motion=motion,
            joints=joints,
            end_sites=end_sites,
            total_channels=total_channels,
            channel_layout_reliable=self.layout_reliable,
        )

    def _tree_stats(self, node: Node) -> tuple[int, int, int]:
        joints = 1 if node.kind in ("root", "joint") else 0
        end_sites = 1 if node.kind == "end" else 0
        channels = len(node.channels) if node.kind in ("root", "joint") else 0
        for child in node.children:
            c_joints, c_ends, c_channels = self._tree_stats(child)
            joints += c_joints
            end_sites += c_ends
            channels += c_channels
        return joints, end_sites, channels

    # ---- 节点 -----------------------------------------------------------
    def _parse_node(self, kind: str) -> Node:
        keyword = self.stream.next()
        assert keyword is not None
        parts = self._read_name_parts()
        name = " ".join(part.text for part in parts) if parts else None
        node = Node(kind=kind, name=name, line=keyword.line)
        if kind in ("root", "joint") and not parts:
            self.emit(
                "MISSING_NODE_NAME",
                "high",
                f"{kind.upper()} 缺少节点名称。",
                keyword.line,
            )
        self._parse_body(node, keyword)
        return node

    def _parse_end_site(self) -> Node:
        keyword = self.stream.next()  # End
        assert keyword is not None
        self.stream.next()  # Site
        parts = self._read_name_parts()
        name = " ".join(part.text for part in parts) if parts else None
        # End Site 的可选标签只被保留用于展示/定位；重复或未被引用都不算问题。
        node = Node(kind="end", name=name, line=keyword.line)
        self._parse_body(node, keyword)
        return node

    def _handle_offset(self, node: Node, args: list[Token], line: int) -> None:
        raw = [arg.text for arg in args]
        if len(args) != 3:
            self.emit(
                "BAD_OFFSET",
                "high",
                f"节点 '{node.name or node.kind}' 的 OFFSET 需要恰好 3 个有限数值，实际得到 {len(args)} 个：{raw}。",
                line,
                values=raw,
            )
            return
        values: list[float] = []
        bad = False
        for index, arg in enumerate(args, 1):
            value, status = _classify_number(arg.text)
            if status != "ok":
                bad = True
                reason = (
                    "不是有限数值（NaN/Inf）"
                    if status == "non_finite"
                    else "不是合法数值"
                )
                self.emit(
                    "BAD_OFFSET",
                    "high",
                    f"节点 '{node.name or node.kind}' 的 OFFSET 第 {index} 个值 '{arg.text}' {reason}。",
                    arg.line,
                    index=index,
                    value=arg.text,
                )
            else:
                assert value is not None
                values.append(value)
        if not bad and len(values) == 3:
            node.offset = (values[0], values[1], values[2])

    def _handle_channels(self, node: Node, args: list[Token], keyword: Token) -> None:
        label = node.name or node.kind
        if not args:
            self.layout_reliable = False
            self.emit(
                "BAD_CHANNELS",
                "high",
                f"节点 '{label}' 的 CHANNELS 缺少通道数量和名称。",
                keyword.line,
                raw=[],
            )
            return
        count_token = args[0]
        name_tokens = args[1:]
        names = [token.text for token in name_tokens]
        node.channels = names

        if not _UINT_RE.fullmatch(count_token.text):
            self.layout_reliable = False
            self.emit(
                "BAD_CHANNELS",
                "high",
                f"节点 '{label}' 的 CHANNELS 数量必须是非负整数，实际为 '{count_token.text}'。",
                count_token.line,
                value=count_token.text,
            )
        else:
            declared = int(count_token.text)
            if declared != len(names):
                self.layout_reliable = False
                self.emit(
                    "CHANNEL_COUNT_MISMATCH",
                    "high",
                    f"节点 '{label}' 声明 {declared} 个通道，但列出了 {len(names)} 个名称。",
                    keyword.line,
                    declared=declared,
                    listed=len(names),
                    names=names,
                )

        seen: set[str] = set()
        for token in name_tokens:
            name = token.text
            if name not in VALID_CHANNEL_SET:
                self.emit(
                    "UNKNOWN_CHANNEL",
                    "high",
                    f"节点 '{label}' 含未知通道名 '{name}'；合法名称为 {'、'.join(VALID_CHANNELS)}。",
                    token.line,
                    channel=name,
                    node=label,
                )
            if name in seen:
                self.emit(
                    "DUPLICATE_CHANNEL",
                    "high",
                    f"节点 '{label}' 的通道 '{name}' 重复出现。",
                    token.line,
                    channel=name,
                    node=label,
                )
            seen.add(name)

    def _parse_body(self, node: Node, keyword: Token) -> None:
        label = node.name or node.kind
        first = self.stream.peek()
        opened = False
        open_line: int | None = None
        body_possible = True

        if first is not None and first.text == "{":
            self.stream.next()
            opened = True
            open_line = first.line
        else:
            found = first.text if first is not None else "文件结尾"
            line = first.line if first is not None else keyword.line
            self.emit(
                "MISSING_OPEN_BRACE",
                "high",
                f"节点 '{label}' 缺少左花括号 '{{'（在 '{found}' 之前）。",
                line,
            )
            if first is None or first.text == "}" or first.text.upper() == "MOTION":
                body_possible = False

        offset_seen = False
        channels_seen = False
        if body_possible:
            while True:
                token = self.stream.peek()
                if token is None:
                    if opened:
                        self.emit(
                            "UNCLOSED_BRACE",
                            "high",
                            f"节点 '{label}' 的左花括号 '{{'（第 {open_line} 行）没有匹配的右花括号。",
                            open_line,
                        )
                    break
                if token.text.upper() == "MOTION":
                    if opened:
                        self.emit(
                            "UNCLOSED_BRACE",
                            "high",
                            f"节点 '{label}' 的左花括号 '{{'（第 {open_line} 行）在 MOTION 之前没有闭合。",
                            open_line,
                        )
                    break
                if token.text == "}":
                    self.stream.next()
                    break
                if token.text == "{":
                    self.emit(
                        "UNEXPECTED_OPEN_BRACE",
                        "high",
                        f"节点 '{label}' 内出现意外多余的左花括号 '{{'。",
                        token.line,
                    )
                    self.stream.next()
                    continue
                upper = token.text.upper()
                if upper == "OFFSET":
                    self.stream.next()
                    args = self._read_clause_args()
                    if offset_seen:
                        self.emit(
                            "DUPLICATE_OFFSET",
                            "high",
                            f"节点 '{label}' 出现重复的 OFFSET；只采用第一次出现的值。",
                            token.line,
                        )
                    else:
                        offset_seen = True
                        self._handle_offset(node, args, token.line)
                    continue
                if upper == "CHANNELS":
                    self.stream.next()
                    args = self._read_clause_args()
                    if node.kind == "end":
                        self.emit(
                            "CHANNELS_ON_END_SITE",
                            "high",
                            f"End Site '{label}' 不应声明 CHANNELS。",
                            token.line,
                        )
                        channels_seen = True
                        continue
                    if channels_seen:
                        self.emit(
                            "DUPLICATE_CHANNELS",
                            "high",
                            f"节点 '{label}' 在同一节点内出现多条 CHANNELS；无法确定列映射。",
                            token.line,
                        )
                        self.layout_reliable = False
                        continue
                    channels_seen = True
                    self._handle_channels(node, args, token)
                    continue
                if upper == "JOINT":
                    node.children.append(self._parse_node("joint"))
                    continue
                if upper == "ROOT":
                    self.emit(
                        "UNEXPECTED_ROOT",
                        "high",
                        f"节点 '{label}' 内出现嵌套的 ROOT；ROOT 只能位于 HIERARCHY 顶层。",
                        token.line,
                    )
                    node.children.append(self._parse_node("root"))
                    continue
                if upper == "END":
                    following = self.stream.peek(1)
                    if following is not None and following.text.upper() == "SITE":
                        if node.kind == "end":
                            self.emit(
                                "UNEXPECTED_TOKEN",
                                "high",
                                "End Site 内不能嵌套另一个 End Site；已跳过该块。",
                                token.line,
                                token="End Site",
                            )
                            self.stream.next()
                            self.stream.next()
                            self._skip_optional_block()
                        else:
                            node.children.append(self._parse_end_site())
                        continue
                    self.emit(
                        "UNEXPECTED_TOKEN",
                        "high",
                        f"节点 '{label}' 内出现意外标记 'End'（应为 'End Site'）。",
                        token.line,
                        token=token.text,
                    )
                    self.stream.next()
                    continue
                if upper in ("HIERARCHY", "FRAME", "FRAMES", "SITE"):
                    self.emit(
                        "UNEXPECTED_TOKEN",
                        "high",
                        f"节点 '{label}' 内出现意外标记 '{token.text}'。",
                        token.line,
                        token=token.text,
                    )
                    self.stream.next()
                    continue
                self.emit(
                    "UNEXPECTED_TOKEN",
                    "high",
                    f"节点 '{label}' 块内出现未知标记 '{token.text}'。",
                    token.line,
                    token=token.text,
                )
                self.stream.next()

        if not offset_seen:
            self.emit(
                "MISSING_OFFSET", "high", f"节点 '{label}' 缺少 OFFSET。", keyword.line
            )
        if node.kind in ("root", "joint") and not channels_seen:
            self.emit(
                "MISSING_CHANNELS",
                "high",
                f"{node.kind.upper()} '{label}' 缺少 CHANNELS。",
                keyword.line,
            )
            self.layout_reliable = False

    # ---- MOTION ---------------------------------------------------------
    def _parse_motion(
        self,
        motion_tok: Token,
        axes: list[str],
        ordered_indices: list[int],
        expected: int | None,
    ) -> MotionData:
        motion = MotionData(root_axes=list(axes))
        base_line = motion_tok.line
        segment = self.text[motion_tok.start :]
        entries: list[tuple[int, str]] = []
        for offset, raw_line in enumerate(segment.split("\n")):
            content = raw_line.strip()
            if content:
                entries.append((base_line + offset, content))

        if not entries:
            self.emit(
                "MISSING_MOTION",
                "high",
                "HIERARCHY 之后缺少 MOTION 段。",
                motion_tok.line,
            )
            return motion
        first_line, first_content = entries[0]
        if first_content.upper() != "MOTION":
            self.emit(
                "MALFORMED_MOTION_HEADER",
                "high",
                f"MOTION 行格式不正确：'{first_content}'。",
                first_line,
            )

        index = 1
        frames_seen = False
        if index < len(entries):
            line_no, content = entries[index]
            match = _FRAMES_RE.match(content)
            if match:
                frames_seen = True
                motion.frames_header_line = line_no
                index += 1
                raw = match.group(1)
                if _UINT_RE.fullmatch(raw):
                    motion.declared_frames = int(raw)
                else:
                    self.emit(
                        "BAD_FRAMES",
                        "high",
                        f"Frames 必须是非负整数，实际为 '{raw}'。",
                        line_no,
                        value=raw,
                    )
        if not frames_seen:
            line = entries[index][0] if index < len(entries) else motion_tok.line
            self.emit(
                "MISSING_FRAMES_HEADER",
                "high",
                "MOTION 之后缺少 'Frames: <非负整数>' 头。",
                line,
            )

        frame_time_seen = False
        if index < len(entries):
            line_no, content = entries[index]
            match = _FRAME_TIME_RE.match(content)
            if match:
                frame_time_seen = True
                index += 1
                raw = match.group(1)
                value, status = _classify_number(raw)
                if status == "ok" and value is not None and value > 0:
                    motion.frame_time = value
                else:
                    self.emit(
                        "BAD_FRAME_TIME",
                        "high",
                        f"Frame Time 必须为正的有限数值（秒），实际为 '{raw}'。",
                        line_no,
                        value=raw,
                    )
        if not frame_time_seen:
            line = entries[index][0] if index < len(entries) else motion_tok.line
            self.emit(
                "MISSING_FRAME_TIME",
                "high",
                "MOTION 之后缺少 'Frame Time: <正数>' 头。",
                line,
            )

        for row_index, (line_no, content) in enumerate(entries[index:]):
            motion.data_rows += 1
            tokens = content.split()
            width_ok = True
            if expected is not None and len(tokens) != expected:
                width_ok = False
                self.emit(
                    "COLUMN_COUNT_MISMATCH",
                    "high",
                    f"第 {row_index + 1} 行数据应有 {expected} 个通道值，实际有 {len(tokens)} 个。",
                    line_no,
                    row=row_index + 1,
                    expected=expected,
                    actual=len(tokens),
                )
            values: list[float | None] = []
            numeric_ok = True
            for column, token_text in enumerate(tokens, 1):
                value, status = _classify_number(token_text)
                if status == "ok":
                    values.append(value)
                else:
                    numeric_ok = False
                    values.append(None)
                    if status == "non_finite":
                        self.emit(
                            "NON_FINITE_VALUE",
                            "high",
                            f"第 {row_index + 1} 行第 {column} 列的值 '{token_text}' 不是有限数（NaN/Inf）。",
                            line_no,
                            row=row_index + 1,
                            column=column,
                            value=token_text,
                        )
                    else:
                        self.emit(
                            "BAD_DATA_VALUE",
                            "high",
                            f"第 {row_index + 1} 行第 {column} 列的值 '{token_text}' 不是合法数值。",
                            line_no,
                            row=row_index + 1,
                            column=column,
                            value=token_text,
                        )
            if axes:
                if expected is not None and width_ok and numeric_ok:
                    motion.root_samples.append(
                        tuple(values[i] for i in ordered_indices)
                    )  # type: ignore[misc]
                else:
                    motion.root_samples.append(None)

        if (
            motion.declared_frames is not None
            and motion.declared_frames != motion.data_rows
        ):
            difference = motion.data_rows - motion.declared_frames
            direction = "多" if difference > 0 else "少"
            self.emit(
                "ROW_COUNT_MISMATCH",
                "high",
                f"Frames 声明 {motion.declared_frames} 帧，但实际解析到 {motion.data_rows} 行数据（{direction} {abs(difference)} 行）。",
                motion.frames_header_line,
                expected=motion.declared_frames,
                actual=motion.data_rows,
                difference=difference,
            )
        return motion


def parse_bvh(text: str) -> tuple[ParsedBvh, list[Finding]]:
    """解析文本 BVH，返回 (结构化的解析结果, 发现列表)。不抛格式异常。"""

    findings: list[Finding] = []
    normalized = normalize_text(text)
    parsed = _HierarchyParser(normalized, findings).parse()
    return parsed, findings
