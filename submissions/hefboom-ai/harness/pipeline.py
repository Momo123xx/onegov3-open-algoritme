"""The harness's only door into the pipeline: fixed subcommands, JSON on stdout.

The agent cannot pass anything here but a known case name. Outcomes and facts come
from the generator and the renderer, never from the model.
"""
import contextlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def cases():
    return sorted(json.loads((ROOT / 'generator' / 'cases.json').read_text(encoding='utf-8'))['cases'])


def case_file(out, case):
    return next(Path(out).glob(f'{case}*.case.json'))


def make(case, out):
    from generator import engine
    if case not in cases():
        raise SystemExit(f'unknown case: {case}')
    with contextlib.redirect_stdout(sys.stderr):
        engine.main(['--case', case, '--out', out])
    audit = json.loads(next(Path(out).glob(f'{case}*.audit.json')).read_text(encoding='utf-8'))
    return {'case': case, 'rule': audit['rule'], 'decision': audit['decision'], **inspect(case, out)}


def inspect(case, out):
    from resident.walking_skeleton import explain
    data = json.loads(case_file(out, case).read_text(encoding='utf-8'))
    try:
        explanation = explain(data)
    except Exception as error:  # no approved text for this rule and outcome
        return {'letter': None, 'refused': str(error)}
    sources = explanation['sources']
    rows = [{'sentence': s['text'], 'sources': [sources[i]['label'] for i in s['source_ids']]}
            for key in ('answer', 'reasons') for s in explanation[key]]
    return {'letter': {'heading': explanation['heading'], 'stage': explanation['stage'], 'sentences': rows}}


def status(out):
    """Every known case, and for the ones already produced: heading, rule and decision."""
    rows = []
    for case in cases():
        audit = next(Path(out).glob(f'{case}*.audit.json'), None)
        row = {'case': case, 'made': audit is not None}
        if audit is not None:
            data = json.loads(audit.read_text(encoding='utf-8'))
            letter = inspect(case, out).get('letter') or {}
            row.update(rule=data['rule']['id'], decision=data['decision'].get('result') or data['decision']['stage'],
                       heading=letter.get('heading'))
        rows.append(row)
    return rows


def serve(base_url, out):
    from product import server

    class Produced(dict):
        """Only letters the harness has produced are reachable, looked up per request."""

        def get(self, slug, default=None):
            return next(Path(out).glob(f'{slug}*.case.json'), default) if slug in server.SLUGS else default

        def __contains__(self, slug):
            return self.get(slug) is not None

    server.CASE_FILES = Produced()
    server.main(['--base-url', base_url])


if __name__ == '__main__':
    command, *args = sys.argv[1:]
    if command == 'serve':
        serve(*args)
    else:
        result = {'cases': cases, 'make': make, 'inspect': inspect, 'status': status}[command](*args)
        print(json.dumps(result, ensure_ascii=False))
