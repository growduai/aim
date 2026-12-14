"""`aim run` —— 统一运行信封（`engine.run/1`）。

把「跑一条能力」从**散的命令行参数**升级成**一份机器可读的请求与结果**：

    aim run --request req.json --result result.json

**为什么要有它**：调用方要按产物信封追产物——每次引擎调用都得说清
「输入是什么、产出了什么、状态如何」。散的命令行说不清这些：
产物路径靠调用方自己拼，诊断是人类可读的文本，状态只有退出码。
信封把它们落成 JSON，调用方拿它登记产物、判步骤状态。

## 形状

请求（`engine.run/1`）：

- `schema` / `engine` / `capability`：哪版信封、哪个引擎、哪条能力；
- `inputs`：`[{"name": …, "path": …}]`——输入产物引用，路径是**绝对路径**
  （调用方管着自己的文件放哪儿）；
- `params`：能力的参数表——v1 里 aim 的能力不收参数，
  给了不认的键当场拒绝（严一点，免得拼错参数还装作跑成了）；
- `task`：`{"id": …, "step": …}`——任务关联，引擎**只回显不解释**。

结果（`engine.result/1`）：

- `status`：契约层那四个词（`ok` / `usage` / `precondition` / `failed`）。
  **它是「这次跑」的粗档，不是能力自己的码**——码在 `exit_code` 里原样；
- `exit_code`：能力的退出码，**原样**；
- `artifacts`：`[{"name": …, "path": …, "kind": …}]`——**声明前先验存在**，
  不许声明不存在的产物；
- `diagnostics`：失败时把标准错误的行带出来（截短），成功就是空表；
- `report`：**报告类能力（doctor）的产出行**——体检的结论本身。
  它不是诊断（诊断是「没跑成」的话），是这次跑的东西；跑活的
  （编译类）没有这一项。stdout 与 stderr 都收——doctor 把缺什么
  打在 stdout，把「契约读不了」打在 stderr，调用方两样都要；
- `task`：回显请求里的那份。

## aim 的码是它自己那份

`doctor` 的退出码不是契约层那套：`0` 齐、`1` 缺素材（渲染会降级，
**不算错**——体检的结论就是「缺什么」，报出来正是它的本职）、
`2` 契约读不了。信封的映射：

- `0` / `1` → `ok`：**跑完了**。缺不缺东西看 `exit_code` 与 `report`，
  调用方按 aim 体检自己的口径读码（v-people 那边的映射表
  `services/exit_code.rs` 只有一份，别处不许另造）；
- `2` → `precondition`：契约读不了——东西没准备好，改好再来；
- 其余 → `failed`。

把 `1` 映成 `failed` 的话，调用方会把「缺素材」当成「这次跑失败」，
该继续的导出被掐断——码是码，跑是跑，两件事别混。

## 边界

- **同步，不做常驻服务**：run 是一次阻塞调用，退出即完成。取消是
  调用方把子进程杀掉（单机桌面应用，调用方管着进程生命周期）——
  `cancel --job` 那种 job 登记**属于异步服务**，本仓没有常驻服务，
  就没有 job 可查；这不是缺，是边界。
- **只登「敢让机器一条请求就跑」的能力**：适配表里只有 `doctor`
  （只读、不消耗额度）。生成类脚本消耗生成额度、素材类会写文件，
  目录里它们标 `run: false`、审批 `quota`——**信封只收
  `approval == "none"` 的能力**，不在适配表里，信封当场拒绝。
- **请求坏了也交一份结果**：调用方的流程以 `result.json` 为准——
  只要命令行的 `--request`/`--result` 给对了，哪怕请求内容全错，
  也写一份 `status: usage` 的结果再退 1，不留调用方对着空文件猜。
"""
from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import cli
from .paths import AIM_ROOT

REQUEST_SCHEMA = "engine.run/1"
RESULT_SCHEMA = "engine.result/1"

#: 截短口径：行数与单行长度都封顶——引擎输出是不可信输入，
#: 别把整段日志塞进一份机器要解析的文件。
行数上限 = 20
单行上限 = 200


class 信封错误(Exception):
    """请求信封不合规（缺键、schema 不对、参数不认）。→ 用法错（1）。"""


@dataclass(frozen=True)
class 适配:
    """一条 run 能力的接法：收哪些输入、出不出报告、argv 怎么拼。

    **输入名住在命令表里**（`cli.py` 的契约四格），接法只管把它拼进
    argv——信封与目录是同一份事实，不各说各话。
    """

    capability: str
    出报告: bool
    拼argv: Callable[[dict, cli.Command], list[str]]

    @property
    def 声明(self) -> cli.Command:
        """这条能力在命令表里的声明（目录与信封的共同出处）。"""
        命令 = cli.找能力(self.capability)
        assert 命令 is not None, f"适配表里的 {self.capability!r} 不在命令表里"
        return 命令


def _输入路径(请求: dict, 名字: str) -> Path:
    """按名字取一条输入的绝对路径；没有就报用法错。

    **输入必须有这个名字**：能力按名字认输入，位置无关——
    调用方多给一条别的输入不影响，少给正主就跑不成立。
    """
    inputs = 请求.get("inputs")
    if not isinstance(inputs, list) or not inputs:
        raise 信封错误(f"能力 {请求.get('capability')!r} 需要 inputs（至少一条）")
    for 一条 in inputs:
        if not isinstance(一条, dict):
            raise 信封错误("inputs 的每条都要是键值映射")
        if 一条.get("name") == 名字:
            路径 = 一条.get("path")
            if not isinstance(路径, str) or not 路径.strip():
                raise 信封错误(f"输入 {名字!r} 的 path 要是非空字符串")
            return Path(路径)
    raise 信封错误(f"inputs 里没有名字为 {名字!r} 的输入")


