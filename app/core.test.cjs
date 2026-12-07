// 39 号文 B3：模型接入的内存契约。
// 硬约束——只存在于内存：换端点作废旧密钥，序列化出去的产物里不得出现密钥。
const {test}=require('node:test');
const assert=require('node:assert/strict');
const S=require('./core.js');

test('model access is held in memory only and never leaks into exported state',()=>{
  assert.deepEqual(S.modelAccess.read(),{endpoint:'',model:'',hasKey:false});
  S.modelAccess.set({endpoint:'https://a.example/v1/chat/completions',model:'m1',key:'sk-secret'});
  assert.deepEqual(S.modelAccess.read(),{endpoint:'https://a.example/v1/chat/completions',model:'m1',hasKey:true});
  assert.equal(S.modelAccess.takeKey('https://a.example/v1/chat/completions'),'sk-secret');
  // 序列化出去的备份/资料里不得出现密钥
  const state=S.initial({records:[]});
  assert.ok(!JSON.stringify(S.exportPayload(state)).includes('sk-secret'));
  S.modelAccess.clear();
  assert.equal(S.modelAccess.takeKey('https://a.example/v1/chat/completions'),'');
});

test('changing endpoint invalidates the previous key',()=>{
  S.modelAccess.set({endpoint:'https://a.example/v1',model:'m1',key:'sk-a'});
  assert.equal(S.modelAccess.takeKey('https://a.example/v1'),'sk-a');
  S.modelAccess.set({endpoint:'https://b.example/v1',model:'m1'});
  assert.equal(S.modelAccess.takeKey('https://b.example/v1'),'','旧密钥不得跨端点复用');
  assert.equal(S.modelAccess.read().hasKey,false);
  S.modelAccess.clear();
});

test('an explicitly supplied key always wins over the stored one',()=>{
  S.modelAccess.set({endpoint:'https://a.example/v1',model:'m1',key:'sk-old'});
  S.modelAccess.set({endpoint:'https://a.example/v1',model:'m1',key:'sk-new'});
  assert.equal(S.modelAccess.takeKey('https://a.example/v1'),'sk-new');
  S.modelAccess.clear();
});

test('a key is never handed out for a different endpoint',()=>{
  S.modelAccess.set({endpoint:'https://a.example/v1',model:'m1',key:'sk-a'});
  assert.equal(S.modelAccess.takeKey('https://evil.example/v1'),'');
  S.modelAccess.clear();
});
