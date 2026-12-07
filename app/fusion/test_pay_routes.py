import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

from app.fusion.server import Workspace, FusionError


class FakeAipayClient:
    """T1 沙箱直签的假客户端：page_execute 返回固定 URL，execute 可编排状态；
    按请求类名分发退款/退款查询/关闭的响应形态，并记录 last_biz 供断言。"""

    def __init__(self, trade_status='TRADE_SUCCESS', refund_ok=True):
        self.trade_status = trade_status
        self.refund_ok = refund_ok
        self.last_biz = None

    def _plain(self, req):
        # 真实 SDK：dict 赋值会被转为对应 Model（键存成 _xxx 属性）。兼容三种形态。
        content = req.biz_content
        if isinstance(content, str):
            content = json.loads(content)
        if hasattr(content, 'to_alipay_dict'):
            content = content.to_alipay_dict() or {}
            content = {k.lstrip('_'): v for k, v in content.items()}
        return content

    def page_execute(self, req, http_method='GET'):
        self.last_return_url = getattr(req, 'return_url', None)
        content = self._plain(req)
        self.last_biz = content
        return 'https://openapi-sandbox.dl.alipaydev.com/gateway.do?out_trade_no=' + str(content.get('out_trade_no'))

    def execute(self, req):
        content = self._plain(req)
        self.last_biz = content
        name = type(req).__name__
        if name == 'AlipayTradeRefundRequest':
            body = {'code': '10000', 'msg': 'Success', 'fund_change': 'Y',
                    'out_trade_no': content.get('out_trade_no', '')} if self.refund_ok else \
                   {'code': '40004', 'msg': 'Business Failed', 'sub_msg': '交易已关闭'}
            return json.dumps({'alipay_trade_refund_response': body})
        if name == 'AlipayTradeFastpayRefundQueryRequest':
            body = {'code': '10000', 'refund_amount': '1.00', 'refund_status': 'REFUND_SUCCESS',
                    'out_request_no': content.get('out_request_no', '')} if self.refund_ok else \
                   {'code': '40004', 'msg': 'Business Failed', 'sub_msg': '退款单不存在'}
            return json.dumps({'alipay_trade_fastpay_refund_query_response': body})
        if name == 'AlipayTradeCloseRequest':
            body = {'code': '10000', 'msg': 'Success',
                    'out_trade_no': content.get('out_trade_no', '')} if self.refund_ok else \
                   {'code': '40004', 'msg': 'Business Failed', 'sub_msg': '交易不存在'}
            return json.dumps({'alipay_trade_close_response': body})
        return json.dumps({'trade_status': self.trade_status,
                           'out_trade_no': content.get('out_trade_no', '')})


