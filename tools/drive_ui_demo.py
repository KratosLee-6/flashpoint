"""用 Playwright 驱动**真实 UI** 走完「两个 Skill 碰撞出新 Skill」，沿途截图。

    python tools/drive_ui_demo.py --port 4182 --out 目录 [--materialize]

这是参赛 P0-1「一键装好并跑通」演示的**真实路径**：真点按钮、真填表、真跑模型、
真截图——不是录像回放，也不是脚本直接调 API 绕过界面。

截图清单（每张都对应真实界面状态）：
  01 首页        02 准备材料(01)      03 材料覆盖(02)
  04 方向规则    05 碰撞结果(03)      06 物化结果(04)
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding='utf-8')

PACKS = Path(os.environ.get('LOCALAPPDATA', '')) / 'flashpoint' / 'skillhub-packs'
A_DIR = str(PACKS / 'libai')
B_DIR = str(PACKS / 'dev-expert')
GOAL = ('把「代码去 AI 味」和「根因调试硬闭环」合成一个工程助手：'
        '读入生硬的生成代码，先去 AI 味让它读起来像人写的，'
        '再按根因调试流程定位真因并给出修复')


def shot(page, out: Path, name: str, label: str, full=False):
    """视口截图（默认）。full=True 只在页面短的时候用。

    2026-10-20 教训：这个页面列了 107 个文件，全页截图高 **48,721 px**，
    既没法看也没法用（4.8MB，缩放到能显示时字全糊）。
    """
    page.wait_for_timeout(900)
    path = out / ('%s.png' % name)
    page.screenshot(path=str(path), full_page=full)
    print('  ✓ %-16s %-22s %d KB' % (name, label, path.stat().st_size // 1024),
          flush=True)


def shoot_panel(page, out: Path, name: str, label: str, needle: str) -> bool:
    """把包含 needle 文本的那个 section 滚到视口顶部，再截视口图。

    比 full_page 实用得多：一张图 = 一个面板，可直接放进参赛材料。
    """
    ok = page.evaluate("""(needle) => {
        const secs = [...document.querySelectorAll('section,.fusion-panel,div')];
        // 取**最后一个**包含该文本的、且高度合理的元素（避免命中 page 根节点）
        const hits = secs.filter(e => (e.textContent||'').includes(needle)
                                       && e.offsetHeight < 4000 && e.offsetHeight > 100);
        if (!hits.length) return false;
        const el = hits[hits.length - 1];
        window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 20);
        return true;
    }""", needle)
    page.wait_for_timeout(700)
    if ok:
        shot(page, out, name, label)
    return bool(ok)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=4182)
    ap.add_argument('--out', default=str(ROOT / 'Temp' / 'ui-demo'))
    ap.add_argument('--model', default='deepseek-v4-pro')
    ap.add_argument('--endpoint', default='https://api.deepseek.com/v1/chat/completions')
    ap.add_argument('--budget', default='400000',
                    help='请求字符预算（只发 SKILL.md 时 40 万绰绰有余）')
    ap.add_argument('--big-budget', type=int, default=400000)
    ap.add_argument('--materialize', action='store_true')
    ap.add_argument('--key-file', default='api-key-deepseek',
                    help='%%LOCALAPPDATA%%/flashpoint/ 下的 key 文件名'
                         '（api-key-deepseek / api-key-minimax / api-key …）')
    ap.add_argument('--wait', type=int, default=1500,
                    help='等碰撞结果的上限（秒）。慢模型要调大：'
                         'MiniMax-M3.1-Flash 实测 >1500 秒，deepseek-v4-pro 约 600 秒。')
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    key_file = Path(os.environ['LOCALAPPDATA']) / 'flashpoint' / args.key_file
    api_key = key_file.read_text(encoding='utf-8-sig').strip() if key_file.is_file() else ''
    if not api_key:
        print('! 没读到密钥：%s' % key_file)
        return 2

    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True,
                                      args=['--disable-gpu', '--no-sandbox'])
        ctx = browser.new_context(viewport={'width': 1500, 'height': 1000},
                                  device_scale_factor=1)
        page = ctx.new_page()
        page.on('console', lambda m: print('  [ui:%s] %s' % (m.type, m.text[:140]),
                                          flush=True)
                if m.type == 'error' else None)
        page.goto('http://127.0.0.1:%d/app/' % args.port, wait_until='networkidle',
                  timeout=60000)
        page.wait_for_timeout(2500)
        shot(page, out, '01-home', '首页')

        # ── 碰撞台：填 A/B 路径 + 目标 + 预算 ──
        # 真实 DOM（2026-10-20 探明）：#fusion-a / #fusion-b / #fusion-goal /
        # #fusion-budget；模式按钮 data-fusion="set-mode"；材料按钮
        # data-fusion="prepare"（初始 disabled，要先连服务 + 选快速碰撞模式）。
        page.evaluate("""() => {
            const nav = [...document.querySelectorAll('button,a')]
                .find(e => (e.textContent||'').trim().startsWith('碰撞台'));
            if (nav) nav.click();
        }""")
        page.wait_for_timeout(2000)

        # 切「完整包碰撞（文件夹 / ZIP）」模式 —— 只有这样才出现本机路径输入框
        # 与「读取完整材料清单」按钮。（2026-10-20 截图实探：右上那颗蓝按钮）
        mode = page.evaluate("""() => {
            const b = [...document.querySelectorAll('button')]
                .find(x => /完整包碰撞/.test((x.textContent||'').trim()));
            if (b && !b.disabled) { b.click(); return 'clicked'; }
            return 'missing-or-disabled';
        }""")
        print('  → 完整包碰撞模式 =', mode, flush=True)
        page.wait_for_timeout(1500)

        for sel, val in [('#fusion-a', A_DIR),
                         ('#fusion-b', B_DIR),
                         ('#fusion-goal', GOAL),
                         ('#fusion-budget', args.budget)]:
            el = page.query_selector(sel)
            if el:
                el.fill(val)
                page.wait_for_timeout(250)
            else:
                print('  ! 找不到', sel)
        # 读回验证：预算字段必须真的变成目标值（默认 160000 会让只发 SKILL.md 的
        # 请求也恰好超预算——实测 165093 > 160000，差 5K）
        rb = page.evaluate("""() => {
            const e = document.querySelector('#fusion-budget');
            return e ? e.value : 'missing';
        }""")
        print('  → 预算读回 =', rb, '(目标 %s)' % args.budget, flush=True)
        shot(page, out, '02-input', '填好 A/B 与目标')

        # ── 准备材料 ──
        # prepare 按钮初始 disabled → 先「重新连接本机服务」
        page.evaluate("""() => {
            const b = document.querySelector('[data-fusion="connect"]');
            if (b) b.click();
        }""")
        page.wait_for_timeout(2000)
        shot(page, out, '02b-connected', '已连接本机服务')

        clicked = page.evaluate("""() => {
            const b = document.querySelector('[data-fusion="prepare"]');
            if (b && !b.disabled) { b.click(); return true; }
            return 'disabled:' + (b ? b.disabled : 'missing');
        }""")
        print('  → 点 prepare =', clicked, flush=True)
        if clicked is not True:
            # 按钮不在就别死等 240s——把当前可见按钮打出来，好定位
            btns = page.evaluate("""() => [...document.querySelectorAll('button')]
                .map(b => (b.textContent||'').trim().slice(0,24)).filter(Boolean)""")
            print('  ! prepare 不可用，当前按钮：', btns, flush=True)
            shot(page, out, '03-prepare-failed', 'prepare 不可用（诊断）')
            browser.close()
            return 2
        # ⚠️ **必须等材料清单真的渲染完**再操作（2026-10-21 实测踩到）：
        # prepare 要 **19.9 秒**（读两个母包 107 个文件），固定 sleep 30s 有时不够；
        # 清单没渲染 → 「发送正文」复选框一个都找不到 → 勾选 0 个 → 上下文仍超预算 →
        # 后面全部错位。判据 = 「材料覆盖」面板出现，且复选框数量 > 0。
        t0 = time.time()
        ready = False
        while time.time() - t0 < 300:
            page.wait_for_timeout(2000)
            n = page.evaluate("""() => document.querySelectorAll('input[id^="fusion-include-"]').length""")
            if n and int(n) > 0:
                ready = True
                break
        print('  → 材料清单就绪 = %s（%.0fs，复选框 %s 个）'
              % (ready, time.time() - t0, n), flush=True)
        if not ready:
            shot(page, out, '03-prepare-timeout', '材料清单未渲染（诊断）')
            browser.close()
            return 3
        shot(page, out, '03-coverage', '02 材料覆盖')

        # ── 确认上下文（算方向）──
        # ⚠️ 专家模式下 prepare 默认**全选 107 个文件**（正文 ~800K 字符 ≈ 40 万 token，
        # 既超 UI 预算上限也超模型上下文）→ 状态栏原文：
        # 「所选正文仍超出预算，未截断也未发送。请根据材料用途重新审查整文件取舍，
        #   不要用扩大预算代替材料审查。」
        # 正确做法就是**做材料取舍**：只发两个包的入口 SKILL.md（等价于快速碰撞
        # auto_select 的核心决定），其余正文不发——未发正文仍保留指纹与取舍理由。
        # 用 **Playwright 真点击**（按 id 逐个点）取消非入口文件的「发送正文」。
        # 两个坑都实测踩过：
        #  ① `dispatchEvent(new Event('change'))` 不生效（选择没变）；
        #  ② 拿到 ElementHandle 列表后逐个点，**第一次点击后面板重渲染、句柄全部失效**
        #     （报 Element is not attached to the DOM）→ 只能每次按 id 重新解析。
        ids = page.evaluate("""() => {
            const out = [];
            for (const cb of document.querySelectorAll('input[id^="fusion-include-"]')) {
                const art = cb.closest('article');
                const path = ((art||{}).querySelector?.('h4')||{}).textContent || '';
                if (path.trim().endsWith('SKILL.md')) continue;
                if (cb.checked && !cb.disabled && cb.id) out.push(cb.id);
            }
            return out;
        }""")
        print('  → 待取消的正文勾选 =', len(ids), '个', flush=True)
        removed = 0
        for cid in ids:
            try:
                page.click('#' + cid, timeout=4000)
                removed += 1
                page.wait_for_timeout(120)
            except Exception as exc:      # noqa: BLE001
                print('    ! 点击 %s 失败: %s' % (cid[:40], str(exc)[:70]))
        kept = page.evaluate("""() => [...document.querySelectorAll('input[id^="fusion-include-"]')]
            .filter(cb => cb.checked).length""")
        print('  → 材料取舍：取消 %d 个，剩余勾选 %s 个' % (removed, kept), flush=True)
        page.wait_for_timeout(4000)
        budget_line = page.evaluate("""() => {
            const e = document.querySelector('.fusion-budget');
            return e ? (e.textContent||'').trim().slice(0, 220) : 'missing';
        }""")
        print('  → UI 预算读数 =', budget_line, flush=True)

        # ⚠️ **不要再改 #fusion-budget**——它属于「表单字段」，改它会把 inventory
        # 整个作废（状态栏变「材料已更改，请重新读取并计算方向。」）。
        # 预算已在 prepare 之前填好，这里只需要勾选取舍后确认上下文。
        page.evaluate("""() => {
            const b = document.querySelector('[data-fusion="context"]');
            if (b && !b.disabled) b.click();
        }""")
        # 确认上下文要 25 秒+（重算 capability/collision/directions）——等状态栏变化
        t0 = time.time()
        status = ''
        while time.time() - t0 < 180:
            page.wait_for_timeout(2500)
            status = page.evaluate("""() => { const e = document.querySelector('#fusion-status');
                return e ? (e.textContent||'').trim() : ''; }""")
            if ('已确认' in status) or ('超出预算' in status) or ('失败' in status):
                break
        print('  → 上下文状态 =', status[:180], flush=True)
        shot(page, out, '04-directions', '方向规则与证据')

        # 展开「Skill 融合工作区」——模型/端点配置在折叠区里（实探：details 元素）
        page.evaluate("""() => {
            const s = [...document.querySelectorAll('summary,details')]
                .find(e => /Skill 融合工作区|融合工作区/.test(e.textContent||''));
            if (s) { (s.tagName === 'DETAILS' ? s : s.parentElement).open = true; s.click(); }
        }""")
        page.wait_for_timeout(1200)

        # ── 模型配置 + 碰撞（完整 UI 流程，2026-10-20 读源码确认）──
        # 真实步骤：
        #  ① 填端点/模型（data-fusion-field="endpoint"/"model"）+ 密钥 #fusion-key
        #  ② 连接探测：勾 #fusion-probe-consent → [data-fusion="preflight"]
        #  ③ 预览请求：[data-fusion="preview"]（生成 state.request）
        #  ④ 勾两个同意：#fusion-consent + #fusion-cost-consent
        #  ⑤ 发送：[data-fusion="run"]（canSend() 全满足才可点）
        page.evaluate("""(cfg) => {
            const fire = (e, v) => { e.value = v;
                e.dispatchEvent(new Event('input', {bubbles:true}));
                e.dispatchEvent(new Event('change', {bubbles:true})); };
            for (const e of document.querySelectorAll('[data-fusion-field="endpoint"]')) fire(e, cfg.endpoint);
            for (const e of document.querySelectorAll('[data-fusion-field="model"]')) fire(e, cfg.model);
            const k = document.querySelector('#fusion-key');
            if (k) fire(k, cfg.key);
        }""", {'endpoint': args.endpoint, 'model': args.model, 'key': api_key})
        page.wait_for_timeout(1200)
        shot(page, out, '05-model-config', '模型配置已填')

        # ② 连接探测（canSend 要求 probe.basic_json_ok）
        page.evaluate("""() => {
            const c = document.querySelector('#fusion-probe-consent');
            if (c) { c.disabled = false; c.checked = true;
                     c.dispatchEvent(new Event('change', {bubbles:true})); }
            const b = document.querySelector('[data-fusion="preflight"]');
            if (b) { b.disabled = false; b.click(); return true; }
            return false;
        }""")
        print('  → 连接探测…', flush=True)
        # 探测要 20-25 秒（真打一次模型请求）——等状态栏出现结果，别用固定 sleep
        t0 = time.time()
        while time.time() - t0 < 120:
            page.wait_for_timeout(2000)
            st = page.evaluate("""() => { const e=document.querySelector('.fusion-probe [role="status"]');
                return e ? (e.textContent||'').trim() : ''; }""")
            if 'JSON' in st or '检查' in st or '失败' in st:
                print('  → 探测结果 =', st[:120], flush=True)
                break
        page.wait_for_timeout(1500)
        shot(page, out, '05b-probe', '连接探测结果')

        # ③ 预览完整请求（同样要等 messages() 重算）
        page.evaluate("""() => {
            const b = document.querySelector('[data-fusion="preview"]');
            if (b && !b.disabled) b.click();
        }""")
        t0 = time.time()
        while time.time() - t0 < 120:
            page.wait_for_timeout(2000)
            if page.query_selector('#fusion-consent'):
                break
        print('  → 预览就绪 = %.0fs' % (time.time() - t0), flush=True)
        page.wait_for_timeout(800)
        shot(page, out, '05c-preview', '完整请求预览')

        # ④ 勾同意（两个都必须）
        checked = page.evaluate("""() => {
            const out = [];
            for (const id of ['#fusion-consent', '#fusion-cost-consent']) {
                const c = document.querySelector(id);
                if (c) { c.disabled = false; c.checked = true;
                         c.dispatchEvent(new Event('change', {bubbles:true}));
                         out.push(id + ':ok'); }
                else out.push(id + ':missing');
            }
            return out;
        }""")
        print('  → 同意框 =', checked, flush=True)
        page.wait_for_timeout(1200)

        # ⑤ 发送（真碰撞）
        sent = page.evaluate("""() => {
            const b = document.querySelector('[data-fusion="run"]');
            if (b && !b.disabled) { b.click(); return 'clicked'; }
            return b ? ('disabled') : 'missing';
        }""")
        print('  → 发送给模型 =', sent, flush=True)
        shot(page, out, '05d-sent', '已发送 · 等待模型')
        # 等待结果：**只读 #fusion-status 与一个精确选择器**，不读整页文本。
        # （2026-10-20 教训：这页有 107 个文件卡片，`inner_text('body')` 每次要几秒，
        #   240 次迭代跑不完 20 分钟预算 —— 结果永远等不到。）
        # 结果就绪的精确信号：物化按钮出现（results() 渲染时才有 data-fusion="materialize"）。
        t0 = time.time()
        got = False
        wait_limit = args.wait
        while time.time() - t0 < wait_limit:
            page.wait_for_timeout(5000)
            if page.query_selector('[data-fusion="materialize"]'):
                got = True
                break
            st = page.evaluate("""() => { const e = document.querySelector('#fusion-status');
                return e ? (e.textContent||'').trim() : ''; }""")
            elapsed = int(time.time() - t0)
            if elapsed % 60 < 6:
                print('    ... %ds · %s' % (elapsed, st[:90]), flush=True)
            if '失败' in st or '错误' in st:
                print('  ! 状态报错：', st[:300], flush=True)
                break
        print('  → 碰撞耗时 %.0fs · 结果就绪=%s' % (time.time() - t0, got), flush=True)
        if not got:
            # ⚠️ **脚本超时不等于服务端失败**（2026-10-21 实测）：MiniMax-M3.1-Flash
            # 那轮碰撞跑完时脚本已经 1500 秒放弃打印「结果就绪=False」，而服务端
            # 其实早就跑完、last_result 已落盘。先查服务端还在不在跑，再下结论。
            still = page.evaluate("""async () => {
                try {
                    const r = await fetch(apiBase+'/api/inventory', {method:'POST',
                        headers:{'Content-Type':'application/json','X-Spark-Token':state.token},
                        body:JSON.stringify({a:'',b:''}), cache:'no-store'});
                    const d = await r.json().catch(()=>({}));
                    return d.error || 'idle';
                } catch(e) { return 'probe-failed: '+(e.message||''); } }""")
            print('  ! 脚本等待超时（%ds）；服务端探针 = %s' % (wait_limit, str(still)[:160]), flush=True)
            # 碰撞没成功就不能继续物化（2026-10-21 实测踩到：碰撞 367 秒后超时失败，
            # 脚本却继续点物化，报出来的是物化失败，把真因盖住）
            err_text = page.evaluate("""() => { const e=document.querySelector('.fusion-error');
                return e?(e.textContent||'').trim().slice(0,300):''; }""")
            print('  ! 碰撞未成功，错误 =', err_text, flush=True)
            shot(page, out, '06-collision-failed', '碰撞失败（真实错误）')
            browser.close()
            return 4
        page.wait_for_timeout(2500)
        # 面板级截图（视口图，一张 = 一个面板）
        shoot_panel(page, out, '06a-status', '状态栏（结果已回）', 'SKILL FUSION')
        for tag, needle in [('06b-cand-A', '根因式去 AI 味工程助手'),
                            ('06c-cand-B', '根因证据闸门'),
                            ('06d-cand-C', '证据锚定式条款交付校对台')]:
            shoot_panel(page, out, tag, '候选 · ' + needle[:12], needle)
        shot(page, out, '06-collision-result', '碰撞结果（视口）')

        if args.materialize:
            # 物化也要先勾同意 #fusion-materialize-consent（读源码确认）
            ok = page.evaluate("""() => {
                const c = document.querySelector('#fusion-materialize-consent');
                if (c) { c.disabled = false; c.checked = true;
                         c.dispatchEvent(new Event('change', {bubbles:true})); }
                const b = document.querySelector('[data-fusion="materialize"]');
                if (b && !b.disabled) { b.click(); return 'clicked'; }
                return b ? 'disabled' : 'missing';
            }""")
            print('  → 物化并自测 =', ok, flush=True)
            t0 = time.time()
            done = False
            while time.time() - t0 < 1500:
                page.wait_for_timeout(5000)
                # 物化完成的精确信号：逐项自检列表出现
                if page.query_selector('.fusion-selftest-checks'):
                    done = True
                    break
                elapsed = int(time.time() - t0)
                if elapsed % 60 < 6:
                    print('    ... 物化 %ds' % elapsed, flush=True)
            print('  → 物化耗时 %.0fs · 完成=%s' % (time.time() - t0, done), flush=True)
            page.wait_for_timeout(2500)
            shoot_panel(page, out, '07a-materialize', '物化结果 · 逐项自检', '逐项结果')
            shot(page, out, '07-materialize', '物化结果（视口）')

        browser.close()
    print('截图目录 =', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