def _拼体检argv(请求: dict, 声明: cli.Command) -> list[str]:
    """体检：目录声明的第一个输入 → 位置参数（doctor 与直调同形）。"""
    return ["python3", "scripts/doctor.py", str(_输入路径(请求, 声明.inputs[0]))]


#: run 能力。**只登敢让机器一条请求就跑的**：doctor 只读、不耗额度。
#: 生成类（耗额度）、素材类（写文件）都进不来——请求点名就报用法错。
_适配们 = (
    适配("doctor", True, _拼体检argv),
)
_适配表: dict = {a.capability: a for a in _适配们}


def _读请求(路径: Path) -> dict:
    """读并验请求信封。schema、engine、未知键都严格——错就用法错。"""
    try:
        请求 = json.loads(路径.read_text(encoding="utf-8"))
    except OSError as exc:
        raise 信封错误(f"请求读不了：{exc}") from exc
    except json.JSONDecodeError as exc:
        raise 信封错误(f"请求不是合法 JSON：{exc}") from exc
    if not isinstance(请求, dict):
        raise 信封错误("请求要是一个键值映射")
    if 请求.get("schema") != REQUEST_SCHEMA:
        raise 信封错误(
            f"schema 要是 {REQUEST_SCHEMA!r}，来了 {请求.get('schema')!r}"
        )
    if 请求.get("engine") != "aim":
        raise 信封错误(f"engine 要是 'aim'，来了 {请求.get('engine')!r}")
    已知键 = {"schema", "engine", "capability", "inputs", "params", "task"}
    多余 = sorted(set(请求) - 已知键)
    if 多余:
        raise 信封错误(f"请求里有这一版信封不认的键：{多余}")
    capability = 请求.get("capability")
    if not isinstance(capability, str) or not capability.strip():
        raise 信封错误("capability 要是非空字符串")
    params = 请求.get("params", {})
    if not isinstance(params, dict):
        raise 信封错误("params 要是一个键值映射")
    if params:
        raise 信封错误(f"这一版信封里 aim 的能力不收参数，来了：{sorted(params)}")
    task = 请求.get("task")
    if task is not None and not isinstance(task, dict):
        raise 信封错误("task 要是一个键值映射（引擎只回显不解释）")
    return 请求


def _状态(退出码: int) -> str:
    """退出码 → 契约层那四个词。**aim 的码是它自己那份**（见模块 docstring）。"""
    if 退出码 in (0, 1):
        # 0 齐、1 缺素材——体检都算「跑完了」；缺不缺看码与 report。
        return "ok"
    if 退出码 == 2:
        return "precondition"  # 契约读不了：东西没准备好，改好再来。
    return "failed"


def _截短(文本: str) -> list[str]:
    """把一段输出截成合规的行——行数与单行都封顶。"""
    行们 = [行.strip() for 行 in 文本.splitlines() if 行.strip()]
    return [行[:单行上限] for 行 in 行们[:行数上限]]


def execute(request路径: str, result路径: str) -> int:
    """跑一次运行信封。返回值就是这条命令的退出码。"""
    结果: dict = {
        "schema": RESULT_SCHEMA,
        "engine": "aim",
        "capability": "",
        "status": "usage",
        "exit_code": 1,
        "artifacts": [],
        "diagnostics": [],
    }
    退出码 = 1
    try:
        请求 = _读请求(Path(request路径))
        capability = 请求["capability"]
        结果["capability"] = capability
        适配项 = _适配表.get(capability)
        if 适配项 is None:
            raise 信封错误(f"能力 {capability!r} 不接受运行信封")
        if 请求.get("task") is not None:
            结果["task"] = 请求["task"]
        proc = subprocess.run(
            [sys.executable, *适配项.拼argv(请求, 适配项.声明)[1:]],
            cwd=str(AIM_ROOT),
            capture_output=True,
            text=True,
        )
        退出码 = proc.returncode
        结果["exit_code"] = 退出码
        结果["status"] = _状态(退出码)
        # **报告是报告类能力的产出**：stdout 与 stderr 都收——
        # doctor 把缺什么打在 stdout，把「契约读不了」打在 stderr。
        if 适配项.出报告:
            结果["report"] = _截短(proc.stdout + "\n" + proc.stderr)
        if 退出码 not in (0, 1):
            结果["diagnostics"] = _截短(proc.stderr)
    except 信封错误 as exc:
        结果["diagnostics"] = [str(exc)[:单行上限]]
    结果路径 = Path(result路径)
    结果路径.parent.mkdir(parents=True, exist_ok=True)
    结果路径.write_text(
        json.dumps(结果, ensure_ascii=False), encoding="utf-8"
    )
    return 退出码


def 用法() -> str:
    return (
        "用法：aim run --request <请求.json> --result <结果.json>\n"
        "\n"
        "统一运行信封：读一份机器可读的请求（engine.run/1），\n"
        "跑它点名的能力，写一份机器可读的结果（engine.result/1）。\n"
        "同步阻塞：退出即完成；取消由调用方杀进程。"
    )
