# -*- coding: utf-8 -*-
"""AI 按量付费（A402）服务端模块——按官方 A2M 协议实现。

协议流程（官方 A2MPaymentDemo 对齐）：
1. 调用方不带 Payment-Proof 访问资源 → 服务端预下单（alipay.aipay.agent.payment.precreate，
   生产模式；沙箱精确匹配 api_mock_service_id 时跳过预下单）→ 返回 402 +
   Payment-Needed（protocol/method 两层，base64url）+ amtPaymentLink 预下单号。
2. 调用方携带 Payment-Proof（base64url JSON：protocol.payment_proof/trade_no +
   method.client_session）→ alipay.aipay.agent.payment.verify 验付（active 校验）→
   订单/金额/资源一致性校验 → 原子履约（只生成一次资源）→
   alipay.aipay.agent.fulfillment.confirm 履约确认 → 返回资源 + Payment-Validation 回执。

订单持久化：本地优先架构无数据库，用「原子写 JSON 文件 + 线程锁」实现
create_pending/find/prepare_fulfillment/mark_fulfilled 四端口（官方 demo 的
order_repository 契约）；prepare_fulfillment 在锁内校验并只生成一次资源。

沙箱精确模式判定（与官方一致）：gateway 为沙箱网关且 service_id == api_mock_service_id。
配置缺失时模块整体惰性停用（resource 接口返回 503），不影响其他支付能力。
"""
import base64
import json
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

RESOURCE_PATH = '/aipay/metered/resource'
RESOURCE_NAME = 'AI 闪光点碰撞台 · 按量付费内容服务'
SANDBOX_GATEWAY = 'https://openapi-sandbox.dl.alipaydev.com/gateway.do'
PROD_GATEWAY = 'https://openapi.alipay.com/gateway.do'
SANDBOX_MOCK_SERVICE_ID = 'api_mock_service_id'

_LOCK = threading.Lock()


# ────────────────────────── 配置 ──────────────────────────

def _env(key):
    import os
    return os.environ.get(key) or ''


def metered_config():
    """按量付费配置；未配置返回 None（模块惰性停用）。"""
    app_id = _env('AIPAY_METERED_APP_ID')
    private_key = _env('AIPAY_METERED_PRIVATE_KEY_PKCS1') or _env('AIPAY_METERED_PRIVATE_KEY')
    public_key = _env('AIPAY_METERED_PUBLIC_KEY')
    seller_id = _env('AIPAY_METERED_SELLER_ID')
    service_id = _env('AIPAY_METERED_SERVICE_ID')
    gateway = _env('AIPAY_METERED_GATEWAY') or PROD_GATEWAY
    if not (app_id and private_key and public_key and seller_id and service_id):
        return None
    return {
        'app_id': app_id,
        'private_key': private_key,
        'public_key': public_key,
        'seller_id': seller_id,
        'service_id': service_id,
        'gateway': gateway,
        'seller_name': _env('AIPAY_METERED_SELLER_NAME') or 'AI 闪光点碰撞台',
    }


def is_exact_sandbox_mode(cfg):
    """官方口径的精确沙箱模式：沙箱网关 + api_mock_service_id。"""
    return cfg['gateway'] == SANDBOX_GATEWAY and cfg['service_id'] == SANDBOX_MOCK_SERVICE_ID


# ────────────────────────── 订单仓库（文件持久化端口）──────────────────────────

