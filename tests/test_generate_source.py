"""形象原型图生成（`scripts/character/generate_source.py`）的守卫。

**为什么这一步存在**：形象生成链以原型参考图「图1」为唯一原型，
没有它整条链**硬停**（`docs/本地素材回路.md` §3.5）。原型图原本是
**使用者的素材**（自己的原画）——那份东西丢了、换机器了、没入库，
链就断在这儿。

这一步把原型图变成**可再生的**：按 `model.json` 里写着的外观事实
（`look` / `persona` / `look_spec`）从文字生成一张。

**这里盯的是「prompt 全部来自模型」**：
写死了这个人的长相，换人就换不掉——生成出来的还是上一个人的东西。
仓库的老规矩（`tests/test_no_hardcoded_person.py`）也盯着同一件事。
"""
from __future__ import annotations

from aimkit import model as model_mod
from aimkit import paths as aim_paths

from _scripts import load_script

_MODEL = model_mod.load()
SLUG = _MODEL.person


def _module():
    """加载 `scripts/character/generate_source.py`（脚本不是包，按路径载入）。"""
    return load_script("character/generate_source.py")


def test_the_prompt_carries_this_persons_own_facts():
    """prompt 里必须有**这个人的**外观事实与身份。"""
    module = _module()
    prompt = module.build_prompt()

    assert _MODEL.look[:20] in prompt, "prompt 里没有这个人的外观描述"
    assert _MODEL.brand.get("name", "") in prompt, "prompt 里没有品牌名"
    persona = (_MODEL.persona or "").strip()
    if persona:
        assert persona[:20] in prompt, "prompt 里没有人格气质"


def test_the_prompt_carries_the_glasses_spec():
    """声明了眼镜，prompt 里就得有；**没声明一个字都不许提**。

    眼镜是这个人的事实（`look_spec.glasses`）——
    通用写法是「不戴眼镜」，写进 prompt 就等于硬加一副。
    """
    from aimkit import look as look_spec

    module = _module()
    prompt = module.build_prompt()

    if look_spec.has_glasses(_MODEL):
        assert look_spec.glasses_style(_MODEL) in prompt, "prompt 里没有眼镜款式"
        assert look_spec.glasses_color(_MODEL) in prompt, "prompt 里没有镜框颜色"
    else:
        assert "眼镜（必须戴）" not in prompt, "没声明眼镜却写进了 prompt"


def test_the_prompt_asks_for_a_blank_badge():
    """胸口那块白铭牌必须**留白**——章是后面用真实字体盖上去的。

    模型自己写出来的字是乱码（规范 §三）。所以 prompt 里要写死
    「保持空白纯白、绝对不要任何文字」。
    """
    module = _module()
    prompt = module.build_prompt()

    assert "白铭牌" in prompt, "prompt 里没有提那块白铭牌"
    assert "空白纯白" in prompt, "prompt 里没有要求铭牌留白"


def test_print_prompt_does_not_spend_anything(monkeypatch, capsys):
    """`--print-prompt` **只看，不生成**——不联网、不耗额度。"""
    module = _module()

    def _boom(*args, **kwargs):
        raise AssertionError("--print-prompt 不许调生成接口")

    monkeypatch.setattr(module, "call", _boom)
    assert module.main(["--print-prompt"]) == 0
    out = capsys.readouterr().out
    assert "白铭牌" in out, "没打印 prompt"


def test_the_source_path_is_the_one_the_model_declares():
    """原型图写到 **model.json 声明的位置**——路径的出处只有一处。

    别的地方（形象生成链、体检）都按 `assets.source` 找那张图；
    这里写到别处去，链照样找不到它。
    """
    module = _module()
    assert module.SOURCE_IMAGE == _MODEL.asset("source")
    assert module.SOURCE_IMAGE is not None
    assert aim_paths.person_assets_dir(SLUG) in module.SOURCE_IMAGE.parents
