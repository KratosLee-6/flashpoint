"""Loopback App host. Explicit source mounts; no package execution or arbitrary file serving."""
from __future__ import annotations
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import secrets
import time
import re
import threading
import webbrowser
from urllib.parse import urlsplit, parse_qs

from .engine import (prepare, preview, messages, synthesize, synthesize_fill, parse_json, check_endpoint,
                     inspect_packages, inspect_documents, select_context, probe_model, _exc_label)
from .materialize import materialize_candidate, materialize_verdict
from .slices import bind_candidate_manifest, symbols_from_texts, verify_manifest
from .engine import segment_probe
from .skillhub import download as skillhub_download
from .skillhub import search as skillhub_search
from .context import auto_selection, source_excerpt
from .deliverables import Deliverables, Download
from .fill import build_messages
from .reviews import EvidenceReviews
from .packages import FusionError
from . import aipay_metered

# 前端静态资源根：默认 = 仓库 app/ 目录（源码运行）。
# PyInstaller sidecar 场景（__file__ 指向冻结临时目录）可用 FLASHPOINT_APP_ASSETS
# 指向随包分发的资源目录——Tauri 壳启动 sidecar 时注入该变量。
import os as _os
APP = Path(_os.environ.get('FLASHPOINT_APP_ASSETS') or Path(__file__).resolve().parents[1])
ASSETS = {'index.html', 'styles.css', 'seed.js', 'skills.js', 'core.js', 'storage.js',
          'runtime.js', 'spark-fx.js', 'app.js', 'fusion-ui.js', 'sw.js', 'manifest.webmanifest',
          'icon.svg', 'icon-192.png', 'icon-512.png', 'icon.ico'}
MAX_BODY = 128 * 1024


def source_packs():
    """包源清单（GUI A/B 路径下拉的数据源）：
    curated = 仓库内 skillhub-skill/ 与 app/examples/；
    skillhub = 本机 SkillHub 下载区（%LOCALAPPDATA%\\flashpoint\\skillhub-packs/，
    第三方上架包不入库）。只读 SKILL.md 头部 frontmatter 的 name/description，
    不读取正文、不执行任何内容。
    """
    import os as _os2
    roots = [
        ('curated', APP.parent / 'skillhub-skill'),
        ('curated', APP.parent / 'app' / 'examples'),
        ('skillhub', Path(_os2.environ.get('LOCALAPPDATA', str(Path.home())))
         / 'flashpoint' / 'skillhub-packs'),
    ]
    packs = []
    seen = set()
    for source, root in roots:
        if not root.is_dir():
            continue
        for entry in sorted(root.iterdir()):
            skill = entry / 'SKILL.md'
            if not entry.is_dir() or not skill.is_file() or entry.name in seen:
                continue
            seen.add(entry.name)
            name, description = entry.name, ''
            try:
                for line in skill.read_text(encoding='utf-8', errors='replace').splitlines()[:30]:
                    low = line.lower()
                    if low.startswith('name:') and name == entry.name:
                        name = line.split(':', 1)[1].strip() or name
                    elif low.startswith('description:'):
                        description = line.split(':', 1)[1].strip()
                    if name != entry.name and description:
                        break
            except OSError:
                pass
            packs.append({'name': name, 'description': description[:200],
                          'source': source, 'path': str(entry)})
    return packs
# 桌面壳（Tauri）页面的来源。WebView2 两种加载方式分别报这两个 Origin。
# 这两个来源是壳自身界面而非第三方站点，因此按第一方处理（仍需 Host 校验与令牌）。
SHELL_ORIGINS = ('tauri://localhost', 'http://tauri.localhost')

PAY_RETURN_PAGE = ("""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>支付结果确认 · AI 闪光点碰撞台</title>
<style>body{font-family:system-ui,sans-serif;background:#f5f7fa;display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0}
.box{background:#fff;border-radius:12px;padding:40px 48px;box-shadow:0 4px 16px rgba(0,0,0,.08);text-align:center;max-width:420px}
h1{font-size:20px;margin:0 0 4px}#st{font-size:16px;margin:18px 0}a{color:#1677ff}</style></head><body>
<div class="box"><h1>支付结果确认</h1><div id="st">正在核对支付结果…</div><a href="/app/">返回碰撞台</a></div>
<script>
const no = new URLSearchParams(location.search).get('out_trade_no') || '';
const st = document.getElementById('st');
(async () => {
  try {
    const s = await (await fetch('/api/session')).json();
    const r = await fetch('/api/pay/query', {method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Spark-Token': s.token},
      body: JSON.stringify({out_trade_no: no})});
    const d = await r.json();
    if (d.paid) { st.textContent = '✓ 支付已确认，功能已解锁。可直接返回碰撞台继续使用。'; st.style.color = '#0a8f4c'; }
    else if (d.trade_status === 'QUERY_FAILED') { st.textContent = '查询失败，请稍后刷新重试。'; }
    else { st.textContent = '尚未查询到支付成功（状态：' + (d.trade_status || '未知') + '）。如已完成付款，请稍后刷新本页。'; }
  } catch (e) { st.textContent = '确认失败，请稍后重试。'; }
})();
</script></body></html>""")



# 2026-11-14（实机验收 installed-070-accept）：碰撞「碰一次成功率」是头号体验
# 问题——模型输出被本地契约/校验拒绝时，同一请求重试往往可过（供应商侧输出
# 抖动，e2e 时代 1/2 通过率即此）。服务端在此把**契约形状类**失败标记
# retry_contract=True，客户端据此自动重试 ≤2 次；额度/网络/配置类不标（重试
# 无意义且费钱）。特征串与 contract.py / engine.py 的固定校验文案同源。
CONTRACT_FAIL_HINTS = (
    'independent_new_skill must',
    'must claim independent_usable',
    'must mark both parent contributions',
    'ablation_checks must hold exactly',
    'Evidence line range or exact quotation is invalid',
    '引用重锚定',
    'Invalid or ambiguous JSON',
    '经 4 次尝试仍未通过本地确定性校验',
    '从未通过本地确定性校验',
)


def is_contract_failure(exc: Exception) -> bool:
    if not isinstance(exc, FusionError):
        return False
    text = str(exc)
    return any(hint in text for hint in CONTRACT_FAIL_HINTS)


# 2026-11-15（48 号文实机验收建议项）：每次真实模型碰撞落一行统计到本机
# collision-history.jsonl——只记**统计面**（模型/终态/耗时/契约失败标记），
# 不记 goal、材料内容或 packet 指纹。用途：深层供应商漂移监测（浅层探针
# 测不出碰撞形状的漂移，installed-070-accept 结论）——重试触发率与成功率
# 的时间序列从这里事后统计。写入失败静默：统计不能影响碰撞主流程。
# ── Vibe Pay 应用收费（50 号文：T1 沙箱直签）──────────────────────────
# 密钥从 FLASHPOINT_AIPAY_DIR 读取（沙箱：app_id.txt / app_private_key_pkcs1.pem /
# alipay_public_key.txt）。SDK 缺失或密钥缺失 → 返回 None（pay_configured=false，
# 前端如实显示「支付接入配置中」，不硬拦——50 号文 §四 T1 诚实边界）。
AIPAY_GATEWAY_SANDBOX = 'https://openapi-sandbox.dl.alipaydev.com/gateway.do'


