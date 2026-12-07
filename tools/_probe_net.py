"""抓浏览器网络事件：UI 点「发送给模型」时，fetch 到底发生了什么。"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding='utf-8')
from playwright.sync_api import sync_playwright  # noqa: E402

P = Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / 'skillhub-packs'
port = int(sys.argv[1]) if len(sys.argv) > 1 else 4185
KEY = (Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / 'api-key-minimax').read_text(
    encoding='utf-8-sig').strip()

with sync_playwright() as pw:
    br = pw.chromium.launch(headless=True, args=['--disable-gpu', '--no-sandbox'])
    ctx = br.new_context(viewport={'width': 1500, 'height': 1000})
    pg = ctx.new_page()

    def on_request(r):
        if '/api/run' in r.url or '/api/job' in r.url:
            print('→ REQ  %s %s' % (r.method, r.url), flush=True)

    def on_response(r):
        if '/api/run' in r.url or '/api/job' in r.url:
            print('← RESP %s %s' % (r.status, r.url), flush=True)

    def on_failed(r):
        if '/api/' in r.url:
            print('✗ FAILED %s  %s' % (r.url, r.failure), flush=True)

    def on_console(m):
        t = m.text
        if any(k in t for k in ('AbortError', 'abort', 'Failed to fetch', 'NetworkError',
                                'TypeError', 'Timeout')):
            print('  [console:%s] %s' % (m.type, t[:300]), flush=True)

    pg.on('request', on_request)
    pg.on('response', on_response)
    pg.on('requestfailed', on_failed)
    pg.on('console', on_console)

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
    pg.wait_for_timeout(30000)
    ids = pg.evaluate("""() => { const out=[];
        for (const cb of document.querySelectorAll('input[id^="fusion-include-"]')) {
            const art=cb.closest('article');
            const path=((art||{}).querySelector?.('h4')||{}).textContent||'';
            if(path.trim().endsWith('SKILL.md'))continue;
            if(cb.checked&&!cb.disabled&&cb.id)out.push(cb.id); }
        return out; }""")
    for cid in ids:
        try:
            pg.click('#' + cid, timeout=3000)
            pg.wait_for_timeout(90)
        except Exception:
            pass
    print('取消勾选', len(ids), '个', flush=True)
    pg.wait_for_timeout(4000)
    pg.evaluate("""() => { const b=document.querySelector('[data-fusion="context"]');
        if(b&&!b.disabled)b.click(); }""")
    pg.wait_for_timeout(30000)
    print('context 状态 =', pg.evaluate("""() => { const e=document.querySelector('#fusion-status');
        return e?(e.textContent||'').trim().slice(0,120):''; }"""), flush=True)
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
    pg.wait_for_timeout(25000)
    pg.evaluate("""() => { const b=document.querySelector('[data-fusion="preview"]');
        if(b&&!b.disabled)b.click(); }""")
    pg.wait_for_timeout(10000)
    pg.evaluate("""() => { for(const id of ['#fusion-consent','#fusion-cost-consent']){
        const c=document.querySelector(id); if(c){c.disabled=false;c.checked=true;
        c.dispatchEvent(new Event('change',{bubbles:true}));}} }""")
    pg.wait_for_timeout(1200)
    print('=== 点发送 ===', flush=True)
    pg.evaluate("""() => { const b=document.querySelector('[data-fusion="run"]');
        if(b&&!b.disabled){b.click();} }""")
    for i in range(24):
        pg.wait_for_timeout(5000)
        st = pg.evaluate("""() => { const e=document.querySelector('#fusion-status');
            return e?(e.textContent||'').trim().slice(0,110):''; }""")
        print('  [%ds] %s' % (i * 5, st), flush=True)
        if 'materialize' in (pg.evaluate(
                "() => !!document.querySelector('[data-fusion=\"materialize\"]')") or ''):
            break
    br.close()
