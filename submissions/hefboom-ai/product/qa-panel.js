/* SPDX-License-Identifier: Apache-2.0
 * Q&A UI: only activates templates shipped in the approved page.
 */
(() => {
  'use strict';

  const panel = document.querySelector('[data-qa-panel]');
  if (!panel) return;

  const form = panel.querySelector('[data-qa-form]');
  const input = form.querySelector('textarea');
  const submit = form.querySelector('button');
  const result = panel.querySelector('[data-qa-result]');
  const wait = panel.querySelector('[data-qa-wait]');
  const templates = new Map(Array.from(panel.querySelectorAll('[data-qa-template]'), el => [el.dataset.qaTemplate, el]));
  const intents = new Map(Array.from(panel.querySelectorAll('[data-qa-intent]'), el => [el.dataset.qaIntent, el]));
  const voiceKey = 'hefboom-mees-answer-voice';
  let pending = false;
  let savedVoice = 'device';
  let resetCloud = () => {};

  async function post(action, question) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 12000);
    try {
      const response = await fetch('/api/case/mees/' + action, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({question}),
        signal: controller.signal,
      });
      return response.ok ? await response.json() : null;
    } catch (_) {
      return null;
    } finally {
      window.clearTimeout(timeout);
    }
  }

  function show(template) {
    resetCloud();
    result.replaceChildren(template.content.cloneNode(true));
    result.hidden = false;
    if (panel.contains(document.activeElement) || document.activeElement === document.body) {
      result.querySelector('[data-qa-heading]').focus();
    }
  }

  function clear() {
    resetCloud();
    result.hidden = true;
    result.replaceChildren();
  }

  function lock(active) {
    pending = active;
    submit.disabled = active;
    input.readOnly = active;
  }

  function showStatus(status, key) {
    status.textContent = status.dataset[key];
    if (status.isConnected && panel.contains(document.activeElement)) {
      status.scrollIntoView({block: 'nearest'});
    }
  }

  function speak(button) {
    const status = result.querySelector('[data-qa-speech-status]');
    const synth = window.speechSynthesis;
    const Utterance = window.SpeechSynthesisUtterance;
    try {
      const voice = synth?.getVoices().find(v => v.localService === true && /^nl(?:[-_]|$)/i.test(v.lang));
      if (!voice || typeof Utterance !== 'function') {
        showStatus(status, 'unavailable');
        return;
      }
      // Do not interrupt or queue behind the case's existing read-aloud.
      if (synth.speaking || synth.pending) return;
      const text = Array.from(result.querySelectorAll('[data-qa-answer-text]'), el => el.textContent.trim());
      if (!text.length) return;
      const message = new Utterance(text.join(' '));
      message.voice = voice;
      message.lang = voice.lang;
      status.textContent = '';
      button.setAttribute('aria-disabled', 'true');
      message.onend = () => button.removeAttribute('aria-disabled');
      message.onerror = () => {
        button.removeAttribute('aria-disabled');
        showStatus(status, 'error');
      };
      synth.speak(message);
    } catch (_) {
      button.removeAttribute('aria-disabled');
      showStatus(status, 'error');
    }
  }

  function cloudSpeech(id, picker, button) {
    const audio = result.querySelector('audio');
    const privacy = result.querySelector('#qa-voice-privacy');
    const status = result.querySelector('[data-qa-cloud-status]');
    const localStatus = result.querySelector('[data-qa-speech-status]');
    const choices = new Set(Array.from(picker.options, option => option.value));
    let controller;
    let url;
    let timer;
    let generation = 0;

    function dispose() {
      generation += 1;
      if (controller || url) button.removeAttribute('aria-disabled');
      controller?.abort();
      controller = null;
      window.clearTimeout(timer);
      audio.onended = audio.onpause = audio.onplaying = audio.onerror = null;
      if (url) {
        audio.pause();
        audio.removeAttribute('src');
        audio.load();
        URL.revokeObjectURL(url);
        url = null;
      }
      audio.hidden = true;
    }
    resetCloud = dispose;

    function syncPrivacy() {
      const cloudSelected = picker.value !== 'device';
      privacy.hidden = !cloudSelected;
      if (cloudSelected) picker.setAttribute('aria-describedby', privacy.id);
      else picker.removeAttribute('aria-describedby');
    }
    try { savedVoice = window.localStorage.getItem(voiceKey) || 'device'; }
    catch (_) { /* The current page choice still works with storage blocked. */ }
    picker.value = choices.has(savedVoice) ? savedVoice : 'device';
    syncPrivacy();
    picker.addEventListener('change', () => {
      dispose();
      status.textContent = '';
      localStatus.textContent = '';
      savedVoice = choices.has(picker.value) ? picker.value : 'device';
      try { window.localStorage.setItem(voiceKey, savedVoice); }
      catch (_) { /* Do not block Play when storage is unavailable. */ }
      syncPrivacy();
    });

    return async function play() {
      if (button.hasAttribute('aria-disabled')) return;
      const voice = picker.value;
      status.textContent = '';
      if (voice === 'device' || !choices.has(voice)) {
        speak(button);
        return;
      }
      if (window.speechSynthesis?.speaking || window.speechSynthesis?.pending) return;
      localStatus.textContent = '';
      button.setAttribute('aria-disabled', 'true');
      const current = ++generation;
      function fallback() {
        if (current !== generation) return;
        dispose();
        button.removeAttribute('aria-disabled');
        showStatus(status, 'fallback');
        speak(button);
      }
      try {
        if (!url) {
          controller = new AbortController();
          timer = window.setTimeout(() => controller?.abort(), 12000);
          const response = await fetch('/api/case/mees/speech', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({intent_id: id, voice}), redirect: 'error', signal: controller.signal,
          });
          if (!response.ok || response.headers.get('Content-Type')?.split(';')[0].trim() !== 'audio/mpeg') {
            throw new Error('Speech not available');
          }
          const blob = await response.blob();
          if (current !== generation) return;
          if (!blob.size) throw new Error('Speech body is empty');
          window.clearTimeout(timer);
          controller = null;
          url = URL.createObjectURL(blob);
          audio.src = url;
        }
        audio.onerror = fallback;
        audio.onplaying = () => {
          button.setAttribute('aria-disabled', 'true');
          audio.hidden = false; // Offer a pause control as soon as the audio plays.
          if (document.activeElement === button) audio.scrollIntoView({block: 'nearest'});
        };
        audio.onpause = audio.onended = () => button.removeAttribute('aria-disabled');
        await audio.play();
      } catch (error) {
        if (current !== generation) return;
        if (url && error.name === 'NotAllowedError') {
          // The handset may require a direct tap on its own audio control.
          audio.hidden = false;
          button.removeAttribute('aria-disabled');
          if (document.activeElement === button) audio.focus();
        } else {
          fallback();
        }
      }
    };
  }

  function showAnswer(id) {
    show(intents.get(id));
    const button = result.querySelector('[data-qa-speak]');
    const picker = result.querySelector('[data-qa-voice]');
    resetCloud = () => {};
    if (picker) button.addEventListener('click', cloudSpeech(id, picker, button));
    else button.addEventListener('click', () => {
      if (!button.hasAttribute('aria-disabled')) speak(button);
    });
  }

  function showClarification(ids) {
    show(templates.get('clarify'));
    const retry = result.querySelector('[data-qa-retry]');
    retry.addEventListener('click', () => {
      input.focus();
      clear();
    });
    for (const id of ids) {
      const choice = document.createElement('button');
      choice.type = 'button';
      choice.textContent = intents.get(id).dataset.qaLabel;
      choice.addEventListener('click', () => showAnswer(id));
      retry.before(choice);
    }
  }

  function showHandoff(question) {
    show(templates.get('handoff'));
    const draft = result.querySelector('[data-qa-draft]');
    const status = result.querySelector('[data-qa-draft-status]');
    draft.addEventListener('click', async () => {
      if (pending) return;
      lock(true);
      draft.disabled = true;
      status.textContent = '';
      const response = await post('draft', question);
      lock(false);
      draft.disabled = false;
      if (response?.state === 'unsent') show(templates.get('unsent'));
      else showStatus(status, 'error');
    });
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    const question = input.value.trim();
    if (pending || !question || question.length > input.maxLength) return;
    clear();
    lock(true);
    wait.textContent = wait.dataset.message;
    const response = await post('intent', question);
    wait.textContent = '';
    lock(false);
    if (response?.state === 'answer' && intents.has(response.intent_id)) {
      showAnswer(response.intent_id);
    } else if (response?.state === 'clarify' && Array.isArray(response.option_ids)
        && response.option_ids.length >= 2 && response.option_ids.every(id => intents.has(id))
        && new Set(response.option_ids).size === response.option_ids.length) {
      showClarification(response.option_ids);
    } else if (response?.state === 'handoff') {
      showHandoff(question);
    } else {
      show(templates.get('unavailable'));
    }
  });
  input.addEventListener('input', clear);
  window.addEventListener('pagehide', () => resetCloud());
  form.hidden = false;
})();