def _aipay_keydir():
    """T1 沙箱直签密钥目录：环境变量注入 > LOCALAPPDATA > 机主凭证目录。"""
    import os as _os
    from pathlib import Path as _Path
    candidates = []
    env_dir = _os.environ.get('FLASHPOINT_AIPAY_DIR')
    if env_dir:
        candidates.append(_Path(env_dir))
    candidates.append(_Path(_os.environ.get('LOCALAPPDATA', str(_Path.home()))) / 'flashpoint' / 'aipay-sandbox')
    extra = _os.environ.get('FLASHPOINT_AIPAY_EXTRA_DIRS', '')
    for extra_dir in [x for x in extra.split(';') if x.strip()]:
        candidates.append(_Path(extra_dir))
    for cand in candidates:
        if (cand / 'app_id.txt').is_file():
            return cand
    return None


def _aipay_app_id(keydir):
    import re as _re
    raw = (keydir / 'app_id.txt').read_text(encoding='utf-8-sig').strip()
    m = _re.search(r'\d{8,20}', raw)
    return m.group(0) if m else raw


def _aipay_public_key(keydir):
    pub = (keydir / 'alipay_public_key.txt').read_text(encoding='utf-8-sig').strip()
    if 'BEGIN' in pub:
        import re as _re
        pub = _re.sub(r'-----[A-Z ]+-----', '', pub).replace('\n', '').strip()
    return pub


def _verify_notify_signature(form: dict, public_key: str) -> bool:
    """支付宝异步通知验签：剔除 sign/sign_type 后按 key 升序拼 k=v&，RSA2 验签。"""
    from alipay.aop.api.util.SignatureUtils import verify_with_rsa
    sign = str(form.get('sign') or '')
    if not sign:
        return False
    pairs = sorted((k, v) for k, v in form.items() if k not in ('sign', 'sign_type') and v is not None)
    content = '&'.join(f'{k}={v}' for k, v in pairs)
    try:
        return bool(verify_with_rsa(public_key, content, sign))
    except Exception:
        return False


def _aipay_client():
    try:
        from alipay.aop.api.AlipayClientConfig import AlipayClientConfig
        from alipay.aop.api.DefaultAlipayClient import DefaultAlipayClient
    except Exception:
        return None
    # 目录挑选收口到 _aipay_keydir()（异步通知验签共用同一密钥源）。
    # 兜底：机主本机的支付宝凭证目录（50 号文 T1 密钥源，不在 LOCALAPPDATA）。
    # 通过 FLASHPOINT_AIPAY_EXTRA_DIRS（分号分隔）注入，不硬编码进产品。
    d = _aipay_keydir()
    if d is None:
        return None
    try:
        app_id = _aipay_app_id(d)
        priv = (d / 'app_private_key_pkcs1.pem').read_text(encoding='utf-8-sig')
        pub = (d / 'alipay_public_key.txt').read_text(encoding='utf-8-sig').strip()
        config = AlipayClientConfig()
        config.app_id = app_id
        config.app_private_key = priv
        config.alipay_public_key = pub
        config.server_url = _os.environ.get('AIPAY_GATEWAY') or AIPAY_GATEWAY_SANDBOX
        config.sign_type = 'RSA2'
        return DefaultAlipayClient(config)
    except Exception:
        return None


def aipay_configured() -> bool:
    return _aipay_client() is not None


def _extract_trade_status(resp) -> str:
    """SDK 的 execute 返回 AlipayResponse 对象（.body 为原始 JSON 报文）；
    测试里可能直接给 JSON 字符串。两种形态都解析出 trade_status。"""
    raw = getattr(resp, 'body', None)
    if not isinstance(raw, str):
        raw = str(resp)
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            if 'trade_status' in data:
                return data.get('trade_status', '')
            inner = data.get('alipay_trade_query_response')
            if isinstance(inner, dict):
                return inner.get('trade_status', '')
    except Exception:
        pass
    return 



def _unwrap_alipay_response(resp) -> dict:
    """SDK execute 的 body 是 {"alipay_trade_refund_response": {...}, "sign": ...}
    形态；取业务响应对象（适配退款/关闭/退款查询等接口）。"""
    raw = getattr(resp, 'body', None)
    if not isinstance(raw, str):
        raw = str(resp)
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    for key, value in data.items():
        if key.endswith('_response') and isinstance(value, dict):
            return value
    return {}


def handle_pay_notify(workspace, form):
    """支付宝异步通知：验签→关键字段校验→主动查单复核→幂等解锁。
    返回 (ok, reason)，HTTP 层按此回 success/failure。通知字段不作支付依据，
    支付确认只信 SDK 查单（内部已验签）。"""
    keydir = _aipay_keydir()
    if not keydir:
        return False, 'keydir missing'
    if not _verify_notify_signature(form, _aipay_public_key(keydir)):
        return False, 'bad signature'
    if _aipay_app_id(keydir) != str(form.get('app_id') or ''):
        return False, 'app_id mismatch'
    order_no = str(form.get('out_trade_no') or '').strip()
    if not order_no:
        return False, 'missing out_trade_no'
    license = read_license()
    if license.get('unlocked') and license.get('order_no') == order_no:
        return True, 'already unlocked'
    client = _aipay_client()
    if not client:
        return False, 'client missing'
    from alipay.aop.api.request.AlipayTradeQueryRequest import AlipayTradeQueryRequest
    req = AlipayTradeQueryRequest()
    req.biz_content = {'out_trade_no': order_no}
    try:
        resp = client.execute(req)
    except Exception as exc:
        return False, 'query failed: ' + str(exc)[:120]
    status = _extract_trade_status(resp)
    if status != 'TRADE_SUCCESS':
        return False, 'trade not success: ' + (status or 'unknown')
    license.update(unlocked=True, order_no=order_no,
                   unlocked_at=time.strftime('%Y-%m-%d %H:%M:%S'))
    license_path().write_text(json.dumps(license, ensure_ascii=False, indent=1),
                              encoding='utf-8')
    return True, 'unlocked'

