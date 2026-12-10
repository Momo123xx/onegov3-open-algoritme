"""The harness's only door into the pipeline: fixed subcommands, JSON on stdout.

Letter tools pass a known case name. Register tools take no arguments and read one
pinned local snapshot. Outcomes and case facts come from the pipeline, not the model.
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


def _produced_case(out, slug, default=None):
    from product import server
    return next(Path(out).glob(f'{slug}*.case.json'), default) if slug in server.SLUGS else default


def letter_pdf_input(slug, base_url, out):
    """Use the existing approved letter and its exact local QR, with no HTTP fetch."""
    from base64 import b64encode
    from harness.letter_presentation import paginate_letter
    from product import qr, server

    path = _produced_case(out, slug)
    if path is None:
        return {'html': None}
    base, _, _ = server.checked_base_url(base_url)
    destination = server.case_url(base, slug)
    case = json.loads(path.read_bytes())
    if case.get('fictional') is not True:
        raise ValueError('expected a fictional case')
    renderer = server.default_renderer()
    explanation = renderer.explain(case, level=server.LEVEL)
    qr_data = b64encode(qr.png_bytes(destination)).decode('ascii')
    return {'html': paginate_letter(renderer.render_letter(
        explanation, case_url=destination, qr_url=f'data:image/png;base64,{qr_data}'))}


def letter_link(slug, base_url):
    """Where the approved letter opens on a phone, and the QR code of that address, with no HTTP fetch."""
    from base64 import b64encode
    from product import qr, server

    if base_url.startswith('https://'):
        base = server.checked_public_url(base_url)
    else:
        base, _, _ = server.checked_base_url(base_url)
    url = server.brief_url(base, slug)
    return {'url': url, 'qr': 'data:image/png;base64,' + b64encode(qr.png_bytes(url)).decode('ascii')}


def serve(base_url, out):
    from harness.letter_presentation import paginate_letter
    from product import server

    def letter_renderer():
        renderer = server.default_renderer()

        class LetterRenderer:
            explain = staticmethod(renderer.explain)
            render_page = staticmethod(renderer.render_page)

            @staticmethod
            def render_letter(*args, **kwargs):
                return paginate_letter(renderer.render_letter(*args, **kwargs))

        return LetterRenderer()

    class Produced(dict):
        """Only letters the harness has produced are reachable, looked up per request."""

        def get(self, slug, default=None):
            return _produced_case(out, slug, default)

        def __contains__(self, slug):
            return self.get(slug) is not None

    try:
        base, host, port = server.checked_base_url(base_url)
    except server.BaseUrlError as error:
        print(f'ongeldige --base-url: {error}', file=sys.stderr)
        raise SystemExit(2) from error

    server.CASE_FILES = Produced()
    try:
        httpd = server.make_server(base, renderer_factory=letter_renderer)
    except OSError as error:
        print(f'kan niet luisteren op {host}:{port} ({error.strerror or error}). '
              'Controleer of dit adres op een netwerkkaart van deze computer staat.', file=sys.stderr)
        raise SystemExit(1) from error
    with httpd as listener:
        print(f'Beschikbaar op {base}/letter/mees (alleen op dit netwerk).', flush=True)
        try:
            listener.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    command, *args = sys.argv[1:]
    if command == 'serve':
        serve(*args)
    else:
        if command in ('check_registration', 'draft_owner_signal'):
            from harness.register_pipeline import check_registration, draft_owner_signal

            if args:
                raise SystemExit('Register commands take no arguments.')
            action = {'check_registration': check_registration, 'draft_owner_signal': draft_owner_signal}[command]
            try:
                result = action()
            except (OSError, KeyError, TypeError, ValueError) as error:
                raise SystemExit(f'Momentopname niet gecontroleerd: {error}') from error
        elif command == 'letter_pdf_input':
            if len(args) != 3:
                raise SystemExit('Letter PDF expects a case, the validated public base and the output directory.')
            try:
                result = letter_pdf_input(*args)
            except (OSError, KeyError, TypeError, ValueError) as error:
                raise SystemExit('Goedgekeurde brief niet beschikbaar.') from error
        elif command == 'letter_link':
            if len(args) != 2:
                raise SystemExit('Letter link expects a case and the public base.')
            try:
                result = letter_link(*args)
            except (OSError, KeyError, TypeError, ValueError) as error:
                raise SystemExit('Adres van de brief niet beschikbaar.') from error
        elif command in ('rule_slot_input', 'rule_slot_trail'):
            from harness.rule_slot_input import read_rule_slot_input, read_rule_slot_trail

            if len(args) != (1 if command == 'rule_slot_trail' else 0):
                raise SystemExit('Invalid rule-slot command arguments.')
            try:
                result = read_rule_slot_trail(ROOT, *args) if command == 'rule_slot_trail' else read_rule_slot_input(ROOT)
            except (OSError, KeyError, TypeError, ValueError) as error:
                raise SystemExit('Vastgelegde tekstvakken of bronnen niet beschikbaar.') from error
        elif command == 'piece_source':
            from harness.piece_source import verified_source

            if args:
                raise SystemExit('Piece source takes no arguments.')
            try:
                result = verified_source(ROOT)
            except (OSError, KeyError, TypeError, ValueError) as error:
                raise SystemExit('Vastgelegde fictieve bron niet beschikbaar.') from error
        elif command == 'check_meaning':
            from harness.check_pipeline import check_meaning

            if args:
                raise SystemExit('The fixed meaning check takes no arguments.')
            try:
                result = check_meaning(ROOT)
            except (OSError, KeyError, TypeError, ValueError) as error:
                raise SystemExit('Geen vastgelegde tekstversie om te controleren.') from error
        elif command == 'read_trail':
            from harness.trail_pipeline import read_trail_input

            if len(args) != 2:
                raise SystemExit('Trail expects one case and the harness output directory.')
            try:
                result = read_trail_input(ROOT, *args)
            except (OSError, KeyError, TypeError, ValueError) as error:
                raise SystemExit(f'Spoor niet beschikbaar: {error}') from error
        else:
            result = {'cases': cases, 'make': make, 'inspect': inspect, 'status': status}[command](*args)
        print(json.dumps(result, ensure_ascii=False))
