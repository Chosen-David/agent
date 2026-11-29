"""Render a standalone, read-only report from archived native trial receipts."""
import argparse
import html
import json
from pathlib import Path


def render(folders):
    sections = []
    for folder in folders:
        def read(name):
            return json.loads((folder/(name+'.json')).read_text())
        outcome = read('outcome')
        title = html.escape(folder.name)
        status = '达到本轮判据' if outcome['passed'] else '未达到本轮判据'
        details = []
        for role in ('source', 'successor'):
            if not (folder/(role+'.json')).exists():
                continue
            record = read(role)
            receipt = record['receipt']
            counts = receipt['usage']['total']
            details.append('<tr>'+''.join(f'<td>{html.escape(str(v))}</td>' for v in
                (role,receipt['identity']['context_id'],counts['inputTokens'],
                 counts['cachedInputTokens'],counts['outputTokens']))+'</tr>')
        evidence = {p.stem: read(p.stem) for p in sorted(folder.glob('*.json'))
                    if p.stem in ('source-start','source-exit','successor-start','successor-exit',
                                  'retirement','outcome','observations')}
        sections.append(f'<details><summary>{title} · {status}</summary><table><thead><tr>'
                        '<th>角色</th><th>原生线程</th><th>输入</th><th>缓存输入</th><th>输出</th>'
                        '</tr></thead><tbody>'+''.join(details)+'</tbody></table><pre>'+
                        html.escape(json.dumps(evidence,indent=2,ensure_ascii=False))+'</pre></details>')
    return """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>原生 CPU 接力试验</title><style>body{max-width:66rem;margin:6vh auto;padding:1rem;color:#142b28;font:16px/1.65 system-ui}
details{border-top:1px solid #a6bab6;padding:1rem 0;overflow-x:auto}summary{cursor:pointer;font-weight:650}
td,th{text-align:left;padding:.35rem .65rem}pre{font-size:.82rem;background:#eff4f1;padding:1rem}</style>
<main><h1>原生 CPU 接力试验</h1><p>逐轮核对退出决策、原生线程、实际用量及等训练步数的优化器对照。
各轮行为契约与时序证据有变化，应分别解读。</p>"""+''.join(sections)+'</main></html>'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders',type=Path,nargs='+')
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    args.output.write_text(render(args.folders),encoding='utf-8')