def _append_run_history(model: str, status: str, elapsed_seconds: float,
                        retry_contract: bool) -> None:
    try:
        import json as _json
        import os as _os
        root = Path(_os.environ.get('FLASHPOINT_HISTORY_DIR')
                    or Path(_os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'flashpoint')
        root.mkdir(parents=True, exist_ok=True)
        record = {'when': time.strftime('%Y-%m-%d %H:%M:%S'), 'model': model,
                  'status': status, 'elapsed_seconds': round(elapsed_seconds, 1),
                  'contract_failed': bool(retry_contract)}
        with open(root / 'collision-history.jsonl', 'a', encoding='utf-8') as fh:
            fh.write(_json.dumps(record, ensure_ascii=False) + chr(10))
    except Exception:
        pass



# ── 免费额度与解锁（50 号文：Vibe Pay 应用收费）────────────────────────
# 免费额度按「真实模型碰撞次数」计——直接读碰撞历史 jsonl（020f76a 的
# 统计沉淀就是计数源，零新基础设施）。解锁状态落 license.json。
# T1 阶段（沙箱/演示）：PAY_CONFIGURED=false 时额度用尽不硬拦（界面如实
# 说明「支付接入配置中」），解锁流程与接口位全部就绪——支付配置一到位
# 即激活硬门槛（诚实边界：本地计数可被重装绕过，正式分发走 T2/T3 服务端权益）。
FREE_COLLISION_QUOTA = 5


def history_root() -> Path:
    import os as _os
    root = _os.environ.get('FLASHPOINT_HISTORY_DIR')
    if not root:
        root = str(Path(_os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'flashpoint')
    return Path(root)


def license_path() -> Path:
    return history_root() / 'license.json'


def read_license() -> dict:
    try:
        data = json.loads(license_path().read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


# 免费额度计数的起算日：0.7.1 发布日。此前的开发/实验消耗（同机同历史文件，
# 74 次）不属于用户计费语义——产品对用户承诺的「免费 N 次」从版本发布起算。
FREE_QUOTA_SINCE = '2026-11-14'


def used_collisions() -> int:
    try:
        hist = history_root() / 'collision-history.jsonl'
        if not hist.is_file():
            return 0
        rows = [json.loads(l) for l in hist.read_text(encoding='utf-8').splitlines() if l.strip()]
        return sum(1 for r in rows
                   if r.get('status') in ('completed', 'failed')
                   and str(r.get('when', '')) >= FREE_QUOTA_SINCE)
    except Exception:
        return 0


class Workspace:
    def __init__(self, deliverables_root=None, review_experiments=None):
        self.deliverables = Deliverables(deliverables_root)
        self.reviews = EvidenceReviews(self.deliverables, review_experiments)
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.packet = None
        self.inventory = None
        self.job = None
        self.running = False
        self.request_identity = None
        self.last_result = None
        self.last_materialize = None

    def call(self, route, body):
        if type(body) is not dict:
            raise FusionError('Expected a JSON object')
        with self.lock:
            if route == 'sources':
                # 包源清单：本地 curated 目录 + SkillHub 下载区（仓库外）。
                # 只列名称与描述，供 A/B 路径输入的下拉选择；不读取正文。
                return {'packs': source_packs()}
            if route == 'quota':
                # 免费额度查询（50 号文：Vibe Pay 应用收费）。
                # used=真实模型碰撞次数（含失败——计费语义是「尝试」）；
                # unlocked=已解锁（license.json）；pay_configured=T1 沙箱密钥是否就位。
                license = read_license()
                return {'used': used_collisions(), 'free_quota': FREE_COLLISION_QUOTA,
                        'unlocked': license.get('unlocked') is True,
                        'pay_configured': aipay_configured()}
            if route == 'skillhub/search':
                # 45 号文批次 3d：在线搜索（只访问 api.skillhub.cn，同步一次
                # GET；不出站用户材料，不调用模型）。
                if self.running:
                    raise FusionError('已有模型请求进行中，请等待结束后再搜索包源')
                return skillhub_search(body.get('query', ''), body.get('page', 1),
                                       body.get('page_size', 20))
            if route == 'skillhub/download':
                # 在线下载整包到本机下载区（%LOCALAPPDATA%/flashpoint/skillhub-packs）。
                # 逐文件 sha256 校验；下载在后台线程跑（大包可能要几十秒），
                # 走与物化相同的 job 轮询。
                slug = body.get('slug')
                if not isinstance(slug, str) or not slug.strip():
                    raise FusionError('请指明要下载的 SkillHub 包（slug）')
                if self.running:
                    raise FusionError('已有模型请求进行中，不能同时下载包源')
                self.request_identity = ('skillhub-download', slug.strip())
                self.job = {'id': secrets.token_hex(12), 'status': 'running',
                            'result': None, 'error': None, 'kind': 'skillhub-download'}
                self.running = True
                threading.Thread(target=self._skillhub_download,
                                 args=(slug.strip(), self.job), daemon=True).start()
                return {'id': self.job['id'], 'status': 'running'}
            if route == 'reviews':
                if body:
                    raise FusionError('证据列表不接受路径参数')
                return self.reviews.list()
            if route == 'reviews/task':
                if set(body) != {'id', 'task', 'evidence_sha256'}:
                    raise FusionError('请从已核对的证据列表选择任务')
                return self.reviews.task(body['id'], body['task'], body['evidence_sha256'])
            if route == 'reviews/note':
                return self.reviews.note(body)
            if route == 'deliverables':
                if body:
                    raise FusionError('下载列表不接受路径或筛选参数')
                return self.deliverables.list()
            if route in {'deliverables/download', 'deliverables/evidence'}:
                if set(body) != {'id'}:
                    raise FusionError('下载请求仅接受交付物 id')
                return self.deliverables.download(body['id'], evidence=route.endswith('/evidence'))
            if route == 'documents':
                if self.running:
                    raise FusionError('A model request is still finishing; wait before replacing materials')
                packet = inspect_documents(body.get('documents'), body.get('goal'), body.get('max_context_chars', 160000))
                report = preview(packet, enforce_budget=False)
                self.inventory, self.packet, self.job = packet, None, None
                return {**report, 'inventory_sha256': packet['sha256']}
            if route in {'prepare', 'inventory', 'packages'}:
                if self.running:
                    raise FusionError('A model request is still finishing; wait before replacing materials')
                a, b = body.get('a'), body.get('b')
                uploads = body.get('uploads') if route == 'packages' else {}
                if not isinstance(uploads, dict) or set(uploads) - {'A', 'B'} or (route == 'packages' and not uploads):
                    raise FusionError('请选择 A/B 文件夹或 ZIP 包，未选择的一方可使用本机路径')
                if not all(parent in uploads or (isinstance(location, str) and location.strip()) for parent, location in [('A', a), ('B', b)]):
                    raise FusionError('请填写 A/B 的本机 Skill 目录或 ZIP 路径')
                reader = prepare if route == 'prepare' else inspect_packages
                options = {'uploads': uploads} if route == 'packages' else {}
                packet = reader(a, b, body.get('goal'), body.get('max_context_chars', 160000), known_gaps=body.get('known_gaps'), resources=body.get('resources'), **options)
                # **快速碰撞**（2026-10-11）：auto_select 让服务端按「SKILL.md 必留 +
                # 体积升序装满预算」自动生成精简选择并正式重签——每个文件的去留仍
                # 逐条带 reason，02 层审查在专家模式保留。
                if route in {'prepare', 'inventory'} and body.get('auto_select'):
                    budget = body.get('lean_budget')
                    packet = auto_selection(packet, budget=budget if isinstance(budget, int) and 1000 <= budget <= 500000 else 30000)
                if route in {'inventory', 'packages'}:
                    report = preview(packet, enforce_budget=False)
                    # **快速碰撞**：auto_select 时选择已定稿，packet 留给 run 直接使用
                    #（专家流程仍置 None，须经 context 层逐文件审查后定稿）。
                    self.inventory = packet
                    self.packet = packet if (route == 'inventory' and body.get('auto_select')) else None
                    self.job = None
                    return {**report, 'inventory_sha256': packet['sha256']}
                self.packet, self.job, self.inventory = packet, None, None
                return preview(packet)
            if route in {'context', 'source'}:
                if not self.inventory or body.get('inventory_sha256') != self.inventory['sha256']:
                    raise FusionError('材料清单已变化，请重新读取并审查')
                if route == 'source':
                    return source_excerpt(self.inventory, body.get('parent'), body.get('path'), body.get('offset', 0))
                if self.running:
                    raise FusionError('模型请求结束前不能替换上下文')
                self.packet, self.job = None, None
                packet = select_context(self.inventory, body.get('selection'))
                report = preview(packet, enforce_budget=False)
                self.packet, self.job = (packet if report['budget_ok'] else None), None
                return {**report, 'inventory_sha256': self.inventory['sha256']}
            if route == 'pay/order':
                # 下单（T1 沙箱直签）：生成支付宝收银台跳转 URL。
                # 支付结果不依赖同步回传——由 pay/query 主动查单确认。
                client = _aipay_client()
                if not client:
                    raise FusionError('支付接入配置中：沙箱密钥未就位（FLASHPOINT_AIPAY_DIR）')
                amount = body.get('amount')
                if not isinstance(amount, (int, float)) or not 0.01 <= amount <= 50:
                    raise FusionError('金额需在 0.01–50 元之间')
                out_trade_no = 'FP' + time.strftime('%Y%m%d%H%M%S') + secrets.token_hex(4)
                from alipay.aop.api.request.AlipayTradePagePayRequest import AlipayTradePagePayRequest
                req = AlipayTradePagePayRequest()
                req.biz_content = {'out_trade_no': out_trade_no,
                                   'product_code': 'FAST_INSTANT_TRADE_PAY',
                                   'total_amount': round(amount, 2),
                                   'subject': 'AI 闪光点碰撞台 · 解锁不限次数'}
                # return_url 是请求级参数（不在 biz_content）：支付后同步回跳到本机结果页；
                # 结果只由服务端主动查单确认，页面不信任回跳参数。
                req.return_url = 'http://127.0.0.1:%d/pay/return' % getattr(self, 'port', 4178)
                # 异步通知可选：调用方提供公网 notify_url 时启用；省略则纯主动查单兜底（官方允许）。
                notify_url = str(body.get('notify_url') or '').strip()
                if notify_url:
                    req.notify_url = notify_url
                url = str(client.page_execute(req, http_method='GET'))
                return {'pay_url': url, 'out_trade_no': out_trade_no, 'amount': round(amount, 2)}
            if route == 'pay/query':
                # 主动查单（官方允许替代异步通知）：TRADE_SUCCESS 才视为已支付。
                client = _aipay_client()
                if not client:
                    raise FusionError('支付接入配置中：沙箱密钥未就位（FLASHPOINT_AIPAY_DIR）')
                out_trade_no = str(body.get('out_trade_no') or '').strip()
                if not out_trade_no:
                    raise FusionError('请提供 out_trade_no')
                from alipay.aop.api.request.AlipayTradeQueryRequest import AlipayTradeQueryRequest
                req = AlipayTradeQueryRequest()
                req.biz_content = {'out_trade_no': out_trade_no}
                try:
                    resp = client.execute(req)
                except Exception as exc:
                    return {'paid': False, 'trade_status': 'QUERY_FAILED', 'detail': str(exc)[:200]}
                status = _extract_trade_status(resp)
                return {'paid': status == 'TRADE_SUCCESS', 'trade_status': status,
                        'out_trade_no': out_trade_no}
            if route == 'pay/refund':
                # 退款（alipay.trade.refund）：out_request_no 幂等，支持多次部分退款。
                client = _aipay_client()
                if not client:
                    raise FusionError('支付接入配置中：沙箱密钥未就位（FLASHPOINT_AIPAY_DIR）')
                out_trade_no = str(body.get('out_trade_no') or '').strip()
                refund_amount = body.get('refund_amount')
                if not out_trade_no:
                    raise FusionError('请提供 out_trade_no')
                if not isinstance(refund_amount, (int, float)) or not 0.01 <= refund_amount <= 50:
                    raise FusionError('退款金额需在 0.01–50 元之间')
                out_request_no = str(body.get('out_request_no') or (out_trade_no + '-R1')).strip()
                from alipay.aop.api.request.AlipayTradeRefundRequest import AlipayTradeRefundRequest
                req = AlipayTradeRefundRequest()
                req.biz_content = {'out_trade_no': out_trade_no,
                                   'refund_amount': round(refund_amount, 2),
                                   'out_request_no': out_request_no}
                try:
                    resp = client.execute(req)
                except Exception as exc:
                    return {'refunded': False, 'detail': str(exc)[:200]}
                data = _unwrap_alipay_response(resp)
                ok = str(data.get('code')) == '10000'
                return {'refunded': ok,
                        'fund_change': str(data.get('fund_change') or ''),
                        'detail': '' if ok else str(data.get('sub_msg') or data.get('msg') or 'unknown')}
            if route == 'pay/refund-query':
                # 退款查询（alipay.trade.fastpay.refund.query）：按 out_request_no 核对退款。
                client = _aipay_client()
                if not client:
                    raise FusionError('支付接入配置中：沙箱密钥未就位（FLASHPOINT_AIPAY_DIR）')
                out_trade_no = str(body.get('out_trade_no') or '').strip()
                out_request_no = str(body.get('out_request_no') or '').strip()
                if not out_trade_no or not out_request_no:
                    raise FusionError('请提供 out_trade_no 与 out_request_no')
                from alipay.aop.api.request.AlipayTradeFastpayRefundQueryRequest import AlipayTradeFastpayRefundQueryRequest
                req = AlipayTradeFastpayRefundQueryRequest()
                req.biz_content = {'out_trade_no': out_trade_no, 'out_request_no': out_request_no}
                try:
                    resp = client.execute(req)
                except Exception as exc:
                    return {'found': False, 'detail': str(exc)[:200]}
                data = _unwrap_alipay_response(resp)
                ok = str(data.get('code')) == '10000'
                return {'found': ok,
                        'refund_amount': str(data.get('refund_amount') or ''),
                        'refund_status': str(data.get('refund_status') or ''),
                        'detail': '' if ok else str(data.get('sub_msg') or data.get('msg') or 'unknown')}
            if route == 'pay/close':
                # 关闭交易（alipay.trade.close）：未支付订单超时/取消时关单，防止迟到支付。
                client = _aipay_client()
                if not client:
                    raise FusionError('支付接入配置中：沙箱密钥未就位（FLASHPOINT_AIPAY_DIR）')
                out_trade_no = str(body.get('out_trade_no') or '').strip()
                if not out_trade_no:
                    raise FusionError('请提供 out_trade_no')
                from alipay.aop.api.request.AlipayTradeCloseRequest import AlipayTradeCloseRequest
                req = AlipayTradeCloseRequest()
                req.biz_content = {'out_trade_no': out_trade_no}
                try:
                    resp = client.execute(req)
                except Exception as exc:
                    return {'closed': False, 'detail': str(exc)[:200]}
                data = _unwrap_alipay_response(resp)
                ok = str(data.get('code')) == '10000'
                return {'closed': ok,
                        'detail': '' if ok else str(data.get('sub_msg') or data.get('msg') or 'unknown')}
            if route == 'unlock':
                # 解锁登记：凭 out_trade_no 主动查单确认 TRADE_SUCCESS 后写 license。
                # （SDK 查单响应自带支付宝签名——client.execute 内部已验签。）
                order_no = str(body.get('order_no') or '').strip()
                if not order_no:
                    raise FusionError('请提供支付订单号')
                client = _aipay_client()
                if not client:
                    raise FusionError('支付接入配置中：沙箱密钥未就位')
                from alipay.aop.api.request.AlipayTradeQueryRequest import AlipayTradeQueryRequest
                req = AlipayTradeQueryRequest()
                req.biz_content = {'out_trade_no': order_no}
                resp = client.execute(req)
                status = _extract_trade_status(resp)
                if status != 'TRADE_SUCCESS':
                    raise FusionError('支付未确认成功（状态：%s）；不会解锁。' % (status or '未知'))
                license = read_license()
                license.update(unlocked=True, order_no=order_no,
                               unlocked_at=time.strftime('%Y-%m-%d %H:%M:%S'))
                license_path().write_text(json.dumps(license, ensure_ascii=False, indent=1),
                                          encoding='utf-8')
                return {'unlocked': True, 'order_no': order_no}
            if route == 'preflight':
                if self.running:
                    raise FusionError('已有模型请求，不能同时发起连接检查')
                return probe_model(body.get('endpoint'), body.get('model'), body.get('api_key', ''),
                                   body.get('allow_billable_probe'), body.get('thinking'))
            if route == 'preview':
                self._packet(body)
                return {'packet_sha256': self.packet['sha256'], 'messages': messages(self.packet)}
            if route == 'run':
                self._packet(body)
                endpoint, model, key = body.get('endpoint'), body.get('model'), body.get('api_key', '')
                thinking = body.get('thinking')
                if not isinstance(endpoint, str) or not isinstance(model, str) or not model.strip():
                    raise FusionError('请填写端点与模型名')
                check_endpoint(endpoint)
                if not isinstance(key, str) or len(key) > 8192 or '\n' in key or '\r' in key:
                    raise FusionError('Invalid API key')
                request_id = body.get('request_id')
                if request_id is not None and (not isinstance(request_id, str) or not re.fullmatch(r'[0-9a-f]{32}', request_id)):
                    raise FusionError('Invalid client request ID')
                identity = (self.packet['sha256'], endpoint, model)
                if request_id and self.job and self.job['id'] == request_id:
                    if self.request_identity != identity:
                        raise FusionError('Request ID belongs to different model input')
                    return {'id': self.job['id'], 'status': self.job['status']}
                if self.running:
                    raise FusionError('已有模型请求，不能重复发送')
                self.request_identity = identity
                self.job = {'id': request_id or secrets.token_hex(12), 'status': 'running', 'result': None, 'error': None}
                self.running = True
                threading.Thread(target=self._run, args=(self.packet, self.job, endpoint, model, key, thinking), daemon=True).start()
                return {'id': self.job['id'], 'status': 'running'}
            if route == 'fill':
                # 第 5 类的补足：带缺口清单再问模型一次，补完由同一个核对器复评。
                self._packet(body)
                endpoint, model, key = body.get('endpoint'), body.get('model'), body.get('api_key', '')
                thinking = body.get('thinking')
                if not isinstance(endpoint, str) or not isinstance(model, str) or not model.strip():
                    raise FusionError('请填写端点与模型名')
                check_endpoint(endpoint)
                if not isinstance(key, str) or len(key) > 8192 or '\n' in key or '\r' in key:
                    raise FusionError('Invalid API key')
                result = self.last_result
                if not isinstance(result, dict) or not isinstance(result.get('result'), dict):
                    raise FusionError('还没有可供补足的方案结果，请先发送一次融合请求')
                title = body.get('title')
                if not isinstance(title, str) or not title.strip():
                    raise FusionError('请指明要补足哪一个方案')
                target = next((c for c in result['result']['candidates'] if c['title'] == title), None)
                if target is None:
                    raise FusionError('该方案不在本次结果中')
                build_messages(self.packet, target, target.get('gaps_to_fill') or [])  # 构造即校验，提前挡住空缺口
                if self.running:
                    raise FusionError('已有模型请求，不能重复发送')
                request_id = body.get('request_id')
                if request_id is not None and (not isinstance(request_id, str) or not re.fullmatch(r'[0-9a-f]{32}', request_id)):
                    raise FusionError('Invalid client request ID')
                self.request_identity = (self.packet['sha256'], endpoint, model, title)
                self.job = {'id': request_id or secrets.token_hex(12), 'status': 'running', 'result': None, 'error': None}
                self.running = True
                threading.Thread(target=self._fill, args=(self.packet, target, self.job, endpoint, model, key, thinking), daemon=True).start()
                return {'id': self.job['id'], 'status': 'running'}
            if route == 'slice/manifest':
                # 「切片绑定」：把客户端提供的冻结切片契约钉到当前 packet + 候选上。
                # 绑定身份（packet/朝向/标题）只由服务端计算——客户端不能自报，
                # 杜绝借切片入口越权扩展上下文。独立 C 不带父包材料；派生/延伸的
                # 父包证据只能复制候选贡献里已核验的 evidence，符号白名单由服务端
                # 对 packet 文本做静态 AST 提取——客户端两者都不能自带。
                self._packet(body)
                body_relationship = None
                try:
                    result = self.last_result
                    candidate = next((c for c in result['result']['candidates']
                                      if c.get('orientation') == body.get('orientation')), None)
                    parent_evidence = None
                    symbols = None
                    if candidate is not None and candidate.get('relationship') in (
                            'derived_from_parents', 'novel_extension'):
                        body_relationship = candidate['relationship']
                        parent_evidence = [entry
                                           for side in (candidate.get('contribution_a'),
                                                        candidate.get('contribution_b'))
                                           if isinstance(side, dict)
                                           for entry in (side.get('evidence') or [])]
                        texts = []
                        for parent in ('A', 'B'):
                            for f in (self.packet['packages'].get(parent) or {}).get('files') or []:
                                if f.get('path', '').endswith('.py') and f.get('text'):
                                    texts.append(f['text'])
                        symbols = symbols_from_texts(texts)
                    manifest = bind_candidate_manifest(
                        self.packet['sha256'], self.last_result, body.get('orientation'),
                        body.get('spec'), body.get('fixture_names'),
                        parent_evidence=parent_evidence, symbols=symbols)
                except (ValueError, TypeError) as exc:
                    raise FusionError('切片绑定被拒绝：%s' % str(exc)) from exc
                return {'manifest': manifest,
                        'manifest_sha256': manifest['manifest_sha256'],
                        'fixture_names': manifest['fixture_names'],
                        'candidate_title': manifest['candidate_title'],
                        'relationship': body_relationship or 'independent_new_skill'}
            if route == 'materialize':
                # 「物化并自测」：把已通过验收的方案变成可运行包体并跑 selftest。
                # 机主裁定（2026-10-07）：「能跑得动就说明是正常的」——
                # 本路由回答「跑不跑得动」，不声称「比父本好」。
                self._packet(body)
                endpoint, model, key = body.get('endpoint'), body.get('model'), body.get('api_key', '')
                thinking = body.get('thinking')
                if not isinstance(endpoint, str) or not isinstance(model, str) or not model.strip():
                    raise FusionError('请填写端点与模型名')
                check_endpoint(endpoint)
                if not isinstance(key, str) or len(key) > 8192 or '\n' in key or '\r' in key:
                    raise FusionError('Invalid API key')
                result = self.last_result
                if not isinstance(result, dict) or not isinstance(result.get('result'), dict):
                    raise FusionError('还没有可供物化的方案结果，请先发送一次融合请求')
                orientation = body.get('orientation')
                if orientation not in {'A', 'B', 'C'}:
                    raise FusionError('请指明要物化的候选朝向（A/B/C）')
                candidate = next((c for c in result['result']['candidates']
                                  if c['orientation'] == orientation), None)
                if candidate is None:
                    raise FusionError('该候选不在本次结果中')
                slice_manifest = body.get('slice_manifest')
                if slice_manifest is not None:
                    try:
                        verify_manifest(slice_manifest, packet_sha256=self.packet['sha256'],
                                        candidate_orientation=orientation,
                                        candidate_title=candidate['title'],
                                        require_binding=True)
                    except (ValueError, TypeError) as exc:
                        raise FusionError('切片契约无效或未绑定当前材料/候选：%s' % str(exc)) from exc
                grader_src = body.get('grader_src')
                grader_sha = body.get('grader_sha256')
                if grader_src is not None:
                    if not isinstance(grader_src, str) or not grader_src.strip() or len(grader_src) > 65536:
                        raise FusionError('行为判分器源码缺失或超出 64KB 上限')
                    if grader_sha is not None and (
                            not isinstance(grader_sha, str)
                            or hashlib.sha256(grader_src.encode('utf-8')).hexdigest() != grader_sha):
                        raise FusionError('行为判分器源码与记录的 sha256 不符')
                    try:
                        compile(grader_src, 'grader.py', 'exec')
                    except SyntaxError as exc:
                        raise FusionError('行为判分器无法编译：%s（第 %d 行）' % (exc.msg, exc.lineno)) from exc
                    if slice_manifest is None:
                        raise FusionError('行为判分需要同时提供已绑定的切片契约')
                slice_fixtures = body.get('slice_fixtures')
                if slice_fixtures is not None:
                    if slice_manifest is None:
                        raise FusionError('夹具需要同时提供已绑定的切片契约')
                    if not isinstance(slice_fixtures, list) or len(slice_fixtures) > 16:
                        raise FusionError('夹具列表非法')
                    fixtures = {}
                    total_bytes = 0
                    for item in slice_fixtures:
                        if not isinstance(item, dict) or set(item) != {'name', 'content'}:
                            raise FusionError('夹具必须形如 {name, content}')
                        name, content = item['name'], item['content']
                        if not isinstance(name, str) or not name.strip() or \
                                not isinstance(content, str) or not content:
                            raise FusionError('夹具名称或内容非法')
                        if len(content) > 256 * 1024:
                            raise FusionError('单个夹具超出 256KB 上限：%s' % name[:80])
                        total_bytes += len(content)
                        if name in fixtures:
                            raise FusionError('夹具名称重复：%s' % name[:80])
                        fixtures[name] = content
                    if total_bytes > 1024 * 1024:
                        raise FusionError('夹具总量超出 1MB 上限')
                    if set(fixtures) != set(slice_manifest['fixture_names']):
                        raise FusionError('夹具与切片契约登记的 fixture_names 不一致')
                else:
                    fixtures = None
                if self.running:
                    raise FusionError('已有模型请求，不能重复发送')
                grader_sha256 = (hashlib.sha256(grader_src.encode('utf-8')).hexdigest()
                                 if grader_src is not None else None)
                self.request_identity = (self.packet['sha256'], endpoint, model, 'materialize', orientation,
                                         slice_manifest.get('manifest_sha256') if slice_manifest else None,
                                         grader_sha256)
                self.job = {'id': secrets.token_hex(12), 'status': 'running',
                            'result': None, 'error': None, 'kind': 'materialize',
                            'slice_manifest_sha256': (slice_manifest or {}).get('manifest_sha256'),
                            'grader_sha256': grader_sha256}
                self.running = True
                threading.Thread(target=self._materialize,
                                 args=(result, orientation, self.job, endpoint, model, key,
                                       thinking, slice_manifest, grader_src, fixtures),
                                 daemon=True).start()
                return {'id': self.job['id'], 'status': 'running'}
            if route == 'deliverables/stage':
                # Phase 4：把最近一次**通过运行/完整性验收**的物化包登记为本地交付物。
                # 行为判分失败的包拒绝登记——「能跑」但「没做到验收」的包不能进包源。
                report = self.last_materialize
                if not isinstance(report, dict) or report.get('orientation') != body.get('orientation'):
                    raise FusionError('没有与该候选对应的已成功物化结果；请先完成一次物化')
                if not (report.get('runnable') and report.get('integrity_ok')):
                    raise FusionError('该物化结果未通过运行/完整性验收，不能登记')
                behavior = report.get('behavior')
                if behavior and behavior.get('status') != 'behavior_passed':
                    raise FusionError('行为判分未通过（%s）——未做到验收行为的包不登记'
                                      % behavior.get('status'))
                suffix = body.get('suffix')
                if suffix is not None and (not isinstance(suffix, str)
                                           or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,32}', suffix)):
                    raise FusionError('suffix 只能是小写字母/数字/连字符（≤33 字符）')
                if report.get('slice_id'):
                    artifact_id = report['slice_id'] + (('-' + suffix) if suffix else '')
                else:
                    # 全量物化登记（2026-11-07）：无切片契约时 id 由朝向+任务号生成，
                    # 证据注记如实声明「无行为判分器、无切片契约」——不冒充切片验收。
                    artifact_id = ('fusion-' + report['orientation'].lower() + '-'
                                   + report['job_id'][:8])
                candidate = next((c for c in self.last_result['result']['candidates']
                                  if c['orientation'] == report['orientation']), None)
                staged = self.deliverables.stage(
                    report['package_dir'], artifact_id=artifact_id,
                    title=candidate['title'] if candidate else report['title'],
                    description=(candidate.get('problem') if candidate else '') or report['title'],
                    mechanism=(candidate.get('new_mechanism') if candidate else '') or report['title'],
                    workflow=(candidate.get('workflow') if candidate else None) or ['运行包内 selftest 入口'],
                    limitations=['由模型物化生成，未经人工验收。',
                                 '可运行与行为达标不证明融合价值：value_verified 恒为 false。'],
                    evidence_status='runtime_slice_smoke' if report.get('slice_id') else 'runtime_full_materialize',
                    evidence_summary=('物化 selftest 退出码 %s；行为判分 %s（得分 %s）。'
                                      '可运行与行为达标不证明融合价值（value_verified=false）。'
                                      % (report.get('selftest', {}).get('exit_code'),
                                         (behavior or {}).get('status') or '未运行',
                                         (behavior or {}).get('score'))
                                      if report.get('slice_id') else
                                      '全量物化（无切片契约、无行为判分器）：selftest 退出码 %s。'
                                      '可运行不证明融合价值（value_verified=false）。'
                                      % report.get('selftest', {}).get('exit_code')),
                    behavior_report=behavior,
                    selftest_report=report.get('selftest'),
                    source={'orientation': report['orientation'],
                            'slice_manifest_sha256': report.get('slice_manifest_sha256'),
                            'grader_sha256': report.get('grader_sha256'),
                            'model': body.get('model') if isinstance(body.get('model'), str) else None,
                            'packet_sha256': self.packet['sha256'] if self.packet else None})
                return staged
            if route in {'job', 'cancel'}:
                if not self.job or body.get('id') != self.job['id']:
                    raise FusionError('该任务已失效，请重新准备材料')
                if route == 'cancel' and self.job['status'] == 'running':
                    self.job['status'] = 'cancelled'
                return {**self.job, 'transport_pending': self.running}
            raise FusionError('Unknown operation')

    def _packet(self, body):
        if not self.packet or body.get('packet_sha256') != self.packet['sha256']:
            raise FusionError('材料快照已变化，请重新准备并检查请求')

    def _fill(self, packet, target, job, endpoint, model, key, thinking=None):
        try:
            report = synthesize_fill(packet, target, endpoint=endpoint, model=model, api_key=key, timeout=180, thinking=thinking)
            with self.lock:
                if job['status'] == 'running':
                    job.update(status='completed', result=report)
        except Exception as exc:
            with self.lock:
                if job['status'] == 'running':
                    job.update(status='failed', error=str(exc) if isinstance(exc, FusionError) else 'Fill request failed; nothing was changed')
        finally:
            with self.lock:
                self.running = False

    def _materialize(self, result, orientation, job, endpoint, model, key, thinking=None,
                     slice_manifest=None, grader_src=None, slice_fixtures=None):
        # 「物化并自测」worker：方案 → 可运行包体 → selftest。机主裁定
        # （2026-10-07）：「能跑得动就说明是正常的」——只回答「跑不跑得动」。
        try:
            workroot = Path(self.deliverables.root).parent / 'materialize'
            # 物化也要用可配超时（2026-10-21 实测）：写死 300 秒时，MiniMax-M3.1-Flash
            # 在物化阶段直接超时失败，产物一个字都没落盘。
            try:
                mat_timeout = max(30, int(os.environ.get('FUSION_TIMEOUT', '600')))
            except ValueError:
                mat_timeout = 600
            report = materialize_candidate(result, orientation, workroot / job['id'],
                                           endpoint=endpoint, model=model, api_key=key,
                                           timeout=mat_timeout, thinking=thinking,
                                           slice_manifest=slice_manifest,
                                           grader_src=grader_src,
                                           slice_fixtures=slice_fixtures)
            with self.lock:
                if job['status'] == 'running':
                    # 交付不全 ≠ 完成（口径见 materialize.materialize_verdict，
                    # 单测直接调那个函数——服务端与测试只有一份实现）。
                    status, error = materialize_verdict(report)
                    if status == 'failed':
                        job.update(status='failed', result=report, error=error)
                    else:
                        job.update(status='completed', result=report)
                        # Phase 4：留存最近一次成功物化，供「登记为本地交付物」路由使用。
                        self.last_materialize = {
                            **report, 'orientation': orientation,
                            'job_id': job['id'],
                            'slice_id': ((slice_manifest or {}).get('slice') or {}).get('id'),
                            'slice_manifest_sha256': (slice_manifest or {}).get('manifest_sha256'),
                            'grader_sha256': (hashlib.sha256(grader_src.encode('utf-8')).hexdigest()
                                              if grader_src else None)}
        except Exception as exc:
            with self.lock:
                if job['status'] == 'running':
                    job.update(status='failed', error=str(exc) if isinstance(exc, FusionError) else '物化请求失败，未产生包体')
        finally:
            with self.lock:
                self.running = False

    def _skillhub_download(self, slug, job):
        # SkillHub 下载 worker：整包落盘（先临时目录再换名，失败不留半个包）。
        # 下载是数据操作，不调用模型；异常文案区分明确拒绝与网络失败。
        try:
            report = skillhub_download(slug)
            with self.lock:
                if job['status'] == 'running':
                    job.update(status='completed', result=report)
        except Exception as exc:
            with self.lock:
                if job['status'] == 'running':
                    job.update(status='failed',
                               error=str(exc) if isinstance(exc, FusionError) else 'SkillHub 下载失败，未落盘任何内容')
        finally:
            with self.lock:
                self.running = False

    @staticmethod
    def _evidence_stats(result):
        """审计 P0-B（48 号文 V3）：候选证据引文的长度分布——只记录，不参与
        接受/拒绝。7 字碎引文曾全链合法流入切片（contract 只查非空≤3000+逐字
        子串），长度不是信息量的可靠代理（短代码引文可以是优质的），所以这里
        只做观测：人工审查碰撞质量时先看这个分布，再决定切片任务是否可用。"""
        try:
            lengths = []
            for cand in result['result']['candidates']:
                for side in ('contribution_a', 'contribution_b'):
                    for ev in (cand.get(side) or {}).get('evidence') or []:
                        q = ev.get('quote')
                        if isinstance(q, str) and q.strip():
                            lengths.append(len(q))
            if not lengths:
                return None
            lengths.sort()
            n = len(lengths)
            return {'count': n,
                    'min': lengths[0],
                    'median': lengths[n // 2],
                    'max': lengths[-1],
                    'total_chars': sum(lengths)}
        except Exception:
            return None

    def _run(self, packet, job, endpoint, model, key, thinking=None):
        run_started = time.monotonic()
        try:
            # 2026-10-01 智谱 glm-4.7 实测：完整方案（最小合规结果约 4,177 token）在 90 秒内
            # 跑不完，报的是「连接/超时/编码失败」——把「模型慢」说成了「连不上」。
            # 界面本来就靠任务轮询显示进度，长一点不会变成无反馈等待。
            #
            # **分段模式转正（2026-10-07，机主批准）**：n=16 两臂 A/B（glm-4.5-air）
            # 整份 0/16 vs 分段 14/16（`evaluations/ab-blocksplit.txt`）。
            #
            # **自适应（2026-10-12，机主裁定「分段按自适应 + 前置探测」）**：M3 导航批
            # 反向——整份 1/4、分段 0/4（引文保真度不过段级重锚定）。分段收益是
            # **模型条件性的**，所以默认改为 `auto`：先用一次调用探测第一段
            # （profiles:A）能否过确定性校验，过→分段，不过→整份并如实留探测读数；
            # `FUSION_SPLIT=on/off` 仍可强制。
            # max_tokens 给 32768（2026-10-13/14 glm-5.3 系实测）：默认 8192 对「始终思考」
            # 模型必然截断——思考链先烧掉大半预算，正文 JSON 写到一半断掉；
            # glm-5.3-flash 全链实测 16384 仍不够、32768 通过。上限不是预扣，
            # 非思考模型无代价。
            split_mode = os.environ.get('FUSION_SPLIT', 'auto')
            # 请求超时。2026-10-21 实测：MiniMax-M3.1-Flash 在 165K 字符上下文上
            # 要跑 367 秒以上（它是「自适应思考」模型，不能关思考，思考链吃满预算），
            # 原来的 300 秒固定值必然超时 → 被 catch 成一句通用英文错误，真因全丢。
            # 改成可用 FUSION_TIMEOUT 覆盖，默认 600 秒。
            try:
                run_timeout = max(30, int(os.environ.get('FUSION_TIMEOUT', '600')))
            except ValueError:
                run_timeout = 600
            probe = None
            if split_mode == 'auto':
                try:
                    probe = segment_probe(packet, endpoint=endpoint, model=model, api_key=key,
                                          timeout=min(run_timeout, 300), thinking=thinking,
                                          max_tokens=32768)
                except Exception as exc:                  # noqa: BLE001
                    probe = {'ok': False, 'segment': None,
                             'issues': ['探测请求失败：%s' % str(exc)[:160]]}
                split = bool(probe.get('ok'))
                with self.lock:
                    if job['status'] == 'running':
                        job['split_probe'] = probe
            else:
                split = split_mode != 'off'
            result = synthesize(packet, endpoint=endpoint, model=model, api_key=key,
                                timeout=run_timeout, thinking=thinking, split_segments=split,
                                segment_retries=3, max_tokens=16384)
            if probe is not None:
                result['split_probe'] = probe
            with self.lock:
                if job['status'] == 'running':
                    job.update(status='completed', result=result)
                    stats = self._evidence_stats(result)
                    if stats:
                        job['evidence_stats'] = stats
                    self.last_result = result
        except Exception as exc:
            with self.lock:
                if job['status'] == 'running':
                    # 真因必须可见（2026-10-21 实测）：MiniMax-M3.1-Flash 在 165K 字符上下文上
                    # 跑了 367 秒才结束，超过 synthesize(timeout=300) → 抛原始异常 →
                    # 被这句通用英文文案整个盖住，用户和机主都只看到「本次请求失败」。
                    # 保留异常类型 + 原文（截断），FusionError 直接给原文。
                    if isinstance(exc, FusionError):
                        detail = str(exc)
                    else:
                        detail = '%s（%s）: %s' % (type(exc).__name__,
                                                  _exc_label(exc), str(exc)[:400])
                    job.update(status='failed', error=detail,
                               retry_contract=is_contract_failure(exc))
        finally:
            key = ''
            try:
                _append_run_history(model, job.get('status', 'unknown'),
                                    time.monotonic() - run_started,
                                    job.get('retry_contract') is True)
            except Exception:
                pass
            with self.lock:
                self.running = False


def _scrub_paths(text: str, body) -> str:
    """把**用户传入的路径**从错误消息里脱敏掉（换成 `<路径>`）。

    2026-10-21：HTTP 层开始回显异常原文后，Python 原生异常消息里的路径
    （`FileNotFoundError: [WinError 2] … 'private-missing-path'`）
    就被原样回给了调用方——用户输入的路径不该从错误里漏回去。
    这里按**本请求体里出现过的路径值**精确替换，不做正则猜路径形态
    （免得把正常文案里的东西也改掉）。
    """
    if not isinstance(body, dict) or not text:
        return text
    values = []
    for key in ('a', 'b'):
        v = body.get(key)
        if isinstance(v, str) and len(v) >= 3:
            values.append(v)
    uploads = body.get('uploads')
    if isinstance(uploads, dict):
        for pack in uploads.values():
            if isinstance(pack, dict):
                for v in pack.values():
                    if isinstance(v, str) and len(v) >= 3:
                        values.append(v)
    for v in sorted(set(values), key=len, reverse=True):
        text = text.replace(v, '<路径>')
    return text


def make_server(port=4178, workspace=None):
    workspace = workspace or Workspace()
    workspace.port = port

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # Neither source paths nor credentials are request logs.

        def reply(self, status, value, content_type='application/json; charset=utf-8', extra_headers=None):
            download = value if isinstance(value, Download) else None
            if download:
                value, content_type = download.data, download.content_type
            data = json.dumps(value, ensure_ascii=False).encode() if not isinstance(value, bytes) else value
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('X-Frame-Options', 'DENY')
            origin = self.cors_origin()
            if origin:
                self.send_header('Access-Control-Allow-Origin', origin)
                self.send_header('Vary', 'Origin')
            if download:
                self.send_header('Content-Disposition', f'attachment; filename="{download.filename}"')
                self.send_header('X-Spark-SHA256', download.sha256)
            for hk, hv in (extra_headers or {}).items():
                self.send_header(hk, str(hv))
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def cors_origin(self):
            """需要回写 CORS 头的来源。

            只有桌面壳那两个来源需要：壳内页面与本机服务不同源（tauri://localhost
            → http://127.0.0.1:port），浏览器会先发预检。启动脚本的浏览器走同源，
            不应带这些头（见 test_deliverables 对下载响应的断言）。
            """
            origin = self.headers.get('Origin')
            return origin if origin in SHELL_ORIGINS else ''

        def allowed(self, mutation=False):
            host = f'127.0.0.1:{self.server.server_port}'
            origin = self.headers.get('Origin')
            # 桌面壳页面取本机服务必然被浏览器判为 cross-site（协议+主机都不同），
            # 它不是「陌生站点」，而是壳自身界面；这两种壳来源按第一方放行，仍需 Host
            # 与令牌。陌生来源、以及带 cross-site 标记的第三方来源照旧拒绝。
            shell = origin in SHELL_ORIGINS
            if self.headers.get('Host') != host:
                return False
            if not shell and self.headers.get('Sec-Fetch-Site') == 'cross-site':
                return False
            # 非浏览器 fetch（curl 等）可能完全没有 Origin 头。本服务绑定 127.0.0.1，
            # 只有本机进程可访问——Origin 检查只防御跨站攻击，对本机调用不构成威胁。
            if origin is not None and not shell and origin != 'http://' + host:
                return False
            return not mutation or secrets.compare_digest(self.headers.get('X-Spark-Token', ''), workspace.token)

        def do_OPTIONS(self):
            # 壳内 fetch 带 X-Spark-Token 与 JSON 体属非简单请求，浏览器先发预检；
            # 没有这一步，所有 POST 都会在真正发送前被浏览器拦掉。
            origin = self.cors_origin()
            if not origin or not self.allowed():
                return self.reply(403, {'error': 'Local origin required'})
            self.send_response(204)
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Spark-Token')
            self.send_header('Access-Control-Max-Age', '600')
            self.send_header('Vary', 'Origin')
            self.send_header('Content-Length', '0')
            self.end_headers()

        def do_GET(self):
            if urlsplit(self.path).path == aipay_metered.RESOURCE_PATH:
                # AI 按量付费 A402 资源入口：调用方为外部 AI Agent（非同源），
                # 协议自身通过商家签名/验签/履约确认保证安全。
                status, body, extra = aipay_metered.handle_metered_resource(dict(self.headers))
                return self.reply(status, body, 'application/json; charset=utf-8', extra_headers=extra)
            if urlsplit(self.path).path == '/pay/return':
                # 支付宝收银台同步回跳：只 serve 静态结果页；支付确认由页面里的
                # 同源 pay/query 完成，不信任回跳参数（官方要求）。
                return self.reply(200, PAY_RETURN_PAGE.encode('utf-8'), 'text/html; charset=utf-8')
            if not self.allowed():
                return self.reply(403, {'error': 'Local origin required'})
            path = urlsplit(self.path).path
            if path == '/api/session':
                return self.reply(200, {'token': workspace.token, 'service': 'spark-fusion', 'protocol': 1,
                                        'capabilities': {'exploration_without_goal': True, 'package_uploads': True, 'evidence_reviews': True}})
            name = path.removeprefix('/app/').removeprefix('/')
            if not name or path == '/app/':
                name = 'index.html'
            if name not in ASSETS:
                return self.reply(404, {'error': 'Not found'})
            mime = {'.js': 'text/javascript', '.css': 'text/css', '.html': 'text/html; charset=utf-8'}.get(Path(name).suffix) or mimetypes.guess_type(name)[0] or 'application/octet-stream'
            return self.reply(200, (APP / name).read_bytes(), mime)

        def do_POST(self):
            if urlsplit(self.path).path == '/pay/notify':
                # 异步通知入口：支付宝服务端外网回调（本模式暂无公网，入口按官方
                # 要求实现并保留；签名/字段/查单复核齐全）。表单编码、无 Origin。
                try:
                    size = int(self.headers.get('Content-Length', '0'))
                    raw = self.rfile.read(size).decode('utf-8', errors='replace') if 0 < size <= 65536 else ''
                    form = {k: v[0] for k, v in parse_qs(raw).items()}
                    ok, _reason = handle_pay_notify(workspace, form)
                except Exception:
                    ok = False
                return self.reply(200, ('success' if ok else 'failure').encode('utf-8'), 'text/plain; charset=utf-8')
            if not self.allowed(True):
                return self.reply(403, {'error': 'Local session required'})
            try:
                size = int(self.headers.get('Content-Length', '0'))
                path = urlsplit(self.path).path
                body_limit = {'/api/documents': 4 * 1024 * 1024, '/api/packages': 48 * 1024 * 1024}.get(path, MAX_BODY)
                if not 0 < size <= body_limit or self.headers.get('Content-Type') != 'application/json':
                    return self.reply(413, {'error': 'Expected bounded JSON request'})
                self.connection.settimeout(10)
                body = parse_json(self.rfile.read(size).decode('utf-8'))
                # 读完请求体后**放宽超时**：上面的 10s 是给「读 body」设的，
                # 但同一个 socket 超时会连带覆盖后续处理——而 inventory/prepare
                # 要读两个母包（实测 6.2s）+ auto_select 再几秒，必然超 10s，
                # 结果是 socket timeout → OSError → 被吞成「无法读取材料或请求格式错误」
                # （真因不可见）。处理阶段不该受读体超时约束。
                self.connection.settimeout(300)
                path = urlsplit(self.path).path
                if not path.startswith('/api/'):
                    return self.reply(404, {'error': 'Not found'})
                return self.reply(200, workspace.call(path[5:], body))
            except (FusionError, OSError, ValueError, TypeError) as exc:
                # **不要把真因吞成一句通用错**（2026-10-20 实测踩到：socket timeout
                # 被吞成「无法读取材料或请求格式错误」，真因完全不可见，排查绕了大弯）。
                # FusionError 是产品级拒绝，原样给；其余是意外，把**类型 + 原文**带上。
                if isinstance(exc, FusionError):
                    detail = str(exc)
                else:
                    detail = '无法读取材料或请求格式错误，请检查路径和输入（%s: %s）' % (
                        type(exc).__name__, _scrub_paths(str(exc)[:200], body))
                return self.reply(400, {'error': detail})

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def main():
    parser = argparse.ArgumentParser(description='AI--boom local App + fusion service')
    parser.add_argument('--port', type=int, default=4178)
    parser.add_argument('--open', action='store_true', help='Open the App after binding the local port')
    args = parser.parse_args()
    with make_server(args.port) as server:
        url = f'http://127.0.0.1:{server.server_port}/app/'
        print(f'AI--boom: {url}', flush=True)
        if args.open:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
