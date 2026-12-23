"""落版头像裁剪（`scripts/character/make_avatar.py`）的守卫。

**头像以前没有生成路径**——落版那一块要么使用者自己放一张，要么空着。
空着不像话：落版是「这个人是谁」的落点。

这一步**从立绘上裁**（同一个角色、同一套配色），不联网、不耗额度。

**这里盯三件事**：

1. 产出是**正方形**——落版上是个圆，方图裁成圆才不露边；
2. 裁的是**上半身**而不是随机一块——取景按主体的包围盒算，
   **不写死坐标**（换人、换姿势都不用改这里）；
3. 产出**不是空的**——透明图裁出透明，等于没裁。
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from _scripts import load_script


def _module():
    """加载 `scripts/character/make_avatar.py`（脚本不是包，按路径载入）。"""
    return load_script("character/make_avatar.py")


def _subject(size: int = 400) -> Image.Image:
    """一张假的立绘：下半截是身体，上半截是头（中间一条明显的界）。"""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pixels = np.array(image)
    # 头：上半截的方块；身体：下半截的窄条。
    pixels[40:200, 120:280] = (200, 210, 220, 255)
    pixels[200:360, 150:250] = (30, 60, 110, 255)
    return Image.fromarray(pixels, "RGBA")


def test_the_avatar_is_square():
    """产出是**正方形**——落版上是个圆。"""
    import tempfile
    from pathlib import Path

    module = _module()
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "mascot.png"
        _subject().save(source)
        out = module.crop_head(source, size=256)

    assert out.size == (256, 256), out.size


def test_the_crop_takes_the_head_not_the_body():
    """裁的是**头**——上半身那一块，不是身体也不是空白。

    判据：产出里必须有**头那块浅色**，
    而且它的位置在**上半截**（落版上的脸要在中间偏上）。
    """
    import tempfile
    from pathlib import Path

    module = _module()
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "mascot.png"
        _subject().save(source)
        out = module.crop_head(source, size=256)

    arr = np.array(out.convert("RGBA"))
    head = (arr[:, :, 0] > 150) & (arr[:, :, 2] > 150) & (arr[:, :, 3] > 0)
    body = (arr[:, :, 2] > 80) & (arr[:, :, 0] < 80) & (arr[:, :, 3] > 0)

    assert head.any(), "裁出来没有头——那一块是空的"
    assert not body.all(), "裁出来全是身体"
    rows = np.where(head.any(axis=1))[0]
    assert rows[0] < 128, f"头不在上半截（起始行 {rows[0]}）——裁错地方了"


def test_the_avatar_is_not_blank():
    """产出**不是全透明的**——透明图裁出透明，等于没裁。"""
    import tempfile
    from pathlib import Path

    module = _module()
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "mascot.png"
        _subject().save(source)
        out = module.crop_head(source, size=256)

    alpha = np.array(out.convert("RGBA"))[:, :, 3]
    assert alpha.max() > 0, "产出一片透明——立绘的包围盒算错了"
    assert (alpha > 0).sum() > 256 * 256 * 0.2, "画面的绝大部分是空的"
