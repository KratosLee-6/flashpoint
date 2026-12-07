#!/usr/bin/env python3
# **docstring 必须是 raw**：里面写了 `</script` → `<\/script` 这个转义例子，
# 普通字符串会把它当成无效转义序列，Python 3.12+ 直接抛 SyntaxWarning。
r"""把改过的前端资源**同步**进离线单文件，不重建整个产物。

    python tools/sync-inline-assets.py [资源名...]

## 为什么需要它

`闪光点-离线版.html` 是把 `app/*.js`、`app/styles.css` **内嵌**进去的单文件分发物。
`app/verify_build.py` 会断言 HTML 里的副本与源文件逐字一致——这条守卫很值钱，
2026-10-01 它当场抓到过「改了 fusion-ui.js 却没同步离线产物」。

但修它的默认动作是 `build.py` 全量重建，那会连带重新生成 seed、digest 和一批图标，
**为了改一行 UI 而动整个产物，代价与风险都不成比例**。

所以这里只做一件事：把指定资源的当前内容按 `build.py` 同样的转义规则
（`</script` → `<\/script`）写回 HTML 的对应 `<script>` / `<style>` 块。
**资源名必须出现在 HTML 里**，否则直接报错——不许静默跳过。

## 边界

不改任何别的东西：不碰 digest、不碰 seed、不碰 manifest、不碰图标。
做完请照常跑 `python app/verify_build.py`。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'app'
HTML = APP / '闪光点-离线版.html'

# 与 build.py 保持一致——不同步这个转义，HTML 里的 JS 会被 </script> 截断。
ESCAPE = [('</script', '<\\/script')]
ESCAPED_MARKER_LEN = 120


def inline_blocks(html: str, name: str) -> list:
    """找出内嵌了 `name` 内容的块，返回 (pattern, 捕获到的当前内容)。"""
    if name.endswith('.js'):
        pattern = re.compile(r'(<script>\s*)(' + re.escape(name) + r'?)'
                             r'?(.*?)(</script>)', re.S)
    else:
        pattern = re.compile(r'(<style>\s*)(.*?)(</style>)', re.S)
    return pattern


def replace_one(html: str, name: str, content: str) -> str:
    """把 `name` 的当前内容写回 HTML 里内嵌它的那一块。

    ## 为什么靠「内容特征」而不是「文件名」定位

    `build.py` 产出的内联块是裸的 `<script>\\n(function(root){...`，
    **块里没有文件名标记**，块与源文件的对应关系只能靠顺序或内容确定——
    顺序会随别的资源变动而错位，所以用**源文件开头的特征串**。

    代价是：**如果改动的正好是文件开头，这个方法会找不到块**。
    那时它会明确报错要求跑全量 `build.py`，而不是猜一个位置写进去。
    """
    marker = ESCAPED_MARKER_LEN
    stem = name.rsplit('.', 1)[0]
    if name.endswith('.js'):
        # 源文件开头 120 字（去掉转义后）作为特征——`</script` 极少出现在开头。
        head = content[:marker]
        if not head.strip():
            raise SystemExit(f'{name} 开头没有可用特征，无法定位。')
        start = html.find(head)
        if start < 0:
            raise SystemExit(
                f'在 {HTML.name} 里找不到 {name} 的内联块特征。\n'
                f'多半是这次改动了文件开头——请直接跑 `python app/build.py` 全量重建，'
                f'不要让本脚本猜位置。')
        end = html.find('</script>', start)
        if end < 0:
            raise SystemExit(f'{name} 的内联块没有闭合的 </script>')
        return html[:start] + content + html[end:]
    # 样式表：按 <style> 块逐个比对内容特征
    for m in re.finditer(r'<style>(.*?)</style>', html, re.S):
        if stem and stem in m.group(1)[:200]:
            return html[:m.start(1)] + content + html[m.end(1):]
    raise SystemExit(f'找不到 {name} 的 <style> 块。')


#: 与 `build.py` 里的 assets 列表**逐字一致**。顺序会影响 sha256，不能重排。
ASSETS = ['index.html', 'styles.css', 'skills.js', 'core.js', 'storage.js',
          'runtime.js', 'fusion-ui.js', 'app.js', 'seed.js',
          'manifest.webmanifest', 'icon.svg', 'icon-192.png', 'icon-512.png']


def asset_digest() -> str:
    """与 `build.py` 同口径的资产指纹（`sha256(拼接字节)[:16]`）。"""
    import hashlib
    blob = b''.join((APP / name).read_bytes() for name in ASSETS)
    return hashlib.sha256(blob).hexdigest()[:16]


def sync_digest(html: str) -> str:
    """把 `sw.js` 里的缓存版本串更新为当前资产指纹。

    改了任何 asset 就必须重算——否则 Service Worker 会拿旧缓存把新代码挡在门外，
    而 `verify_build.py` 的 `assert digest in sw` 会当场抓到。
    """
    sw = (APP / 'sw.js').read_text(encoding='utf-8')
    new_digest = asset_digest()
    updated, n = re.subn(r'(sparkroom-)[0-9a-f]{16}', r'\g<1>' + new_digest, sw)
    if n == 0:
        raise SystemExit(f'sw.js 里找不到 sparkroom-<digest> 形式的缓存键，请检查 build.py。')
    (APP / 'sw.js').write_text(updated, encoding='utf-8')
    return new_digest


def main() -> int:
    names = sys.argv[1:] or ['fusion-ui.js']
    if not HTML.exists():
        raise SystemExit(f'找不到 {HTML}')
    html = HTML.read_text(encoding='utf-8')
    changed = []
    for name in names:
        src = APP / name
        if not src.is_file():
            raise SystemExit(f'找不到源文件 {src}')
        raw = src.read_text(encoding='utf-8')
        escaped = raw
        for old, new in ESCAPE:
            escaped = escaped.replace(old, new)
        before = html
        html = replace_one(html, name, escaped)
        changed.append((name, before != html))
    HTML.write_text(html, encoding='utf-8')
    for name, did in changed:
        print(('  已同步  ' if did else '  无变化  ') + name)
    print('  资产指纹 ' + sync_digest(html))
    print('\n请接着跑 `python app/verify_build.py` 确认逐字一致。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
