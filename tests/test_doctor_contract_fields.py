"""体检要**查契约段**——`identity` / `look` / `persona` / `brand` 的文字字段。

**以前是个洞**：把 `model.json` 复制到别处，把 `brand.token` 清空、
`persona` 清空、`identity` 清空，`doctor` 一声不响——**什么都没报**。
契约里最要命的几段（这个人是谁、什么性格、什么品牌词）空着，
体检却说是「齐了」。

**为什么判据要跟下游写成一样**：跨仓零 import，两边各判各的——
所以「哪些字段算缺、怎么算缺」必须**写成一样的**，否则同一个契约
在这边说齐了、在那边说缺了。空 = 还没定（去空白后为空即缺）。

**为什么只报不挡**：按本仓 AGENTS.md「空 = 还没定，不是错误」——
这些字段空着**不挡**（`severity: warning`），退出码不动。
（`look_spec.vest_color` 与 `look_spec.headset` 由「形象规格」那组判，
判据一样；但那两条本来就挡着退出码——既有口径，本轮不动。）
"""
from __future__ import annotations

import json

import pytest

from aimkit import model as model_mod

from _scripts import load_script

#: 下游（v-people 平台）判的那一套软缺项——**判据要写成一样的**。
#: 前九条归「契约段」这组（只报不挡），后两条归「形象规格」那组
#: （既有口径：空即缺，且本来就挡着退出码）。
SOFT_FIELDS = [
    ("identity.name", "aim.doctor.identity.name"),
    ("identity.role", "aim.doctor.identity.role"),
    ("identity.positioning", "aim.doctor.identity.positioning"),
    ("identity.audience", "aim.doctor.identity.audience"),
    ("look", "aim.doctor.look.description"),
    ("persona", "aim.doctor.persona.text"),
    ("brand.token", "aim.doctor.brand.token"),
    ("brand.tagline", "aim.doctor.brand.tagline"),
    ("brand.site", "aim.doctor.brand.site"),
    ("look_spec.vest_color", "aim.doctor.look.vest_color"),
    ("look_spec.headset", "aim.doctor.look.headset"),
]

#: 契约段那组（**只报不挡**的九条）。
REPORT_ONLY_FIELDS = SOFT_FIELDS[:9]


@pytest.fixture(scope="module")
def doctor():
    return load_script("doctor.py", name="aim_script_doctor_contract")


def _complete_model(tmp_path, name="model.json") -> str:
    """一份**别的都齐**的契约——只剩契约段的字段可变。"""
    data = {
        "schema": model_mod.SCHEMA_VERSION,
        "person": "someone",
        "voice": {"voice_id": "v", "pitch": -1, "speed": 1.33},
        "identity": {"name": "站名", "role": "角色", "positioning": "定位",
                     "audience": "受众"},
        "look": "外观描述",
        "persona": "一整段人格",
        "brand": {
            "token": "品牌词",
            "tagline": "标语",
            "site": "落版",
            "clips": {"intro": "assets/brand/clips/intro.mp4",
                      "outro": "assets/brand/clips/outro.mp4"},
            "audio": {"intro": "assets/brand/audio/intro.wav",
                      "outro": "assets/brand/audio/outro.wav"},
            "windows": "brand_windows.json",
            "backgrounds": {"intro": "prompt", "outro": "prompt"},
            "colors": {"deep": "#001122", "light": "#FFEEDD"},
        },
        "look_spec": {"glasses": {"style": "方形", "color": "#111111"},
                      "vest_color": "#112233",
                      "badge_icon_color": "#445566",
                      "badge_text_color": "#778899",
                      "headset": "耳麦"},
        "assets": {"mascot": "assets/character/mascot.png"},
    }
    for relative in ("assets/character/mascot.png",
                     "assets/brand/clips/intro.mp4",
                     "assets/brand/clips/outro.mp4",
                     "assets/brand/audio/intro.wav",
                     "assets/brand/audio/outro.wav",
                     "brand_windows.json"):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x", encoding="utf-8")
    target = tmp_path / name
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(target)


