"""Refresh the production snapshot and matched context trials in the existing report."""
import argparse
import json
from contextlib import closing
from html import escape
from pathlib import Path
import sqlite3
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agent_runtime.mission_experiments import registry_view
from agent_runtime.mission_state import MissionGraph
from agent_runtime.plan_review import sha
from agent_runtime.mission_intake import request_status
from agent_runtime.mission_views import compile_packet, read_view_snapshot
from scripts.report_context_recovery import collect

BEGIN = '<!-- production-snapshot:begin -->'
END = '<!-- production-snapshot:end -->'


def development_usage(trials):
    archive = json.loads((trials/'development-session-usage.json').read_bytes())
    rows = []
    roles = {'primary':'主 AI','review':'独立审查'}
    seen = set()
    for session in archive['sessions']:
        thread = session['thread']
        if thread in seen:
            raise ValueError('development trace counted twice')
        seen.add(thread)
        total = session['total']
        groups = session['by_host_turn_trigger']
        uncached = total['input_tokens'] - total['cached_input_tokens']
        if (uncached != session['uncached_input'] or uncached < 0
                or total['total_tokens'] != total['input_tokens'] + total['output_tokens']
                or any(sum(g['usage'].get(key,0) for g in groups.values()) != value
                       for key,value in total.items())):
            raise ValueError('development usage does not reconcile with turn groups')
        goal = groups['goal']
        values = (total['input_tokens'],total['cached_input_tokens'],uncached,
                  total['output_tokens'],goal['turns'],goal['usage']['input_tokens'])
        rows.append('<tr><th>'+roles[session['role']]+'</th>'+
                    ''.join(f'<td>{value:,}</td>' for value in values)+'</tr>')
    return ('<details><summary>开发会话累计 Token 与自动续轮</summary>'
            f'<p>统计截止 {escape(archive["through_utc"])}（UTC）。主线程与审查线程分别列示。'
            '自动续轮输入已包含在累计输入中；费用需结合实际计价另行核算。</p>'
            '<table><thead><tr><th>线程</th><th>累计输入</th><th>其中缓存</th><th>非缓存输入</th>'
            '<th>输出</th><th>自动续轮数</th><th>自动续轮输入</th></tr></thead><tbody>'
            +''.join(rows)+'</tbody></table><a href="../../agent_doc/results/mission-context-v5-pilot/'
            'development-session-usage.json">逐线程计数、归因口径与统计截止时间</a></details>')


def v4_timer_trials(trials):
    folder = trials/'v4-timer-recovery'
    protocol = json.loads((folder/'protocol.json').read_bytes())
    review = json.loads((folder/'verification.json').read_bytes())
    if review['status'] != 'usable-with-scope' or review['packet_sha256'] != protocol['packet_sha256']:
        raise ValueError('V4 verification is not bound to this packet')
    from scripts.benchmark_v4_timer_recovery import fixture_contexts
    contexts = fixture_contexts(folder/'fixture.json',protocol)
    reference = protocol['reference']
    samples = {'full':[], 'index':[]}
    rows = []
    for number,(arm,verified) in enumerate(zip(protocol['order'],review['trials'],strict=True),1):
        name = f'{number}-{arm}.json'
        sample = json.loads((folder/name).read_bytes())
        receipt,reply = sample['receipt'],sample['reply']
        identity = receipt['identity']
        if sample['prompt_sha256'] != sha(protocol['question']+'\nFrozen mission evidence:\n'+contexts[arm]):
            raise ValueError('V4 trial prompt differs from archived conditions')
        if ((number,arm,identity['context_id'],identity['invocation_id'],sha(reply)) !=
                (verified['trial'],verified['arm'],verified['context'],verified['invocation'],verified['response_sha256'])
                or sha(reply)!=receipt['response_sha256'] or receipt['status']!='completed'
                or receipt['tools'] or identity['model_id']!=review['model']):
            raise ValueError('V4 native trial differs from its independent verification')
        passed = (all(type(reply[k]) in (int,float) and abs(reply[k]-reference[k]) <= reference['tolerance']
                      for k in ('muon_percent','adamw_percent')) and
                  all(reply[k] is reference[k] for k in ('achieved','launch_now','measured_gain')) and
                  type(reply['required_cards']) is int and reply['required_cards']==reference['required_cards'])
        usage = receipt['usage']['total']
        if verified['passed'] is not passed or usage['totalTokens']!=verified['settled']:
            raise ValueError('V4 grading or usage differs from verified result')
        samples[arm].append((usage,passed))
    for arm,label in [('full','完整任务包'),('index','证据索引')]:
        group = samples[arm]
        cells = ''.join(f'<td>{median(u[k] for u,_ in group):,.0f}</td>'
                        for k in ('inputTokens','cachedInputTokens','outputTokens'))
        rows.append(f'<tr><th>{label}</th>{cells}<td>{sum(p for _,p in group)}/{len(group)}</td></tr>')
    fraction = 1-median(u['inputTokens'] for u,_ in samples['index'])/median(u['inputTokens'] for u,_ in samples['full'])
    return ('<details><summary>V4 性能决策恢复 · 证据索引对照</summary>'
            f'<p>修订 34，同一模型、问题与证据。证据索引的输入中位数减少 {fraction:.1%}。'
            f'三次试验的合计输入分别为 {sum(u["inputTokens"] for u,_ in samples["full"]):,}（完整）与 '
            f'{sum(u["inputTokens"] for u,_ in samples["index"]):,}（索引）。'
            '评分检查两项优化器计时占比、八卡约束、当前准入、假设扣时及 Mission 验收结论。'
            '适用范围为这一道冻结题。</p><table><thead><tr><th>上下文</th><th>输入中位数</th>'
            '<th>其中缓存输入</th><th>输出中位数</th><th>通过</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table><a href="../../agent_doc/results/mission-context-v5-pilot/'
            'v4-timer-recovery/verification.json">独立核验及逐次调用身份</a></details>')


