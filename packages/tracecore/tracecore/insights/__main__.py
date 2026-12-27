# python -m tracecore.insights report [match_id ...] [--n 6] [--out data/report_eval] [--pause 20]
"""Evaluate the AI match report with the configured provider (TRACE_LLM_PROVIDER, see tracecore.insights.llm) on local
match stores. It records, per match:
- whether the report passed the number check;
- requests, tool calls, seconds and tokens.

It also writes each report next to the template summary, in random order, for a blind read:
data/report_eval/<match>.md, with the key in results.json.

Free tiers allow about 100 requests a day; a report takes 2-5, so the default of 6 matches uses about 20.
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path


def _load_env():
    try:  # the platform's .env holds the provider settings; tracecore itself does not read it
        from traceplatform.config import load_dotenv
        load_dotenv()
    except ImportError:
        pass


def match_data(mid):
    """What the API gives the agent, built from a local store: analytics, win-probability swings, threat report."""
    from tracecore import analytics
    from tracecore.models import threat as T
    from tracecore.models import winprob as W
    from tracecore.parse import store
    meta = store.load_meta(mid)
    data = {'map_name': meta['map_name'], 'team_names': None}
    for n in ('players', 'rounds', 'teams', 'player_rounds'):
        data[n] = analytics.load(mid, n)
    tables = {}
    for t in ('frames', 'rounds', 'roster', 'kills', 'utility', 'grenades', 'bomb', 'visibility'):
        df = store.load_table(mid, t)  # empty when the store has no such file
        if len(df):
            tables[t] = df
    if W.load() is not None:
        data['series'] = W.match_series(tables, meta['map_name'])
        data['swings'] = W.kill_swings(data['series'], tables.get('kills'))
    if T.load() is not None and 'visibility' in tables:
        data['deaths'] = T.death_report(T.match_risk(tables, meta['map_name']), tables.get('kills'))
    return data


def pro_history(team, map_name, source):
    from tracecore.analytics import scouting
    return scouting.report(team, map_name=map_name, match_ids=scouting.corpus_matches())


def report(argv):
    from tracecore.insights import llm, match_findings
    from tracecore.insights.report import MatchTools, write_report
    from tracecore.insights.summary import template_summary
    from tracecore.parse import store
    ap = argparse.ArgumentParser(prog='python -m tracecore.insights report')
    ap.add_argument('matches', nargs='*', help='match store ids (default: the first --n local stores)')
    ap.add_argument('--n', type=int, default=6)
    ap.add_argument('--out', default=None, help='folder for the reports (default data/report_eval)')
    ap.add_argument('--pause', type=float, default=20.0, help='seconds between matches (free tiers limit requests a minute)')
    a = ap.parse_args(argv)
    _load_env()
    chat = llm.client()
    if chat is None:
        print('No LLM provider configured. Put these in tactical_os/.env (never in the repo or chat):\n'
              '  TRACE_LLM_PROVIDER=groq\n  GROQ_API_KEY=<your key from console.groq.com>\n'
              'or see tracecore/insights/llm.py for gemini, openrouter, ollama and any OpenAI-compatible URL.')
        return 2
    from tracecore.config import DATA
    out = Path(a.out) if a.out else DATA / 'report_eval'
    out.mkdir(parents=True, exist_ok=True)
    mids = a.matches or [m for m in store.list_matches() if (store.match_dir(m) / 'analytics').exists()][:a.n]
    print('provider %s, model %s, %d matches -> %s' % (chat.provider, chat.model, len(mids), out))
    rng = random.Random(7)
    rows = []
    for i, mid in enumerate(mids):
        if i:
            time.sleep(a.pause)
        data = match_data(mid)
        findings = match_findings(data)
        tools = MatchTools(data, findings, history=pro_history)
        for attempt in (1, 2):
            try:
                rep = write_report(tools, chat)
                break
            except llm.RateLimited as e:
                if attempt == 2:
                    print('rate limited twice; stopping. %s' % e)
                    rep = None
                    break
                wait = e.retry_after or 60
                print('rate limited; waiting %.0f s' % wait)
                time.sleep(wait)
            except llm.LLMError as e:
                print('%s: provider error: %s' % (mid, e))
                rep = None
                break
        if rep is None:
            break
        words = len(rep['text'].split())
        row = {'match': mid, 'source': rep['source'], 'requests': rep['requests'], 'tool_calls': [c['tool'] for c in rep['tool_calls']],
               'retried': rep['retried'], 'seconds': rep['seconds'], 'tokens': rep['tokens'], 'words': words,
               'error': rep.get('error')}
        versions = [('ai', rep['text']), ('template', template_summary(findings)['text'])]
        rng.shuffle(versions)
        row['blind_key'] = {'Version 1': versions[0][0], 'Version 2': versions[1][0]}
        (out / (mid + '.md')).write_text('# %s\n\n## Version 1\n\n%s\n\n## Version 2\n\n%s\n' % (mid, versions[0][1], versions[1][1]),
                                         encoding='utf-8')
        rows.append(row)
        print('%-48s %-8s requests=%d tools=%-40s %5.1fs %4d words%s' % (
            mid[:48], rep['source'], rep['requests'], ','.join(row['tool_calls'])[:40], rep['seconds'], words,
            ('  ' + rep['error']) if rep.get('error') else ''))
    if not rows:
        return 1
    passed = sum(r['source'] == 'llm' for r in rows)
    summary = {'provider': chat.provider, 'model': chat.model, 'matches': len(rows), 'passed_number_check': passed,
               'retried': sum(r['retried'] for r in rows),
               'mean_seconds': round(sum(r['seconds'] for r in rows) / len(rows), 1),
               'mean_requests': round(sum(r['requests'] for r in rows) / len(rows), 1),
               'tokens': {k: sum(r['tokens'][k] for r in rows) for k in ('prompt_tokens', 'completion_tokens')}}
    (out / 'results.json').write_text(json.dumps({'summary': summary, 'matches': rows}, indent=1), encoding='utf-8')
    print(json.dumps(summary))
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] != 'report':
        print(__doc__)
        return 2
    return report(argv[1:])


if __name__ == '__main__':
    sys.exit(main())