def _with(tmp_path, dotted: str, value: str) -> str:
    """把契约里某个字段改成 `value`（点分路径）。"""
    data = json.loads(open(_complete_model(tmp_path), encoding="utf-8").read())
    parts = dotted.split(".")
    node = data
    for part in parts[:-1]:
        node = node[part]
    node[parts[-1]] = value
    target = tmp_path / f"model-{dotted.replace('.', '-')}.json"
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(target)


def _report(doctor, capsys, path) -> dict:
    doctor.main([path, "--format", "json"])
    return json.loads(capsys.readouterr().out)


def _rule(payload: dict, rule_id: str) -> dict:
    for result in payload["results"]:
        if result["rule_id"] == rule_id:
            return result
    raise AssertionError(f"报告里没有这条：{rule_id}")


# ---- 查得到 --------------------------------------------------------------


@pytest.mark.parametrize("dotted, rule_id", SOFT_FIELDS)
def test_every_soft_field_has_a_rule(doctor, capsys, tmp_path, dotted, rule_id):
    """下游判的那一套，**这边一条都不能少**。"""
    payload = _report(doctor, capsys, _complete_model(tmp_path))
    ids = {r["rule_id"] for r in payload["results"]}
    for _, wanted in SOFT_FIELDS:
        assert wanted in ids, f"缺这条规则：{wanted}"


@pytest.mark.parametrize("dotted, rule_id", SOFT_FIELDS)
def test_an_empty_field_is_reported_as_a_failure(doctor, capsys, tmp_path, dotted, rule_id):
    """空 = 还没定——**要报出来**（以前一声不响）。"""
    path = _with(tmp_path, dotted, "")
    result = _rule(_report(doctor, capsys, path), rule_id)
    assert result["status"] == "fail", result
    assert result["evidence"].strip(), result


@pytest.mark.parametrize("dotted, rule_id", REPORT_ONLY_FIELDS)
def test_a_filled_field_passes(doctor, capsys, tmp_path, dotted, rule_id):
    """填了就该过——不然这条规则就是永远红的。"""
    payload = _report(doctor, capsys, _complete_model(tmp_path))
    result = _rule(payload, rule_id)
    assert result["status"] == "pass", result


# ---- 只报不挡 ------------------------------------------------------------


@pytest.mark.parametrize("dotted, rule_id", REPORT_ONLY_FIELDS)
def test_the_contract_fields_do_not_block(doctor, capsys, tmp_path, dotted, rule_id):
    """契约段空着**不挡**：退出码不动。

    「空 = 还没定，不是错误」——挡了就是把这个人的确认流程卡死，
    而下游自己也在判同一套（各判各的）。
    """
    path = _with(tmp_path, dotted, "")
    result = _rule(_report(doctor, capsys, path), rule_id)
    assert result["severity"] == "warning", result


def test_emptying_the_contract_fields_does_not_change_the_exit_code(
        doctor, capsys, tmp_path):
    """**空一片也不改退出码**——改了就跨仓炸（下游按退出码判齐不齐）。"""
    complete = _complete_model(tmp_path)
    doctor.main([complete])
    before = capsys.readouterr().out

    empty = tmp_path / "empty.json"
    data = json.loads(open(complete, encoding="utf-8").read())
    data["identity"] = {}
    data["look"] = ""
    data["persona"] = ""
    data["brand"]["token"] = ""
    data["brand"]["tagline"] = ""
    data["brand"]["site"] = ""
    empty.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    doctor.main([str(empty)])
    after = capsys.readouterr().out

    def _missing(text: str) -> int:
        for line in text.splitlines():
            if line.startswith("缺 "):
                return int(line.split()[1])
        return 0

    assert _missing(before) == _missing(after), (before, after)


def test_the_contract_fields_are_reported_in_json(doctor, capsys, tmp_path):
    """它们**在 JSON 里报出来**——文本那份逐字不变（下游在解析文本）。"""
    data = json.loads(open(_complete_model(tmp_path), encoding="utf-8").read())
    data["brand"]["token"] = ""
    target = tmp_path / "no-token.json"
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    doctor.main([str(target)])
    text = capsys.readouterr().out
    assert "品牌词" not in text, "文本输出变了——下游在解析它"
