/* Offline FCKeditor-style Inbuilt Rich Text Editor for HAU ERP */
(function (window, document) {
  'use strict';

  const REGISTRY = new Map();

  function createEl(tag, cls, html) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (html !== undefined) el.innerHTML = html;
    return el;
  }

  function buildEditor(ta) {
    if (!ta || ta.dataset.hrtInit === '1') return;
    ta.dataset.hrtInit = '1';
    const height = parseInt(ta.dataset.height || '260', 10);

    const wrap = createEl('div', 'hrt-wrap');
    const toolbar = createEl('div', 'hrt-toolbar');
    const row1 = createEl('div', 'hrt-row');
    const row2 = createEl('div', 'hrt-row');
    const row3 = createEl('div', 'hrt-row');

    const editor = createEl('div', 'hrt-editor');
    editor.contentEditable = 'true';
    editor.style.minHeight = height + 'px';
    editor.style.maxHeight = Math.max(height + 200, 520) + 'px';
    editor.innerHTML = ta.value || '';

    const source = createEl('textarea', 'hrt-source');
    source.style.height = height + 'px';
    source.value = ta.value || '';

    const status = createEl('div', 'hrt-status', '<span>WYSIWYG Mode</span><span class="hrt-wc">0 chars</span>');
    const wcSpan = status.querySelector('.hrt-wc');

    let isSource = false;

    function syncToTextarea() {
      const val = isSource ? source.value : editor.innerHTML;
      ta.value = val;
      const plain = (isSource ? source.value.replace(/<[^>]+>/g, '') : (editor.textContent || '')).trim();
      wcSpan.textContent = plain.length + ' chars';
    }

    function setValue(html) {
      const val = html || '';
      ta.value = val;
      editor.innerHTML = val;
      source.value = val;
      syncToTextarea();
    }

    function exec(cmd, val) {
      if (isSource) return;
      editor.focus();
      document.execCommand(cmd, false, val === undefined ? null : val);
      syncToTextarea();
    }

    function addBtn(row, label, title, onClick) {
      const b = createEl('button', 'hrt-btn', label);
      b.type = 'button';
      b.title = title;
      b.addEventListener('mousedown', e => e.preventDefault());
      b.addEventListener('click', () => onClick(b));
      row.appendChild(b);
      return b;
    }

    function addSep(row) {
      row.appendChild(createEl('span', 'hrt-sep'));
    }

    // --- Row 1: Source, Preview, Print, Clipboard, Undo/Redo, Clear ---
    const srcBtn = addBtn(row1, '&lt;/&gt; Source', 'Toggle HTML Source', () => {
      isSource = !isSource;
      if (isSource) {
        source.value = editor.innerHTML;
        editor.style.display = 'none';
        source.style.display = 'block';
        srcBtn.classList.add('active');
        status.firstChild.textContent = 'HTML Source Mode';
      } else {
        editor.innerHTML = source.value;
        source.style.display = 'none';
        editor.style.display = 'block';
        srcBtn.classList.remove('active');
        status.firstChild.textContent = 'WYSIWYG Mode';
      }
      syncToTextarea();
    });
    addBtn(row1, 'Preview', 'Preview Document', () => {
      syncToTextarea();
      const w = window.open('', '_blank', 'width=850,height=650');
      if (w) {
        w.document.write('<!doctype html><html><head><title>Preview</title><style>body{font-family:Arial,sans-serif;padding:20px;line-height:1.5;}table{border-collapse:collapse;width:100%;}td,th{border:1px solid #444;padding:5px;}</style></head><body>' + ta.value + '</body></html>');
        w.document.close();
      }
    });
    addBtn(row1, '&#128424; Print', 'Print Editor Content', () => {
      syncToTextarea();
      const w = window.open('', '_blank', 'width=850,height=650');
      if (w) {
        w.document.write('<!doctype html><html><head><title>Print</title><style>body{font-family:Arial,sans-serif;padding:20px;line-height:1.5;}table{border-collapse:collapse;width:100%;}td,th{border:1px solid #444;padding:5px;}</style></head><body>' + ta.value + '</body></html>');
        w.document.close();
        w.print();
      }
    });
    addSep(row1);
    addBtn(row1, 'Cut', 'Cut', () => exec('cut'));
    addBtn(row1, 'Copy', 'Copy', () => exec('copy'));
    addBtn(row1, 'Undo', 'Undo', () => exec('undo'));
    addBtn(row1, 'Redo', 'Redo', () => exec('redo'));
    addSep(row1);
    addBtn(row1, 'Select All', 'Select All', () => exec('selectAll'));
    addBtn(row1, 'Clear Format', 'Remove Formatting', () => exec('removeFormat'));
    addSep(row1);
    addBtn(row1, '&#x26F6; Maximize', 'Maximize / Restore Editor', b => {
      wrap.classList.toggle('hrt-maximized');
      b.classList.toggle('active');
    });

    // --- Row 2: Text formatting, Lists, Indent, Align, Link, Table, HR, Symbols ---
    addBtn(row2, '<b>B</b>', 'Bold', () => exec('bold'));
    addBtn(row2, '<i>I</i>', 'Italic', () => exec('italic'));
    addBtn(row2, '<u>U</u>', 'Underline', () => exec('underline'));
    addBtn(row2, '<s>S</s>', 'Strike Through', () => exec('strikeThrough'));
    addBtn(row2, 'X<sub>2</sub>', 'Subscript', () => exec('subscript'));
    addBtn(row2, 'X<sup>2</sup>', 'Superscript', () => exec('superscript'));
    addSep(row2);
    addBtn(row2, '1. List', 'Insert/Remove Numbered List', () => exec('insertOrderedList'));
    addBtn(row2, '&bull; List', 'Insert/Remove Bulleted List', () => exec('insertUnorderedList'));
    addBtn(row2, '&larr; Outdent', 'Decrease Indent', () => exec('outdent'));
    addBtn(row2, '&rarr; Indent', 'Increase Indent', () => exec('indent'));
    addSep(row2);
    addBtn(row2, 'Left', 'Align Left', () => exec('justifyLeft'));
    addBtn(row2, 'Center', 'Center Align', () => exec('justifyCenter'));
    addBtn(row2, 'Right', 'Align Right', () => exec('justifyRight'));
    addBtn(row2, 'Justify', 'Block Justify', () => exec('justifyFull'));
    addSep(row2);
    addBtn(row2, 'Link', 'Insert Link', () => {
      const url = prompt('Enter URL (e.g. https://hau.ac.in):', 'https://');
      if (url) exec('createLink', url);
    });
    addBtn(row2, 'Unlink', 'Remove Link', () => exec('unlink'));
    addBtn(row2, 'Table', 'Insert Table', () => {
      const r = parseInt(prompt('Number of rows:', '3'), 10);
      const c = parseInt(prompt('Number of columns:', '4'), 10);
      if (r > 0 && c > 0 && r <= 30 && c <= 15) {
        let html = '<table border="1" cellpadding="4" cellspacing="0" style="border-collapse:collapse;width:100%;">';
        for (let i = 0; i < r; i++) {
          html += '<tr>';
          for (let j = 0; j < c; j++) {
            html += i === 0 ? '<th>Header ' + (j + 1) + '</th>' : '<td>&nbsp;</td>';
          }
          html += '</tr>';
        }
        html += '</table><p>&nbsp;</p>';
        exec('insertHTML', html);
      }
    });
    addBtn(row2, 'HR', 'Insert Horizontal Line', () => exec('insertHorizontalRule'));

    // --- Row 3: Format, Font, Size, Text Color, BG Color, Special Symbols ---
    const fmtSel = createEl('select', 'hrt-select');
    fmtSel.title = 'Paragraph Format';
    [['', 'Format'], ['P', 'Normal'], ['H1', 'Heading 1'], ['H2', 'Heading 2'], ['H3', 'Heading 3'], ['H4', 'Heading 4'], ['PRE', 'Formatted']].forEach(([v, t]) => {
      const o = document.createElement('option'); o.value = v; o.textContent = t; fmtSel.appendChild(o);
    });
    fmtSel.onchange = () => { if (fmtSel.value) exec('formatBlock', '<' + fmtSel.value + '>'); fmtSel.selectedIndex = 0; };
    row3.appendChild(fmtSel);

    const fontSel = createEl('select', 'hrt-select');
    fontSel.title = 'Font Name';
    [['', 'Font'], ['Arial', 'Arial'], ['Times New Roman', 'Times New Roman'], ['Calibri', 'Calibri'], ['Tahoma', 'Tahoma'], ['Verdana', 'Verdana'], ['Georgia', 'Georgia'], ['Courier New', 'Courier New']].forEach(([v, t]) => {
      const o = document.createElement('option'); o.value = v; o.textContent = t; fontSel.appendChild(o);
    });
    fontSel.onchange = () => { if (fontSel.value) exec('fontName', fontSel.value); fontSel.selectedIndex = 0; };
    row3.appendChild(fontSel);

    const sizeSel = createEl('select', 'hrt-select');
    sizeSel.title = 'Font Size';
    [['', 'Size'], ['1', '8pt'], ['2', '10pt'], ['3', '12pt'], ['4', '14pt'], ['5', '18pt'], ['6', '24pt'], ['7', '36pt']].forEach(([v, t]) => {
      const o = document.createElement('option'); o.value = v; o.textContent = t; sizeSel.appendChild(o);
    });
    sizeSel.onchange = () => { if (sizeSel.value) exec('fontSize', sizeSel.value); sizeSel.selectedIndex = 0; };
    row3.appendChild(sizeSel);

    addSep(row3);
    const fgLbl = createEl('label', 'hrt-color-lbl', '<b>A</b><input type="color" value="#000000" title="Text Color">');
    fgLbl.querySelector('input').onchange = e => exec('foreColor', e.target.value);
    row3.appendChild(fgLbl);

    const bgLbl = createEl('label', 'hrt-color-lbl', 'BG<input type="color" value="#ffff00" title="Background Color">');
    bgLbl.querySelector('input').onchange = e => exec('hiliteColor', e.target.value);
    row3.appendChild(bgLbl);

    addSep(row3);
    const symSel = createEl('select', 'hrt-select');
    symSel.title = 'Insert Special Character';
    ['\u03A9 Symbol', '\u00B0', '\u00B1', '\u00D7', '\u00F7', '\u2264', '\u2265', '\u03B1', '\u03B2', '\u03B3', '\u03BC', '\u20B9', '\u00A9', '\u00AE'].forEach((s, i) => {
      const o = document.createElement('option'); o.value = i === 0 ? '' : s; o.textContent = s; symSel.appendChild(o);
    });
    symSel.onchange = () => { if (symSel.value) exec('insertText', symSel.value); symSel.selectedIndex = 0; };
    row3.appendChild(symSel);

    toolbar.appendChild(row1);
    toolbar.appendChild(row2);
    toolbar.appendChild(row3);
    wrap.appendChild(toolbar);
    wrap.appendChild(editor);
    wrap.appendChild(source);
    wrap.appendChild(status);

    ta.style.display = 'none';
    ta.parentNode.insertBefore(wrap, ta.nextSibling);

    editor.addEventListener('input', syncToTextarea);
    editor.addEventListener('blur', syncToTextarea);
    source.addEventListener('input', syncToTextarea);
    if (ta.form) {
      ta.form.addEventListener('submit', syncToTextarea);
      ta.form.addEventListener('reset', () => setTimeout(() => setValue(''), 10));
    }

    syncToTextarea();
    const api = { setValue, sync: syncToTextarea, editor, source };
    if (ta.id) REGISTRY.set(ta.id, api);
  }

  window.HauRichText = {
    initAll: function () {
      document.querySelectorAll('textarea.hau-richtext').forEach(buildEditor);
    },
    setValue: function (id, html) {
      const api = REGISTRY.get(id);
      if (api) api.setValue(html);
      else {
        const el = document.getElementById(id);
        if (el) el.value = html || '';
      }
    },
    resetAll: function () {
      REGISTRY.forEach(api => api.setValue(''));
    }
  };

  document.addEventListener('DOMContentLoaded', function () {
    window.HauRichText.initAll();
  });
})(window, document);
