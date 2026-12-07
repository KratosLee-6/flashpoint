# -*- coding: utf-8 -*-
"""AI 按量付费（A402）模块测试：402 账单、验付流程、幂等履约、订单仓库。"""
import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.fusion import aipay_metered as am


def _gen_keypair_b64():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pkcs1_der = key.private_bytes(serialization.Encoding.DER,
                                  serialization.PrivateFormat.TraditionalOpenSSL,
                                  serialization.NoEncryption())
    pub_b64 = base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
    return base64.b64encode(pkcs1_der).decode(), pub_b64


class A402Tests(unittest.TestCase):
    """A402 协议核心：402 账单 → 验付 → 幂等履约 → Payment-Validation。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='aipay-metered-')
        self.priv_b64, self.pub_b64 = _gen_keypair_b64()
        env = {
            'AIPAY_METERED_APP_ID': '9021000168625350',
            'AIPAY_METERED_PUBLIC_KEY': self.pub_b64,
            'AIPAY_METERED_PRIVATE_KEY_PKCS1': self.priv_b64,
            'AIPAY_METERED_SELLER_ID': '2088002651527020',
            'AIPAY_METERED_SERVICE_ID': am.SANDBOX_MOCK_SERVICE_ID,
            'AIPAY_METERED_GATEWAY': am.SANDBOX_GATEWAY,
            'FLASHPOINT_DATA_DIR': self.tmp,
        }
        patcher = patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        am._ORDER_REPO = None

    def tearDown(self):
        am._ORDER_REPO = None

    def _proof(self, out_trade_no, trade_no):
        return base64.urlsafe_b64encode(json.dumps({
            'protocol': {'payment_proof': 'PROOF-' + out_trade_no, 'trade_no': trade_no},
            'method': {'client_session': 'CS'},
        }, ensure_ascii=False).encode('utf-8')).decode('utf-8').rstrip('=')

    def test_unconfigured_returns_503(self):
        with patch.dict(os.environ, {}, clear=False):
            for k in list(os.environ):
                if k.startswith('AIPAY_METERED_'):
                    os.environ.pop(k)
            status, body, headers = am.handle_metered_resource({})
        self.assertEqual(status, 503)
        self.assertEqual(headers, {})

    def test_402_payment_needed_shape(self):
        status, body, headers = am.handle_metered_resource({})
        self.assertEqual(status, 402)
        self.assertEqual(body['code'], 'Payment-Needed')
        self.assertTrue(body['out_trade_no'].startswith('FPX'))
        needed = json.loads(am.base64url_decode(headers['Payment-Needed']))
        # 官方 local_402_sandbox_pay 的必填路径核对
        self.assertEqual(needed['protocol']['out_trade_no'], body['out_trade_no'])
        self.assertEqual(needed['protocol']['currency'], 'CNY')
        self.assertEqual(needed['protocol']['resource_id'], am.RESOURCE_PATH)
        self.assertIn('seller_signature', needed['protocol'])
        self.assertEqual(needed['protocol']['seller_sign_type'], 'RSA2')
        self.assertEqual(needed['method']['service_id'], am.SANDBOX_MOCK_SERVICE_ID)
        self.assertEqual(needed['method']['seller_app_id'], '9021000168625350')
        # 沙箱精确模式：跳过预下单，无 amtPaymentLink
        self.assertNotIn('amtPaymentLink', headers)
        # 订单已持久化
        order = am.order_repository().find_by_out_trade_no(body['out_trade_no'])
        self.assertEqual(order['order_status'], 'PENDING_PAYMENT')
        self.assertEqual(order['amount'], '0.01')

    def test_seller_signature_roundtrip(self):
        params = {'amount': '0.01', 'currency': 'CNY', 'out_trade_no': 'FPX1'}
        sig = am.generate_seller_signature(params, self.priv_b64)
        # 用配套公钥验签
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        der = base64.b64decode(self.pub_b64)
        pub = serialization.load_der_public_key(der)
        content = '&'.join(f'{k}={params[k]}' for k in sorted(params))
        pub.verify(base64.b64decode(sig), content.encode('utf-8'), padding.PKCS1v15(), hashes.SHA256())

    def test_verify_and_deliver_happy_path(self):
        # 第一次：402 账单
        status, body, _ = am.handle_metered_resource({})
        out_trade_no = body['out_trade_no']
        trade_no = 'TRX20261122001'
        proof = self._proof(out_trade_no, trade_no)

        verify_resp = {'code': '10000', 'msg': 'Success', 'active': True,
                       'trade_no': trade_no, 'out_trade_no': out_trade_no,
                       'amount': '0.01', 'resource_id': am.RESOURCE_PATH}
        confirm_resp = {'alipay_aipay_agent_fulfillment_confirm_response':
                        {'code': '10000', 'msg': 'Success'}}
        with patch.object(am, '_client') as mock_client:
            inst = mock_client.return_value
            inst.execute.side_effect = [json.dumps(verify_resp), json.dumps(confirm_resp)]
            status, body, headers = am.handle_metered_resource({'Payment-Proof': proof})
        self.assertEqual(status, 200)
        self.assertTrue(body['fulfillment_confirmed'])
        self.assertFalse(body['already_fulfilled'])
        self.assertIn('Payment-Validation', headers)
        validation = json.loads(am.base64url_decode(headers['Payment-Validation']))
        self.assertTrue(validation['validated'])
        self.assertEqual(validation['trade_no'], trade_no)

        # 幂等：同一凭证再来一次 → 已履约路径，不再发履约确认
        with patch.object(am, '_client') as mock_client2:
            inst2 = mock_client2.return_value
            inst2.execute.side_effect = [json.dumps(verify_resp)]
            status, body, headers = am.handle_metered_resource({'Payment-Proof': proof})
        self.assertEqual(status, 200)
        self.assertTrue(body['already_fulfilled'])
        self.assertEqual(mock_client2.return_value.execute.call_count, 1)

    def test_verify_rejects_inactive_proof(self):
        status, body, _ = am.handle_metered_resource({})
        out_trade_no = body['out_trade_no']
        proof = self._proof(out_trade_no, 'TRX001')
        verify_resp = {'code': '10000', 'active': False, 'trade_no': 'TRX001',
                       'out_trade_no': out_trade_no, 'amount': '0.01',
                       'resource_id': am.RESOURCE_PATH}
        with patch.object(am, '_client') as mock_client:
            mock_client.return_value.execute.return_value = json.dumps(verify_resp)
            status, body, headers = am.handle_metered_resource({'Payment-Proof': proof})
        self.assertEqual(status, 402)
        self.assertEqual(body['code'], 'INVALID_PAYMENT_PROOF')

    def test_verify_rejects_wrong_resource(self):
        status, body, _ = am.handle_metered_resource({})
        out_trade_no = body['out_trade_no']
        proof = self._proof(out_trade_no, 'TRX002')
        verify_resp = {'code': '10000', 'active': True, 'trade_no': 'TRX002',
                       'out_trade_no': out_trade_no, 'amount': '0.01',
                       'resource_id': '/other/resource'}
        with patch.object(am, '_client') as mock_client:
            mock_client.return_value.execute.return_value = json.dumps(verify_resp)
            status, body, headers = am.handle_metered_resource({'Payment-Proof': proof})
        self.assertEqual(status, 402)

    def test_fulfillment_confirm_failure_returns_502(self):
        status, body, _ = am.handle_metered_resource({})
        out_trade_no = body['out_trade_no']
        proof = self._proof(out_trade_no, 'TRX003')
        verify_resp = {'code': '10000', 'active': True, 'trade_no': 'TRX003',
                       'out_trade_no': out_trade_no, 'amount': '0.01',
                       'resource_id': am.RESOURCE_PATH}
        confirm_resp = {'alipay_aipay_agent_fulfillment_confirm_response':
                        {'code': '40004', 'msg': 'Business Failed'}}
        with patch.object(am, '_client') as mock_client:
            mock_client.return_value.execute.side_effect = [json.dumps(verify_resp),
                                                            json.dumps(confirm_resp)]
            status, body, headers = am.handle_metered_resource({'Payment-Proof': proof})
        self.assertEqual(status, 502)
        self.assertEqual(body['code'], 'FULFILLMENT_CONFIRM_FAILED')
        # 订单处于 PENDING_CONFIRM，同一凭证重试可走 FULFILLED 兜底
        order = am.order_repository().find_by_out_trade_no(out_trade_no)
        self.assertEqual(order['fulfill_status'], 'PENDING_CONFIRM')


class OrderRepoTests(unittest.TestCase):
    """订单仓库四端口：create/find/prepare_fulfillment/mark_fulfilled。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='aipay-repo-')
        self.repo = am.MeteredOrderRepository(Path(self.tmp) / 'orders.json')

    def test_create_and_find(self):
        order = {'out_trade_no': 'FPX1', 'amount': '0.01', 'order_status': 'PENDING_PAYMENT'}
        created = self.repo.create_pending(order)
        self.assertEqual(created['out_trade_no'], 'FPX1')
        found = self.repo.find_by_out_trade_no('FPX1')
        self.assertEqual(found['amount'], '0.01')
        # 幂等创建：重复 create 不覆盖
        self.repo.create_pending({'out_trade_no': 'FPX1', 'amount': '9.99'})
        self.assertEqual(self.repo.find_by_out_trade_no('FPX1')['amount'], '0.01')

    def test_prepare_fulfillment_lifecycle(self):
        self.repo.create_pending({'out_trade_no': 'FPX2', 'amount': '0.01',
                                  'fulfill_status': 'UNFULFILLED'})
        calls = []

        def create_resource():
            calls.append(1)
            return 'resource-content'

        result = self.repo.prepare_fulfillment({
            'out_trade_no': 'FPX2', 'trade_no': 'T1',
            'create_resource': create_resource})
        self.assertEqual(result['state'], 'PENDING_CONFIRM')
        self.assertEqual(len(calls), 1)
        # FULFILLED 之前重入 → 仍是 PENDING_CONFIRM，资源不重新生成
        again = self.repo.prepare_fulfillment({
            'out_trade_no': 'FPX2', 'trade_no': 'T1', 'create_resource': create_resource})
        self.assertEqual(again['state'], 'PENDING_CONFIRM')
        self.assertEqual(len(calls), 1)
        self.repo.mark_fulfilled('FPX2', 'T1')
        final = self.repo.prepare_fulfillment({
            'out_trade_no': 'FPX2', 'trade_no': 'T1', 'create_resource': create_resource})
        self.assertEqual(final['state'], 'FULFILLED')
        self.assertEqual(len(calls), 1)

    def test_find_unknown_order_returns_none(self):
        self.assertIsNone(self.repo.find_by_out_trade_no('NOPE'))


if __name__ == '__main__':
    unittest.main()
