/* Live ERP Cascading Dropdowns for Leave Management (Module 75)
 * Exact SQL mappings:
 *   Controlling Officer -> Posting DDO (DDO_Mst.fk_Controllid)
 *   Posting DDO         -> Location (DDO_Loc_Mapping)
 *   Posting DDO         -> Department (Sal_DDO_Dept_Map_Mst / Sal_DDO_Dept_Map_Dtl)
 * Pure DOM manipulation (zero innerHTML).
 */
(function () {
    'use strict';

    function repopulateSelect(sel, placeholder, items, preserveVal) {
        if (!sel) return;
        var prev = preserveVal ? String(sel.value || '') : '';
        sel.textContent = '';
        var defOpt = document.createElement('option');
        defOpt.value = '';
        defOpt.textContent = placeholder;
        sel.appendChild(defOpt);
        var matched = false;
        (items || []).forEach(function (item) {
            var opt = document.createElement('option');
            opt.value = String(item.id || '');
            opt.textContent = String(item.name || '');
            if (prev && opt.value === prev) {
                opt.selected = true;
                matched = true;
            }
            sel.appendChild(opt);
        });
        if (!matched) sel.value = '';
    }

    window.initLeaveCascade = function (cfg) {
        var ctrlEl = cfg.ctrlSelector ? document.querySelector(cfg.ctrlSelector) : null;
        var ddoEl = cfg.ddoSelector ? document.querySelector(cfg.ddoSelector) : null;
        var locEl = cfg.locSelector ? document.querySelector(cfg.locSelector) : null;
        var deptEl = cfg.deptSelector ? document.querySelector(cfg.deptSelector) : null;
        var emptyIfNoDdo = cfg.emptyIfNoDdo !== false;

        function refreshDdoChildren(ddoId, preserve) {
            var q = '/leave/api/cascade_ddo_children?ddo_id=' + encodeURIComponent(ddoId || '') +
                    '&empty_if_none=' + (emptyIfNoDdo ? '1' : '0');
            return fetch(q)
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (locEl) repopulateSelect(locEl, '-- Select Location --', data.locations, preserve);
                    if (deptEl) repopulateSelect(deptEl, '-- Select Department --', data.departments, preserve);
                })
                .catch(function (err) { console.error('Leave DDO cascade error:', err); });
        }

        if (ctrlEl && ddoEl) {
            ctrlEl.addEventListener('change', function () {
                var cid = ctrlEl.value || '';
                fetch('/leave/api/cascade_ddos?controlling_id=' + encodeURIComponent(cid))
                    .then(function (r) { return r.json(); })
                    .then(function (data) {
                        repopulateSelect(ddoEl, '-- Select DDO --', data.ddos, false);
                        refreshDdoChildren('', false);
                    })
                    .catch(function (err) { console.error('Leave Controlling cascade error:', err); });
            });
        }

        if (ddoEl) {
            ddoEl.addEventListener('change', function () {
                refreshDdoChildren(ddoEl.value || '', false);
            });
        }
    };
})();
