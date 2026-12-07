const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createHash}=require('node:crypto');
const K=require('./skills.js'),S=require('./core.js');
const source=(id,body)=>S.makeRecord({id,title:K.parse(body).name,body,kind:'document',evidence:{type:'skill-source',schema:1,sha256:K.fingerprint(body)}});
const a='---\nname: collect-evidence\ndescription: Collect verifiable evidence.\n---\n## Inputs\n- brief.md\n## Outputs\n- evidence.json\n## Constraints\n- Cite all sources\n## Steps\n- Read the brief\n- Verify claims\n## Dependencies\n- Local documents';
const b='# Write a report\nTurn evidence into a report.\n## 输入\n- evidence.json\n- style.md\n## 输出\n- report.md\n## 约束\n- Do not invent claims\n## 步骤\n- Review evidence';

test('SHA-256 matches platform vectors, UTF-8 and padding boundaries',()=>{for(const text of ['',a,'中文😀',...Array.from({length:130},(_,i)=>'x'.repeat(i)),'字'.repeat(60000)])assert.equal(K.fingerprint(text),createHash('sha256').update(text).digest('hex'))});
test('parse bilingual declarations with original line references and multiline metadata',()=>{
 const result=K.parse(a.replace('Collect verifiable evidence.','>\n  Collect verifiable\n  evidence.'));
 assert.equal(result.description,'Collect verifiable evidence.');assert.equal(result.fields.inputs[0].quote,'- brief.md');assert.equal(result.fields.inputs[0].line,8);
 assert.equal(K.parse(b).fields.outputs[0].text,'report.md');
});
test('fenced instructions cannot manufacture declarations or execute markup',()=>{
 const result=K.parse('# Safe\n```md\n## Outputs\n- fake.json\n```\n## Inputs\n- <img src=x onerror=evil()>');
 assert.equal(result.fields.outputs.length,0);assert.equal(result.fields.inputs[0].line,7);assert.match(S.markdown(result.fields.inputs[0].text),/&lt;img/);
});
test('actual A and B content determines matches and unresolved inputs',()=>{
 const A=source('a',a),B=source('b',b),result=K.compose(A,B);
 assert.equal(result.matches.length,1);assert.match(result.body,/A L8「evidence.json」 ↔ B L4/);assert.match(result.body,/style.md/);assert.deepEqual(result.parents,['a','b']);
 assert.equal(K.compose(source('a2',a.replace('evidence.json','other.json')),B).matches.length,0);
 assert.equal(K.compose(A,source('b2',b.replace('evidence.json','other.json'))).matches.length,0);
 assert.notEqual(result.body,K.compose(B,A).body);assert.match(result.body,/未执行/);assert.match(result.body,/SHA-256/);
 assert.match(K.parse(result.body).name,/^spark-combination-/);
});
test('missing declarations and overlong declarations remain explicit, never inferred',()=>{
 const result=K.parse('# Incomplete\nPurpose only.\n## Outputs\n- '+'x'.repeat(281));
 assert.equal(result.fields.outputs.length,0);assert.ok(result.warnings.some(w=>w.includes('超长')));assert.ok(result.warnings.some(w=>w.includes('未识别输入')));
 assert.equal(K.compose(source('a',a),source('unknown','# Unknown\nNo contract.')).matches.length,0);
});
test('manual additions are part of the fingerprinted source with real line numbers',()=>{
 const body=K.augment('# A\nPurpose',{inputs:'a.json\nb.json',outputs:'out.md',constraints:'Offline'}),parsed=K.parse(body);
 assert.equal(parsed.fields.inputs.length,2);assert.equal(body.split('\n')[parsed.fields.outputs[0].line-1],parsed.fields.outputs[0].quote);assert.match(body,/人工补充/);assert.notEqual(K.fingerprint(body),K.fingerprint('# A\nPurpose'));
});
test('identical or non-Skill inputs are rejected',()=>{
 assert.throws(()=>K.compose(source('a',a),source('a2',a)),/不同/);assert.throws(()=>K.compose(source('a',a),S.makeRecord({body:b})),/已导入/);
});
test('malformed, binary and oversized content cannot become sources',()=>{
 for(const text of ['', '---\nname: x', '# x\n\0', '# x\n'+'字'.repeat(86000),'No heading or name'])assert.throws(()=>K.parse(text));
});
test('source tampering fails validation and valid two-source backup round-trips',()=>{
 const A=source('a',a),B=source('b',b),result=K.compose(A,B);
 const record=S.makeRecord({id:'result',title:result.title,body:result.body,kind:'collision',parents:result.parents,evidence:{method:result.method,sources:result.sources,executed:false}});
 const state=S.initial({records:[A,B,record]}),round=S.readBackup(JSON.stringify(S.exportPayload(state)));
 assert.deepEqual(round.records[2].parents,['a','b']);assert.deepEqual(round.records[2].evidence.sources,result.sources);
 round.records[0].body+='\nchanged';assert.throws(()=>S.validateState(round),/指纹/);
});

test('matching preserves case, underscores and wildcard meaning',()=>{
 for(const [x,y] of [['my_file.json','myfile.json'],['Report.md','report.md'],['*.md','.md']])assert.notEqual(K.normalize(x),K.normalize(y));
 assert.equal(K.normalize('`evidence.json`'),K.normalize('evidence.json'));
});
test('backup rejects detached, missing or mismatched dual-source references',()=>{
 const A=source('a',a),B=source('b',b),result=K.compose(A,B),record=S.makeRecord({id:'r',title:result.title,body:result.body,kind:'collision',parents:result.parents,evidence:{method:result.method,sources:result.sources,executed:false}});
 const initial=S.initial({records:[A,B,record]});
 for(const mutate of [s=>s.records[2].parents.pop(),s=>s.records[2].evidence.sources[0].sha256='0'.repeat(64),s=>s.records.shift(),s=>s.records[2].evidence.executed=true]){const copy=JSON.parse(JSON.stringify(initial));mutate(copy);assert.throws(()=>S.validateState(copy))}
});