def successor_trials(trials):
    archive = trials/'successor-contract-ablation'
    rows = []
    counts = {}
    order = json.loads((archive/'summary.json').read_text())['order']
    expected = [archive/f'trial-{i}-{revision}'/'answer.json' for i,revision in enumerate(order,1)]
    if set(expected) != set(archive.glob('trial-*/answer.json')):
        raise ValueError('successor trial inventory differs from recorded protocol')
    sessions = set()
    invocations = set()
    conditions = set()
    for record, planned_revision in zip(expected, order):
        sample = json.loads(record.read_text())
        revision = sample['revision']
        receipt = sample['receipt']
        identity = receipt['identity']
        session, invocation = identity['context_id'], identity['invocation_id']
        if not session or not invocation or session in sessions or invocation in invocations:
            raise ValueError('successor trial requires an independent native invocation and session')
        sessions.add(session)
        invocations.add(invocation)
        conditions.add((identity['provider_id'], identity['model_id'], sample['question'],
                        json.dumps(sample['schema'], sort_keys=True)))
        if len(conditions) != 1 or planned_revision != revision or receipt['status'] != 'completed':
            raise ValueError('successor trial conditions differ from matched protocol')
        usage = receipt['usage']['total']
        counts.setdefault(revision, []).append(usage['inputTokens'])
        checks = sample['tests']
        if receipt['response_sha256'] != sha(sample['reply']):
            raise ValueError('successor answer differs from native receipt')
        if checks.keys() != {'action', 'revision', 'baselines', 'gain'} or any(
                type(value) is not bool for value in checks.values()):
            raise ValueError('incomplete or invalid successor grading record')
        href = '../../agent_doc/results/mission-context-v5-pilot/successor-contract-ablation/' + record.parent.name + '/answer.json'
        rows.append(f"<tr><td><a href='{escape(href)}'>{escape(record.parent.name)}</a></td>"
                    f"<td>{usage['inputTokens']:,}</td><td>{usage['cachedInputTokens']:,}</td>"
                    f"<td>{usage['outputTokens']:,}</td><td>{sum(checks.values())}/{len(checks)}</td></tr>")
    baseline = median(counts['fead3f5a'])
    change = (baseline - median(counts['a44b34cd'])) / baseline
    return ('<details><summary>V5 后继 Session 合同上下文消融</summary>'
            f'<p>同一恢复题，两个版本各自的输入中位数相差 {change:.2%}（相对基线）。'
            '四项判据分别检查 Action Loss、合同修订、基线与完整训练结论。每行链接到原始回执。</p>'
            '<table><thead><tr><th>试次与版本</th><th>累计输入</th><th>其中缓存输入</th>'
            '<th>输出</th><th>通过判据</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table></details>')


def regression_history(db, projects):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='harness_regression_replays'").fetchone():
        return ''
    groups = []
    for project in sorted(set(projects)):
        records = db.execute("""SELECT signature, test, fixture FROM harness_regressions
                                WHERE project=? ORDER BY signature""", (project,))
        for signature, test, fixture in records:
            attempts = db.execute("""SELECT baseline,candidate,candidate_rc,digest,path
                FROM harness_regression_replays WHERE project=? AND signature=? ORDER BY rowid""",
                (project,signature))
            rows = ''.join(f'<tr><td><code>{escape(base[:12])}</code></td><td><code>{escape(candidate[:12])}</code></td>'
                           f'<td>{rc}</td><td>{escape(Path(path).name)}<br><code>{escape(digest)}</code></td></tr>'
                           for base,candidate,rc,digest,path in attempts)
            groups.append(f'<details><summary>{escape(signature)}</summary><p>{escape(project)} · {escape(test)}</p>'
                          f'<p>输入 SHA-256 <code>{escape(fixture)}</code></p><table><thead><tr>'
                          '<th>复现失败的基线</th><th>候选版本</th><th>候选退出码</th><th>回执与 SHA-256</th>'
                          f'</tr></thead><tbody>{rows}</tbody></table></details>')
    return '<details><summary>已登记的 Harness 回归回放</summary>'+''.join(groups)+'</details>' if groups else ''


