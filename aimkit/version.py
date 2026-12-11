"""程序版本号——**只有一处出处**（仓根的 `VERSION` 文件）。

**为什么不在代码里写一个字符串**：版本号写在两处（代码常量 + 文档），
涨版本时必有一头忘了改。文件是数据，读取器各归各层——和
`rules/model-schema.json` 一个道理，只是那个跨仓、这个只在本仓。

`aim --version` 打印它；`scripts/doctor.py` 的 JSON 报告也带上它，
让下游一眼看出**这份报告是哪一版工具出的**。
"""
from __future__ import annotations

from . import paths

#: 版本号文件读不出来时的兜底值。
#:
#: 兜底而不是报错：`--version` 是给人看的，文件丢了不该把人挡在门外；
#: 真正靠版本号做判断的地方（doctor 的 JSON）会原样带上这个兜底值。
#:
#: **兜底值里不带数字**——版本号**只有一处出处**（那个文件）。
#: 兜底值长得像个版本号，就成了第二个出处。
FALLBACK = "unknown"


def version() -> str:
    """程序版本号（形如 `x.y.z`）。读不到 `VERSION` 文件时给兜底值。"""
    try:
        text = paths.VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return FALLBACK
    return text or FALLBACK
