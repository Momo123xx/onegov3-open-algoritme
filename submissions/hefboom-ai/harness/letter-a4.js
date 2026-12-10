// Harness-only presentation: lay the product letter out as A4 sheets (210 × 297 mm, 14 mm margins).
// It moves the letter's own nodes into sheets; it never rewrites text, facts, links or order.
// The same sheets are shown scaled in the preview and printed one per A4 page.
(() => {
  'use strict';
  // The script is inlined in the letter's head: wait until the letter itself is in the document.
  const deadline = performance.now() + 3000;
  const begin = () => {
    const source = document.querySelector('body > main');
    if (!source) return;
    // A letter inside a hidden pane cannot be measured: wait until it is shown.
    if (document.body.getBoundingClientRect().height === 0 && performance.now() < deadline) {
      setTimeout(begin, 100);
      return;
    }
    const root = document.documentElement;
    root.classList.add('a4-pending');

    const ATOMIC = new Set(['P', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'FIGURE', 'IMG', 'A', 'SPAN', 'LI', 'UL', 'TABLE', 'HR', 'BLOCKQUOTE']);
    const isHeading = (el) => /^H[1-6]$/.test(el.tagName);
    const isList = (el) => el.classList.contains('source-list');
    const splittable = (el) => !ATOMIC.has(el.tagName) && !isList(el) && el.children.length > 0;
    const pxPerMm = (() => {
      const probe = document.createElement('div');
      probe.style.cssText = 'position:absolute;visibility:hidden;width:100mm';
      document.body.append(probe);
      const px = probe.getBoundingClientRect().width / 100;
      probe.remove();
      return px;
    })();

    const holder = document.createElement('div');
    holder.className = 'a4-pages';
    document.body.append(holder); // sheets must be in the document to be measured
    const pages = [];
    let cur = null;
    let open = [];
    const seen = new Set();

    const makePage = () => {
      const sheet = document.createElement('div');
      sheet.className = 'a4-sheet';
      const page = document.createElement('div');
      page.className = 'a4-page';
      const body = document.createElement('div');
      body.className = 'a4-body';
      const content = document.createElement('main');
      content.className = 'a4-content';
      body.append(content);
      page.append(body);
      sheet.append(page);
      holder.append(sheet);
      const entry = { sheet, page, body, content, items: [] };
      pages.push(entry);
      return entry;
    };

    const contentBottom = () => cur.body.getBoundingClientRect().bottom;
    // Lowest edge of anything placed on the page (a grid column can be taller than the last child).
    const lastBottom = () => {
      let low = cur.content.getBoundingClientRect().bottom;
      for (const el of cur.content.querySelectorAll('*')) {
        const bottom = el.getBoundingClientRect().bottom;
        if (bottom > low) low = bottom;
      }
      return low;
    };
    const fits = () => lastBottom() <= contentBottom() + 0.5;

    const introParts = new WeakMap();
    const qrNodes = [];
    let qrPlaced = false;
    // The QR of a letter is placed beside the first text that stays on a page, not as an item of its own.
    const childrenOf = (node) => Array.from(node.children)
      .filter((child) => !(node.classList.contains('letter-intro') && child.classList.contains('qr')));
    const openShell = (node, parent) => {
      const cont = seen.has(node);
      seen.add(node);
      const shell = node.cloneNode(false);
      if (cont) shell.classList.add('a4-cont');
      if (node.classList.contains('letter-intro')) {
        // The QR stays beside the first part; a continuation uses the full width.
        let parts = introParts.get(node);
        if (!parts) {
          parts = { col: node.firstElementChild.cloneNode(false), qr: node.querySelector(':scope > .qr') };
          introParts.set(node, parts);
          if (parts.qr) qrNodes.push(parts.qr);
        }
        const col = parts.col.cloneNode(false);
        shell.append(col);
        parent.append(shell);
        return { node, shell, slot: col };
      }
      parent.append(shell);
      return { node, shell, slot: shell };
    };

    const pruneEmpty = () => {
      while (open.length) {
        const top = open[open.length - 1];
        if (top.slot.childElementCount === 0 && !top.shell.querySelector('.qr')) {
          top.shell.remove();
          open.pop();
        } else break;
      }
    };

    const isEmptyShell = (entry) => entry.slot.childElementCount === 0 && !entry.shell.querySelector('.qr');

    // Starts the next sheet. A heading never ends a page: it is handed back to move along with what follows.
    const startPage = () => {
      let carried = null;
      if (cur) {
        const last = cur.items.pop();
        if (last && isHeading(last.node)) {
          last.node.remove();
          carried = last;
        } else if (last) cur.items.push(last);
        pruneEmpty();
        if (cur.items.length === 0 && cur.content.childElementCount === 0) {
          cur.sheet.remove(); // the carried heading was all this page held
          pages.pop();
        }
      }
      cur = makePage();
      open = [];
      return carried;
    };

    const slotFor = (item) => {
      let k = 0;
      while (k < open.length && k < item.path.length && open[k].node === item.path[k]) k++;
      // Close the containers this item does not belong to; keep the ones that already hold content.
      for (let i = open.length - 1; i >= k; i--) {
        if (isEmptyShell(open[i])) open[i].shell.remove();
        open.pop();
      }
      let slot = k ? open[k - 1].slot : cur.content;
      for (let i = k; i < item.path.length; i++) {
        const entry = openShell(item.path[i], slot);
        open.push(entry);
        slot = entry.slot;
      }
      // The QR joins the first page that keeps text beside it, next to the first column.
      const intro = open[0];
      if (intro && intro.node === item.path[0] && item.path.length > 1 && !isHeading(item.node) && !qrPlaced) {
        const parts = introParts.get(intro.node);
        if (parts && parts.qr) {
          intro.shell.append(parts.qr);
          qrPlaced = true; // one QR in the letter: it stays on the page it joined
        }
      }
      return slot;
    };

    // A two-column list that is taller than the page: keep what fits in two columns, hand back the rest.
    const splitList = (list, slot) => {
      const available = contentBottom() - lastBottom();
      list.style.height = available + 'px';
      list.style.columnFill = 'auto';
      slot.append(list);
      const rows = Array.from(list.children);
      const lefts = [...new Set(rows.map((row) => Math.round(row.offsetLeft)))].sort((a, b) => a - b);
      if (lefts.length < 2) {
        list.remove();
        list.style.height = '';
        list.style.columnFill = '';
        return null;
      }
      const pitch = lefts[1] - lefts[0];
      const rest = list.cloneNode(false);
      rest.style.height = '';
      rest.style.columnFill = '';
      for (const row of rows) {
        if (row.offsetLeft >= lefts[0] + 2 * pitch - 1) {
          row.remove();
          rest.append(row);
        }
      }
      list.style.height = '';
      list.style.columnFill = '';
      return rest;
    };

    const textNodes = (el) => {
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      const nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      return nodes;
    };
    const cutText = (el, cut, keepBefore) => {
      let left = cut;
      for (const node of textNodes(el)) {
        const take = Math.min(left, node.data.length);
        if (keepBefore) node.data = node.data.slice(take);
        else node.data = node.data.slice(0, take);
        left -= take;
      }
      for (const node of Array.from(el.querySelectorAll('a, span, strong, em, b, i'))) {
        if (!node.textContent.trim() && !node.querySelector('img, br')) node.remove();
      }
    };

    // A block of text that is taller than the page: keep the lines that fit, hand back the rest.
    const splitText = (el, slot) => {
      slot.append(el);
      const nodes = textNodes(el);
      const flat = nodes.map((node) => node.data).join('');
      const bottom = contentBottom();
      const range = document.createRange();
      const endAt = (offset) => {
        let left = offset;
        for (const node of nodes) {
          if (left <= node.data.length) return [node, left];
          left -= node.data.length;
        }
        const last = nodes[nodes.length - 1];
        return [last, last.data.length];
      };
      const bottomAt = (offset) => {
        const [node, index] = endAt(offset);
        range.setStart(nodes[0], 0);
        range.setEnd(node, index);
        const rects = range.getClientRects();
        return rects.length ? rects[rects.length - 1].bottom : 0;
      };
      let low = 0, high = flat.length, best = 0;
      while (low <= high) {
        const mid = (low + high) >> 1;
        if (bottomAt(mid) <= bottom + 0.5) { best = mid; low = mid + 1; } else high = mid - 1;
      }
      if (best === 0) { el.remove(); return null; }
      // The text's own box is shorter than its line: step back word by word until the page really fits.
      let cut = best;
      for (let guard = 0; guard < 400 && cut > 0; guard++) {
        while (cut > 0 && !/\s/.test(flat[cut - 1])) cut--;
        if (cut === 0) break;
        const head = el.cloneNode(true);
        const rest = el.cloneNode(true);
        rest.removeAttribute('id');
        rest.removeAttribute('aria-labelledby');
        cutText(head, cut, false);
        cutText(rest, cut, true);
        el.remove();
        slot.append(head);
        if (fits()) return { rest: rest.textContent.trim() ? rest : null };
        head.remove();
        slot.append(el);
        cut = flat.lastIndexOf(' ', Math.max(0, cut - 2)) + 1;
      }
      el.remove();
      return null;
    };

    const queue = Array.from(source.children, (node) => ({ node, path: [] }));
    const paginate = () => {
      while (queue.length) {
        const item = queue.shift();
        const { node, path } = item;
        if (!cur) cur = makePage();
        if (node.classList.contains('letter-sources') && cur.items.length) {
          const carried = startPage();
          if (carried) queue.unshift(carried);
        }
        const slot = slotFor(item);
        slot.append(node);
        if (fits()) { cur.items.push(item); continue; }
        node.remove();
        // Nothing but a carried heading on this page counts as empty: a block taller than the rest may split.
        const roomy = cur.items.length === 0 || (cur.items.length === 1 && cur.items[0].carried);
        if (roomy) {
          // Taller than a whole page: split it.
          if (isList(node)) {
            const rest = splitList(node, slot);
            if (rest) queue.unshift({ node: rest, path });
            else slot.append(node); // nothing to hand back: keep it whole rather than loop
            cur.items.push(item);
            continue;
          }
          if (splittable(node)) {
            const entry = openShell(node, slot);
            open.push(entry);
            queue.unshift(...childrenOf(node).map((child) => ({ node: child, path: [...path, node] })));
            continue;
          }
          const split = splitText(node, slot);
          if (!split) slot.append(node); // a block that cannot be split further
          else if (split.rest) queue.unshift({ node: split.rest, path });
          cur.items.push(item);
          continue;
        }
        if (cur.items.length === 1 && cur.items[0].carried && isList(node)) {
          // A carried heading plus a list that does not fit under it: split the list here.
          const rest = splitList(node, slot);
          if (rest) { cur.items.push(item); queue.unshift({ node: rest, path }); continue; }
        }
        if (splittable(node)) {
          const entry = openShell(node, slot);
          open.push(entry);
          queue.unshift(...childrenOf(node).map((child) => ({ node: child, path: [...path, node] })));
          continue;
        }
        const carried = startPage();
        queue.unshift(item);
        if (carried) {
          carried.carried = true;
          queue.unshift(carried);
        }
      }
      pruneEmpty();
      // Safety net: a letter whose QR never found text to stand beside still shows it.
      const orphan = qrNodes.find((qr) => !qr.isConnected);
      if (orphan) (document.querySelector('.letter-intro') || pages[0].content).append(orphan);
    };

    const fit = () => {
      const width = root.clientWidth - 32;
      const scale = Math.min(1.6, Math.max(0.2, width / (210 * pxPerMm)));
      root.style.setProperty('--a4-scale', String(scale));
    };

    const run = () => {
      try {
        paginate();
        source.remove();
        pages.forEach((entry, index) => {
          const label = `Pagina ${index + 1} van ${pages.length}`;
          entry.sheet.setAttribute('role', 'group');
          entry.sheet.setAttribute('aria-label', label);
          const meta = document.createElement('p');
          meta.className = 'a4-meta';
          meta.textContent = label;
          holder.insertBefore(meta, entry.sheet.nextSibling);
        });
        root.style.setProperty('--a4-pages', String(pages.length));
        fit();
        window.addEventListener('resize', fit);
        root.classList.add('a4-ready');
      } finally {
        root.classList.remove('a4-pending');
      }
    };

    // Paging needs the sheet stylesheet, the fonts and the QR image in place: measure only once they are.
    const images = Array.from(document.images);
    const imagesLoaded = Promise.all(images.map((img) => img.complete ? null : new Promise((done) => {
      img.addEventListener('load', done, { once: true });
      img.addEventListener('error', done, { once: true });
    })));
    const styleReady = () => new Promise((done) => {
      const expected = 269 * pxPerMm;
      const probe = document.createElement('div');
      probe.className = 'a4-body';
      probe.style.cssText = 'position:absolute;visibility:hidden;left:-9999px;top:0';
      document.body.append(probe);
      const started = performance.now();
      const check = () => {
        const height = probe.getBoundingClientRect().height;
        if (Math.abs(height - expected) < 2 || performance.now() - started > 3000) {
          probe.remove();
          done();
        } else setTimeout(check, 30);
      };
      check();
    });
    const fontsReady = document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve();
    Promise.race([
      Promise.all([imagesLoaded, styleReady(), fontsReady]),
      new Promise((done) => setTimeout(done, 4000)),
    ]).then(run);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', begin, { once: true });
  else begin();
})();
