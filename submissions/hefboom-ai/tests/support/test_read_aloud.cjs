// Exercise product/read-aloud.js against a fake window: local Dutch voice only,
// nothing spoken before a click, and no overlap when the button is pressed twice.
const path = require('path');
const assert = require('assert');

const loud = require(path.join(__dirname, '..', '..', 'product', 'read-aloud.js'));

function makeDocument(sentences) {
  const button = {
    handlers: {},
    addEventListener(type, handler) { this.handlers[type] = handler; },
    click() { if (this.handlers.click) this.handlers.click({type: 'click'}); },
  };
  const status = {
    textContent: '',
    dataset: {
      unavailable: 'Voorlezen lukt hier niet.',
      speaking: 'De uitleg wordt voorgelezen.',
      error: 'Het voorlezen is gestopt.',
    },
  };
  return {
    button,
    status,
    document: {
      querySelector(selector) {
        if (selector === '[data-read-aloud]') return button;
        if (selector === '[data-read-aloud-status]') return status;
        return null;
      },
      querySelectorAll(selector) {
        if (selector !== '[data-sentence-text]') return [];
        return sentences.map((text) => ({textContent: text}));
      },
    },
  };
}

function makeSpeech(voices) {
  const calls = {spoken: [], cancelled: 0, listeners: {}};
  return {
    calls,
    speechSynthesis: {
      voices,
      getVoices() { return this.voices; },
      speak(utterance) { calls.spoken.push(utterance); },
      cancel() { calls.cancelled += 1; },
      addEventListener(type, handler) { calls.listeners[type] = handler; },
    },
  };
}

function makeWindow(voices) {
  const dom = makeDocument([
    'De gemeente heeft nog geen besluit genomen over het paspoort.',
    'Vraag bij de rechtbank een uittreksel uit het gezagsregister op.',
  ]);
  const speech = makeSpeech(voices);
  const win = {
    document: dom.document,
    speechSynthesis: speech.speechSynthesis,
    SpeechSynthesisUtterance: function (text) { this.text = text; this.voice = null; this.lang = ''; },
  };
  return {win, dom, speech};
}

let checks = 0;
function ok(label, condition) {
  checks += 1;
  assert.ok(condition, label);
}

// 1. Nothing is spoken before the visitor presses the button.
{
  const {win, speech} = makeWindow([{lang: 'nl-NL', localService: true, name: 'Lokaal'}]);
  loud.setup(win);
  ok('no autoplay', speech.calls.spoken.length === 0);
}

// 2. A local Dutch voice speaks every sentence, in order, on click only.
{
  const {win, dom, speech} = makeWindow([
    {lang: 'en-US', localService: true, name: 'Engels'},
    {lang: 'nl-NL', localService: true, name: 'Nederlands lokaal'},
  ]);
  loud.setup(win);
  dom.button.click();
  ok('first sentence spoken', speech.calls.spoken.length === 1);
  ok('first sentence text', speech.calls.spoken[0].text.startsWith('De gemeente heeft nog geen besluit'));
  ok('voice set explicitly', speech.calls.spoken[0].voice.name === 'Nederlands lokaal');
  ok('speaking status', dom.status.textContent === dom.status.dataset.speaking);
  dom.button.click();
  ok('no overlap while speaking', speech.calls.spoken.length === 1);
  speech.calls.spoken[0].onend();
  ok('second sentence spoken', speech.calls.spoken.length === 2);
  ok('second sentence text', speech.calls.spoken[1].text.startsWith('Vraag bij de rechtbank'));
  ok('no source link text', !speech.calls.spoken.map((u) => u.text).join(' ').includes('Bron'));
  speech.calls.spoken[1].onend();
  ok('status cleared when done', dom.status.textContent === '');
}

// 3. A Dutch voice that is not local is refused.
{
  const {win, dom, speech} = makeWindow([{lang: 'nl-NL', localService: false, name: 'Netwerk'}]);
  loud.setup(win);
  ok('unavailable shown up front', dom.status.textContent === dom.status.dataset.unavailable);
  dom.button.click();
  ok('nothing spoken without local voice', speech.calls.spoken.length === 0);
}

// 4. An English local voice is refused.
{
  const {win, dom, speech} = makeWindow([{lang: 'en-GB', localService: true, name: 'English'}]);
  loud.setup(win);
  dom.button.click();
  ok('no English fallback', speech.calls.spoken.length === 0);
  ok('unavailable for English', dom.status.textContent === dom.status.dataset.unavailable);
}

// 5. Voices that arrive later (iOS) are picked up without speaking anything.
{
  const {win, dom, speech} = makeWindow([]);
  loud.setup(win);
  ok('unavailable without voices', dom.status.textContent === dom.status.dataset.unavailable);
  speech.speechSynthesis.voices = [{lang: 'nl-BE', localService: true, name: 'Later'}];
  if (speech.calls.listeners.voiceschanged) speech.calls.listeners.voiceschanged();
  ok('status cleared when voice appears', dom.status.textContent === '');
  ok('still no autoplay', speech.calls.spoken.length === 0);
  dom.button.click();
  ok('speaks after voices load', speech.calls.spoken.length === 1);
}

// 6. A browser without the speech API reports unavailable.
{
  const {win, dom} = makeWindow([]);
  win.speechSynthesis = undefined;
  loud.setup(win);
  ok('missing API is unavailable', dom.status.textContent === dom.status.dataset.unavailable);
  dom.button.click();
  ok('missing API speaks nothing', dom.status.textContent === dom.status.dataset.unavailable);
}

// 7. A speech error shows the error status.
{
  const {win, dom, speech} = makeWindow([{lang: 'nl-NL', localService: true, name: 'Lokaal'}]);
  loud.setup(win);
  dom.button.click();
  speech.calls.spoken[0].onerror();
  ok('error status', dom.status.textContent === dom.status.dataset.error);
}

console.log('read-aloud checks passed: ' + checks);
