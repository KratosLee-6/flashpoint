"""点发送后，直接读 UI 的 .fusion-error —— 看真正的失败原因。

之前把它误判成「网络问题」，因为 catch 分支用 e.status 区分，
而 canSend() 抛的 Error 没有 status。
"""
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding='utf-8')
from playwright.sync_api import sync_playwright  # noqa: E402

P = Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / 'skillhub-packs'
port = int(sys.argv[1]) if len(sys.argv) > 1 else 4185
KEY = (Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / 'api-key-minimax').read_text(
    encoding='utf-8-sig').strip()
OUT = ROOT / 'Temp' / 'err-probe'
OUT.mkdir(parents=True, exist_ok=True)


def st(pg):
    return pg.evaluate("""() => { const e=document.querySelector('#fusion-status');
        return e?(e.textContent||'').trim().slice(0,160):''; }""")


def err(pg):
    return pg.evaluate("""() => { const e=document.querySelector('.fusion-error');
        return e?(e.textContent||'').trim().slice(0,300):''; }""")


with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=['--disable-gpu', '--no-sandbox'])
    pg = br.new_context(viewport={'width': 1500, 'height': 1000}).new_page()
    pg.goto('http://127.0.0.1:%d/app/' % port, wait_until='networkidle', timeout=60000)
    pg.wait_for_timeout(2000)
    pg.evaluate("""() => { const n=[...document.querySelectorAll('button,a')]
        .find(e=>(e.textContent||'').trim().startsWith('碰撞台')); if(n)n.click(); }""")
    pg.wait_for_timeout(1500)
    pg.evaluate("""() => { const b=[...document.querySelectorAll('button')]
        .find(x=>/完整包碰撞/.test(x.textContent||'')); if(b&&!b.disabled)b.click(); }""")
    pg.wait_for_timeout(1500)
    for sel, v in [('#fusion-a', str(P / 'libai')), ('#fusion-b', str(P / 'dev-expert')),
                   ('#fusion-goal', '把代码去 AI 味和根因调试硬闭环合成一个工程助手'),
                   ('#fusion-budget', '400000')]:
        e = pg.query_selector(sel)
        if e:
            e.fill(v)
            pg.wait_for_timeout(200)
    pg.evaluate("""() => { const b=document.querySelector('[data-fusion="prepare"]');
        if(b&&!b.disabled)b.click(); }""")
    # 等清单渲染
    for _ in range(60):
        pg.wait_for_timeout(2000)
        n = pg.evaluate("""() => document.querySelectorAll('input[id^="fusion-include-"]').length""")
        if n:
            break
    print('清单复选框 =', n, flush=True)
    ids = pg.evaluate("""() => { const out=[];
        for (const cb of document.querySelectorAll('input[id^="fusion-include-"]')) {
            const art=cb.closest('article');
            const path=((art||{}).querySelector?.('h4')||{}).textContent||'';
            if(path.trim().endsWith('SKILL.md'))continue;
            if(cb.checked&&!cb.disabled&&cb.id)out.push(cb.id);} return out; }""")
    for cid in ids:
        try:
            pg.click('#' + cid, timeout=3000)
            pg.wait_for_timeout(80)
        except Exception:
            pass
    print('取消勾选', len(ids), '个', flush=True)
    pg.wait_for_timeout(4000)
    pg.evaluate("""() => { const b=document.querySelector('[data-fusion="context"]');
        if(b&&!b.disabled)b.click(); }""")
    for _ in range(40):
        pg.wait_for_timeout(2500)
        s = st(pg)
        if '已确认' in s or '超出预算' in s or '失败' in s:
            break
    print('context:', st(pg), flush=True)
    pg.evaluate("""(cfg) => {
        const fire=(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));
            e.dispatchEvent(new Event('change',{bubbles:true}));};
        for(const e of document.querySelectorAll('[data-fusion-field="endpoint"]'))fire(e,cfg.ep);
        for(const e of document.querySelectorAll('[data-fusion-field="model"]'))fire(e,cfg.m);
        const k=document.querySelector('#fusion-key'); if(k)fire(k,cfg.key);
    }""", {'ep': 'https://api.minimaxi.com/v1/chat/completions',
           'm': 'MiniMax-M3.1-Flash', 'key': KEY})
    pg.wait_for_timeout(1500)
    pg.evaluate("""() => { const c=document.querySelector('#fusion-probe-consent');
        if(c){c.disabled=false;c.checked=true;c.dispatchEvent(new Event('change',{bubbles:true}));}
        const b=document.querySelector('[data-fusion="preflight"]');
        if(b){b.disabled=false;b.click();} }""")
    for _ in range(40):
        pg.wait_for_timeout(2000)
        s = pg.evaluate("""() => { const e=document.querySelector('.fusion-probe [role="status"]');
            return e?(e.textContent||'').trim():''; }""")
        if s:
            break
    print('probe:', s[:120], flush=True)
    pg.evaluate("""() => { const b=document.querySelector('[data-fusion="preview"]');
        if(b&&!b.disabled)b.click(); }""")
    for _ in range(40):
        pg.wait_for_timeout(2000)
        if pg.query_selector('#fusion-consent'):
            break
    print('preview 就绪', flush=True)
    for cid in ('#fusion-consent', '#fusion-cost-consent'):
        c = pg.query_selector(cid)
        if c:
            try:
                c.click()          # 真点击，让 UI 的 change 处理跑
            except Exception:
                c.evaluate("""e => { e.disabled=false; e.checked=true;
                    e.dispatchEvent(new Event('change',{bubbles:true})); }""")
    pg.wait_for_timeout(1500)
    print('勾选状态 =', pg.evaluate("""() => ({
        consent: document.querySelector('#fusion-consent')?.checked,
        cost: document.querySelector('#fusion-cost-consent')?.checked,
        runDisabled: document.querySelector('[data-fusion="run"]')?.disabled})"""), flush=True)
    print('=== 点发送 ===', flush=True)
    pg.evaluate("""() => { const b=document.querySelector('[data-fusion="run"]');
        if(b&&!b.disabled)b.click(); }""")
    for i in range(12):
        pg.wait_for_timeout(3000)
        e = err(pg)
        if e:
            print('  ★ 错误文案 =', e, flush=True)
            break
        print('  [%ds] %s' % (i * 3, st(pg)[:100]), flush=True)
    pg.screenshot(path=str(OUT / 'after-run.png'), full_page=False)
    br.close()
