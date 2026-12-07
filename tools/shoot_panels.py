"""按面板定位重拍界面截图（视口图）。

为什么要有这个脚本（2026-10-21）：原来的 shot() 只截**当前视口**，而页面在
材料审查之后就一直停在材料面板不动 → 后面 4 张截图的 sha256 完全相同，
归档里 `05-请求预览.png` 显示的其实是材料面板、`06-已发送等待模型.png`
显示的其实是碰撞失败画面。**截图和文件名对不上 = 参赛材料里的假证据。**

这个脚本按**面板**定位：找到面板 → 滚到视口顶部 → 截视口图，一张图 = 一个面板。

不跑完整碰撞：模型配置、连接探测、请求预览、方向规则四个面板在
「准备 + 确认上下文 + 探测 + 预览」之后就能截到。
「已发送」面板需要真的发一次（慢模型 25 分钟），所以发出去 5 秒截完就关浏览器。

    python tools/shoot_panels.py --port 4189 --model MiniMax-M3.1-Flash \
        --endpoint https://api.minimaxi.com/v1/chat/completions \
        --key-file api-key-minimax --out Temp/panels
"""
import os
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
P = Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / 'skillhub-packs'
PORT = int(sys.argv[sys.argv.index('--port') + 1]) if '--port' in sys.argv else 4189
MODEL = sys.argv[sys.argv.index('--model') + 1] if '--model' in sys.argv else 'MiniMax-M3.1-Flash'
ENDPOINT = (sys.argv[sys.argv.index('--endpoint') + 1] if '--endpoint' in sys.argv
            else 'https://api.minimaxi.com/v1/chat/completions')
KEYFILE = sys.argv[sys.argv.index('--key-file') + 1] if '--key-file' in sys.argv else 'api-key-minimax'
OUT = Path(sys.argv[sys.argv.index('--out') + 1]) if '--out' in sys.argv else ROOT / 'Temp' / 'panels'
OUT.mkdir(parents=True, exist_ok=True)
KEY = (Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / KEYFILE).read_text(
    encoding='utf-8-sig').strip()


