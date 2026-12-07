const S=require('../core.js'),K=require('../skills.js');
function makeSkill(id,name,input='brief.md',output='evidence.json'){
 const body=`---\nname: ${name}\ndescription: 合成验收技能，用于验证输入输出与来源追溯。\n---\n## Inputs\n- ${input}\n## Outputs\n- ${output}\n## Constraints\n- 保留原始来源\n## Steps\n- 检查输入\n- 生成并核对输出`;
 return S.makeRecord({id,title:name,body,summary:'仅用于测试的合成 Skill',kind:'document',project:'产品实验',tags:['合成验收','Skill'],updated:'2026-09-20T00:00:00Z',evidence:{type:'skill-source',schema:1,sha256:K.fingerprint(body)}});
}
module.exports={makeSkill};
