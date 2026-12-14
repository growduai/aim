"""**运行信封**要站得住：请求坏了也交一份结果，码与报告不掺水。

**为什么这是条守卫**：`aim run` 是给**下游**（v-people 平台）的
产物信封用的——调用方拿 `result.json` 判步骤状态、读体检报告。
信封要是「请求写错就静默退出」「把体检的结论当成跑挂了」，
调用方的流程就建在沙子上。

守四件事：

1. **只要 `--request`/`--result` 给对了，结果文件就一定在**——
   哪怕请求内容全错（坏 JSON、不认的 schema），也写一份
   `status: usage` 的结果再退 1。调用方对着空文件猜，比拿到
   一份「我错了」的结果糟得多。
2. **aim 的码是它自己那份**——`doctor` 的 `1` 是体检结论
   （缺素材，渲染会降级，不算错），信封说 `ok`、码原样、
   缺什么在 `report` 里；`2`（契约读不了）才是 `precondition`。
   把 `1` 映成失败，调用方会把「缺素材」当成「这次跑失败」。
3. **严进**：schema 不对、引擎不对、不认的键、不收的参数，
   一律用法错（1）——严一点，免得拼错参数还装作跑成了。
4. **只登敢跑的能力**——适配表里只有 `doctor`（只读、不耗额度）；
   生成类（耗额度）、素材类（写文件）不在表里，信封当场拒绝。
"""
from __future__ import annotations

import dataclasses
import json
import subprocess
import sys
from pathlib import Path

from aimkit import cli as cli_mod
from aimkit import model as model_mod
from aimkit import paths
from aimkit import run as run_mod

AIM_ROOT = paths.AIM_ROOT
AIM_CMD = AIM_ROOT / "aim"


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _契约(tmp_path: Path, **覆盖: object) -> Path:
    """写一份能读的契约（素材指到不存在的地方——doctor 该报缺）。"""
    data: dict = {
        "schema": model_mod.SCHEMA_VERSION,
        "person": "someone",
        "voice": {"voice_id": "v"},
        "identity": {"name": "n"},
        "assets": {"mascot": "assets/character/mascot.png"},
    }
    data.update(覆盖)
    return _write(tmp_path / "model.json", json.dumps(data, ensure_ascii=False))


def _request(tmp_path: Path, **覆盖: object) -> Path:
    请求: dict = {
        "schema": run_mod.REQUEST_SCHEMA,
        "engine": "aim",
        "capability": "doctor",
        "inputs": [{"name": "契约", "path": str(_契约(tmp_path))}],
    }
    请求.update(覆盖)
    return _write(tmp_path / "request.json", json.dumps(请求, ensure_ascii=False))


def _run_facade(request: Path, result: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable, str(AIM_CMD), "run",
            "--request", str(request),
            "--result", str(result),
        ],
        cwd=str(AIM_ROOT), capture_output=True, text=True,
    )


def _读结果(result: Path) -> dict:
    assert result.is_file(), f"结果文件不在：{result}——信封保证有结果"
    parsed = json.loads(result.read_text(encoding="utf-8"))
    assert parsed["schema"] == run_mod.RESULT_SCHEMA
    assert parsed["engine"] == "aim"
    return parsed


def test_doctor_runs_through_the_envelope(tmp_path: Path) -> None:
    """**体检的结论是产出不是失败**：缺素材（码 1）→ status ok、码原样。"""
    result = tmp_path / "out" / "result.json"
    proc = _run_facade(_request(tmp_path), result)
    assert proc.returncode == 1, f"素材不在，doctor 该退 1：\n{proc.stderr}"
    parsed = _读结果(result)
    assert parsed["status"] == "ok", "码 1 是体检结论（缺素材），不是这次跑挂了"
    assert parsed["exit_code"] == 1, "码要原样——调用方按 aim 自己那份口径读它"
    assert parsed["capability"] == "doctor"
    assert parsed["artifacts"] == [], "体检只读不写，没有产物可声明"
    assert parsed["diagnostics"] == [], "跑完了就没有诊断——结论在 report 里"
    assert parsed["report"], "report 是体检的产出，不许是空的"
    assert any("mascot" in 行 for 行 in parsed["report"]), parsed["report"]


def test_a_broken_contract_maps_to_precondition(tmp_path: Path) -> None:
    """**契约读不了（码 2）→ precondition**：东西没准备好，改好再来。"""
    result = tmp_path / "result.json"
    坏契约 = _write(tmp_path / "坏.json", "不是 JSON")
    request = _write(
        tmp_path / "request.json",
        json.dumps(
            {
                "schema": run_mod.REQUEST_SCHEMA,
                "engine": "aim",
                "capability": "doctor",
                "inputs": [{"name": "契约", "path": str(坏契约)}],
            },
            ensure_ascii=False,
        ),
    )
    proc = _run_facade(request, result)
    assert proc.returncode == 2, f"契约读不了该退 2，实际 {proc.returncode}"
    parsed = _读结果(result)
    assert parsed["status"] == "precondition"
    assert parsed["exit_code"] == 2
    assert parsed["diagnostics"], "没跑成要有诊断"
    assert any("契约读不了" in 行 for 行 in parsed["report"]), parsed["report"]


