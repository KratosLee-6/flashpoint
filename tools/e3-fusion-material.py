"""跑一次真实融合，把方案渲染成 fusion 臂的「方法材料」。

只跑一次：fusion 臂的**方法**（哪套机制、什么流程、要造什么产物）应当是固定的，
变的是「据同一套方法写出检查规则」这一步。三个非融合臂的方法材料本来就是固定的，
所以这样才公平。
"""
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))  # 同目录的 _key
from _key import load_key

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.fusion.engine import inspect_packages, synthesize  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def locate(name):
    for folder in ('skillhub-skill', 'app/examples'):
        p = ROOT / folder / name
        if (p / 'SKILL.md').exists():
            return p
    raise SystemExit(f'找不到包 {name}')


def render(result) -> str:
    """把融合结果渲染成人/模型都能读的「方法」描述——只取机制、流程、产物、留用与舍弃。"""
    r = result['result']
    lines = []
    for cand in r['candidates']:
        lines.append(f"## 方向 {cand['orientation']} · {cand['title']}")
        lines.append(f"要解决的问题：{cand['problem']}")
        lines.append(f"新机制：{cand['new_mechanism']}")
        lines.append(f"A 的贡献：{cand['contribution_a']['mechanism']}")
        lines.append(f"B 的贡献：{cand['contribution_b']['mechanism']}")
        if cand.get('workflow'):
            lines.append('执行流程：' + ' → '.join(cand['workflow']))
        if cand.get('artifacts'):
            lines.append('要造出的产物：'
                         + '；'.join(f"{a['path']}（{a['purpose']}）" for a in cand['artifacts']))
        lines.append('')
    for p in r['profiles']:
        ret = p['retention']
        lines.append(f"## {p['parent']} 的取舍")
        lines.append('保留：' + '；'.join(ret['keep']))
        lines.append('舍弃：' + '；'.join(ret['discard']))
        lines.append('')
    return '\n'.join(lines)


if __name__ == '__main__':
    key = load_key()
    # 单次生成是抽奖（实测会被引文或结构规则拒），所以**重试到成功为止**，
    # 但**如实记录重试了几次**——这些失败本身就是真实通路的样本，不该藏起来。
    dest = ROOT / 'app' / 'fusion' / 'evaluations' / 'e3-fusion-method.md'
    attempts = []
    for n in range(1, 6):
        packet = inspect_packages(locate('ast-static-scan-arch'),
                                  locate('device-key-attestation'),
                                  goal='把静态分析里的证据链方法用到设备密钥证明上')
        try:
            out = synthesize(packet, endpoint='https://open.bigmodel.cn/api/paas/v4/chat/completions',
                             model='glm-4.7', api_key=key, timeout=300, thinking='disabled')
        except Exception as exc:
            attempts.append({'n': n, 'outcome': 'rejected', 'error': str(exc)[:300]})
            print(f'第 {n} 次被拒：{str(exc)[:90]}', flush=True)
            continue
        text = render(out)
        attempts.append({'n': n, 'outcome': 'accepted'})
        print(f'第 {n} 次通过', flush=True)
        break
    else:
        print('5 次都没通过；如实的失败记录已留下')
        (ROOT / 'app' / 'fusion' / 'evaluations' / 'e3-fusion-method-attempts.json'
         ).write_text(json.dumps(attempts, ensure_ascii=False, indent=2), encoding='utf-8')
        raise SystemExit(1)
    (ROOT / 'app' / 'fusion' / 'evaluations' / 'e3-fusion-method-attempts.json'
     ).write_text(json.dumps(attempts, ensure_ascii=False, indent=2), encoding='utf-8')
    dest = ROOT / 'app' / 'fusion' / 'evaluations' / 'e3-fusion-method.md'
    dest.write_text(text, encoding='utf-8')
    print(f'融合方法材料已写入 {dest}（{len(text)} 字符）')
    print('五类分布：', {c['claimed_class'] for c in out['spark']['candidates']})
