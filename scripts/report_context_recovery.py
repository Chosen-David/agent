"""Render native recovery trials and cross-check their charged usage from receipts."""
import argparse
import html
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.benchmark_context_recovery import grade
from agent_runtime.plan_review import sha


def collect(folder, *, seen_threads=None):
    score=json.loads((folder/'score.json').read_text())
    stages={'A':['answer'],'B':['compact','answer'],'C':['answer'],
            'D':['retrieve','answer'],'E':['retrieve','answer'],
            'literal-opinion':['answer'],'referenced-opinion':['answer']}[score['arm']]
    counters=['inputTokens','cachedInputTokens','outputTokens','totalTokens']
    prior={}
    rows=[]
    for stage in stages:
        data=json.loads((folder/(stage+'.json')).read_text())
        receipt=data['receipt']
        if receipt['response_sha256'] != sha(data['output']):
            raise ValueError('archived output differs from native response digest')
        if stage == 'answer':
            tests = grade(data['output'])
            if score['tests'] != tests or score['passed'] is not all(tests.values()):
                raise ValueError('recorded grade differs from native answer')
        identity=receipt['identity']
        if identity['model_id']!=score['model'] or receipt['status']!='completed' or receipt['tools']:
            raise ValueError('native identity, completion or tool policy mismatch')
        thread=identity['context_id']
        current=receipt['usage']['total']
        delta={k:current[k]-prior.get(thread,{}).get(k,0) for k in counters}
        if (any(type(v) is not int or v < 0 for v in delta.values()) or
                delta['cachedInputTokens'] > delta['inputTokens'] or
                delta['totalTokens'] != delta['inputTokens'] + delta['outputTokens']):
            raise ValueError('inconsistent native counters')
        prior[thread]=current
        rows.append(dict(stage=stage,thread=thread,**delta))
    if len(prior)!=(1 if score['arm']=='D' else len(stages)):
        raise ValueError('session reset differs from protocol')
    for k in counters:
        if sum(r[k] for r in rows)!=score['usage'][k]:
            raise ValueError('cumulative usage counted twice or omitted')
    uncached = sum(row['inputTokens'] - row['cachedInputTokens'] for row in rows)
    if score['usage'].get('uncachedInputTokens') != uncached:
        raise ValueError('uncached input differs from native receipts')
    if seen_threads is not None:
        if seen_threads.intersection(prior):
            raise ValueError('native session reused across independent trials')
        seen_threads.update(prior)
    return score,rows


def opinion_comparison(root):
    from urllib.parse import quote
    path = root/'opinion-reference-ablation'
    if not path.is_dir():
        return ''
    protocol = json.loads((path/'protocol.json').read_text())
    groups = {}
    threads = set()
    digest = None
    details = []
    for index, arm in enumerate(protocol['order'], 1):
        folder = path/f'trial-{index}-{arm}'
        score, rows = collect(folder)
        row, = rows
        if (row['thread'] in threads or score['arm'] != arm or score['model'] != protocol['model']
                or digest is not None and score['inputs_sha256'] != digest):
            raise ValueError('incompatible opinion trial or repeated session')
        threads.add(row['thread'])
        digest = score['inputs_sha256']
        groups.setdefault(arm, []).append(row['inputTokens'])
        href = quote((folder/'answer.json').relative_to(root).as_posix())
        grade = quote((folder/'score.json').relative_to(root).as_posix())
        details.append(f'<tr><td>{index}</td><td>{html.escape(arm)}</td><td>{row["inputTokens"]}</td>'
                       f'<td>{row["cachedInputTokens"]}</td><td>{row["outputTokens"]}</td>'
                       f'<td><a href="{grade}">{sum(score["tests"].values())}/6</a></td>'
                       f'<td><a href="{href}">原生回执</a></td></tr>')
    literal, referenced = (sum(groups[key])/len(groups[key]) for key in ('literal-opinion','referenced-opinion'))
    return (f'<section><h2>审查意见按证据引用</h2><p>同一份 V5 恢复题，每次使用新线程。平均输入从 '
            f'{literal:,.0f} 降至 {referenced:,.0f} Token，差值 {(1-referenced/literal):.1%}。'
            '缓存命中未受控，无法由此确定费用降幅。</p><details><summary>逐次用量、评分与回执</summary>'
            '<table><thead><tr><th>试次</th><th>表示方式</th><th>输入</th><th>缓存输入</th>'
            '<th>输出</th><th>通过项</th><th>来源</th></tr></thead><tbody>'
            + ''.join(details) + '</tbody></table></details></section>')


def render(root):
    body=[]
    seen_threads = set()
    for folder in sorted(root.glob('trial-*')):
        score,rows=collect(folder, seen_threads=seen_threads)
        usage=score['usage']
        values=[folder.name,','.join(r['stage'] for r in rows),rows[0]['inputTokens'],
                rows[-1]['totalTokens'],usage['cachedInputTokens'],usage['uncachedInputTokens'],
                usage['outputTokens'],usage['totalTokens'],sum(score['tests'].values())]
        body.append('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in values)+'</tr>')
    return """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>V5 上下文恢复试跑</title><style>body{max-width:72rem;margin:5vw auto;padding:1rem;font:1rem/1.6 system-ui;color:#173831}
section{overflow-x:auto}td,th{padding:.5rem;text-align:right;border-bottom:1px solid #bbc9c3}td:first-child,th:first-child{text-align:left}
summary{cursor:pointer;font-weight:bold}</style><main><h1>V5 历史时点恢复</h1>
<p>同一冻结快照、同一原生模型、同一组事实与决策问题。各阶段用量按服务端计数重算。D 的第二回合从同一线程累计值中扣除第一回合，E 的两次调用分别计费。</p>
<section><table><thead><tr><th>试次</th><th>调用阶段</th><th>首次输入</th><th>最终调用总量</th><th>缓存输入</th><th>非缓存输入</th><th>输出</th><th>全程总量</th><th>通过项 / 6</th></tr></thead><tbody>"""+''.join(body)+"""</tbody></table></section>
<details open><summary>解释范围</summary><p>A 读取基准内的完整证据历史。B 先生成摘要，C 使用既有结构化交接。D 按 ID 取证后在同一线程回答。E 按 ID 取证后重置线程，以稳定规则前缀重新加载合同。固定顺序、单一开发样例，缓存与任务难度均不能外推。选项返回的是恢复决策，本轮没有授予训练启动能力，因此只能评价重复启动意图。</p></details>"""+opinion_comparison(root)+"""</main></html>"""


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    a=p.parse_args()
    (a.root/'index.html').write_text(render(a.root))