def shoot(page, name, title, anchor_text=None, sel=None, max_h=1000):
    """元素级截图：定位**最内层**匹配元素 → 裁剪 → 一张图 = 一个面板。

    两轮踩坑（2026-10-21）：
    1. 整视口截图只反映**滚动位置**，与「这张图要证明什么」无关
       —— 实测把「请求预览」拍成了「本地已构建的实验 Skill」面板。
    2. `locator(...).filter(has_text=...).first` 会选中**外层**容器
       —— 实测抓出 1192×47141 的整页图（5.2 MB）。
    所以改成：在候选里取**最矮**的那个（= 最内层），再按高度裁剪。
    """
    path = OUT / (name + '.png')
    try:
        if sel:
            # 直接用元素截图：Playwright 会自动滚动并按元素边界裁剪
            # （整视口 clip 会把 fixed 页眉一起裁进来——实测状态栏就是这么拍坏的）
            loc = page.locator(sel).first
            loc.scroll_into_view_if_needed(timeout=8000)
            page.wait_for_timeout(600)
            loc.screenshot(path=str(path), timeout=15000)
            ok = True
            rect = None
        else:
            loc = page.locator('section, details').filter(has_text=anchor_text).first
            loc.scroll_into_view_if_needed(timeout=8000)
            page.wait_for_timeout(700)
            rect = page.evaluate(
                """(t) => {
                    let best = null, bestEl = null;
                    for (const n of document.querySelectorAll('section,details')) {
                        if (t && !(n.textContent||'').includes(t)) continue;
                        const r = n.getBoundingClientRect();
                        if (r.width < 80 || r.height < 20) continue;
                        if (!best || r.height < best.h) { best = {x:r.x,y:r.y,w:r.width,h:r.height};
                                                            bestEl = n; }
                    }
                    if (!bestEl) return null;
                    // 滚到视口顶部 → clip 用的是视口相对坐标
                    bestEl.scrollIntoView({block:'start'});
                    window.scrollBy(0, -10);
                    const r2 = bestEl.getBoundingClientRect();
                    return {x:r2.x, y:r2.y, w:r2.width, h:r2.height}; }""", anchor_text or '')
            if not rect:
                raise RuntimeError('没找到匹配元素')
            page.screenshot(path=str(path), clip={
                'x': max(0, rect['x']), 'y': max(0, rect['y']),
                'width': rect['w'], 'height': min(rect['h'], max_h)})
            ok = True
    except Exception as exc:
        ok = False
        print('    ! 截图失败：%s' % str(exc)[:110], flush=True)
        page.screenshot(path=str(path), full_page=False)
    print('  ✓ %-28s %s (%d KB)  裁剪=%s'
          % (name, title, path.stat().st_size // 1024, 'OK' if ok else '退回整视口'), flush=True)
    return ok


with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=['--disable-gpu', '--no-sandbox'])
    page = br.new_context(viewport={'width': 1500, 'height': 1000}).new_page()
    page.goto('http://127.0.0.1:%d/app/' % PORT, wait_until='networkidle', timeout=60000)
    page.wait_for_timeout(2000)
    page.evaluate("""() => { const n=[...document.querySelectorAll('button,a')]
        .find(e=>(e.textContent||'').trim().startsWith('碰撞台')); if(n)n.click(); }""")
    page.wait_for_timeout(1500)
    page.evaluate("""() => { const b=[...document.querySelectorAll('button')]
        .find(x=>/完整包碰撞/.test(x.textContent||'')); if(b&&!b.disabled)b.click(); }""")
    page.wait_for_timeout(1500)
    for sel, v in [('#fusion-a', str(P / 'libai')), ('#fusion-b', str(P / 'dev-expert')),
                   ('#fusion-goal', '把「代码去 AI 味」和「根因调试硬闭环」合成一个工程助手：'
                                     '读入生硬的生成代码，先去 AI 味让它读起来像人写的，'
                                     '再按根因调试流程定位真因并给出修复'),
                   ('#fusion-budget', '400000')]:
        e = page.query_selector(sel)
        if e:
            e.fill(v)
            page.wait_for_timeout(200)
    page.evaluate("""() => { const b=document.querySelector('[data-fusion="prepare"]');
        if(b&&!b.disabled)b.click(); }""")
    for _ in range(90):                      # 等清单渲染（prepare 实测 19.9 秒）
        page.wait_for_timeout(2000)
        n = page.evaluate("""() => document.querySelectorAll('input[id^="fusion-include-"]').length""")
        if n:
            break
    print('清单复选框 =', n, flush=True)
    ids = page.evaluate("""() => { const out=[];
        for (const cb of document.querySelectorAll('input[id^="fusion-include-"]')) {
            const art=cb.closest('article');
            const path=((art||{}).querySelector?.('h4')||{}).textContent||'';
            if(path.trim().endsWith('SKILL.md'))continue;
            if(cb.checked&&!cb.disabled&&cb.id)out.push(cb.id);} return out; }""")
    for cid in ids:
        try:
            page.click('#' + cid, timeout=3000)
            page.wait_for_timeout(80)
        except Exception:
            pass
    print('取消勾选', len(ids), '个', flush=True)
    page.wait_for_timeout(4000)
    shoot(page, '01-材料覆盖与取舍', '材料覆盖与取舍（107 文件逐项）',
          anchor_text='SOURCE MATERIALS', max_h=1000)
    page.evaluate("""() => { const b=document.querySelector('[data-fusion="context"]');
        if(b&&!b.disabled)b.click(); }""")
    for _ in range(60):
        page.wait_for_timeout(2500)
        s = page.evaluate("""() => { const e=document.querySelector('#fusion-status');
            return e?(e.textContent||'').trim():''; }""")
        if '已确认' in s or '超出预算' in s or '失败' in s:
            break
    print('上下文状态 =', s[:120], flush=True)
    page.evaluate("""(cfg) => {
        const fire=(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));
            e.dispatchEvent(new Event('change',{bubbles:true}));};
        for(const e of document.querySelectorAll('[data-fusion-field="endpoint"]'))fire(e,cfg.ep);
        for(const e of document.querySelectorAll('[data-fusion-field="model"]'))fire(e,cfg.m);
        const k=document.querySelector('#fusion-key'); if(k)fire(k,cfg.key);
    }""", {'ep': ENDPOINT, 'm': MODEL, 'key': KEY})
    page.wait_for_timeout(1500)
    # 模型配置：截「模型评审」整块（端点 + 模型名 + 推理 + 密钥），不是单个 input
    shoot(page, '02-模型配置', '模型配置（端点 + 模型名 + 密钥）',
          anchor_text='MODEL REVIEW')
    page.evaluate("""() => { const c=document.querySelector('#fusion-probe-consent');
        if(c){c.disabled=false;c.checked=true;c.dispatchEvent(new Event('change',{bubbles:true}));}
        const b=document.querySelector('[data-fusion="preflight"]');
        if(b){b.disabled=false;b.click();} }""")
    for _ in range(40):
        page.wait_for_timeout(2000)
        p = page.evaluate("""() => { const e=document.querySelector('.fusion-probe [role="status"]');
            return e?(e.textContent||'').trim():''; }""")
        if p:
            break
    print('探测结果 =', p[:130], flush=True)
    shoot(page, '03-连接探测', '连接探测结果', anchor_text='先检查连接')
    page.evaluate("""() => { const b=document.querySelector('[data-fusion="preview"]');
        if(b&&!b.disabled)b.click(); }""")
    for _ in range(40):
        page.wait_for_timeout(2000)
        if page.query_selector('#fusion-consent'):
            break
    print('预览就绪', flush=True)
    # 请求预览：把 <details> 展开，截顶部 900 px（展开后整块 5.4 MB 没法进材料）
    page.evaluate("""() => { for(const d of document.querySelectorAll('details')) d.open = true; }""")
    page.wait_for_timeout(900)
    shoot(page, '04-请求预览', '完整请求预览（含源文件正文与双同意框）',
          anchor_text='完整发送内容', max_h=900)
    shoot(page, '05-方向规则', '方向规则与证据（DIRECTIONS）', anchor_text='DIRECTIONS', max_h=1100)
    for cid in ('#fusion-consent', '#fusion-cost-consent'):
        c = page.query_selector(cid)
        if c:
            try:
                c.click()
            except Exception:
                c.evaluate("""e => { e.disabled=false; e.checked=true;
                    e.dispatchEvent(new Event('change',{bubbles:true})); }""")
    page.wait_for_timeout(1200)
    if '--no-send' in sys.argv:
        print('--no-send：跳过真实发送（省一次模型调用；06 图沿用上一轮）', flush=True)
        br.close()
        print('输出目录 =', OUT)
        raise SystemExit(0)
    page.evaluate("""() => { const b=document.querySelector('[data-fusion="run"]');
        if(b&&!b.disabled)b.click(); }""")
    page.wait_for_timeout(8000)
    st = page.evaluate("""() => { const e=document.querySelector('#fusion-status');
        return e?(e.textContent||'').trim():''; }""")
    print('发送后状态 =', st[:130], flush=True)
    # 等待态：截「模型评审」整块（能看到发送按钮变成「停止等待…」）
    shoot(page, '06-已发送等待模型', '已发送 · 等待模型（模型评审面板）',
          anchor_text='MODEL REVIEW', max_h=1200)
    # 状态栏单独一条（薄图就薄图——它就是一行状态）
    shoot(page, '07-状态栏', '状态栏原文', sel='#fusion-status')
    br.close()
print('输出目录 =', OUT)
