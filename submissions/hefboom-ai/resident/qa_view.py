# SPDX-License-Identifier: Apache-2.0
"""Render the optional Mees Q&A panel from its reviewed answer bank only."""
from html import escape
from urllib.parse import urlsplit


CSS = """
.qa-panel { min-inline-size:0; overflow-wrap:anywhere; }
.qa-panel p { margin:0 0 .75rem; }
.qa-panel form:not([hidden]),.qa-options { display:grid; gap:.65rem; }
.qa-panel textarea { width:100%; min-inline-size:0; min-block-size:5rem; padding:.55rem;
  border:1px solid var(--soft); border-radius:.5rem; resize:vertical; font:inherit; }
.qa-panel .qa-hint { margin:0; }
.qa-panel button { min-block-size:3rem; inline-size:100%; text-align:start; }
.qa-panel button:disabled,.qa-panel button[aria-disabled="true"] { cursor:default; opacity:.7; }
.qa-result { margin-block-start:.75rem; padding-block-start:1rem; border-block-start:1px solid var(--line); }
.qa-panel .qa-status { margin:0; }
.qa-panel .qa-status:not(:empty) { margin-block-start:.65rem; }
.qa-panel .qa-action { display:flex; align-items:center; min-block-size:3rem; }
.qa-panel :focus-visible { scroll-margin-block:1rem; }
@media print { .qa-panel { display:none; } }
"""
ASSETS = f'<style>{CSS}</style><script src="/qa-panel.js" defer></script>'


def panel(bank, sources, indices):
    """Use inert templates; the browser activates only locally known IDs."""
    copy = bank['copy']

    def text(key):
        return escape(copy[key])

    def heading(key):
        return f'<h3 tabindex="-1" data-qa-heading>{text(key)}</h3>'

    def paragraph(key):
        return f'<p>{text(key)}</p>'

    def template(kind, content):
        return f'<template data-qa-template="{kind}">{content}</template>'

    def cloud_picker():
        cloud = bank.get('cloud_voice')
        if not isinstance(cloud, dict) or not all(
            isinstance(copy.get(key), str) and copy[key].strip()
            for key in ('voice_label', 'voice_device', 'voice_privacy', 'voice_fallback')
        ):
            return '', ''
        voices = cloud.get('voices', [])
        if (not isinstance(voices, list) or len(voices) != 4
                or not all(isinstance(voice, str) for voice in voices)
                or set(voices) != {'adam', 'bill', 'matilda', 'sarah'}
                or cloud.get('default') not in voices):
            return '', ''
        ordered = [cloud['default']] + [voice for voice in voices if voice != cloud['default']]
        options = ''.join(f'<option value="{voice}">{voice.title()}</option>' for voice in ordered)
        picker = ('<div style="display:grid;gap:.5rem;margin-block-end:.65rem">'
                  f'<label for="qa-voice">{text("voice_label")}</label>'
                  '<select id="qa-voice" data-qa-voice style="width:100%;min-block-size:3rem;font:inherit;'
                  'color:var(--ink);background:white;border:1px solid var(--accent);'
                  'border-radius:.5rem;padding:.5rem">'
                  f'<option value="device">{text("voice_device")}</option>{options}</select>'
                  f'<p id="qa-voice-privacy" style="margin:0" hidden>{text("voice_privacy")}</p></div>')
        audio = (f'<audio controls controlslist="nodownload" preload="metadata" aria-label="{text("speech")}" '
                 'style="width:100%;margin-block-start:.5rem" hidden></audio>'
                 f'<p class="qa-status" role="status" data-qa-cloud-status '
                 f'data-fallback="{text("voice_fallback")}"></p>')
        return picker, audio

    picker, audio = cloud_picker()

    def answer(intent):
        sentences = []
        for row in intent['answer']:
            refs = ' '.join(
                f'<a class="source-link" href="#source-{escape(ref, quote=True)}">Bron {indices[ref]}</a>'
                for ref in row['source_ids']
            )
            sentences.append(f'<p><span data-qa-answer-text>{escape(row["text"])}</span> {refs}</p>')
        action = intent.get('action')
        link = ''
        if action:
            url = sources[action['source_id']]['url']
            parsed = urlsplit(url)
            if parsed.scheme != 'https' or not parsed.hostname:
                raise ValueError('expected an approved HTTPS action')
            link = (f'<a class="qa-action" href="{escape(url, quote=True)}">'
                    f'{escape(action["label"])}</a>')
        return (heading('answer_heading') + ''.join(sentences) + link + picker
                + f'<button type="button" data-qa-speak>{text("speech")}</button>' + audio
                + f'<p class="qa-status" role="status" data-qa-speech-status '
                  f'data-unavailable="{text("speech_unavailable")}" data-error="{text("speech_error")}"></p>')

    approved = []
    for id, intent in bank['intents'].items():
        approved.append(f'<template data-qa-intent="{escape(id, quote=True)}" '
                        f'data-qa-label="{escape(intent["label"], quote=True)}">'
                        f'{answer(intent)}</template>')

    clarify = template('clarify', heading('clarify_heading') + paragraph('clarify_body')
                       + '<div class="qa-options" data-qa-options>'
                         f'<button type="button" data-qa-retry>{text("retry")}</button></div>')
    handoff = template('handoff', heading('handoff_heading') + paragraph('handoff_body')
                       + f'<button type="button" data-qa-draft>{text("draft_action")}</button>'
                         '<p class="qa-status" role="status" data-qa-draft-status '
                         f'data-error="{text("draft_error")}"></p>')
    unsent = template('unsent', heading('draft_heading') + paragraph('draft_warning'))
    fallback = heading('unavailable_heading') + paragraph('unavailable_body')
    return (f'<section class="qa-panel" data-qa-panel aria-labelledby="qa-title">'
            f'<h2 id="qa-title">{text("heading")}</h2>{paragraph("disclaimer")}{paragraph("answer_language")}'
            '<form data-qa-form method="post" hidden>'
            f'<label for="qa-question">{text("input_label")}</label>'
            f'<p id="qa-hint" class="qa-hint">{text("input_hint")}</p>'
            '<textarea id="qa-question" aria-describedby="qa-hint" rows="2" maxlength="500" '
            'autocomplete="off" required></textarea>'
            f'<button type="submit">{text("submit")}</button></form>'
            f'<noscript>{fallback}</noscript>'
            f'<p class="qa-status" role="status" data-qa-wait data-message="{text("waiting")}"></p>'
            '<div class="qa-result" data-qa-result hidden></div>'
            + clarify + handoff + unsent + template('unavailable', fallback)
            + ''.join(approved) + '</section>')
