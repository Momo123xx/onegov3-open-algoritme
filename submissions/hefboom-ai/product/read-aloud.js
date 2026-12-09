/*
 * Read the explanation aloud with a Dutch voice that lives on this device.
 *
 * Only the visible sentence texts ([data-sentence-text]) are spoken, in document
 * order. Source links are never read out. Nothing is fetched, nothing is spoken
 * until the visitor presses the button, and a missing or non-local Dutch voice is
 * reported through the renderer's own status data instead of being guessed at.
 */
(function () {
  'use strict';

  var DUTCH = /^nl(?:[-_]|$)/i;

  function isDutchLocal(voice) {
    return Boolean(voice) && voice.localService === true && DUTCH.test(String(voice.lang || ''));
  }

  function pickVoice(voices) {
    if (!voices) return null;
    for (var i = 0; i < voices.length; i += 1) {
      if (isDutchLocal(voices[i])) return voices[i];
    }
    return null;
  }

  function sentenceTexts(root) {
    var nodes = root.querySelectorAll('[data-sentence-text]');
    var texts = [];
    for (var i = 0; i < nodes.length; i += 1) {
      var text = String(nodes[i].textContent || '').replace(/\s+/g, ' ').trim();
      if (text) texts.push(text);
    }
    return texts;
  }

  function setup(win) {
    var doc = win.document;
    if (!doc) return null;
    var button = doc.querySelector('[data-read-aloud]');
    var status = doc.querySelector('[data-read-aloud-status]');
    if (!button || !status) return null;

    var synth = win.speechSynthesis;
    var Utterance = win.SpeechSynthesisUtterance;
    var speaking = false;

    function clear() {
      status.textContent = '';
    }

    function say(key) {
      var text = status.dataset ? status.dataset[key] : null;
      status.textContent = text || '';
    }

    function voices() {
      if (!synth || typeof synth.getVoices !== 'function') return [];
      try { return synth.getVoices() || []; }
      catch (_) { return []; }
    }

    if (!synth || typeof Utterance !== 'function' || typeof synth.speak !== 'function') {
      say('unavailable');
      return null;
    }

    if (!pickVoice(voices())) say('unavailable');

    // iOS may deliver the voice list only after the page has loaded. Re-check
    // without speaking anything: the visitor still has to press the button.
    if (typeof synth.addEventListener === 'function') {
      synth.addEventListener('voiceschanged', function () {
        if (!speaking && pickVoice(voices())) clear();
      });
    }

    function speak(index, texts, voice) {
      if (index >= texts.length) {
        speaking = false;
        clear();
        return;
      }
      function failed() {
        speaking = false;
        say('error');
      }
      try {
        var utterance = new Utterance(texts[index]);
        utterance.voice = voice;
        utterance.lang = voice.lang;
        utterance.onend = function () { speak(index + 1, texts, voice); };
        utterance.onerror = failed;
        synth.speak(utterance);
      } catch (_) {
        failed();
      }
    }

    button.addEventListener('click', function () {
      if (speaking) return;  // never overlap the visitor's own playback
      var texts = sentenceTexts(doc);
      var voice = pickVoice(voices());
      if (!texts.length || !voice) {
        say('unavailable');
        return;
      }
      speaking = true;
      say('speaking');
      speak(0, texts, voice);
    });

    return {button: button, status: status, texts: function () { return sentenceTexts(doc); }};
  }

  if (typeof window !== 'undefined') setup(window);

  if (typeof module === 'object' && module && module.exports) {
    module.exports = {setup: setup, pickVoice: pickVoice, sentenceTexts: sentenceTexts, isDutchLocal: isDutchLocal};
  }
}());