class MeteredOrderRepository:
    """order_repository 四端口契约：create_pending / find_by_out_trade_no /
    prepare_fulfillment / mark_fulfilled。原子写 JSON + 线程锁实现本地优先持久化。"""

    def __init__(self, store_path):
        self.store_path = Path(store_path)
        self._lock = threading.Lock()

    def _load(self):
        try:
            data = json.loads(self.store_path.read_text(encoding='utf-8'))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save(self, data):
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.store_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(self.store_path)

    def create_pending(self, order):
        with self._lock:
            data = self._load()
            out = order['out_trade_no']
            if out in data:
                return data[out]
            data[out] = dict(order)
            self._save(data)
            return order

    def find_by_out_trade_no(self, out_trade_no):
        with self._lock:
            return self._load().get(out_trade_no)

    def prepare_fulfillment(self, claim):
        """锁内校验订单并只生成一次资源；返回 PENDING_CONFIRM/FULFILLED 结果。
        PENDING_CONFIRM 重入返回已存储的资源，不重复生成（官方契约：只生成一次）。"""
        with self._lock:
            data = self._load()
            order = data.get(claim['out_trade_no'])
            if not order:
                return None
            fulfill = order.get('fulfill_status', 'UNFULFILLED')
            if fulfill == 'FULFILLED':
                return {'state': 'FULFILLED', 'service_result': order.get('service_result', '')}
            if fulfill == 'PENDING_CONFIRM':
                return {'state': 'PENDING_CONFIRM', 'service_result': order.get('service_result', '')}
            service_result = claim['create_resource']()
            order['fulfill_status'] = 'PENDING_CONFIRM'
            order['trade_no'] = claim.get('trade_no', '')
            order['service_result'] = service_result
            self._save(data)
            return {'state': 'PENDING_CONFIRM', 'service_result': service_result}

    def mark_fulfilled(self, out_trade_no, trade_no):
        with self._lock:
            data = self._load()
            order = data.get(out_trade_no)
            if not order:
                return
            order['fulfill_status'] = 'FULFILLED'
            order['trade_no'] = trade_no
            self._save(data)


_ORDER_REPO = None


def order_repository():
    """按需初始化订单仓库：存储位置跟随项目数据目录（fusion 数据目录约定）。"""
    global _ORDER_REPO
    if _ORDER_REPO is None:
        import os
        root = os.environ.get('FLASHPOINT_DATA_DIR') or str(
            Path.home() / '.flashpoint')
        _ORDER_REPO = MeteredOrderRepository(Path(root) / 'aipay-metered-orders.json')
    return _ORDER_REPO


# ────────────────────────── 编码与工具 ──────────────────────────

def base64url_encode(data):
    if isinstance(data, str):
        data = data.encode('utf-8')
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('utf-8')


def base64url_decode(data):
    padding = 4 - len(data) % 4
    if padding != 4:
        data += '=' * padding
    return base64.urlsafe_b64decode(data).decode('utf-8')


def normalize_amount(value):
    import re
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    text = str(value).strip()
    if not re.fullmatch(r'\d+(?:\.\d{1,2})?', text):
        return None
    return f'{Decimal(text):.2f}'


def amounts_equal(left, right):
    left_amount = normalize_amount(left)
    right_amount = normalize_amount(right)
    return left_amount is not None and right_amount is not None and left_amount == right_amount


def is_future(value):
    try:
        return datetime.fromisoformat(value).timestamp() > time.time()
    except (TypeError, ValueError):
        return False


