"""路径**只有一处出处**——`aimkit/paths.py`。

**为什么这是条规矩**：同一个目录名写两遍，改的时候只改一处，
另一处就指错地方——而且**不报错**（路径指错，脚本照样跑，只是找不到
文件或者找错了文件）。

这条守卫盯三件事：

1. **素材目录从 `paths` 拿**——脚本里不许自己拼 `assets/voice`。
2. **`paths` 里不许有没人引用的函数**——悬着的路径是死代码
   （以前 `samples_dir()` 就没人引用：定义了，没人对，删了才知道）。
3. **临时目录也是路径**——探针音频不许写死在 `/tmp` 里
   （全机共享，两个人撞在一起；也没人知道上次的残留是哪来的）。
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from aimkit import paths

AIM_ROOT = Path(__file__).resolve().parents[1]


def _python_files() -> list[Path]:
    return sorted(
        p for p in AIM_ROOT.rglob("*.py")
        if ".git" not in p.parts and "__pycache__" not in p.parts
    )


def _code_strings(path: Path) -> list[str]:
    """文件里的**字符串字面量**（文档字符串不算）。

    文档字符串里写「探针落在 `models/<slug>/assets/voice/_probe/`」
    是给人看的说明；**代码里**出现同一个路径才是「自己拼路径」。
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef,
                             ast.AsyncFunctionDef, ast.ClassDef)):
            doc = ast.get_docstring(node, clean=False)
            if doc:
                docstrings.add(doc)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value not in docstrings:
                out.append(node.value)
    return out


# ---- 目录从 paths 拿 -----------------------------------------------------


def test_the_voice_dir_is_under_the_person_assets():
    """参照录音 / 样音住在 `models/<slug>/assets/voice/`。"""
    assert paths.voice_dir("growdu") == \
        paths.person_assets_dir("growdu") / "voice"
    assert paths.voice_dir("growdu") == \
        paths.MODELS_DIR / "growdu" / "assets" / "voice"


def test_the_probe_dir_is_under_the_voice_dir():
    """探针目录在音色目录底下——**跟着这个人走**。"""
    assert paths.voice_probe_dir("growdu") == \
        paths.voice_dir("growdu") / "_probe"


def test_the_probe_files_are_never_committed():
    """探针音频**不入库**——`assets/` 整个在 `.gitignore` 里。"""
    gitignore = (AIM_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "/models/*/assets/" in gitignore, \
        "素材目录必须整个不入库（探针音频住在里面）"


@pytest.mark.parametrize("needle", ["assets/voice", "/tmp/pron"])
def test_no_script_builds_these_paths_by_hand(needle):
    """脚本里**不许自己拼**这些路径——从 `aimkit.paths` 拿。"""
    me = Path(__file__).resolve()
    offenders = []
    for path in _python_files():
        if path.resolve() == me:
            continue  # 这条守卫自己就写着这两个词
        for text in _code_strings(path):
            if needle in text:
                offenders.append(f"{path.relative_to(AIM_ROOT)}: {text!r}")
    assert not offenders, "自己拼路径了：\n" + "\n".join(offenders)


# ---- 不许有悬着的路径 ----------------------------------------------------


def test_every_helper_in_paths_is_used_somewhere():
    """`paths` 里每个函数都得有人用——没人用的就是死代码。

    以前 `samples_dir()` 定义了、没人引用：`.gitignore` 里那条
    `/assets/samples/` 与 `tests/` 里那条指的是**仓根的**素材目录，
    跟 `models/<slug>/assets/samples` 不是一回事——所以它一直悬着，
    没人发现。悬着的路径有两个坏处：改了没人跟着改；
    读代码的人以为那里有个目录。

    **自己定义自己不算「有人用」**（定义行从搜索范围里去掉）；
    **这条守卫自己也不算**——它提到那个名字是为了说明缺陷。
    """
    me = Path(__file__).resolve()
    paths_file = AIM_ROOT / "aimkit" / "paths.py"
    source = paths_file.read_text(encoding="utf-8")
    names = re.findall(r"^def (\w+)\(", source, flags=re.MULTILINE)
    assert names, "paths.py 里一个函数都没有？"

    haystacks = [
        # 定义行本身不算——把 `def xxx(` 抹掉，剩下的引用才算
        re.sub(r"^def \w+\(", "def (", source, flags=re.MULTILINE),
    ]
    for path in _python_files():
        if path.resolve() == me or path.resolve() == paths_file.resolve():
            continue  # 守卫自己不算；paths.py 用抹掉定义行的那份
        haystacks.append(path.read_text(encoding="utf-8"))
    for document in sorted(AIM_ROOT.rglob("*.md")):
        haystacks.append(document.read_text(encoding="utf-8"))

    for name in names:
        pattern = re.compile(rf"\b{name}\b")
        assert any(pattern.search(text) for text in haystacks), \
            f"paths.{name}() 没人用——悬着的路径是死代码"


# ---- 文档也得指向同一处 --------------------------------------------------


@pytest.mark.parametrize("document", ["README.md", "specs/平台契约.md"])
def test_the_documents_point_at_the_helper(document):
    """文档里那几处音色目录**要指向 `paths`**——不然改目录只改一处。"""
    text = (AIM_ROOT / document).read_text(encoding="utf-8")
    assert "voice_dir" in text, f"{document} 没指向 aimkit.paths.voice_dir()"