def test_a_broken_request_still_writes_a_result(tmp_path: Path) -> None:
    """**请求全错也要交一份结果**——调用方的流程以 result.json 为准。"""
    result = tmp_path / "result.json"
    坏请求 = _write(tmp_path / "request.json", "不是 JSON")
    proc = _run_facade(坏请求, result)
    assert proc.returncode == 1, f"请求坏了该退 1（用法错），实际 {proc.returncode}"
    parsed = _读结果(result)
    assert parsed["status"] == "usage"
    assert parsed["artifacts"] == []
    assert parsed["diagnostics"], "坏了要说清坏在哪儿"


def test_a_wrong_schema_is_rejected(tmp_path: Path) -> None:
    result = tmp_path / "result.json"
    proc = _run_facade(_request(tmp_path, schema="engine.run/99"), result)
    assert proc.returncode == 1
    parsed = _读结果(result)
    assert parsed["status"] == "usage"
    assert any("schema" in 行 for 行 in parsed["diagnostics"])


def test_a_wrong_engine_is_rejected(tmp_path: Path) -> None:
    """信封的 engine 要对上仓：aid 的请求递给 aim，当场拒绝。"""
    result = tmp_path / "result.json"
    proc = _run_facade(_request(tmp_path, engine="aid"), result)
    assert proc.returncode == 1
    parsed = _读结果(result)
    assert parsed["status"] == "usage"
    assert any("engine" in 行 for 行 in parsed["diagnostics"])


def test_unknown_keys_and_params_are_rejected(tmp_path: Path) -> None:
    """严进：这一版信封不认的键、不收的参数，都当场拒绝。"""
    result = tmp_path / "result.json"
    proc = _run_facade(_request(tmp_path, 冒出来的键=1), result)
    assert proc.returncode == 1
    parsed = _读结果(result)
    assert parsed["status"] == "usage"

    result2 = tmp_path / "result2.json"
    proc = _run_facade(_request(tmp_path, params={"format": "json"}), result2)
    assert proc.returncode == 1
    parsed = _读结果(result2)
    assert parsed["status"] == "usage"


def test_a_missing_input_is_named(tmp_path: Path) -> None:
    """能力按**名字**认输入：少给正主要点名，别让人对着空 inputs 猜。"""
    result = tmp_path / "result.json"
    请求 = _request(tmp_path)
    请求.write_text(
        json.dumps(
            {
                "schema": run_mod.REQUEST_SCHEMA,
                "engine": "aim",
                "capability": "doctor",
                "inputs": [{"name": "别的", "path": "/tmp/x"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    proc = _run_facade(请求, result)
    assert proc.returncode == 1
    parsed = _读结果(result)
    assert any("契约" in 行 for 行 in parsed["diagnostics"])


def test_the_envelope_follows_the_table_not_a_hardcoded_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """信封的输入名读**命令表**——与目录是同一份声明。

    **反向验证**：把表里的输入名改掉，信封的行为得跟着变——
    这个名字要是在 run.py 里手抄了一份，改表就不起作用，这条当场红。
    目录说收什么输入，调用方（v-people）照着拼请求；
    信封与目录各说各话，缝就是两套，漂移只是时间问题。
    """
    旧 = cli_mod.找能力("doctor")
    assert 旧 is not None
    改名 = dataclasses.replace(旧, inputs=("别的名",))
    monkeypatch.setattr(cli_mod, "COMMANDS", (改名,))

    # **进程内跑**（execute）：monkeypatch 传不进子进程——
    # 验的是「信封读表」，不是「子进程读盘上的表」。
    result = tmp_path / "result.json"
    码 = run_mod.execute(str(_request(tmp_path)), str(result))
    assert 码 == 1, f"表里改了输入名，旧请求该被拒：{码}"
    parsed = _读结果(result)
    assert parsed["status"] == "usage"
    assert any("别的名" in 行 for 行 in parsed["diagnostics"]), parsed["diagnostics"]


def test_generation_capabilities_do_not_take_the_envelope(tmp_path: Path) -> None:
    """**生成类不走信封**：耗额度的动作不给「一条请求就跑」的入口。"""
    result = tmp_path / "result.json"
    proc = _run_facade(_request(tmp_path, capability="character generate"), result)
    assert proc.returncode == 1
    parsed = _读结果(result)
    assert parsed["status"] == "usage"
    assert any("不接受运行信封" in 行 for 行 in parsed["diagnostics"])


def test_the_task_reference_is_echoed(tmp_path: Path) -> None:
    """任务关联**只回显不解释**：请求里给什么，结果里原样带回来。"""
    result = tmp_path / "result.json"
    task = {"id": "t-1", "step": "identity-check"}
    proc = _run_facade(_request(tmp_path, task=task), result)
    assert proc.returncode == 1
    parsed = _读结果(result)
    assert parsed["task"] == task


def test_the_catalog_marks_which_capabilities_take_the_envelope() -> None:
    """目录里的 `run` 标志与适配表一致——下游按目录发现，不靠口头约定。"""
    catalog = {entry["id"]: entry for entry in cli_mod._capabilities()}
    for entry in catalog.values():
        assert isinstance(entry["run"], bool), f"{entry['id']} 的 run 不是布尔"
    for 适配项 in run_mod._适配们:
        assert catalog[适配项.capability]["run"] is True, (
            f"{适配项.capability} 在适配表里，目录却没标 run"
        )
    消耗额度的 = catalog["character generate"]
    assert 消耗额度的["run"] is False, "生成类不该标 run"


def test_the_facade_answers_run_help() -> None:
    proc = subprocess.run(
        [sys.executable, str(AIM_CMD), "run", "--help"],
        cwd=str(AIM_ROOT), capture_output=True, text=True,
    )
    assert proc.returncode == 0
    assert "--request" in proc.stdout
