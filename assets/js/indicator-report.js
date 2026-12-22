/*
 * Indikatorenbericht: Auswahl von Indikatoren und Zusammenfügen der vorab
 * erzeugten Indikatorenblätter (public/indikatorenbericht/<lang>/) zu einem PDF
 * mit Deckblatt, Inhaltsverzeichnis und fortlaufenden Seitenzahlen.
 *
 * Benötigt pdf-lib (window.PDFLib) und @pdf-lib/fontkit (window.fontkit).
 */
(function (root) {
  'use strict';

  // Seitengeometrie der Indikatorenblätter (A4, in pt) – passend zu
  // scripts/indicator_report/templates/style.css
  var PAGE = { width: 595.28, height: 841.89, left: 70.866, right: 524.41 };
  var FOOTER = { baseline: 50.18, size: 10.5 };

  function hexToRgb(rgb, hex) {
    var n = parseInt(hex.replace('#', ''), 16);
    return rgb(((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255);
  }

  function wrap(text, font, size, width) {
    var words = String(text).split(/\s+/), lines = [], line = '';
    words.forEach(function (w) {
      var test = line ? line + ' ' + w : w;
      if (font.widthOfTextAtSize(test, size) > width && line) { lines.push(line); line = w; }
      else { line = test; }
    });
    if (line) lines.push(line);
    return lines;
  }

  /**
   * Fügt den Bericht zusammen.
   * opts: { PDFLib, fontkit, index, selected: [ids], fetchBytes(path) -> Promise<Uint8Array>,
   *         fonts: {regular: bytes, bold: bytes}, onProgress(done, total) }
   * Rückgabe: Promise<Uint8Array>
   */
  async function assembleReport(opts) {
    var L = opts.PDFLib, rgb = L.rgb, index = opts.index;
    var doc = await L.PDFDocument.create();
    doc.registerFontkit(opts.fontkit);
    var regular = await doc.embedFont(opts.fonts.regular, { subset: true });
    var bold = await doc.embedFont(opts.fonts.bold, { subset: true });
    var black = rgb(0, 0, 0);

    var selected = index.indicators.filter(function (i) {
      return i.available !== false && opts.selected.indexOf(i.id) >= 0;
    });
    var front = index.front || [];
    var total = selected.length + front.length + 1, done = 0;
    var progress = function () { if (opts.onProgress) opts.onProgress(++done, total); };

    // 1) Deckblatt
    var coverSrc = await L.PDFDocument.load(await opts.fetchBytes(index.cover));
    (await doc.copyPages(coverSrc, coverSrc.getPageIndices())).forEach(function (p) { doc.addPage(p); });
    var noNumber = doc.getPageCount();   // Deckblatt ohne Seitenzahl
    progress();

    // Textseiten (Impressum, Hinweise …); stehen vor dem Inhaltsverzeichnis
    var frontStart = {};
    for (var f = 0; f < front.length; f++) {
      var fsrc = await L.PDFDocument.load(await opts.fetchBytes(front[f].file));
      frontStart[front[f].id] = doc.getPageCount() + 1;
      var fpages = await doc.copyPages(fsrc, fsrc.getPageIndices());
      fpages.forEach(function (p) { doc.addPage(p); });
      if (!front[f].page_number && doc.getPageCount() - fpages.length === noNumber) noNumber = doc.getPageCount();
      front[f]._first = fpages[0];
      progress();
    }

    // 2) Inhaltsverzeichnis setzen (zuerst nur Zeilen und Umbrüche, Seitenzahlen später)
    var goals = {};
    index.goals.forEach(function (g) { goals[g.goal] = g; });
    var codeWidth = 62, numWidth = 30, size = 11, lead = 15;
    var textWidth = PAGE.right - PAGE.left - codeWidth - numWidth;
    var top = PAGE.height - 102, bottom = 90;
    var tocPages = [[]], y = top - 40, lastGoal = null;
    front.forEach(function (fr) {
      if (!fr.toc) return;
      var lines = wrap(fr.title, regular, size, textWidth + codeWidth);
      tocPages[0].push({ type: 'front', y: y, front: fr, lines: lines });
      y -= lines.length * lead + 4;
    });
    if (tocPages[0].length) y -= 6;
    selected.forEach(function (ind) {
      var lines = wrap(ind.name, regular, size, textWidth);
      var need = lines.length * lead + 4 + (ind.goal !== lastGoal ? 34 : 0);
      if (y - need < bottom) { tocPages.push([]); y = top; }
      var page = tocPages[tocPages.length - 1];
      if (ind.goal !== lastGoal) {
        y -= 14;
        page.push({ type: 'goal', y: y, goal: ind.goal });
        y -= 20;
        lastGoal = ind.goal;
      }
      page.push({ type: 'ind', y: y, ind: ind, lines: lines });
      y -= lines.length * lead + 4;
    });

    // 3) Seitenzahlen ermitteln: Deckblatt = Seite 1
    var coverPages = doc.getPageCount();
    var pageNo = coverPages + tocPages.length + 1;
    var startPage = {};
    selected.forEach(function (ind) { startPage[ind.id] = pageNo; pageNo += ind.pages; });

    var tocPdfPages = [];
    tocPages.forEach(function (items, i) {
      var p = doc.addPage([PAGE.width, PAGE.height]);
      tocPdfPages.push(p);
      if (i === 0) {
        p.drawText(index.toc_title, { x: PAGE.left, y: top + 8, size: 20, font: bold, color: black });
      }
      items.forEach(function (it) {
        if (it.type === 'front') {
          it.lines.forEach(function (line, k) {
            p.drawText(line, { x: PAGE.left, y: it.y - k * lead, size: size, font: bold, color: black });
          });
          var fnum = String(frontStart[it.front.id]);
          var fy = it.y - (it.lines.length - 1) * lead;
          p.drawText(fnum, { x: PAGE.right - regular.widthOfTextAtSize(fnum, size), y: fy, size: size,
                             font: regular, color: black });
          it.linkRect = [PAGE.left, fy - 3, PAGE.right, it.y + size];
          it.target = it.front._first;
        } else if (it.type === 'goal') {
          var g = goals[it.goal];
          // Zielnummer in der Code-Spalte, Zielname bündig mit den Indikatornamen
          var gColor = hexToRgb(rgb, g.color);
          p.drawText(String(it.goal), { x: PAGE.left, y: it.y, size: 12, font: bold, color: gColor });
          p.drawText(g.title, { x: PAGE.left + codeWidth, y: it.y, size: 12, font: bold, color: gColor });
        } else {
          p.drawText(it.ind.display, { x: PAGE.left, y: it.y, size: size, font: bold, color: black });
          it.lines.forEach(function (line, k) {
            p.drawText(line, { x: PAGE.left + codeWidth, y: it.y - k * lead, size: size, font: regular, color: black });
          });
          var num = String(startPage[it.ind.id]);
          var ly = it.y - (it.lines.length - 1) * lead;
          p.drawText(num, { x: PAGE.right - regular.widthOfTextAtSize(num, size), y: ly, size: size,
                            font: regular, color: black });
          it.linkRect = [PAGE.left, ly - 3, PAGE.right, it.y + size];
        }
      });
      p.drawText(index.footer, { x: PAGE.left, y: FOOTER.baseline, size: FOOTER.size, font: regular, color: black });
    });

    // 4) Indikatorenblätter anhängen
    var firstPageOf = {};
    for (var i = 0; i < selected.length; i++) {
      var ind = selected[i];
      var src = await L.PDFDocument.load(await opts.fetchBytes(ind.file));
      var pages = await doc.copyPages(src, src.getPageIndices());
      pages.forEach(function (p, k) {
        doc.addPage(p);
        if (k === 0) firstPageOf[ind.id] = p;
      });
      progress();
    }

    // 5) Seitenzahlen rechts unten (ab Inhaltsverzeichnis, Deckblatt ohne Zahl)
    doc.getPages().forEach(function (p, i) {
      if (i < noNumber) return;
      var num = String(i + 1);
      p.drawText(num, { x: PAGE.right - regular.widthOfTextAtSize(num, FOOTER.size), y: FOOTER.baseline,
                        size: FOOTER.size, font: regular, color: black });
    });

    // 6) Verweise im Inhaltsverzeichnis anklickbar machen
    tocPages.forEach(function (items, i) {
      var p = tocPdfPages[i], annots = [];
      items.forEach(function (it) {
        if (it.type !== 'ind' && it.type !== 'front') return;
        var target = it.type === 'ind' ? firstPageOf[it.ind.id] : it.target;
        annots.push(doc.context.register(doc.context.obj({
          Type: 'Annot', Subtype: 'Link', Border: [0, 0, 0],
          Rect: it.linkRect,
          Dest: [target.ref, 'XYZ', null, null, null]
        })));
      });
      if (annots.length) p.node.set(L.PDFName.of('Annots'), doc.context.obj(annots));
    });

    doc.setTitle(index.toc_title === 'Inhalt' ? 'Indikatorenbericht ' + index.year : 'Indicator Report ' + index.year);
    doc.setLanguage(index.language);
    doc.setProducer('dns-indikatoren.de');
    return doc.save();
  }

  // ------------------------------------------------------------ Auswahlseite

  function el(tag, attrs, children) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') e.textContent = attrs[k];
      else if (k === 'class') e.className = attrs[k];
      else e.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) e.appendChild(c); });
    return e;
  }

  async function init(container, cfg) {
    var T = cfg.texts;
    var base = cfg.baseUrl.replace(/\/$/, '');
    var dataUrl = base + '/public/indikatorenbericht/' + cfg.lang + '/';
    var fetchBytes = function (path) {
      var url = /^(https?:)?\//.test(path) ? path : dataUrl + path;
      return fetch(url).then(function (r) {
        if (!r.ok) throw new Error(url + ': ' + r.status);
        return r.arrayBuffer();
      }).then(function (b) { return new Uint8Array(b); });
    };

    var index;
    try {
      index = await fetch(dataUrl + 'index.json').then(function (r) { return r.json(); });
    } catch (e) {
      container.textContent = T.loadError;
      return;
    }

    var form = el('form', { class: 'ir-form', id: 'ir-form' });
    var status = el('p', { class: 'ir-status', role: 'status', 'aria-live': 'polite' });
    var allBox = el('input', { type: 'checkbox', id: 'ir-all' });
    var allLabel = el('label', { class: 'ir-all', for: 'ir-all' }, [allBox, document.createTextNode(' ' + T.selectAll)]);
    var btnBuild = el('button', { type: 'submit', form: 'ir-form', class: 'btn btn-primary ir-build', text: T.build });
    var count = el('span', { class: 'ir-count' });

    var boxes = [];
    index.goals.forEach(function (g) {
      var inds = index.indicators.filter(function (i) { return i.goal === g.goal; });
      var goalBox = el('input', { type: 'checkbox', id: 'ir-goal-' + g.goal });
      var list = el('ul', { class: 'ir-list' });
      var section = null;
      inds.forEach(function (ind) {
        if (ind.section !== section) {
          section = ind.section;
          list.appendChild(el('li', { class: 'ir-section', text: ind.section + ' – ' + ind.postulate }));
        }
        var available = ind.available !== false;
        var cb = el('input', { type: 'checkbox', id: 'ir-' + ind.id, value: ind.id, 'data-goal': g.goal });
        if (available) boxes.push(cb);
        else cb.disabled = true;
        list.appendChild(el('li', available ? { class: 'ir-item' } :
                            { class: 'ir-item ir-disabled', title: T.notAvailable }, [
          cb, el('label', { for: 'ir-' + ind.id }, [
            el('span', { class: 'ir-code', text: ind.display }), el('span', { class: 'ir-name', text: ind.name })
          ])
        ]));
      });
      if (!inds.some(function (i) { return i.available !== false; })) goalBox.disabled = true;
      goalBox.addEventListener('change', function () {
        boxes.forEach(function (b) { if (+b.dataset.goal === g.goal) b.checked = goalBox.checked; });
        update();
      });
      form.appendChild(el('fieldset', { class: 'ir-goal', style: '--goal:' + g.color }, [
        el('legend', {}, [
          el('img', { src: base + '/' + g.icon, alt: '', class: 'ir-goal-icon' }),
          goalBox,
          el('label', { for: 'ir-goal-' + g.goal, text: g.goal + ' ' + g.title })
        ]),
        list
      ]));
    });

    function selectedIds() {
      return boxes.filter(function (b) { return b.checked; }).map(function (b) { return b.value; });
    }
    function update() {
      index.goals.forEach(function (g) {
        var gb = boxes.filter(function (b) { return +b.dataset.goal === g.goal; });
        var n = gb.filter(function (b) { return b.checked; }).length;
        var box = document.getElementById('ir-goal-' + g.goal);
        box.checked = gb.length > 0 && n === gb.length;
        box.indeterminate = n > 0 && n < gb.length;
      });
      var n = selectedIds().length;
      allBox.checked = n === boxes.length;
      allBox.indeterminate = n > 0 && n < boxes.length;
      count.textContent = T.count.replace('{n}', n);
      btnBuild.disabled = n === 0;
    }
    boxes.forEach(function (b) { b.addEventListener('change', update); });
    allBox.addEventListener('change', function () {
      var on = allBox.checked;
      boxes.forEach(function (b) { b.checked = on; });
      update();
    });

    form.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      var ids = selectedIds();
      if (!ids.length) return;
      btnBuild.disabled = true;
      status.textContent = T.working;
      try {
        var fonts = {
          regular: await fetchBytes(base + '/assets/fonts/FiraSans-Regular-report.ttf'),
          bold: await fetchBytes(base + '/assets/fonts/FiraSans-Bold-report.ttf')
        };
        var bytes = await assembleReport({
          PDFLib: root.PDFLib, fontkit: root.fontkit, index: index, selected: ids,
          fetchBytes: fetchBytes, fonts: fonts,
          onProgress: function (d, t) { status.textContent = T.progress.replace('{d}', d).replace('{t}', t); }
        });
        var blob = new Blob([bytes], { type: 'application/pdf' });
        var a = el('a', { href: URL.createObjectURL(blob), download: T.filename.replace('{year}', index.year) });
        document.body.appendChild(a); a.click(); a.remove();
        status.textContent = T.done;
      } catch (e) {
        console.error(e);
        status.textContent = T.error;
      }
      update();
    });

    var toolbar = el('div', { class: 'ir-toolbar' }, [allLabel, count, btnBuild]);
    container.innerHTML = '';
    container.appendChild(toolbar);
    container.appendChild(status);
    container.appendChild(form);
    update();
  }

  var api = { assembleReport: assembleReport, init: init };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.IndicatorReport = api;
})(typeof window !== 'undefined' ? window : this);
