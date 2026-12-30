# python -m tracecore.insights report [match_id ...] [--n 6] [--out data/report_eval] [--pause 20] [--transcripts]
"""Evaluate the AI match report with the configured provider (TRACE_LLM_PROVIDER, see tracecore.insights.llm) on local
match stores. It records, per match:
- whether the report passed the number check, and the sentences dropped because they failed it;
- what the model's fact check found and dropped (with TRACE_LLM_VERIFY=1);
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
    """What the API gives the agent, built from a local store: analytics, win probability (series, swings, WPA,
    highlights and mistakes), threat report."""
    from tracecore import analytics
    from tracecore.insights import moments as MO
    from tracecore.models import wpa as WPA
    from tracecore.models import threat as T
    from tracecore.models import winprob as W
    from tracecore.parse import store
    meta = store.load_meta(mid)
    data = {'map_name': meta['map_name'], 'team_names': None}
    for n in ('players', 'rounds', 'teams', 'player_rounds'):
        data[n] = analytics.load(mid, n)
    tables = {}
    for t in ('frames', 'rounds', 'roster', 'kills', 'damage', 'utility', 'grenades', 'bomb', 'visibility'):
        df = store.load_table(mid, t)  # empty when the store has no such file
        if len(df):
            tables[t] = df
    if W.load() is not None:
        data['series'] = W.match_series(tables, meta['map_name'])
        w = WPA.match_wpa(tables, meta['map_name'])
        data['swings'], data['impact'] = WPA.swings(w['events']), w['players']
        names = dict(zip(tables['roster'].slot.astype(int), tables['roster'].name))
        h = MO.highlights(tables, w, player_rounds=data['player_rounds'])
        mi = MO.mistakes(tables, w, T.load() if 'visibility' in tables else None, meta['map_name'])
        data['highlights'], data['mistakes'] = MO.annotate(h, mi, lambda s: names.get(int(s), '?'))
    if T.load() is not None and 'visibility' in tables:
        data['deaths'] = T.death_report(T.match_risk(tables, meta['map_name']), tables.get('kills'))
    return data


class Recorder:
    """Wraps the chat client and appends every request's last message and the reply to a JSONL file."""

    def __init__(self, chat, path):
        self.inner, self.path = chat, path
        self.provider, self.model, self.max_tokens = chat.provider, chat.model, getattr(chat, 'max_tokens', None)

    def chat(self, messages, **kw):
        out = self.inner.chat(messages, **kw)
        with open(self.path, 'a', encoding='utf-8') as f:
            f.write(json.dumps({'system': messages[0]['content'][:60], 'n_messages': len(messages), 'last': messages[-1],
                                'tools': bool(kw.get('tools')), 'reply': out}, ensure_ascii=False, default=str) + '\n')
        return out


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
    ap.add_argument('--transcripts', action='store_true', help='write every request and reply to <out>/<match>.jsonl')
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
        model = chat
        if a.transcripts:
            (out / (mid + '.jsonl')).unlink(missing_ok=True)
            model = Recorder(chat, out / (mid + '.jsonl'))
        for attempt in (1, 2):
            try:
                rep = write_report(tools, model)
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
                print('%s: provider error: %s' % (mid, str(e)[:300]))
                rep = {'source': 'error', 'error': str(e)[:300]}
                break
        if rep is None:
            break
        if rep['source'] == 'error':  # one failed match does not stop the run
            rows.append({'match': mid, 'source': 'error', 'error': rep['error'], 'requests': 0, 'retried': False, 'seconds': 0,
                         'tokens': {'prompt_tokens': 0, 'completion_tokens': 0}, 'tool_calls': [], 'words': 0})
            continue
        words = len(rep['text'].split())
        row = {'match': mid, 'source': rep['source'], 'requests': rep['requests'], 'tool_calls': [c['tool'] for c in rep['tool_calls']],
               'retried': rep['retried'], 'seconds': rep['seconds'], 'tokens': rep['tokens'], 'words': words,
               'error': rep.get('error'), 'dropped': rep.get('dropped') or [], 'verified': rep.get('verified')}
        versions = [('ai', rep['text']), ('template', template_summary(findings)['text'])]
        rng.shuffle(versions)
        row['blind_key'] = {'Version 1': versions[0][0], 'Version 2': versions[1][0]}
        (out / (mid + '.md')).write_text('# %s\n\n## Version 1\n\n%s\n\n## Version 2\n\n%s\n' % (mid, versions[0][1], versions[1][1]),
                                         encoding='utf-8')
        rows.append(row)
        v = rep.get('verified') or {}
        check = 'off' if not v else 'unread' if v.get('problems') is None else '%d found, %d dropped' % (
            len(v['problems']), len(v.get('dropped') or []))
        print('%-48s %-8s requests=%d tools=%-34s %5.1fs %4d words  dropped %d  fact check: %s%s' % (
            mid[:48], rep['source'], rep['requests'], ','.join(row['tool_calls'])[:34], rep['seconds'], words,
            len(row['dropped']), check,
            ('  ' + rep['error']) if rep.get('error') else ''))
    if not rows:
        return 1
    passed = sum(r['source'] == 'llm' for r in rows)
    summary = {'provider': chat.provider, 'model': chat.model, 'matches': len(rows), 'passed_number_check': passed,
               'retried': sum(r['retried'] for r in rows),
               'sentences_dropped': sum(len(r.get('dropped') or []) for r in rows),
               'fact_check_dropped': sum(len((r.get('verified') or {}).get('dropped') or []) for r in rows),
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
