"""契约里的路径**不许越界**，`person` **必须等于目录名**。

**为什么路径要拦**：契约里的路径是**给下游看的**——下游只读 JSON，
按里面写的相对位置取文件（缝是文件）。以前 `resolve()` 是
`base / path` 一把梭：绝对路径照单全收，`../` 也不拦。
于是 `assets.mascot` 写上 `../../别人的素材/x.png` 也照样加载——
**下游会读到这个人目录之外的文件**。这是契约坏了，不是「还没定」，
所以**报错**，不静默改写（改写出来的路径下游也跟着走，只是错得更隐蔽）。

**为什么 `person` 要等于目录名**：README 说 `person` 就是目录名
（`models/<slug>/`），但**没有守卫**——目录 `alice/` 里放着
`person: bob` 的契约，谁都看不出不对；换人的时候更糟：
两个目录都写着同一个人。

**为什么只在 `models/<slug>/` 布局下判**：下游（v-people 平台）
把契约导到别处（`data/works/model.json`，目录名不是人的标识），
那不是本仓布局——拿本仓的约定去判它，会把平台那份好好的契约
判成坏的，体检直接退出 2（契约读不了）——**跨仓炸**。
"""
from __future__ import annotations

import json

import pytest

from aimkit import model as model_mod
from aimkit import paths

from _scripts import load_script


def _write(tmp_path, data, name="model.json"):
    target = tmp_path / name
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return target


def _base() -> dict:
    return {
        "schema": model_mod.SCHEMA_VERSION,
        "person": "someone",
        "voice": {"voice_id": "v"},
    }


# ---- 路径不许越界 --------------------------------------------------------


def test_a_relative_path_under_the_base_is_fine(tmp_path):
    assert model_mod.resolve(tmp_path, "assets/character/m.png") == \
        tmp_path / "assets/character/m.png"


def test_an_absolute_path_inside_the_base_is_kept_as_it_is(tmp_path):
    absolute = tmp_path / "somewhere" / "mascot.png"
    assert model_mod.resolve(tmp_path, str(absolute)) == absolute


def test_a_path_that_climbs_out_is_an_error(tmp_path):
    """`../` 越界 = 契约坏了。"""
    with pytest.raises(model_mod.ModelError) as excinfo:
        model_mod.resolve(tmp_path, "../别人的素材/mascot.png")
    message = str(excinfo.value)
    assert "越界" in message, message


def test_an_absolute_path_outside_the_base_is_an_error(tmp_path):
    """绝对路径**不能照单全收**——它能指到机器上任何地方。"""
    with pytest.raises(model_mod.ModelError):
        model_mod.resolve(tmp_path, "/etc/passwd")


def test_a_model_with_an_escaping_asset_path_does_not_load(tmp_path):
    data = _base()
    data["assets"] = {"mascot": "../../别人的素材/mascot.png"}
    target = _write(tmp_path, data)
    with pytest.raises(model_mod.ModelError):
        model_mod.load(str(target))


def test_a_model_with_an_escaping_brand_path_does_not_load(tmp_path):
    """品牌层的路径也是路径——越界一样是硬错误。"""
    data = _base()
    data["brand"] = {"clips": {"intro": "../../别人的素材/intro.mp4"}}
    target = _write(tmp_path, data)
    with pytest.raises(model_mod.ModelError):
        model_mod.load(str(target))


def test_the_person_model_still_loads():
    """仓里这个人的契约**照旧加载**——别把下游搞红。"""
    loaded = model_mod.load(str(paths.model_path("growdu")))
    assert loaded.person == "growdu"
    assert loaded.assets["mascot"].name == "growdu_character_2k_nobg.png"


# ---- person = 目录名 -----------------------------------------------------


def test_the_person_must_match_the_directory_in_this_repo_layout(
        tmp_path, monkeypatch):
    """本仓布局（`models/<slug>/`）里，`person` 必须等于目录名。"""
    people = tmp_path / "models"
    (people / "alice").mkdir(parents=True)
    target = people / "alice" / "model.json"
    target.write_text(json.dumps(_base(), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(model_mod.paths, "MODELS_DIR", people)

    with pytest.raises(model_mod.ModelError) as excinfo:
        model_mod.load(str(target))
    message = str(excinfo.value)
    assert "someone" in message and "alice" in message, message


def test_a_matching_person_loads(tmp_path, monkeypatch):
    people = tmp_path / "models"
    (people / "alice").mkdir(parents=True)
    data = _base()
    data["person"] = "alice"
    target = people / "alice" / "model.json"
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(model_mod.paths, "MODELS_DIR", people)

    assert model_mod.load(str(target)).person == "alice"


def test_a_contract_from_another_layout_still_loads(tmp_path):
    """**别的布局不判**——下游把契约导到 `data/works/model.json`，
    目录名不是人的标识。那份契约好好的，不能被判成坏的。"""
    works = tmp_path / "works"
    works.mkdir()
    target = works / "model.json"
    target.write_text(json.dumps(_base(), ensure_ascii=False), encoding="utf-8")
    assert model_mod.load(str(target)).person == "someone"


# ---- 体检看得见 ----------------------------------------------------------


def test_the_doctor_reports_a_broken_contract_as_exit_two(tmp_path, capsys):
    """路径越界 → 契约坏了 → 退出码 2（不是「缺东西」的 1）。"""
    doctor = load_script("doctor.py", name="aim_script_doctor_pathsafety")
    data = _base()
    data["assets"] = {"mascot": "../../别人的素材/mascot.png"}
    target = _write(tmp_path, data)

    code = doctor.main([str(target)])
    err = capsys.readouterr().err
    assert code == 2
    assert "契约读不了" in err
    assert "越界" in err
