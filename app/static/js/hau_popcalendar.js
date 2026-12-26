/* ============================================================================
 * CCS HAU ERP — Live PopCalendar-Exact Date Picker Engine
 * Clean, zero-dependency, MIT-safe replacement for live PopCalendarXP 9.7.290.
 *
 * Features:
 *  - Identical live PopCalendarXP visual design (Mo Tu We Th Fr Sa Su,
 *    sky-blue Sat/Sun columns, Month & Year 1850-2080 dropdowns, < > arrows,
 *    #DB5141 selected box, white Today cell, clickable "Today : Mon D, YYYY").
 *  - Full drop-in compatibility with window.flatpickr(el, opts) and el._flatpickr
 *    (.open, .close, .clear, .setDate, .destroy, .altInput, .selectedDates)
 *    across all 130+ templates without breaking existing form submissions.
 *  - Smart fixed viewport positioning (never clipped by scroll containers/modals).
 * ============================================================================ */
(function (global) {
    'use strict';

    var MONTHS_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    var DOW_LABELS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']; // Monday-first matching live giFirstDOW = 1
    var MIN_YEAR = 1850;
    var MAX_YEAR = 2080;

    var activePopup = null;
    var activeInst = null;
    var globalBound = false;

    function pad2(n) {
        return n < 10 ? '0' + n : String(n);
    }

    function makeDate(y, m0, d) {
        var dt = new Date(y, m0, d, 12, 0, 0, 0);
        if (isNaN(dt.getTime())) return null;
        if (dt.getFullYear() !== y || dt.getMonth() !== m0 || dt.getDate() !== d) return null;
        return dt;
    }

    function sameDay(a, b) {
        return !!(a && b &&
            a.getFullYear() === b.getFullYear() &&
            a.getMonth() === b.getMonth() &&
            a.getDate() === b.getDate());
    }

    function parseDateVal(val) {
        if (val == null || val === '') return null;
        if (val instanceof Date) {
            return isNaN(val.getTime()) ? null : makeDate(val.getFullYear(), val.getMonth(), val.getDate());
        }
        var s = String(val).trim();
        if (!s) return null;
        if (s.toLowerCase() === 'today') {
            var now = new Date();
            return makeDate(now.getFullYear(), now.getMonth(), now.getDate());
        }
        // YYYY-MM-DD (optionally with time)
        var mIso = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(s);
        if (mIso) {
            return makeDate(parseInt(mIso[1], 10), parseInt(mIso[2], 10) - 1, parseInt(mIso[3], 10));
        }
        // DD/MM/YYYY or DD-MM-YYYY
        var mDmy = /^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{4})$/.exec(s);
        if (mDmy) {
            return makeDate(parseInt(mDmy[3], 10), parseInt(mDmy[2], 10) - 1, parseInt(mDmy[1], 10));
        }
        // Fallback: native parse
        var d2 = new Date(s);
        if (!isNaN(d2.getTime())) {
            return makeDate(d2.getFullYear(), d2.getMonth(), d2.getDate());
        }
        return null;
    }

    function formatDate(dt, fmt) {
        if (!dt) return '';
        var y = dt.getFullYear();
        var m = dt.getMonth() + 1;
        var d = dt.getDate();
        var f = fmt || 'd/m/Y';
        if (f === 'Y-m-d') return y + '-' + pad2(m) + '-' + pad2(d);
        if (f === 'd/m/Y') return pad2(d) + '/' + pad2(m) + '/' + y;
        if (f === 'd-m-Y') return pad2(d) + '-' + pad2(m) + '-' + y;
        if (f === 'm/d/Y') return pad2(m) + '/' + pad2(d) + '/' + y;
        return f
            .replace(/Y/g, String(y))
            .replace(/y/g, String(y).slice(-2))
            .replace(/m/g, pad2(m))
            .replace(/n/g, String(m))
            .replace(/d/g, pad2(d))
            .replace(/j/g, String(d))
            .replace(/M/g, MONTHS_SHORT[dt.getMonth()]);
    }

    function dispatchChange(el) {
        if (!el) return;
        try {
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
        } catch (e) {
            var ev = document.createEvent('Event');
            ev.initEvent('change', true, true);
            el.dispatchEvent(ev);
        }
    }

    function ensurePopupEl() {
        if (activePopup) return activePopup;
        var wrap = document.createElement('div');
        wrap.className = 'hau-popcal';
        wrap.id = 'hauPopCalendar';
        wrap.setAttribute('role', 'dialog');
        wrap.setAttribute('aria-label', 'Date Picker');

        var yearOpts = '';
        for (var y = MIN_YEAR; y <= MAX_YEAR; y++) {
            yearOpts += '<option value="' + y + '">' + y + '</option>';
        }
        var monOpts = '';
        for (var m = 0; m < 12; m++) {
            monOpts += '<option value="' + m + '">' + MONTHS_SHORT[m] + '</option>';
        }
        var dowHeaders = DOW_LABELS.map(function (lbl) {
            return '<th>' + lbl + '</th>';
        }).join('');

        wrap.innerHTML =
            '<table class="hau-popcal-outer" cellspacing="0" cellpadding="0"><tbody>' +
              '<tr><td class="hau-popcal-top">' +
                '<div class="hau-popcal-top-inner">' +
                  '<button type="button" class="hau-popcal-nav" data-nav="-1" title="Previous Month">&lt;</button>' +
                  '<select class="hau-popcal-select hau-popcal-mon" aria-label="Month">' + monOpts + '</select>' +
                  '<select class="hau-popcal-select hau-popcal-yr" aria-label="Year">' + yearOpts + '</select>' +
                  '<button type="button" class="hau-popcal-nav" data-nav="1" title="Next Month">&gt;</button>' +
                '</div>' +
              '</td></tr>' +
              '<tr><td class="hau-popcal-mid">' +
                '<div class="hau-popcal-inner">' +
                  '<table class="hau-popcal-grid" cellspacing="1" cellpadding="0">' +
                    '<thead><tr>' + dowHeaders + '</tr></thead>' +
                    '<tbody class="hau-popcal-days"></tbody>' +
                  '</table>' +
                '</div>' +
              '</td></tr>' +
              '<tr><td class="hau-popcal-bottom">' +
                '<a href="javascript:void(0)" class="hau-popcal-today-link"></a>' +
              '</td></tr>' +
            '</tbody></table>';

        document.body.appendChild(wrap);

        // Prevent blur/outside-close when interacting with calendar controls
        wrap.addEventListener('mousedown', function (e) {
            if (e.target && e.target.tagName !== 'SELECT' && e.target.tagName !== 'OPTION') {
                e.preventDefault();
            }
        });

        var prevBtn = wrap.querySelector('[data-nav="-1"]');
        var nextBtn = wrap.querySelector('[data-nav="1"]');
        var monSel = wrap.querySelector('.hau-popcal-mon');
        var yrSel = wrap.querySelector('.hau-popcal-yr');
        var daysBody = wrap.querySelector('.hau-popcal-days');
        var todayLink = wrap.querySelector('.hau-popcal-today-link');

        prevBtn.addEventListener('click', function (e) {
            e.preventDefault();
            if (!activeInst) return;
            activeInst._shiftMonth(-1);
        });
        nextBtn.addEventListener('click', function (e) {
            e.preventDefault();
            if (!activeInst) return;
            activeInst._shiftMonth(1);
        });
        monSel.addEventListener('change', function () {
            if (!activeInst) return;
            activeInst._viewMonth = parseInt(monSel.value, 10);
            activeInst._render();
        });
        yrSel.addEventListener('change', function () {
            if (!activeInst) return;
            activeInst._viewYear = parseInt(yrSel.value, 10);
            activeInst._render();
        });
        daysBody.addEventListener('click', function (e) {
            var td = e.target.closest('td[data-iso]');
            if (!td || td.classList.contains('hau-disabled') || !activeInst) return;
            e.preventDefault();
            var dt = parseDateVal(td.getAttribute('data-iso'));
            if (dt) {
                activeInst.setDate(dt, true);
                activeInst.close();
            }
        });
        todayLink.addEventListener('click', function (e) {
            e.preventDefault();
            if (!activeInst) return;
            var now = new Date();
            var td = makeDate(now.getFullYear(), now.getMonth(), now.getDate());
            if (!activeInst._isDisabled(td)) {
                activeInst.setDate(td, true);
                activeInst.close();
            } else {
                activeInst._viewYear = td.getFullYear();
                activeInst._viewMonth = td.getMonth();
                activeInst._render();
            }
        });

        activePopup = wrap;
        bindGlobalEvents();
        return wrap;
    }

    function bindGlobalEvents() {
        if (globalBound) return;
        globalBound = true;

        document.addEventListener('mousedown', function (e) {
            if (!activeInst || !activePopup || !activePopup.classList.contains('open')) return;
            var t = e.target;
            if (activePopup.contains(t)) return;
            if (t === activeInst.input || t === activeInst.altInput) return;
            if (activeInst._icon && (t === activeInst._icon || activeInst._icon.contains(t))) return;
            if (t && t.closest && t.closest('.date-container') &&
                activeInst.input.closest && t.closest('.date-container') === activeInst.input.closest('.date-container')) {
                return;
            }
            activeInst.close();
        }, true);

        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && activeInst) {
                activeInst.close();
            }
        });

        window.addEventListener('resize', function () {
            if (activeInst && activePopup && activePopup.classList.contains('open')) {
                activeInst._position();
            }
        });
        window.addEventListener('scroll', function () {
            if (activeInst && activePopup && activePopup.classList.contains('open')) {
                activeInst._position();
            }
        }, true);
    }

    function HauDatePicker(el, config) {
        if (typeof el === 'string') {
            el = document.querySelector(el);
        }
        if (!el) return null;
        if (el._flatpickr) return el._flatpickr;

        this.input = el;
        this.element = el;
        this.config = Object.assign({
            dateFormat: 'd/m/Y',
            altInput: false,
            altFormat: 'd/m/Y',
            altInputClass: '',
            allowInput: true,
            clickOpens: true,
            minDate: null,
            maxDate: null,
            defaultDate: null,
            onReady: null,
            onChange: null
        }, config || {});

        this.selectedDates = [];
        this.altInput = null;
        this._icon = null;
        this._minDate = parseDateVal(this.config.minDate);
        this._maxDate = parseDateVal(this.config.maxDate);

        var initDt = parseDateVal(this.config.defaultDate) || parseDateVal(el.value);
        var now = new Date();
        this._viewYear = initDt ? initDt.getFullYear() : now.getFullYear();
        this._viewMonth = initDt ? initDt.getMonth() : now.getMonth();

        var self = this;

        if (this.config.altInput) {
            var alt = document.createElement('input');
            alt.type = 'text';
            alt.className = (this.config.altInputClass || el.className || 'textbox').trim();
            alt.classList.remove('datepicker', 'flatpickr');
            alt.classList.add('flatpickr-alt-input');
            alt.dataset.fp_init = 'true';
            alt.autocomplete = 'off';
            alt.maxLength = 10;
            alt.placeholder = el.getAttribute('placeholder') || 'DD/MM/YYYY';
            if (el.disabled) alt.disabled = true;
            if (el.readOnly && !this.config.allowInput) alt.readOnly = true;
            if (el.hasAttribute('required')) {
                alt.setAttribute('required', '');
                el.removeAttribute('required');
                this._movedRequired = true;
            }
            if (el.style && el.style.width) {
                alt.style.width = el.style.width;
            }

            // Switch original input to hidden so native browser date UI never interferes
            // while preserving el.name & el.value for form POST/GET submissions
            this._origType = el.getAttribute('type') || 'text';
            try { el.type = 'hidden'; } catch (e) { el.style.display = 'none'; }
            el.classList.add('flatpickr-input');
            el.parentNode.insertBefore(alt, el.nextSibling);
            this.altInput = alt;

            alt.addEventListener('click', function () {
                if (self.config.clickOpens && !alt.disabled) self.open();
            });
            alt.addEventListener('keydown', function (e) {
                if (e.key === 'ArrowDown' || e.key === 'F4') {
                    e.preventDefault();
                    self.open();
                } else if (e.key === 'Tab') {
                    self.close();
                }
            });
            alt.addEventListener('change', function () {
                self._syncFromTyped(alt.value);
            });
            alt.addEventListener('blur', function () {
                self._syncFromTyped(alt.value);
            });
        } else {
            if ((el.getAttribute('type') || '').toLowerCase() === 'date') {
                this._origType = 'date';
                try { el.type = 'text'; } catch (e) {}
            }
            el.autocomplete = 'off';
            el.addEventListener('click', function () {
                if (self.config.clickOpens && !el.disabled) self.open();
            });
            el.addEventListener('keydown', function (e) {
                if (e.key === 'ArrowDown' || e.key === 'F4') {
                    e.preventDefault();
                    self.open();
                } else if (e.key === 'Tab') {
                    self.close();
                }
            });
            el.addEventListener('change', function () {
                var parsed = parseDateVal(el.value);
                if (parsed) {
                    self.selectedDates = [parsed];
                    self._viewYear = parsed.getFullYear();
                    self._viewMonth = parsed.getMonth();
                } else if (!el.value.trim()) {
                    self.selectedDates = [];
                }
            });
        }

        el._flatpickr = this;
        el.dataset.fp_init = 'true';

        if (initDt) {
            this.setDate(initDt, false);
        }

        if (typeof this.config.onReady === 'function') {
            this.config.onReady(this.selectedDates, this.input.value, this);
        } else if (Array.isArray(this.config.onReady)) {
            this.config.onReady.forEach(function (fn) {
                if (typeof fn === 'function') fn(self.selectedDates, self.input.value, self);
            });
        }
    }

    HauDatePicker.prototype._syncFromTyped = function (raw) {
        var s = String(raw || '').trim();
        if (!s) {
            this.clear(true);
            return;
        }
        var parsed = parseDateVal(s);
        if (parsed && !this._isDisabled(parsed)) {
            this.setDate(parsed, true);
        } else if (this.selectedDates.length) {
            if (this.altInput) this.altInput.value = formatDate(this.selectedDates[0], this.config.altFormat);
        } else {
            if (this.altInput) this.altInput.value = '';
            this.input.value = '';
        }
    };

    HauDatePicker.prototype._isDisabled = function (dt) {
        if (!dt) return false;
        if (this._minDate && dt < this._minDate) return true;
        if (this._maxDate && dt > this._maxDate) return true;
        return false;
    };

    HauDatePicker.prototype._shiftMonth = function (delta) {
        var m = this._viewMonth + delta;
        var y = this._viewYear;
        if (m < 0) { m = 11; y -= 1; }
        if (m > 11) { m = 0; y += 1; }
        if (y < MIN_YEAR) { y = MIN_YEAR; m = 0; }
        if (y > MAX_YEAR) { y = MAX_YEAR; m = 11; }
        this._viewYear = y;
        this._viewMonth = m;
        this._render();
    };

    HauDatePicker.prototype._render = function () {
        var pop = ensurePopupEl();
        var monSel = pop.querySelector('.hau-popcal-mon');
        var yrSel = pop.querySelector('.hau-popcal-yr');
        var daysBody = pop.querySelector('.hau-popcal-days');
        var todayLink = pop.querySelector('.hau-popcal-today-link');

        if (this._viewYear < MIN_YEAR) this._viewYear = MIN_YEAR;
        if (this._viewYear > MAX_YEAR) this._viewYear = MAX_YEAR;

        monSel.value = String(this._viewMonth);
        yrSel.value = String(this._viewYear);

        var now = new Date();
        var today = makeDate(now.getFullYear(), now.getMonth(), now.getDate());
        var selected = this.selectedDates.length ? this.selectedDates[0] : null;

        todayLink.textContent = 'Today : ' + MONTHS_SHORT[today.getMonth()] + ' ' + today.getDate() + ', ' + today.getFullYear();

        // Monday-first grid: Monday=0 .. Friday=4, Saturday=5, Sunday=6
        var firstOfMonth = new Date(this._viewYear, this._viewMonth, 1, 12, 0, 0, 0);
        var startOffset = (firstOfMonth.getDay() + 6) % 7; // Mon=0, Tue=1, ..., Sat=5, Sun=6
        var gridStart = new Date(this._viewYear, this._viewMonth, 1 - startOffset, 12, 0, 0, 0);

        var html = '';
        for (var row = 0; row < 6; row++) {
            var rowStart = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + (row * 7), 12, 0, 0, 0);
            if (row === 5 && rowStart.getMonth() !== this._viewMonth) break;
            html += '<tr>';
            for (var col = 0; col < 7; col++) {
                var cellDate = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + (row * 7 + col), 12, 0, 0, 0);
                var isOther = cellDate.getMonth() !== this._viewMonth;
                var isWknd = (col === 5 || col === 6); // Saturday (5) & Sunday (6)
                var isToday = sameDay(cellDate, today);
                var isSel = sameDay(cellDate, selected);
                var isDis = this._isDisabled(cellDate);

                var cls = [];
                if (isWknd) cls.push('hau-wknd');
                if (isOther) cls.push('hau-other');
                if (isToday) cls.push('hau-today');
                if (isSel) cls.push('hau-selected');
                if (isDis) cls.push('hau-disabled');

                var iso = formatDate(cellDate, 'Y-m-d');
                html += '<td class="' + cls.join(' ') + '" data-iso="' + iso + '">' +
                        '<span class="hau-popcal-day">' + cellDate.getDate() + '</span>' +
                        '</td>';
            }
            html += '</tr>';
        }
        daysBody.innerHTML = html;
    };

    HauDatePicker.prototype._position = function () {
        var pop = ensurePopupEl();
        var anchor = this.altInput || this.input;
        if (!anchor || !anchor.getBoundingClientRect) return;
        var rect = anchor.getBoundingClientRect();
        var popW = pop.offsetWidth || 176;
        var popH = pop.offsetHeight || 168;
        var vw = window.innerWidth || document.documentElement.clientWidth;
        var vh = window.innerHeight || document.documentElement.clientHeight;

        var left = rect.left;
        if (left + popW > vw - 6) left = Math.max(6, vw - popW - 6);
        if (left < 4) left = 4;

        var top = rect.bottom + 2;
        if (top + popH > vh - 6 && rect.top - popH - 2 > 4) {
            top = rect.top - popH - 2;
        }
        if (top < 4) top = 4;

        pop.style.left = Math.round(left) + 'px';
        pop.style.top = Math.round(top) + 'px';
    };

    HauDatePicker.prototype.open = function () {
        var target = this.altInput || this.input;
        if (target && target.disabled) return;
        // Re-read current input value in case external JS updated it directly
        var cur = parseDateVal(this.input.value) || (this.altInput ? parseDateVal(this.altInput.value) : null);
        if (cur) {
            this.selectedDates = [cur];
            this._viewYear = cur.getFullYear();
            this._viewMonth = cur.getMonth();
        } else {
            var now = new Date();
            this._viewYear = now.getFullYear();
            this._viewMonth = now.getMonth();
        }
        var pop = ensurePopupEl();
        activeInst = this;
        this._render();
        pop.classList.add('open');
        this._position();
    };

    HauDatePicker.prototype.close = function () {
        if (activePopup) {
            activePopup.classList.remove('open');
        }
        if (activeInst === this) {
            activeInst = null;
        }
    };

    HauDatePicker.prototype.toggle = function () {
        if (activeInst === this && activePopup && activePopup.classList.contains('open')) {
            this.close();
        } else {
            this.open();
        }
    };

    HauDatePicker.prototype.setDate = function (val, triggerChange) {
        if (val == null || val === '') {
            this.clear(!!triggerChange);
            return;
        }
        var dt = parseDateVal(val);
        if (!dt) return;
        this.selectedDates = [dt];
        this._viewYear = dt.getFullYear();
        this._viewMonth = dt.getMonth();

        var valStr = formatDate(dt, this.config.dateFormat);
        this.input.value = valStr;
        if (this.altInput) {
            this.altInput.value = formatDate(dt, this.config.altFormat);
        }
        if (triggerChange) {
            dispatchChange(this.input);
            if (typeof this.config.onChange === 'function') {
                this.config.onChange(this.selectedDates, valStr, this);
            } else if (Array.isArray(this.config.onChange)) {
                var self = this;
                this.config.onChange.forEach(function (fn) {
                    if (typeof fn === 'function') fn(self.selectedDates, valStr, self);
                });
            }
        }
    };

    HauDatePicker.prototype.clear = function (emitChange) {
        this.selectedDates = [];
        this.input.value = '';
        if (this.altInput) this.altInput.value = '';
        if (emitChange) {
            dispatchChange(this.input);
            if (typeof this.config.onChange === 'function') {
                this.config.onChange([], '', this);
            }
        }
    };

    HauDatePicker.prototype.set = function (opt, val) {
        this.config[opt] = val;
        if (opt === 'minDate') this._minDate = parseDateVal(val);
        if (opt === 'maxDate') this._maxDate = parseDateVal(val);
        if (activeInst === this) this._render();
    };

    HauDatePicker.prototype.destroy = function () {
        if (activeInst === this) this.close();
        if (this.altInput && this.altInput.parentNode) {
            if (this._movedRequired) this.input.setAttribute('required', '');
            this.altInput.parentNode.removeChild(this.altInput);
        }
        if (this._origType) {
            try { this.input.type = this._origType; } catch (e) {}
            this.input.style.display = '';
        }
        delete this.input._flatpickr;
        delete this.input.dataset.fp_init;
    };

    // Drop-in flatpickr(target, config) factory
    function flatpickrFactory(target, config) {
        if (!target) return null;
        if (typeof target === 'string') {
            var nodes = document.querySelectorAll(target);
            if (nodes.length === 1) return new HauDatePicker(nodes[0], config);
            return Array.prototype.map.call(nodes, function (n) { return new HauDatePicker(n, config); });
        }
        if (target instanceof NodeList || Array.isArray(target)) {
            return Array.prototype.map.call(target, function (n) { return new HauDatePicker(n, config); });
        }
        return new HauDatePicker(target, config);
    }

    flatpickrFactory.parseDate = parseDateVal;
    flatpickrFactory.formatDate = formatDate;

    global.HauDatePicker = HauDatePicker;
    global.flatpickr = flatpickrFactory;
})(window);
