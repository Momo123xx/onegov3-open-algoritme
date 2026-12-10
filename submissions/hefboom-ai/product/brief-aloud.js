/*
 * Play one sentence of the approved letter when the reader taps it.
 *
 * The page asks for audio by the sentence's id only. The server looks up the
 * approved text itself, so this script cannot make it speak anything else.
 * Nothing is fetched and nothing plays until the reader taps a sentence.
 */
(function () {
  'use strict';

  var base = document.currentScript.dataset.audio;
  var audio = new Audio();
  var current = null;

  var style = document.createElement('style');
  style.textContent = '.say{cursor:pointer;border-radius:3px}.say:hover{background:#f1f6fa}.say.on{background:#d9ebf7}'
    + '.say button{font:inherit;width:28px;height:28px;margin:0 6px 0 -34px;padding:0;border:0;border-radius:50%;background:none;color:#01689b;cursor:pointer;vertical-align:middle}'
    + '.say button:focus-visible{outline:2px solid #01689b}section[data-slot]{padding-left:34px}'
    + '.say-note{margin:0 0 1.6em;padding:10px 12px;border-left:4px solid #01689b;background:#f1f6fa}'
    + '@media print{.say button,.say-note{display:none}section[data-slot]{padding-left:0}}';
  document.head.appendChild(style);

  var note = document.createElement('p');
  note.className = 'say-note';
  note.setAttribute('role', 'status');
  var hint = 'Tik op een zin om die te laten voorlezen.';
  note.textContent = hint;
  var first = document.querySelector('section[data-slot]');
  if (!first) return;
  first.parentNode.insertBefore(note, first);

  function stop() {
    audio.pause();
    if (current) {
      current.classList.remove('on');
      current.firstChild.setAttribute('aria-pressed', 'false');
    }
    current = null;
  }

  audio.addEventListener('ended', stop);
  audio.addEventListener('error', function () {
    if (!current) return;
    stop();
    note.textContent = 'Voorlezen lukt nu niet. Laad de pagina opnieuw en probeer het nog een keer.';
  });

  var sentences = document.querySelectorAll('section[data-slot] p[id]');
  Array.prototype.forEach.call(sentences, function (sentence) {
    var button = document.createElement('button');
    button.type = 'button';
    button.textContent = '🔊';
    button.setAttribute('aria-label', 'Lees deze zin voor');
    button.setAttribute('aria-pressed', 'false');
    sentence.insertBefore(button, sentence.firstChild);
    sentence.className = 'say';
    // A tap anywhere on the sentence plays it, except on a source number, which stays a link.
    sentence.addEventListener('click', function (event) {
      if (event.target.closest('a')) return;
      var again = current === sentence;
      stop();
      if (again) return;
      current = sentence;
      sentence.classList.add('on');
      button.setAttribute('aria-pressed', 'true');
      note.textContent = hint;
      audio.src = base + encodeURIComponent(sentence.id) + '.mp3';
      var playing = audio.play();
      if (playing && playing.catch) playing.catch(function () {});
    });
  });
}());
