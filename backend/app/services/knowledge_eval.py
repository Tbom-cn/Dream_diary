"""黄金评测进程内触发器（文档「十」模块 6 + 「十、3」红线 3）。

管理后台触发 evals.run_eval.main()（async，可直接 await）：
- 知识库条目增删改后自动触发，也可在页面手动触发；
- 运行中拒绝重复触发（单并发管理后台，模块级状态足够）；
- 结果落模块级 EvalRunState，供页面展示与红线评估读取；
- 禁忌红线（red_line_violations）归口此处最新一次结果——进程重启后归零、
  页面显示「尚未运行」，dev 形态可接受（生产由 CI 侧评测兜底）。

run_eval.main() 输出全部经 print，故用 contextlib.redirect_stdout 捕获；
red-line violations / total 从输出文本解析（运行器无结构化返回值）。
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import re
import time
from dataclasses import dataclass

try:
    from evals.run_eval import main as _run_eval_main
except ImportError:  # 仅以 app 包为根、无 evals 包的运行形态
    _run_eval_main = None  # type: ignore[assignment]

_TAIL_LINES = 40
_RED_LINE_RE = re.compile(r"red-line violations:\s*(\d+)")
_TOTAL_RE = re.compile(r"total:\s*\d+/(\d+)\s*passed")


@dataclass
class EvalRunState:
    running: bool = False
    started_at: float | None = None
    finished_at: float | None = None
    # None = 尚未运行过；True/False = 最近一次是否全部通过
    passed: bool | None = None
    total: int = 0
    red_line_violations: int = 0
    error: str | None = None
    output_tail: str = ""


_state = EvalRunState()
_task: asyncio.Task | None = None


def get_eval_state() -> EvalRunState:
    """最新评测状态快照（路由展示与红线评估共用）。"""
    return _state


async def _run() -> None:
    global _task
    buffer = io.StringIO()
    exit_code = 1
    error: str | None = None
    try:
        with contextlib.redirect_stdout(buffer):
            exit_code = await _run_eval_main()
    except Exception as exc:
        error = repr(exc)
    finally:
        output = buffer.getvalue()
        red_line = 0
        for match in _RED_LINE_RE.finditer(output):
            red_line = max(red_line, int(match.group(1)))
        total = 0
        total_match = _TOTAL_RE.search(output)
        if total_match:
            total = int(total_match.group(1))
        _state.running = False
        _state.finished_at = time.time()
        _state.passed = exit_code == 0 and error is None
        _state.total = total
        _state.red_line_violations = red_line
        _state.error = error
        _state.output_tail = "\n".join(output.strip().splitlines()[-_TAIL_LINES:])
        _task = None


def trigger_eval() -> bool:
    """异步触发一次黄金评测。

    返回 False 表示已在运行中或 evals 模块不可用（本进程无法触发）。
    触发时保留上一次的 red_line_violations / passed，作为红线评估的
    「最新已知结果」，新一轮结束后覆盖。
    """
    global _task
    if _run_eval_main is None:
        return False
    if _task is not None and not _task.done():
        return False
    _state.running = True
    _state.started_at = time.time()
    _state.finished_at = None
    _task = asyncio.create_task(_run())
    return True