class PayRouteTests(unittest.TestCase):
    """Vibe Pay 应用收费路由（50 号文 T1 沙箱直签）：下单/查单/解锁真实验签。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pay-route-')
        self.old_hist = os.environ.get('FLASHPOINT_HISTORY_DIR')
        self.old_dir = os.environ.get('FLASHPOINT_AIPAY_DIR')
        os.environ['FLASHPOINT_HISTORY_DIR'] = self.tmp
        self.ws = Workspace()

    def tearDown(self):
        if self.old_hist is None:
            os.environ.pop('FLASHPOINT_HISTORY_DIR', None)
        else:
            os.environ['FLASHPOINT_HISTORY_DIR'] = self.old_hist
        if self.old_dir is None:
            os.environ.pop('FLASHPOINT_AIPAY_DIR', None)
        else:
            os.environ['FLASHPOINT_AIPAY_DIR'] = self.old_dir

    def _with_client(self, trade_status='TRADE_SUCCESS'):
        client = FakeAipayClient(trade_status)
        return patch('app.fusion.server._aipay_client', return_value=client)

    def test_pay_order_returns_url_and_out_trade_no(self):
        with self._with_client():
            result = self.ws.call('pay/order', {'amount': 1})
        self.assertTrue(result['pay_url'].startswith('https://openapi-sandbox.dl.alipaydev.com'))
        self.assertTrue(result['out_trade_no'].startswith('FP'))
        self.assertEqual(result['amount'], 1)

    def test_pay_order_rejects_out_of_range_amount(self):
        for amount in (0, 0.005, 51):
            with self._with_client():
                with self.assertRaises(FusionError):
                    self.ws.call('pay/order', {'amount': amount})

    def test_pay_order_without_client_is_configuring(self):
        with patch('app.fusion.server._aipay_client', return_value=None):
            with self.assertRaises(FusionError) as ctx:
                self.ws.call('pay/order', {'amount': 1})
        self.assertIn('配置中', str(ctx.exception))

    def test_unlock_requires_trade_success(self):
        for status in ('WAIT_BUYER_PAY', 'TRADE_CLOSED', ''):
            with self._with_client(status):
                with self.assertRaises(FusionError) as ctx:
                    self.ws.call('unlock', {'order_no': 'FP001'})
            self.assertIn('不会解锁', str(ctx.exception))

    def test_unlock_writes_license_on_trade_success(self):
        with self._with_client():
            result = self.ws.call('unlock', {'order_no': 'FP001'})
        self.assertTrue(result['unlocked'])
        license_path = Path(self.tmp) / 'license.json'
        data = json.loads(license_path.read_text(encoding='utf-8'))
        self.assertTrue(data['unlocked'])
        self.assertEqual(data['order_no'], 'FP001')

    def test_unlock_fails_without_client(self):
        with patch('app.fusion.server._aipay_client', return_value=None):
            with self.assertRaises(FusionError) as ctx:
                self.ws.call('unlock', {'order_no': 'FP001'})
        self.assertIn('配置中', str(ctx.exception))


    def test_pay_refund_success(self):
        with self._with_client():
            result = self.ws.call('pay/refund', {'out_trade_no': 'FP001', 'refund_amount': 1})
        self.assertTrue(result['refunded'])
        self.assertEqual(result['fund_change'], 'Y')

    def test_pay_refund_requires_order_and_bounded_amount(self):
        for body in ({'refund_amount': 1}, {'out_trade_no': 'FP001'},
                     ({'out_trade_no': 'FP001', 'refund_amount': 0}),
                     ({'out_trade_no': 'FP001', 'refund_amount': 99})):
            with self._with_client():
                with self.assertRaises(FusionError):
                    self.ws.call('pay/refund', body)

    def test_pay_refund_failure_returns_refunded_false(self):
        client = FakeAipayClient(trade_status='TRADE_SUCCESS', refund_ok=False)
        with patch('app.fusion.server._aipay_client', return_value=client):
            result = self.ws.call('pay/refund', {'out_trade_no': 'FP001', 'refund_amount': 1})
        self.assertFalse(result['refunded'])
        self.assertIn('已关闭', result['detail'])

    def test_pay_refund_query_returns_found(self):
        with self._with_client():
            result = self.ws.call('pay/refund-query', {'out_trade_no': 'FP001', 'out_request_no': 'FP001-R1'})
        self.assertTrue(result['found'])
        self.assertEqual(result['refund_amount'], '1.00')

    def test_pay_close_returns_closed(self):
        with self._with_client():
            result = self.ws.call('pay/close', {'out_trade_no': 'FP001'})
        self.assertTrue(result['closed'])

    def test_pay_order_carries_local_return_url(self):
        client = FakeAipayClient()
        with patch('app.fusion.server._aipay_client', return_value=client):
            self.ws.call('pay/order', {'amount': 1})
        self.assertTrue(client.last_return_url, 'return_url 未设置')
        self.assertIn('/pay/return', client.last_return_url)

    def test_pay_query_reports_status(self):
        with self._with_client('WAIT_BUYER_PAY'):
            result = self.ws.call('pay/query', {'out_trade_no': 'FP001'})
        self.assertFalse(result['paid'])
        self.assertEqual(result['trade_status'], 'WAIT_BUYER_PAY')


import json
import os
import tempfile


class NotifyTests(unittest.TestCase):
    """异步通知入口（官方要求实现并保留）：验签→字段校验→主动查单复核→幂等解锁。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pay-notify-')
        self.old_hist = os.environ.get('FLASHPOINT_HISTORY_DIR')
        os.environ['FLASHPOINT_HISTORY_DIR'] = self.tmp
        self.ws = Workspace()
        # 伪造密钥目录：notify 校验需要 app_id 与支付宝公钥文件
        self.keydir = Path(self.tmp) / 'keys'
        self.keydir.mkdir()
        (self.keydir / 'app_id.txt').write_text('9021000168624882', encoding='utf-8')
        (self.keydir / 'alipay_public_key.txt').write_text('TESTPUBLICKEY', encoding='utf-8')
        self.old_dir = os.environ.get('FLASHPOINT_AIPAY_DIR')
        os.environ['FLASHPOINT_AIPAY_DIR'] = str(self.keydir)

    def tearDown(self):
        if self.old_hist is None:
            os.environ.pop('FLASHPOINT_HISTORY_DIR', None)
        else:
            os.environ['FLASHPOINT_HISTORY_DIR'] = self.old_hist
        if self.old_dir is None:
            os.environ.pop('FLASHPOINT_AIPAY_DIR', None)
        else:
            os.environ['FLASHPOINT_AIPAY_DIR'] = self.old_dir

    def _form(self, order='FP001'):
        return {'app_id': '9021000168624882', 'out_trade_no': order,
                'trade_status': 'TRADE_SUCCESS', 'total_amount': '1.00', 'sign': 'x'}

    def test_bad_signature_rejected(self):
        with patch('app.fusion.server._verify_notify_signature', return_value=False):
            ok, reason = __import__('app.fusion.server', fromlist=['handle_pay_notify'])\
                .handle_pay_notify(self.ws, self._form())
        self.assertFalse(ok)
        self.assertEqual(reason, 'bad signature')

    def test_app_id_mismatch_rejected(self):
        with patch('app.fusion.server._verify_notify_signature', return_value=True):
            form = self._form()
            form['app_id'] = '9021000999999999'
            ok, reason = __import__('app.fusion.server', fromlist=['handle_pay_notify'])\
                .handle_pay_notify(self.ws, form)
        self.assertFalse(ok)
        self.assertEqual(reason, 'app_id mismatch')

    def test_notify_confirms_and_unlocks_idempotently(self):
        from app.fusion.server import handle_pay_notify
        with patch('app.fusion.server._verify_notify_signature', return_value=True), \
             patch('app.fusion.server._aipay_client', return_value=FakeAipayClient('TRADE_SUCCESS')):
            ok, reason = handle_pay_notify(self.ws, self._form())
            self.assertTrue(ok)
            self.assertEqual(reason, 'unlocked')
            license_path = Path(self.tmp) / 'license.json'
            data = json.loads(license_path.read_text(encoding='utf-8'))
            self.assertTrue(data['unlocked'])
            self.assertEqual(data['order_no'], 'FP001')
            # 幂等：同一订单重复通知不重复处理
            ok2, reason2 = handle_pay_notify(self.ws, self._form())
            self.assertTrue(ok2)
            self.assertEqual(reason2, 'already unlocked')

    def test_notify_non_success_trade_not_unlocked(self):
        from app.fusion.server import handle_pay_notify
        with patch('app.fusion.server._verify_notify_signature', return_value=True), \
             patch('app.fusion.server._aipay_client', return_value=FakeAipayClient('WAIT_BUYER_PAY')):
            ok, reason = handle_pay_notify(self.ws, self._form())
        self.assertFalse(ok)
        self.assertIn('trade not success', reason)
        self.assertFalse((Path(self.tmp) / 'license.json').exists())