def render(ledger, catalog, scopes, trials):
    cards = []
    with closing(sqlite3.connect(ledger.resolve(strict=True).as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        history = regression_history(db, [project for project,_ in scopes])
        for project,mission in scopes:
            snap = read_view_snapshot(db,MissionGraph(None,project,mission))
            snap.update(registry_view(snap,catalog))
            packet = compile_packet(snap,role='primary',focus=[])
            evidence = [n for n in snap['nodes'] if n['kind']=='evidence']
            figures = []
            comparisons = {
                ('forge-universal','V4-Muon-performance'):('formal-paired-200','八卡同布局对照，每组一次运行。预热 20 步，计时 180 步。'),
                ('chosen-agent','V5-loss-and-research-continuation-20261129'):('full-sea-endpoint-three-arm','第 1000 步的独立 holdout。总损失含 router 项。每种配方一条轨迹。')}
            if (project,mission) in comparisons:
                from scripts.plot_mission_comparisons import comparison_figure
                key,caption = comparisons[project,mission]
                node, = [item for item in evidence if item['id']==key]
                filename = key+'.svg'
                digest = comparison_figure(node,ROOT/'docs/mission-harness'/filename)
                figures.append(f'<figure><a href="{filename}"><img style="width:100%" src="{filename}" '
                               f'alt="{caption}"></a><figcaption>{caption} 证据 <code>{key}</code> · '
                               f'<code>{digest[:12]}</code></figcaption></figure>')
            recent_rows = []
            for node in evidence[-3:]:
                source = node['source']
                if isinstance(source,str):
                    for root,label in ((ROOT,'Agent 仓库'),(Path.home()/'agent_doc','工作区 agent_doc')):
                        if Path(source).is_relative_to(root):
                            source = f"{label} / {Path(source).relative_to(root)}"
                            break
                else:
                    source = json.dumps(source,ensure_ascii=False,sort_keys=True)
                recent_rows.append(f"<li><details><summary><code>{escape(node['id'])}</code></summary>"
                                   f"<p>{escape(node['summary'])}</p><p>证据来源 <code>{escape(source)}</code></p>"
                                   "</details></li>")
            latest = ''.join(recent_rows)
            decision = next((n for n in reversed(snap['nodes']) if n['kind']=='decision'),None)
            decision_html = ''
            if decision:
                by_id = {node['id']:node for node in evidence}
                references = []
                for key in decision['links']['based_on']:
                    node = by_id[key]
                    experiments = ', '.join(escape(run) for run in node['links']['observed_in'])
                    references.append(f"<details><summary>{escape(key)}</summary><p>{escape(node['summary'])}</p>"
                                      f"<p>实验 <code>{experiments}</code></p></details>")
                decision_html = (f"<details><summary>最近研究决策</summary><p>{escape(decision['summary'])}</p>"
                                 f"<p><code>{escape(decision['id'])}</code></p>{''.join(references)}</details>")
            waits = ''.join(
                f"<li><details><summary>接力 {escape(h['state'])} · <code>{escape(h['intent'])}</code></summary>"
                f"<p>交接时合同版本 {int(h['basis'][0])} · 研究图版本 {int(h['basis'][1])}</p>"
                f"<dl><dt>来源 Session</dt><dd>{escape(h['source'])}</dd>"
                f"<dt>责任 Supervisor</dt><dd>{escape(h['supervisor'] or '尚未认领')}</dd>"
                f"<dt>后继 Session</dt><dd>{escape(h['successor'] or '尚无登记')}</dd>"
                f"<dt>唤醒条件</dt><dd>{escape(str(h['wake_condition']))}</dd></dl></details></li>"
                for h in snap.get('continuations', []))
            dependencies = []
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='mission_intake_after'").fetchone():
                for request_id, in db.execute("""SELECT request_id FROM mission_intake_after
                        WHERE project=? AND predecessor=? ORDER BY request_id""",(project,mission)):
                    receipt = request_status(db,project,request_id)
                    conditions_text = '、'.join(escape(c) for c in receipt['all_of'])
                    dependencies.append(f"<li>{escape(receipt['mission'])} · {escape(receipt['state'])}"
                                        f"<p>须全部满足：{conditions_text}</p>"
                                        f"<code>{escape(request_id)}</code></li>")
            after = ('<details><summary>后续 Mission 与生效条件</summary><ul>'
                     + ''.join(dependencies) + '</ul></details>') if dependencies else ''
            cards.append(f"<article><h3>{escape(mission)}</h3><p>{escape(snap['outcome']['status'])}"
                         f" · 合同 {snap['basis'][0]} · 研究图 {snap['basis'][1]}</p>"
                         f"{''.join(figures)}{decision_html}{after}<details><summary>最近证据与接力记录</summary><ul>{latest}{waits}</ul>"
                         f"<p>状态摘要 <code>{packet['state_sha256']}</code></p></details></article>")
    rows = []
    conditions = set()
    seen_threads = set()
    for arm in 'ABCDE':
        samples = [collect(p, seen_threads=seen_threads)[0] for p in sorted(trials.glob('trial-*-'+arm))]
        if not samples or any(s['arm']!=arm for s in samples):
            raise ValueError('missing or mismatched trial arm '+arm)
        conditions.update((s['model'],s['inputs_sha256'],tuple(sorted(s['tests']))) for s in samples)
        if len(conditions)!=1 or any(s['passed'] != all(s['tests'].values()) for s in samples):
            raise ValueError('inconsistent model, fixture or grading')
        counts = [s['usage']['inputTokens'] for s in samples]
        usage_cells = ''.join(f"<td>{median(s['usage'][key] for s in samples):,.0f}</td>"
                              for key in ('cachedInputTokens','uncachedInputTokens','outputTokens'))
        rows.append(f"<tr><th>{arm}</th><td>{len(samples)}</td><td>{median(counts):,.0f}</td>"
                    f"<td>{min(counts):,}–{max(counts):,}</td>{usage_cells}"
                    f"<td>{sum(s['passed'] for s in samples)}/{len(samples)}</td></tr>")
    rollback_path = ROOT/'agent_doc/results/mission-v4-v5-registry/graph-rollback.json'
    rollback = json.loads(rollback_path.read_text())
    stages = ''.join(
        f"<tr><td>{escape(row['stage'])}</td><td><code>{escape(row['checkout'][:8])}</code></td>"
        f"<td>{row['basis'][0]}</td><td>{row['basis'][1]}</td></tr>"
        for row in rollback['raw_observations'])
    rollback_view = ('<details><summary>V5 科研图读写与版本回滚</summary>'
                     '<p>在生产 SQLite 在线副本上切换版本。每一行对应一个独立进程读取的修订。</p>'
                     '<table><thead><tr><th>阶段</th><th>运行版本</th><th>合同修订</th><th>图修订</th>'
                     '</tr></thead><tbody>'+stages+'</tbody></table>'
                     '<p>适用范围为科研图与合同。生产监督器、资源账本与外部作业回滚仍待演练。</p>'
                     '<a href="../../agent_doc/results/mission-v4-v5-registry/graph-rollback.json">'
                     '原始观测、哈希与独立核验</a></details>')
    return ('<section id="production-snapshot"><h2>生产 Mission 与上下文试验快照</h2>'
            +''.join(cards)+history+rollback_view+development_usage(trials)+v4_timer_trials(trials)+successor_trials(trials)+'<details><summary>V5 归档恢复题 · A–E 实测</summary>'
            '<p>同一开发题的重复试验，输入为各阶段服务端计数。通过率仅适用于该题。</p>'
            '<table><thead><tr><th>方案</th><th>试验数</th><th>输入中位数</th><th>输入范围</th>'
            '<th>缓存输入中位数</th><th>非缓存输入中位数</th><th>输出中位数</th>'
            '<th>达到判据</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table>'
            '<a href="../../agent_doc/results/mission-context-v5-pilot/protocol.md">协议及方案定义</a>'
            '</details></section>')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ledger',type=Path)
    parser.add_argument('catalog',type=Path)
    parser.add_argument('--scope',nargs=2,action='append',required=True,metavar=('PROJECT','MISSION'))
    args=parser.parse_args()
    report=ROOT/'docs/mission-harness/index.html'
    page=report.read_text()
    if page.count(BEGIN)!=1 or page.count(END)!=1:
        raise ValueError('expected one snapshot insertion point')
    prefix,tail=page.split(BEGIN)
    _,suffix=tail.split(END)
    section=render(args.ledger,args.catalog,args.scope,ROOT/'agent_doc/results/mission-context-v5-pilot')
    from tempfile import NamedTemporaryFile
    import os
    with NamedTemporaryFile(mode='w',dir=report.parent,delete=False,encoding='utf-8') as stream:
        stream.write(prefix+BEGIN+'\n'+section+'\n'+END+suffix)
    os.chmod(stream.name,report.stat().st_mode & 0o777)
    os.replace(stream.name,report)