def generate_seller_signature(params, private_key_pkcs1_b64):
    """商家签名：key 字典序拼 k=v&，RSA2(SHA256+PKCS1v15)，私钥为裸 PKCS#1 Base64。"""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    pairs = []
    for key in sorted(params.keys()):
        value = params[key]
        if value is not None and value != '':
            pairs.append(f'{key}={value}')
    content = '&'.join(pairs).encode('utf-8')
    der = base64.b64decode(private_key_pkcs1_b64, validate=True)
    key = serialization.load_der_private_key(der, password=None)
    sig = key.sign(content, padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(sig).decode('utf-8')


# ────────────────────────── 支付宝 API 调用 ──────────────────────────

def _client(cfg):
    from alipay.aop.api.AlipayClientConfig import AlipayClientConfig
    from alipay.aop.api.DefaultAlipayClient import DefaultAlipayClient
    config = AlipayClientConfig()
    config.server_url = cfg['gateway']
    config.app_id = cfg['app_id']
    config.app_private_key = cfg['private_key']
    config.alipay_public_key = cfg['public_key']
    config.sign_type = 'RSA2'
    return DefaultAlipayClient(config)


def precreate_metered_order(cfg, out_trade_no, amount, pay_before, goods_name):
    """预下单（生产模式）：返回 amt_pre_pay_id；沙箱精确模式返回 None（跳过）。"""
    if is_exact_sandbox_mode(cfg):
        return None
    from alipay.aop.api.request.AlipayAipayAgentPaymentPrecreateRequest import \
        AlipayAipayAgentPaymentPrecreateRequest
    from alipay.aop.api.domain.AlipayAipayAgentPaymentPrecreateModel import \
        AlipayAipayAgentPaymentPrecreateModel
    req = AlipayAipayAgentPaymentPrecreateRequest()
    model = AlipayAipayAgentPaymentPrecreateModel()
    model.amount = amount
    model.currency = 'CNY'
    model.goods_name = goods_name
    model.memo = 'AI 闪光点碰撞台 · 按量付费'
    model.out_trade_no = out_trade_no
    model.pay_before = pay_before
    model.service_id = cfg['service_id']
    req.biz_content = model
    raw = _client(cfg).execute(req)
    data = _response_body(raw)
    if str(data.get('code')) != '10000':
        raise RuntimeError('预下单失败：%s %s' % (data.get('sub_code') or data.get('code'),
                                                data.get('sub_msg') or data.get('msg') or ''))
    return data.get('amt_pre_pay_id')


def _response_body(raw):
    data = json.loads(raw) if isinstance(raw, str) else json.loads(str(raw))
    for key, value in data.items():
        if key.endswith('_response') and isinstance(value, dict):
            return value
    return data


def verify_payment_proof(cfg, payment_proof_value, trade_no, client_session=None):
    """验付（alipay.aipay.agent.payment.verify）：返回完整响应 dict（含 active）。"""
    from alipay.aop.api.request.AlipayAipayAgentPaymentVerifyRequest import \
        AlipayAipayAgentPaymentVerifyRequest
    from alipay.aop.api.domain.AlipayAipayAgentPaymentVerifyModel import \
        AlipayAipayAgentPaymentVerifyModel
    req = AlipayAipayAgentPaymentVerifyRequest()
    model = AlipayAipayAgentPaymentVerifyModel()
    model.payment_proof = payment_proof_value
    model.trade_no = trade_no
    if client_session:
        model.client_session = client_session
    req.biz_model = model
    raw = _client(cfg).execute(req)
    data = _response_body(raw)
    return data


def send_fulfillment_confirm(cfg, trade_no):
    """履约确认（alipay.aipay.agent.fulfillment.confirm）。"""
    from alipay.aop.api.request.AlipayAipayAgentFulfillmentConfirmRequest import \
        AlipayAipayAgentFulfillmentConfirmRequest
    from alipay.aop.api.domain.AlipayAipayAgentFulfillmentConfirmModel import \
        AlipayAipayAgentFulfillmentConfirmModel
    req = AlipayAipayAgentFulfillmentConfirmRequest()
    model = AlipayAipayAgentFulfillmentConfirmModel()
    model.trade_no = trade_no
    req.biz_model = model
    raw = _client(cfg).execute(req)
    data = _response_body(raw)
    return str(data.get('code')) == '10000'


# ────────────────────────── 协议处理入口 ──────────────────────────

def new_metered_order(cfg):
    out_trade_no = 'FPX' + time.strftime('%Y%m%d%H%M%S') + secrets.token_hex(4)
    amount = '0.01'
    pay_before = (datetime.now(timezone.utc).astimezone()
                  + timedelta(minutes=30)).isoformat()
    order = {
        'out_trade_no': out_trade_no,
        'amount': normalize_amount(amount),
        'currency': 'CNY',
        'resource_id': RESOURCE_PATH,
        'goods_name': RESOURCE_NAME,
        'pay_before': pay_before,
        'order_status': 'PENDING_PAYMENT',
        'fulfill_status': 'UNFULFILLED',
        'service_id': cfg['service_id'],
        'seller_id': cfg['seller_id'],
    }
    order_repository().create_pending(order)
    return order


def build_payment_needed(cfg, order):
    """构造 Payment-Needed 两层负载（base64url）。生产模式先预下单取 amt_pre_pay_id。"""
    amt_pre_pay_id = precreate_metered_order(
        cfg, order['out_trade_no'], order['amount'], order['pay_before'], order['goods_name'])
    seller_signature = generate_seller_signature({
        'amount': order['amount'],
        'currency': order['currency'],
        'goods_name': order['goods_name'],
        'out_trade_no': order['out_trade_no'],
        'pay_before': order['pay_before'],
        'resource_id': order['resource_id'],
        'seller_id': cfg['seller_id'],
        'service_id': cfg['service_id'],
    }, cfg['private_key'])
    payment_needed = {
        'protocol': {
            'out_trade_no': order['out_trade_no'],
            'amount': order['amount'],
            'currency': order['currency'],
            'resource_id': order['resource_id'],
            'pay_before': order['pay_before'],
            'seller_signature': seller_signature,
            'seller_sign_type': 'RSA2',
            'seller_unique_id': cfg['seller_id'],
        },
        'method': {
            'seller_name': cfg['seller_name'],
            'seller_id': cfg['seller_id'],
            'seller_app_id': cfg['app_id'],
            'goods_name': order['goods_name'],
            'seller_unique_id_key': 'seller_id',
            'service_id': cfg['service_id'],
        },
    }
    headers = {'Payment-Needed': base64url_encode(json.dumps(payment_needed, ensure_ascii=False))}
    if amt_pre_pay_id:
        headers['amtPaymentLink'] = str(amt_pre_pay_id)
    body = {'code': 'Payment-Needed', 'message': '需要支付',
            'out_trade_no': order['out_trade_no'], 'amount': order['amount'],
            'currency': order['currency'], 'goods_name': order['goods_name']}
    return 402, body, headers


def generate_service_result(resource_id):
    return json.dumps({
        'status': 'success',
        'service_type': 'AI_FLASHPOINT_METERED',
        'resource_id': resource_id,
        'content': 'AI 闪光点碰撞台按量付费内容已交付。',
        'generated_at': datetime.now(timezone.utc).astimezone().isoformat(),
    }, ensure_ascii=False)


def handle_metered_resource(headers_in, order_repository_override=None):
    """A402 资源接口核心处理。返回 (status, body_dict, headers)。
    模块未配置时返回 (503, {...}, {})。"""
    cfg = metered_config()
    if not cfg:
        return 503, {'error': '按量付费未配置（AIPAY_METERED_* 环境变量缺失）'}, {}
    repo = order_repository_override or order_repository()
    payment_proof = str(headers_in.get('Payment-Proof') or '').strip()
    if not payment_proof:
        order = new_metered_order(cfg)
        return (*build_payment_needed(cfg, order), )

    # 解析 Payment-Proof
    try:
        proof = json.loads(base64url_decode(payment_proof))
        protocol = proof.get('protocol', {})
        method = proof.get('method', {})
        proof_value = str(protocol.get('payment_proof') or '').strip()
        proof_trade_no = str(protocol.get('trade_no') or '').strip()
        client_session = method.get('client_session')
        if not proof_value or not proof_trade_no:
            return 402, {'code': 'INVALID_PAYMENT_PROOF', 'message': '支付凭证缺失字段'}, {}
    except Exception:
        return 402, {'code': 'INVALID_PAYMENT_PROOF_FORMAT', 'message': '支付凭证格式无效'}, {}

    # 验付
    data = verify_payment_proof(cfg, proof_value, proof_trade_no, client_session)
    if str(data.get('code')) != '10000':
        return 402, {'code': 'VERIFY_FAILED',
                     'message': '支付凭证验证失败：%s' % (data.get('sub_msg') or 'unknown')}, {}

    returned_trade_no = data.get('trade_no') or data.get('tradeNo') or ''
    verify_out_trade_no = data.get('out_trade_no') or data.get('outTradeNo') or ''
    returned_amount = data.get('amount')
    returned_resource_id = data.get('resource_id') or data.get('resourceId') or ''
    active = data.get('active')

    order = repo.find_by_out_trade_no(verify_out_trade_no) if verify_out_trade_no else None
    sandbox_mode = is_exact_sandbox_mode(cfg)
    verify_trade_no = returned_trade_no or (proof_trade_no if sandbox_mode else '')
    amount_missing = returned_amount is None or returned_amount == ''
    verify_amount = order.get('amount') if amount_missing and sandbox_mode and order else returned_amount
    resource_id_verified = returned_resource_id or (order.get('resource_id') if sandbox_mode and order else '')

    if active is not True or not verify_trade_no or verify_trade_no != proof_trade_no \
            or not verify_out_trade_no or not resource_id_verified:
        return 402, {'code': 'INVALID_PAYMENT_PROOF', 'message': '支付凭证无效或已过期'}, {}

    amount_matches = order and amounts_equal(order.get('amount'), verify_amount)
    resource_matches = (order and order.get('resource_id') == resource_id_verified
                        and resource_id_verified == RESOURCE_PATH)
    fulfill_status = order.get('fulfill_status') if order else None
    order_usable = (order and order.get('currency') == 'CNY'
                    and order.get('order_status') in ('PENDING_PAYMENT', 'PAID')
                    and fulfill_status in ('UNFULFILLED', 'PENDING_CONFIRM', 'FULFILLED')
                    and (fulfill_status in ('PENDING_CONFIRM', 'FULFILLED')
                         or is_future(order.get('pay_before'))))
    if not amount_matches or not resource_matches or not order_usable:
        return 402, {'code': 'RESOURCE_ID_MISMATCH', 'message': '订单与凭证不匹配'}, {}

    fulfillment = repo.prepare_fulfillment({
        'out_trade_no': verify_out_trade_no,
        'trade_no': verify_trade_no,
        'expected_amount': normalize_amount(verify_amount),
        'expected_resource_id': resource_id_verified,
        'create_resource': lambda: generate_service_result(resource_id_verified),
    })
    if not fulfillment or fulfillment.get('state') not in ('PENDING_CONFIRM', 'FULFILLED') \
            or not fulfillment.get('service_result'):
        raise RuntimeError('prepare_fulfillment 未返回持久化履约结果')

    if fulfillment['state'] == 'FULFILLED':
        return _delivered(verify_trade_no, verify_out_trade_no, resource_id_verified,
                          fulfillment['service_result'], True)

    if not send_fulfillment_confirm(cfg, verify_trade_no):
        return 502, {'code': 'FULFILLMENT_CONFIRM_FAILED',
                     'message': '资源已生成但履约确认失败，请稍后使用同一 Payment-Proof 重试'}, {}
    repo.mark_fulfilled(verify_out_trade_no, verify_trade_no)
    return _delivered(verify_trade_no, verify_out_trade_no, resource_id_verified,
                      fulfillment['service_result'], False)


def _delivered(trade_no, out_trade_no, resource_id, service_result, already_fulfilled):
    payment_validation = base64url_encode(json.dumps({
        'trade_no': trade_no,
        'out_trade_no': out_trade_no,
        'validated': True,
        'resource_id': resource_id,
    }, ensure_ascii=False))
    return 200, {
        'resource_id': resource_id,
        'content': service_result,
        'trade_no': trade_no,
        'out_trade_no': out_trade_no,
        'already_fulfilled': already_fulfilled,
        'fulfillment_confirmed': True,
    }, {'Payment-Validation': payment_validation}
