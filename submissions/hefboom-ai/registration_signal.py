# SPDX-License-Identifier: Apache-2.0
"""Print one unsent R08 draft from the pinned gezag registration, offline."""

import argparse
from datetime import date
from pathlib import Path
import sys

# Reuse the starter's local snapshot reader and R08; no installed package needed.
STARTER = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(STARTER / 'tooling'))
from openalgoritme.check import ONTBREEKT, check_objection
from openalgoritme.register import API, load_snapshot, page_url, record_hash

SNAPSHOT = Path('data/algoritmeregister/gezag-61781447.json')
RECORD_SHA256 = 'b376a4f3a7977cce0cd8a209f2a3f24ad5841eacdd6f44a5c8ccb2e40bb289d1'


def draft(snapshot):
    record = snapshot['record']
    if snapshot['sha256'] != RECORD_SHA256 or record_hash(record) != RECORD_SHA256:
        raise ValueError('De momentopname komt niet overeen met de vastgelegde registratiehash.')
    lars, owner = record['lars'], record['organization']
    if snapshot['source'] != API.format(language='NLD', lars=lars) or snapshot['page'] != page_url(record):
        raise ValueError('De bronlinks komen niet overeen met de vastgelegde registratie.')
    status, _ = check_objection(record, date.fromisoformat(snapshot['retrieved']))
    if status != ONTBREEKT or 'objection_procedure' not in record or record['objection_procedure'] is not None:
        raise ValueError('R08: verwacht leeg registratieveld niet bevestigd.')

    return f'''CONCEPT — NIET VERSTUURD

Voor: beheerder van de algoritmeregistratie bij {owner}
Onderwerp: R08 — voeg een route voor inwoners toe (LARS {lars})

Beste beheerder,

In de gecontroleerde momentopname van ‘{record['name']}’ staat in `record.objection_procedure` de waarde `null`. De registratiecheck geeft daarom bij R08 ‘ontbreekt’. De tekst over terugmelden beschrijft een route voor organisaties die de uitkomst gebruiken, niet voor inwoners. Dit signaal gaat alleen over deze momentopname, niet over de huidige registratie of over het bestaan van een route buiten het register.

Wilt u het veld `objection_procedure` invullen met twee aparte stappen, elk met een officiële link?
1. Bij wie kan een inwoner de gebruikte gegevens controleren en vragen om verbetering als een gegeven niet klopt?
2. Waar leest een inwoner hoe die bezwaar kan maken bij de organisatie die het besluit nam, als de uitkomst bij dat besluit is gebruikt?

Registratie: {snapshot['page']}
API-bron van de momentopname: {snapshot['source']}
Lokaal bewijs: {SNAPSHOT.as_posix()}
SHA-256 van het vastgelegde record: {RECORD_SHA256}
'''


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    try:
        text = draft(load_snapshot(STARTER / SNAPSHOT))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(2, f'Geen concept gemaakt: {exc}\n')
    sys.stdout.write(text)


if __name__ == '__main__':
    main()
