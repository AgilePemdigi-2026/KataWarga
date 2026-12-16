/* ==========================================================================
   KataWarga — shared UI behaviour (Design System v2)
   No dependencies. Every interaction is progressive enhancement: pages stay
   usable when JavaScript is disabled.
   ========================================================================== */
(function () {
    "use strict";

    var THEME_KEY = "kw-theme";
    var SIDEBAR_KEY = "kw-sidebar-collapsed";
    var VIEW_PREFIX = "kw-view:";
    var doc = document.documentElement;

    function safeStorageGet(key) {
        try {
            return window.localStorage.getItem(key);
        } catch (error) {
            return null;
        }
    }

    function safeStorageSet(key, value) {
        try {
            window.localStorage.setItem(key, value);
        } catch (error) {
            /* Storage can be disabled; interactions still work for this session. */
        }
    }

    function cssVar(name, fallback) {
        try {
            var val = window.getComputedStyle(doc).getPropertyValue(name).trim();
            return val || fallback;
        } catch (error) {
            return fallback;
        }
    }

    function isTypingTarget(target) {
        if (!target) return false;
        var tag = (target.tagName || "").toLowerCase();
        return tag === "input" || tag === "textarea" || tag === "select" || Boolean(target.isContentEditable);
    }

    function hasOpenModal() {
        return Boolean(document.querySelector(".kw-modal.is-open"));
    }

    /* ---------------------------------------------------------------------
       Theme switching (Obsidian Dark default / Alabaster Light toggle)
       --------------------------------------------------------------------- */
    function currentTheme() {
        return doc.classList.contains("light") ? "light" : "dark";
    }

    function syncThemeControls(theme) {
        document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
            var isLight = theme === "light";
            button.setAttribute("aria-label", isLight ? "Aktifkan mode gelap" : "Aktifkan mode terang");
            button.setAttribute("title", isLight ? "Mode gelap" : "Mode terang");
            button.setAttribute("aria-pressed", String(isLight));
        });

        document.querySelectorAll("[data-theme-option]").forEach(function (option) {
            option.setAttribute("aria-pressed", String(option.dataset.themeOption === theme));
        });

        var themeMeta = document.querySelector('meta[name="theme-color"]');
        if (themeMeta) {
            themeMeta.setAttribute("content", theme === "light" ? "#FAF9FC" : "#0E0D12");
        }

        document.querySelectorAll("[data-theme-label]").forEach(function (label) {
            label.textContent = theme === "light" ? "Mode terang" : "Mode gelap";
        });
    }

    function applyTheme(theme) {
        var next = theme === "light" ? "light" : "dark";
        doc.classList.remove("light", "dark");
        doc.classList.add(next);
        safeStorageSet(THEME_KEY, next);
        syncThemeControls(next);
        document.dispatchEvent(new CustomEvent("kw:themechange", { detail: { theme: next } }));
    }

    function initTheme() {
        var stored = safeStorageGet(THEME_KEY);
        var initial = stored === "light" || stored === "dark" ? stored : "dark";
        if (!doc.classList.contains(initial)) {
            doc.classList.remove("light", "dark");
            doc.classList.add(initial);
        }
        syncThemeControls(initial);

        document.addEventListener("click", function (event) {
            var toggle = event.target.closest("[data-theme-toggle]");
            if (toggle) {
                event.preventDefault();
                applyTheme(currentTheme() === "light" ? "dark" : "light");
                return;
            }

            var option = event.target.closest("[data-theme-option]");
            if (option) {
                event.preventDefault();
                applyTheme(option.dataset.themeOption);
            }
        });
    }

    /* ---------------------------------------------------------------------
       Desktop collapsible sidebar rail (248px <-> 68px)
       --------------------------------------------------------------------- */
    function initDesktopSidebarCollapse() {
        var triggers = document.querySelectorAll("[data-sidebar-collapse]");
        if (!triggers.length) return;

        function sync(collapsed) {
            doc.classList.toggle("kw-sidebar-collapsed", collapsed);
            triggers.forEach(function (btn) {
                btn.setAttribute("aria-expanded", String(!collapsed));
                btn.setAttribute("aria-label", collapsed ? "Bentangkan navigasi" : "Ciutkan navigasi");
                btn.setAttribute("title", collapsed ? "Bentangkan navigasi" : "Ciutkan navigasi");
            });
        }

        var initialCollapsed = safeStorageGet(SIDEBAR_KEY) === "1" || doc.classList.contains("kw-sidebar-collapsed");
        sync(initialCollapsed);

        triggers.forEach(function (btn) {
            btn.addEventListener("click", function (event) {
                event.preventDefault();
                var next = !doc.classList.contains("kw-sidebar-collapsed");
                safeStorageSet(SIDEBAR_KEY, next ? "1" : "0");
                sync(next);
                document.dispatchEvent(new CustomEvent("kw:sidebarcollapse", { detail: { collapsed: next } }));
            });
        });
    }

    /* ---------------------------------------------------------------------
       Dropdowns (notifications, profile)
       --------------------------------------------------------------------- */
    function closeDropdown(dropdown, restoreFocus) {
        var trigger = dropdown.querySelector("[data-dropdown-trigger]");
        var panel = dropdown.querySelector("[data-dropdown-panel]");
        if (!panel || panel.hidden) return;
        panel.hidden = true;
        if (trigger) {
            trigger.setAttribute("aria-expanded", "false");
            if (restoreFocus) trigger.focus();
        }
    }

    function closeAllDropdowns(except) {
        document.querySelectorAll("[data-dropdown].is-open").forEach(function (dropdown) {
            if (dropdown !== except) {
                dropdown.classList.remove("is-open");
                closeDropdown(dropdown, false);
            }
        });
    }

    function initDropdowns() {
        document.querySelectorAll("[data-dropdown]").forEach(function (dropdown) {
            var trigger = dropdown.querySelector("[data-dropdown-trigger]");
            var panel = dropdown.querySelector("[data-dropdown-panel]");
            if (!trigger || !panel) return;

            panel.hidden = true;
            trigger.setAttribute("aria-expanded", "false");
            trigger.setAttribute("aria-haspopup", "true");

            trigger.addEventListener("click", function (event) {
                event.preventDefault();
                var willOpen = panel.hidden;
                closeAllDropdowns(dropdown);
                panel.hidden = !willOpen;
                trigger.setAttribute("aria-expanded", String(willOpen));
                dropdown.classList.toggle("is-open", willOpen);
                if (willOpen) {
                    var firstItem = panel.querySelector("a, button, input");
                    if (firstItem && event.detail !== 0) firstItem.focus({ preventScroll: true });
                }
            });

            panel.addEventListener("keydown", function (event) {
                if (event.key === "Escape") {
                    event.preventDefault();
                    dropdown.classList.remove("is-open");
                    closeDropdown(dropdown, true);
                    return;
                }

                if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;

                var items = Array.prototype.slice
                    .call(panel.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled])'))
                    .filter(function (element) {
                        return element.offsetParent !== null;
                    });
                if (!items.length) return;

                event.preventDefault();
                var currentIndex = items.indexOf(document.activeElement);
                var nextIndex;

                if (event.key === "ArrowDown") {
                    nextIndex = currentIndex < 0 ? 0 : (currentIndex + 1) % items.length;
                } else {
                    nextIndex = currentIndex < 0 ? items.length - 1 : (currentIndex - 1 + items.length) % items.length;
                }
                items[nextIndex].focus();
            });
        });

        document.addEventListener("click", function (event) {
            if (!event.target.closest("[data-dropdown]")) closeAllDropdowns(null);
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape") closeAllDropdowns(null);
        });
    }

    /* ---------------------------------------------------------------------
       Mobile sidebar drawer (< 1024px)
       --------------------------------------------------------------------- */
    function initSidebar() {
        var sidebar = document.getElementById("kw-sidebar");
        if (!sidebar) return;

        var overlay = document.querySelector("[data-sidebar-overlay]");
        var openers = document.querySelectorAll("[data-sidebar-open]");
        var closers = document.querySelectorAll("[data-sidebar-close]");
        var lastFocused = null;

        function focusable() {
            return Array.prototype.slice
                .call(sidebar.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'))
                .filter(function (element) {
                    return element.offsetParent !== null;
                });
        }

        function open() {
            lastFocused = document.activeElement;
            sidebar.classList.add("is-open");
            if (overlay) overlay.classList.add("is-open");
            document.body.style.overflow = "hidden";
            openers.forEach(function (button) {
                button.setAttribute("aria-expanded", "true");
            });
            var first = sidebar.querySelector("[data-sidebar-close]") || focusable()[0];
            if (first) first.focus();
        }

        function close() {
            sidebar.classList.remove("is-open");
            if (overlay) overlay.classList.remove("is-open");
            document.body.style.overflow = "";
            openers.forEach(function (button) {
                button.setAttribute("aria-expanded", "false");
            });
            if (lastFocused && typeof lastFocused.focus === "function") lastFocused.focus();
        }

        openers.forEach(function (button) {
            button.addEventListener("click", function (event) {
                event.preventDefault();
                open();
            });
        });

        closers.forEach(function (button) {
            button.addEventListener("click", close);
        });

        if (overlay) overlay.addEventListener("click", close);

        document.addEventListener("keydown", function (event) {
            if (!sidebar.classList.contains("is-open")) return;
            if (event.key === "Escape") {
                event.preventDefault();
                close();
                return;
            }
            if (event.key !== "Tab") return;

            var items = focusable();
            if (!items.length) return;
            var first = items[0];
            var last = items[items.length - 1];

            if (event.shiftKey && document.activeElement === first) {
                event.preventDefault();
                last.focus();
            } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first.focus();
            }
        });

        window.addEventListener("resize", function () {
            if (window.innerWidth >= 1024 && sidebar.classList.contains("is-open")) close();
        });
    }

    /* ---------------------------------------------------------------------
       Modals & Airbnb Filter Sheet support
       --------------------------------------------------------------------- */
    function initModals() {
        var lastFocused = null;

        function closeModal(modal, restoreFocus) {
            if (!modal) return;
            modal.classList.remove("is-open");
            modal.setAttribute("aria-hidden", "true");
            document.body.style.overflow = "";
            if (restoreFocus && lastFocused && typeof lastFocused.focus === "function") {
                lastFocused.focus();
            }
        }

        function openModal(modal) {
            if (!modal) return;
            lastFocused = document.activeElement;
            closeAllDropdowns(null);
            modal.classList.add("is-open");
            modal.setAttribute("aria-hidden", "false");
            document.body.style.overflow = "hidden";
            var target = modal.querySelector("[data-modal-autofocus]") || modal.querySelector(".kw-modal__panel");
            if (target) {
                if (!target.hasAttribute("tabindex")) target.setAttribute("tabindex", "-1");
                target.focus({ preventScroll: true });
            }
        }

        document.querySelectorAll("[data-modal-open]").forEach(function (trigger) {
            trigger.addEventListener("click", function (event) {
                event.preventDefault();
                openModal(document.getElementById(trigger.dataset.modalOpen));
            });
        });

        document.querySelectorAll(".kw-modal").forEach(function (modal) {
            modal.querySelectorAll("[data-modal-close]").forEach(function (button) {
                button.addEventListener("click", function (event) {
                    event.preventDefault();
                    closeModal(modal, true);
                });
            });

            modal.querySelectorAll("[data-modal-reset]").forEach(function (button) {
                button.addEventListener("click", function (event) {
                    event.preventDefault();
                    var form = modal.querySelector("form");
                    if (!form) return;
                    form.querySelectorAll('input[type="text"], input[type="search"], input[type="number"]').forEach(function (el) {
                        el.value = "";
                    });
                    form.querySelectorAll("select").forEach(function (el) {
                        el.selectedIndex = 0;
                    });
                    form.querySelectorAll('input[type="checkbox"], input[type="radio"]').forEach(function (el) {
                        el.checked = false;
                    });
                    form.dispatchEvent(new Event("change", { bubbles: true }));
                });
            });

            modal.addEventListener("click", function (event) {
                if (event.target.matches(".kw-modal__backdrop")) closeModal(modal, true);
            });

            modal.addEventListener("keydown", function (event) {
                if (event.key === "Escape") {
                    event.preventDefault();
                    closeModal(modal, true);
                    return;
                }
                if (event.key !== "Tab") return;

                var items = Array.prototype.slice
                    .call(modal.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'))
                    .filter(function (element) {
                        return element.offsetParent !== null;
                    });
                if (!items.length) return;
                var first = items[0];
                var last = items[items.length - 1];
                if (event.shiftKey && document.activeElement === first) {
                    event.preventDefault();
                    last.focus();
                } else if (!event.shiftKey && document.activeElement === last) {
                    event.preventDefault();
                    first.focus();
                }
            });
        });

        document.querySelectorAll("[data-open-modal-on-load]").forEach(function (node) {
            openModal(document.getElementById(node.dataset.openModalOnLoad));
        });
    }

    /* ---------------------------------------------------------------------
       Toasts (bottom-right)
       --------------------------------------------------------------------- */
    function initToasts() {
        var stack = document.querySelector("[data-toasts]");
        if (!stack) return;

        stack.querySelectorAll("[data-toast]").forEach(function (toast, index) {
            var close = toast.querySelector("[data-toast-close]");
            var timer = null;

            var remove = function () {
                if (timer) window.clearTimeout(timer);
                timer = null;
                toast.classList.add("is-leaving");
                window.setTimeout(function () {
                    toast.remove();
                    if (!stack.querySelector("[data-toast]")) stack.hidden = true;
                }, 150);
            };

            var schedule = function () {
                if (timer || toast.classList.contains("kw-toast--error")) return;
                timer = window.setTimeout(remove, 6500 + index * 400);
            };

            var pause = function () {
                if (!timer) return;
                window.clearTimeout(timer);
                timer = null;
            };

            if (close) close.addEventListener("click", remove);

            toast.addEventListener("mouseenter", pause);
            toast.addEventListener("mouseleave", schedule);
            toast.addEventListener("focusin", pause);
            toast.addEventListener("focusout", function (event) {
                if (!toast.contains(event.relatedTarget)) schedule();
            });

            schedule();
        });
    }

    /* ---------------------------------------------------------------------
       Forms: confirmation, genuine loading feedback, auto-submit
       (Contract markers strictly preserved: data-kw-loading, data-kw-submitting)
       --------------------------------------------------------------------- */
    function restoreSubmitter(submitter) {
        if (!submitter) return;
        if (!document.body.contains(submitter)) return;

        // ONLY restore elements that were explicitly put into loading state by KataWarga
        if (submitter.dataset.kwLoading !== "1") return;

        delete submitter.dataset.kwLoading;
        submitter.disabled = false;
        submitter.classList.remove("is-loading");
        submitter.removeAttribute("aria-busy");

        if (submitter.tagName === "INPUT") {
            if (typeof submitter.dataset.originalValue !== "undefined") {
                submitter.value = submitter.dataset.originalValue;
                delete submitter.dataset.originalValue;
            }
        } else {
            if (typeof submitter.dataset.originalHtml !== "undefined") {
                submitter.innerHTML = submitter.dataset.originalHtml;
                delete submitter.dataset.originalHtml;
            } else {
                var spinner = submitter.querySelector(".kw-spinner");
                if (spinner) spinner.remove();
            }
        }

        if (submitter.form) {
            delete submitter.form.dataset.kwSubmitting;
        }
    }

    function initForms() {
        var activeConfirm = null;

        function closeConfirm(confirmed) {
            if (!activeConfirm) return;

            var state = activeConfirm;
            activeConfirm = null;
            state.dialog.classList.remove("is-open");
            state.dialog.setAttribute("aria-hidden", "true");
            document.body.style.overflow = "";

            window.setTimeout(function () {
                if (state.dialog.parentNode) state.dialog.parentNode.removeChild(state.dialog);
            }, 160);

            if (confirmed) {
                state.form.dataset.kwConfirmed = "1";
                window.setTimeout(function () {
                    if (state.form.dataset.kwConfirmed === "1") {
                        delete state.form.dataset.kwConfirmed;
                    }
                }, 0);

                if (typeof state.form.requestSubmit === "function") {
                    if (state.submitter && state.submitter.form === state.form) {
                        state.form.requestSubmit(state.submitter);
                    } else {
                        state.form.requestSubmit();
                    }
                } else {
                    state.form.submit();
                }
                return;
            }

            if (state.previousFocus && typeof state.previousFocus.focus === "function") {
                state.previousFocus.focus({ preventScroll: true });
            }
        }

        function openConfirm(message, form, submitter) {
            if (activeConfirm) closeConfirm(false);

            var previousFocus = submitter || document.activeElement;
            var dialog = document.createElement("div");
            dialog.className = "kw-modal kw-confirm is-open";
            dialog.setAttribute("aria-hidden", "false");
            dialog.innerHTML = [
                '<div class="kw-modal__backdrop" data-confirm-cancel></div>',
                '<div class="kw-modal__panel kw-confirm__panel" role="alertdialog" aria-modal="true" aria-labelledby="kw-confirm-title" aria-describedby="kw-confirm-message" tabindex="-1">',
                '  <div class="kw-modal__head">',
                '    <div class="kw-inline" style="align-items:flex-start;gap:12px">',
                '      <span class="kw-confirm__icon" aria-hidden="true"><svg><use href="#icon-alert"></use></svg></span>',
                '      <div>',
                '        <h2 class="kw-modal__title" id="kw-confirm-title">Konfirmasi tindakan</h2>',
                '        <p class="kw-modal__desc">Periksa kembali sebelum melanjutkan.</p>',
                '      </div>',
                '    </div>',
                '    <button class="kw-iconbtn kw-iconbtn--ghost kw-modal__close" type="button" data-confirm-cancel aria-label="Tutup dialog"><svg aria-hidden="true"><use href="#icon-close"></use></svg></button>',
                '  </div>',
                '  <div class="kw-modal__body">',
                '    <p class="kw-confirm__message" id="kw-confirm-message"></p>',
                '  </div>',
                '  <div class="kw-modal__foot">',
                '    <button class="kw-btn kw-btn--secondary" type="button" data-confirm-cancel>Batal</button>',
                '    <button class="kw-btn kw-btn--danger" type="button" data-confirm-accept>Ya, lanjutkan</button>',
                '  </div>',
                '</div>'
            ].join("");

            var messageNode = dialog.querySelector("#kw-confirm-message");
            if (messageNode) messageNode.textContent = message;

            document.body.appendChild(dialog);
            document.body.style.overflow = "hidden";
            activeConfirm = {
                dialog: dialog,
                form: form,
                submitter: submitter,
                previousFocus: previousFocus
            };

            dialog.querySelectorAll("[data-confirm-cancel]").forEach(function (node) {
                node.addEventListener("click", function () {
                    closeConfirm(false);
                });
            });

            var accept = dialog.querySelector("[data-confirm-accept]");
            if (accept) {
                accept.addEventListener("click", function () {
                    closeConfirm(true);
                });
            }

            var cancel = dialog.querySelector(".kw-modal__foot [data-confirm-cancel]");
            if (cancel) {
                cancel.focus({ preventScroll: true });
            } else if (accept) {
                accept.focus({ preventScroll: true });
            }

            dialog.addEventListener("keydown", function (event) {
                if (event.key === "Escape") {
                    event.preventDefault();
                    closeConfirm(false);
                    return;
                }
                if (event.key !== "Tab") return;

                var items = Array.prototype.slice
                    .call(dialog.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'))
                    .filter(function (element) {
                        return element.offsetParent !== null;
                    });
                if (!items.length) return;

                var first = items[0];
                var last = items[items.length - 1];
                if (event.shiftKey && document.activeElement === first) {
                    event.preventDefault();
                    last.focus();
                } else if (!event.shiftKey && document.activeElement === last) {
                    event.preventDefault();
                    first.focus();
                }
            });
        }

        document.addEventListener("submit", function (event) {
            var form = event.target;
            if (!(form instanceof HTMLFormElement)) return;

            if (form.dataset.kwSubmitting === "1") {
                event.preventDefault();
                return;
            }

            var confirmationSource = event.submitter ||
                form.querySelector('button[type="submit"], input[type="submit"]');
            var confirmMessage =
                (confirmationSource && confirmationSource.dataset.confirm) ||
                form.dataset.confirm;
            var alreadyConfirmed = form.dataset.kwConfirmed === "1";

            if (alreadyConfirmed) delete form.dataset.kwConfirmed;

            if (confirmMessage && !alreadyConfirmed) {
                event.preventDefault();
                openConfirm(confirmMessage, form, confirmationSource);
                return;
            }

            if (form.method.toLowerCase() !== "post" || form.dataset.loading === "off") return;

            var submitter = event.submitter || form.querySelector('button[type="submit"], input[type="submit"]');
            if (!submitter || submitter.disabled || submitter.classList.contains("is-loading")) {
                if (submitter && (submitter.disabled || submitter.classList.contains("is-loading"))) {
                    event.preventDefault();
                }
                return;
            }

            if (submitter.tagName === "INPUT") {
                if (typeof submitter.dataset.originalValue === "undefined") {
                    submitter.dataset.originalValue = submitter.value;
                }
                submitter.value = "Memproses…";
            } else {
                if (typeof submitter.dataset.originalHtml === "undefined") {
                    submitter.dataset.originalHtml = submitter.innerHTML;
                }
                submitter.innerHTML = '<span class="kw-spinner" aria-hidden="true"></span><span>Memproses…</span>';
            }

            submitter.dataset.kwLoading = "1";
            submitter.classList.add("is-loading");
            submitter.setAttribute("aria-busy", "true");
            submitter.disabled = true;
            form.dataset.kwSubmitting = "1";

            if (form.id === "pipeline-run-form" || form.hasAttribute("data-pipeline-form")) {
                var progressBox = document.getElementById("pipeline-progress");
                if (progressBox) {
                    progressBox.hidden = false;
                    if (typeof progressBox.scrollIntoView === "function") {
                        progressBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
                    }
                }
            }
        });

        document.querySelectorAll("[data-auto-submit]").forEach(function (control) {
            control.addEventListener("change", function () {
                if (control.form) control.form.requestSubmit();
            });
        });

        window.addEventListener("pageshow", function () {
            document.querySelectorAll('[data-kw-loading="1"], .is-loading[data-kw-loading="1"]').forEach(function (btn) {
                restoreSubmitter(btn);
            });

            document.querySelectorAll("form[data-kw-submitting]").forEach(function (form) {
                delete form.dataset.kwSubmitting;
            });

            var progressBox = document.getElementById("pipeline-progress");
            if (progressBox && progressBox.dataset.jobActive !== "1") progressBox.hidden = true;

            document.querySelectorAll(".kw-spinner").forEach(function (spinner) {
                var parentBtn = spinner.closest("button, a, .kw-btn");
                if (parentBtn && parentBtn.dataset.kwLoading !== "1" && spinner.dataset.serverSpinner !== "1") {
                    spinner.remove();
                }
            });
        });
    }

    /* ---------------------------------------------------------------------
       Kanban columns as tabs on small screens
       --------------------------------------------------------------------- */
    function initBoardTabs() {
        var tablist = document.querySelector("[data-board-tabs]");
        if (!tablist) return;

        var tabs = Array.prototype.slice.call(tablist.querySelectorAll("[data-board-tab]"));
        var columns = Array.prototype.slice.call(document.querySelectorAll("[data-board-col]"));

        function activate(key, moveFocus) {
            tabs.forEach(function (tab) {
                var isActive = tab.dataset.boardTab === key;
                tab.setAttribute("aria-selected", String(isActive));
                tab.setAttribute("tabindex", isActive ? "0" : "-1");
                if (isActive && moveFocus) tab.focus();
            });
            columns.forEach(function (column) {
                column.classList.toggle("is-active", column.dataset.boardCol === key);
            });
        }

        tabs.forEach(function (tab, index) {
            tab.addEventListener("click", function () {
                activate(tab.dataset.boardTab, false);
            });
            tab.addEventListener("keydown", function (event) {
                if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
                event.preventDefault();
                var next = index;
                if (event.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
                if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
                if (event.key === "Home") next = 0;
                if (event.key === "End") next = tabs.length - 1;
                activate(tabs[next].dataset.boardTab, true);
            });
        });

        if (tabs.length) activate(tabs[0].dataset.boardTab, false);
    }

    /* ---------------------------------------------------------------------
       Notion View Switcher (Tabel | Kartu | Board)
       --------------------------------------------------------------------- */
    function initViewSwitchers() {
        document.querySelectorAll("[data-view-switcher]").forEach(function (switcher) {
            var key = switcher.dataset.viewSwitcher || "default";
            var buttons = Array.prototype.slice.call(
                switcher.querySelectorAll("[data-view-btn], [data-view-target]")
            );
            if (!buttons.length) return;

            var scope = switcher.closest("[data-view-scope]") || document;
            var panels = Array.prototype.slice.call(
                scope.querySelectorAll('.kw-view-panel[data-view-panel]')
            ).filter(function (panel) {
                var group = panel.dataset.viewGroup;
                return !group || group === key;
            });

            function viewOf(btn) {
                return btn.dataset.viewBtn || btn.dataset.viewTarget || "";
            }

            function activate(viewName, persist) {
                var matched = false;
                buttons.forEach(function (btn) {
                    var active = viewOf(btn) === viewName;
                    if (active) matched = true;
                    btn.classList.toggle("is-active", active);
                    btn.setAttribute("aria-pressed", String(active));
                });

                if (!matched) {
                    viewName = viewOf(buttons[0]);
                    buttons.forEach(function (btn, idx) {
                        var active = idx === 0;
                        btn.classList.toggle("is-active", active);
                        btn.setAttribute("aria-pressed", String(active));
                    });
                }

                panels.forEach(function (panel) {
                    var isMatch = panel.dataset.viewPanel === viewName;
                    panel.hidden = !isMatch;
                    panel.classList.toggle("is-active", isMatch);
                });

                if (persist) safeStorageSet(VIEW_PREFIX + key, viewName);
                document.dispatchEvent(new CustomEvent("kw:viewchange", {
                    detail: { key: key, view: viewName }
                }));
            }

            var stored = safeStorageGet(VIEW_PREFIX + key);
            var defaultBtn = buttons.find(function (btn) {
                return btn.classList.contains("is-active") || btn.getAttribute("aria-pressed") === "true";
            }) || buttons[0];
            var validStored = stored && buttons.some(function (btn) { return viewOf(btn) === stored; });
            activate(validStored ? stored : viewOf(defaultBtn), false);

            buttons.forEach(function (btn) {
                btn.addEventListener("click", function (event) {
                    event.preventDefault();
                    activate(viewOf(btn), true);
                });
            });
        });
    }

    /* ---------------------------------------------------------------------
       Apple Mail Master-Detail Validation Split (/validasi-ekstraksi/)
       --------------------------------------------------------------------- */
    function initMasterDetail() {
        document.querySelectorAll("[data-master-detail]").forEach(function (root) {
            var items = Array.prototype.slice.call(root.querySelectorAll("[data-md-item]"));
            var panes = Array.prototype.slice.call(root.querySelectorAll("[data-md-pane]"));
            if (!items.length || !panes.length) return;

            var searchInput = root.querySelector("[data-md-search]");
            var filterSelects = Array.prototype.slice.call(root.querySelectorAll("select[data-md-filter]"));
            var filterButtons = Array.prototype.slice.call(root.querySelectorAll("[data-md-filter-btn]"));
            var countNode = root.querySelector("[data-md-count]");
            var emptyNode = root.querySelector("[data-md-empty]");
            var detailContainer = root.querySelector(".kw-md-detail");

            var activeFilters = {};
            var activeId = null;

            function visibleItems() {
                return items.filter(function (item) { return !item.hidden; });
            }

            function activate(id, scrollQueue) {
                activeId = String(id);
                items.forEach(function (item) {
                    var isMatch = String(item.dataset.mdItem) === activeId;
                    item.classList.toggle("is-active", isMatch);
                    item.setAttribute("aria-selected", String(isMatch));
                    if (isMatch && scrollQueue && typeof item.scrollIntoView === "function") {
                        item.scrollIntoView({ block: "nearest", behavior: "smooth" });
                    }
                });

                panes.forEach(function (pane) {
                    var isMatch = String(pane.dataset.mdPane) === activeId;
                    pane.hidden = !isMatch;
                    pane.classList.toggle("is-active", isMatch);
                    if (isMatch) {
                        var body = pane.querySelector(".kw-md-detail__body");
                        if (body) body.scrollTop = 0;
                    }
                });
            }

            function applyFilters() {
                var query = searchInput ? searchInput.value.trim().toLowerCase() : "";
                var shown = 0;

                items.forEach(function (item) {
                    var hay = (item.dataset.mdText || item.textContent || "").toLowerCase();
                    var matchesQuery = !query || hay.indexOf(query) !== -1;
                    var matchesFilters = true;

                    Object.keys(activeFilters).forEach(function (key) {
                        var expected = activeFilters[key];
                        if (!expected) return;
                        var attrName = "md" + key.charAt(0).toUpperCase() + key.slice(1);
                        var actual = (item.dataset[attrName] || "").toLowerCase();
                        if (actual.indexOf(expected.toLowerCase()) === -1) {
                            matchesFilters = false;
                        }
                    });

                    var show = matchesQuery && matchesFilters;
                    item.hidden = !show;
                    if (show) shown += 1;
                });

                if (countNode) countNode.textContent = String(shown);
                if (emptyNode) emptyNode.hidden = shown > 0;

                var visible = visibleItems();
                if (!visible.length) {
                    panes.forEach(function (pane) {
                        pane.hidden = true;
                        pane.classList.remove("is-active");
                    });
                    activeId = null;
                    return;
                }

                var currentStillVisible = visible.some(function (item) {
                    return String(item.dataset.mdItem) === activeId;
                });
                if (!currentStillVisible) {
                    activate(visible[0].dataset.mdItem, false);
                }
            }

            items.forEach(function (item) {
                item.addEventListener("click", function (event) {
                    event.preventDefault();
                    activate(item.dataset.mdItem, false);
                    if (window.innerWidth < 1024 && detailContainer && typeof detailContainer.scrollIntoView === "function") {
                        detailContainer.scrollIntoView({ behavior: "smooth", block: "start" });
                    }
                });
            });

            if (searchInput) {
                searchInput.addEventListener("input", applyFilters);
            }

            filterSelects.forEach(function (select) {
                var key = select.dataset.mdFilter;
                select.addEventListener("change", function () {
                    activeFilters[key] = select.value || "";
                    applyFilters();
                });
            });

            filterButtons.forEach(function (btn) {
                btn.addEventListener("click", function (event) {
                    event.preventDefault();
                    var key = btn.dataset.mdFilterKey || "type";
                    var value = btn.dataset.mdFilterValue || "";
                    activeFilters[key] = value;
                    filterButtons.forEach(function (sibling) {
                        if ((sibling.dataset.mdFilterKey || "type") === key) {
                            sibling.classList.toggle("is-active", sibling === btn);
                        }
                    });
                    applyFilters();
                });
            });

            var initialItem = items.find(function (item) { return item.classList.contains("is-active"); }) || items[0];
            if (initialItem) activate(initialItem.dataset.mdItem, false);

            document.addEventListener("keydown", function (event) {
                if (event.metaKey || event.ctrlKey || event.altKey) return;
                if (isTypingTarget(event.target) || hasOpenModal()) return;

                var key = event.key.toLowerCase();
                if (key !== "j" && key !== "k" && key !== "a" && key !== "r") return;

                var visible = visibleItems();
                if (!visible.length) return;

                if (key === "j" || key === "k") {
                    event.preventDefault();
                    var idx = visible.findIndex(function (item) {
                        return String(item.dataset.mdItem) === activeId;
                    });
                    var nextIdx = key === "j"
                        ? (idx < 0 ? 0 : Math.min(idx + 1, visible.length - 1))
                        : (idx <= 0 ? 0 : idx - 1);
                    activate(visible[nextIdx].dataset.mdItem, true);
                    return;
                }

                var activePane = panes.find(function (pane) {
                    return String(pane.dataset.mdPane) === activeId && !pane.hidden;
                });
                if (!activePane) return;

                if (key === "a") {
                    var approveBtn = activePane.querySelector("[data-md-approve]");
                    if (approveBtn && !approveBtn.disabled) {
                        event.preventDefault();
                        approveBtn.focus({ preventScroll: true });
                        approveBtn.click();
                    }
                } else if (key === "r") {
                    var rejectBtn = activePane.querySelector("[data-md-reject]");
                    if (rejectBtn && !rejectBtn.disabled) {
                        event.preventDefault();
                        rejectBtn.focus({ preventScroll: true });
                        rejectBtn.click();
                    }
                }
            });
        });
    }

    /* ---------------------------------------------------------------------
       Airbnb Segmented Search Bar & Filter Enhancements
       --------------------------------------------------------------------- */
    function initAirbnbFilters() {
        document.querySelectorAll("[data-airbnb-bar]").forEach(function (bar) {
            bar.querySelectorAll("[data-airbnb-clear]").forEach(function (btn) {
                var selector = btn.dataset.airbnbClear;
                var input = selector
                    ? document.querySelector(selector)
                    : btn.closest(".kw-airbnb-bar__seg") && btn.closest(".kw-airbnb-bar__seg").querySelector("input");
                if (!input) return;

                function syncVisibility() {
                    btn.hidden = !input.value;
                }

                syncVisibility();
                input.addEventListener("input", syncVisibility);
                btn.addEventListener("click", function (event) {
                    event.preventDefault();
                    input.value = "";
                    syncVisibility();
                    input.focus();
                    if (btn.dataset.airbnbAutoSubmit === "1" && input.form) {
                        input.form.requestSubmit();
                    }
                });
            });
        });

        document.querySelectorAll("[data-filter-form]").forEach(function (form) {
            var countTargets = document.querySelectorAll(
                '[data-filter-live-count="' + (form.dataset.filterForm || "") + '"]'
            );
            if (!countTargets.length) return;

            function recount() {
                var active = 0;
                form.querySelectorAll("select, input[type='text'], input[type='search'], input[type='number']").forEach(function (el) {
                    if (el.name && el.value && el.value.trim() !== "") active += 1;
                });
                form.querySelectorAll("input[type='checkbox']:checked, input[type='radio']:checked").forEach(function (el) {
                    if (el.value !== "") active += 1;
                });
                countTargets.forEach(function (node) {
                    node.textContent = String(active);
                    node.hidden = active === 0;
                });
            }

            form.addEventListener("change", recount);
            form.addEventListener("input", recount);
            recount();
        });
    }

    /* ---------------------------------------------------------------------
       Collapsible Pipeline Runner Drawer (Keeps #pipeline-run-form in DOM)
       --------------------------------------------------------------------- */
    function initPipelineDrawer() {
        document.querySelectorAll("[data-pipeline-drawer]").forEach(function (drawer) {
            var id = drawer.id || drawer.dataset.pipelineDrawer;
            var toggles = Array.prototype.slice.call(
                document.querySelectorAll('[data-pipeline-drawer-toggle="' + id + '"], [data-pipeline-drawer-toggle=""]')
            );
            var closers = Array.prototype.slice.call(
                drawer.querySelectorAll("[data-pipeline-drawer-close]")
            );

            function setOpen(open) {
                drawer.classList.toggle("is-open", open);
                toggles.forEach(function (btn) {
                    btn.setAttribute("aria-expanded", String(open));
                });
            }

            var startsOpen = drawer.classList.contains("is-open") || drawer.dataset.defaultOpen === "true";
            setOpen(startsOpen);

            toggles.forEach(function (btn) {
                btn.addEventListener("click", function (event) {
                    event.preventDefault();
                    setOpen(!drawer.classList.contains("is-open"));
                });
            });

            closers.forEach(function (btn) {
                btn.addEventListener("click", function (event) {
                    event.preventDefault();
                    setOpen(false);
                });
            });
        });
    }

    /* ---------------------------------------------------------------------
       Upgraded Dependency-Free Combo Chart
       - Secondary series: subtle rounded vertical bars (User Story count)
       - Primary series: smooth cubic Bezier curve + gradient area fill
       - Vertical crosshair + Source Code Pro tabular tooltip
       --------------------------------------------------------------------- */
    var chartUid = 0;

    function buildSvgElement(name, attributes) {
        var element = document.createElementNS("http://www.w3.org/2000/svg", name);
        Object.keys(attributes || {}).forEach(function (key) {
            element.setAttribute(key, attributes[key]);
        });
        return element;
    }

    function seriesUsesIntegerValues(item) {
        return /story|cerita/i.test(String(item.unit || "")) ||
            /story|cerita/i.test(String(item.name || ""));
    }

    function formatChartValue(value, integerOnly) {
        var number = Number(value);
        if (!Number.isFinite(number)) return "0";
        if (integerOnly) return String(Math.round(number));
        var rounded = Math.round(number * 10) / 10;
        return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
    }

    function niceAxisStep(rawStep, integerOnly) {
        if (!Number.isFinite(rawStep) || rawStep <= 0) return 1;
        var magnitude = Math.pow(10, Math.floor(Math.log10(rawStep)));
        var residual = rawStep / magnitude;
        var niceResidual;

        if (residual <= 1) niceResidual = 1;
        else if (residual <= 2) niceResidual = 2;
        else if (residual <= 2.5) niceResidual = 2.5;
        else if (residual <= 5) niceResidual = 5;
        else niceResidual = 10;

        var step = niceResidual * magnitude;
        if (integerOnly) step = Math.max(1, Math.round(step));
        return step;
    }

    function buildAxisTicks(maxValue, integerOnly) {
        var max = Math.max(Number(maxValue) || 0, 1);
        var step = niceAxisStep(max / 5, integerOnly);
        var top = Math.ceil(max / step) * step;
        if (top <= 0) top = step;

        var ticks = [];
        for (var value = 0; value <= top + step * 0.001; value += step) {
            ticks.push(Math.round(value * 1000) / 1000);
            if (ticks.length > 24) break;
        }
        return { ticks: ticks, top: top };
    }

    function buildSmoothPath(points, minY, maxY) {
        if (!points.length) return "";
        if (points.length === 1) return "M " + points[0].x + " " + points[0].y;

        var d = "M " + points[0].x.toFixed(2) + " " + points[0].y.toFixed(2);
        for (var i = 0; i < points.length - 1; i++) {
            var p0 = points[i === 0 ? i : i - 1];
            var p1 = points[i];
            var p2 = points[i + 1];
            var p3 = points[i + 2 < points.length ? i + 2 : i + 1];

            var cp1x = p1.x + (p2.x - p0.x) / 6;
            var cp1y = p1.y + (p2.y - p0.y) / 6;
            var cp2x = p2.x - (p3.x - p1.x) / 6;
            var cp2y = p2.y - (p3.y - p1.y) / 6;

            // Clamp control points so smooth curve never overshoots baseline or ceiling
            cp1y = Math.max(minY, Math.min(maxY, cp1y));
            cp2y = Math.max(minY, Math.min(maxY, cp2y));

            d += " C " +
                cp1x.toFixed(2) + " " + cp1y.toFixed(2) + ", " +
                cp2x.toFixed(2) + " " + cp2y.toFixed(2) + ", " +
                p2.x.toFixed(2) + " " + p2.y.toFixed(2);
        }
        return d;
    }

    function resolveSeriesColor(item, seriesIndex) {
        if (seriesIndex === 0) return cssVar("--kw-accent", item.color || "#7C5CFA");
        if (seriesIndex === 1) return cssVar("--kw-success", item.color || "#34D399");
        return item.color || cssVar("--kw-info", "#60A5FA");
    }

    function initCharts() {
        var rerenders = [];

        document.querySelectorAll("[data-chart-source]").forEach(function (container) {
            var source = document.getElementById(container.dataset.chartSource);
            if (!source) return;

            var payload;
            try {
                payload = JSON.parse(source.textContent);
            } catch (error) {
                return;
            }

            var labels = payload.labels || [];
            var series = payload.series || [];
            if (!labels.length || !series.length) return;

            var primarySeries = series[0];
            var secondarySeries = series.length > 1 ? series[1] : null;
            var primaryInteger = seriesUsesIntegerValues(primarySeries);
            var secondaryInteger = secondarySeries ? seriesUsesIntegerValues(secondarySeries) : false;

            var primaryMax = Number(primarySeries.max) || 0;
            (primarySeries.values || []).forEach(function (value) {
                primaryMax = Math.max(primaryMax, Number(value) || 0);
            });
            if (primaryMax <= 0) primaryMax = 1;

            var secondaryMax = 0;
            if (secondarySeries) {
                secondaryMax = Number(secondarySeries.max) || 0;
                (secondarySeries.values || []).forEach(function (value) {
                    secondaryMax = Math.max(secondaryMax, Number(value) || 0);
                });
                if (secondaryMax <= 0) secondaryMax = 1;
            }

            var primaryAxis = buildAxisTicks(primaryMax, primaryInteger);
            var secondaryAxis = secondarySeries ? buildAxisTicks(secondaryMax, secondaryInteger) : null;

            var renderTimer = null;
            var lastSize = "";
            var gradId = "kw-chart-grad-" + (++chartUid);

            function render() {
                var width = Math.max(container.clientWidth || 0, 320);
                var height = Math.max(container.clientHeight || 0, 240);
                var padding = {
                    top: 28,
                    right: secondarySeries ? 48 : 24,
                    bottom: 36,
                    left: 44
                };
                var plotWidth = Math.max(width - padding.left - padding.right, 120);
                var plotHeight = Math.max(height - padding.top - padding.bottom, 100);
                var baselineY = padding.top + plotHeight;

                var primaryColor = resolveSeriesColor(primarySeries, 0);
                var secondaryColor = secondarySeries ? resolveSeriesColor(secondarySeries, 1) : null;

                function yFor(value, top) {
                    return padding.top + plotHeight - (Number(value) / top) * plotHeight;
                }

                // Pad x coordinates nicely so bars never clip against left/right axes
                var colCount = labels.length;
                var slotWidth = plotWidth / Math.max(colCount, 1);
                function xFor(index) {
                    return colCount === 1
                        ? padding.left + plotWidth / 2
                        : padding.left + slotWidth * index + slotWidth / 2;
                }

                var svg = buildSvgElement("svg", {
                    viewBox: "0 0 " + width + " " + height,
                    role: "img",
                    "aria-label": payload.aria_label || "Grafik tren bulanan"
                });

                var title = buildSvgElement("title", {});
                title.textContent = payload.aria_label || "Grafik tren bulanan";
                svg.appendChild(title);

                // Vertical soft gradient for primary series area fill
                var defs = buildSvgElement("defs", {});
                var gradient = buildSvgElement("linearGradient", {
                    id: gradId,
                    x1: "0%",
                    y1: "0%",
                    x2: "0%",
                    y2: "100%"
                });
                gradient.appendChild(buildSvgElement("stop", {
                    offset: "0%",
                    "stop-color": primaryColor,
                    "stop-opacity": "0.24"
                }));
                gradient.appendChild(buildSvgElement("stop", {
                    offset: "100%",
                    "stop-color": primaryColor,
                    "stop-opacity": "0.0"
                }));
                defs.appendChild(gradient);
                svg.appendChild(defs);

                if (secondarySeries) {
                    var leftTitle = buildSvgElement("text", {
                        x: padding.left,
                        y: 13,
                        "text-anchor": "start",
                        class: "kw-chart-axis-title"
                    });
                    leftTitle.textContent = "Sentimen";
                    svg.appendChild(leftTitle);

                    var rightTitle = buildSvgElement("text", {
                        x: width - padding.right,
                        y: 13,
                        "text-anchor": "end",
                        class: "kw-chart-axis-title"
                    });
                    rightTitle.textContent = "User Story";
                    svg.appendChild(rightTitle);
                }

                primaryAxis.ticks.forEach(function (tick) {
                    var y = yFor(tick, primaryAxis.top);
                    svg.appendChild(buildSvgElement("line", {
                        x1: padding.left,
                        x2: width - padding.right,
                        y1: y,
                        y2: y,
                        class: "kw-chart-grid"
                    }));

                    var label = buildSvgElement("text", {
                        x: padding.left - 10,
                        y: y + 4,
                        "text-anchor": "end",
                        class: "kw-chart-axis"
                    });
                    label.textContent = formatChartValue(tick, primaryInteger);
                    svg.appendChild(label);
                });

                if (secondaryAxis) {
                    secondaryAxis.ticks.forEach(function (tick) {
                        var y = yFor(tick, secondaryAxis.top);
                        var label = buildSvgElement("text", {
                            x: width - padding.right + 10,
                            y: y + 4,
                            "text-anchor": "start",
                            class: "kw-chart-axis"
                        });
                        label.textContent = formatChartValue(tick, secondaryInteger);
                        svg.appendChild(label);
                    });
                }

                labels.forEach(function (labelText, index) {
                    var x = xFor(index);
                    var label = buildSvgElement("text", {
                        x: x,
                        y: height - 9,
                        "text-anchor": "middle",
                        class: "kw-chart-axis"
                    });
                    label.textContent = labelText;
                    svg.appendChild(label);
                });

                // Hover crosshair line
                var crosshair = buildSvgElement("line", {
                    x1: padding.left,
                    x2: padding.left,
                    y1: padding.top,
                    y2: baselineY,
                    class: "kw-chart-crosshair"
                });
                svg.appendChild(crosshair);

                // Secondary series: subtle rounded vertical bars
                var barNodes = [];
                if (secondarySeries && secondaryAxis) {
                    var barWidth = Math.max(12, Math.min(34, slotWidth * 0.42));
                    (secondarySeries.values || []).forEach(function (rawVal, index) {
                        var val = Math.max(0, Number(rawVal) || 0);
                        var y = yFor(val, secondaryAxis.top);
                        var barH = Math.max(val > 0 ? 4 : 0, baselineY - y);
                        var rect = buildSvgElement("rect", {
                            x: (xFor(index) - barWidth / 2).toFixed(2),
                            y: (baselineY - barH).toFixed(2),
                            width: barWidth.toFixed(2),
                            height: barH.toFixed(2),
                            rx: "4",
                            ry: "4",
                            class: "kw-chart-bar",
                            style: "fill:" + secondaryColor
                        });
                        svg.appendChild(rect);
                        barNodes[index] = rect;
                    });
                }

                // Primary series: smooth cubic Bezier curve + vertical gradient area fill
                var primaryPoints = (primarySeries.values || []).map(function (rawVal, index) {
                    var val = Number(rawVal) || 0;
                    return {
                        x: xFor(index),
                        y: yFor(val, primaryAxis.top),
                        value: val
                    };
                });

                if (primaryPoints.length > 1) {
                    var smoothLine = buildSmoothPath(primaryPoints, padding.top, baselineY);
                    var firstPt = primaryPoints[0];
                    var lastPt = primaryPoints[primaryPoints.length - 1];
                    var areaPath = smoothLine +
                        " L " + lastPt.x.toFixed(2) + " " + baselineY.toFixed(2) +
                        " L " + firstPt.x.toFixed(2) + " " + baselineY.toFixed(2) + " Z";

                    svg.appendChild(buildSvgElement("path", {
                        d: areaPath,
                        class: "kw-chart-area",
                        fill: "url(#" + gradId + ")"
                    }));

                    svg.appendChild(buildSvgElement("path", {
                        d: smoothLine,
                        class: "kw-chart-line",
                        style: "stroke:" + primaryColor
                    }));
                }

                var tooltip = document.createElement("div");
                tooltip.className = "kw-chart-tooltip";
                tooltip.hidden = true;

                var pointNodes = [];

                function highlightIndex(index) {
                    var pt = primaryPoints[index];
                    if (!pt) return;

                    crosshair.setAttribute("x1", pt.x.toFixed(2));
                    crosshair.setAttribute("x2", pt.x.toFixed(2));
                    crosshair.classList.add("is-visible");

                    pointNodes.forEach(function (node, i) {
                        node.classList.toggle("is-active", i === index);
                    });
                    barNodes.forEach(function (node, i) {
                        if (node) node.classList.toggle("is-active", i === index);
                    });

                    tooltip.textContent = "";
                    var heading = document.createElement("strong");
                    heading.className = "kw-chart-tooltip__title";
                    heading.textContent = String(labels[index]);
                    tooltip.appendChild(heading);

                    series.forEach(function (entry, sIdx) {
                        var row = document.createElement("div");
                        row.className = "kw-chart-tooltip__row";

                        var swatch = document.createElement("span");
                        swatch.className = "kw-chart-tooltip__swatch";
                        swatch.style.background = resolveSeriesColor(entry, sIdx);
                        row.appendChild(swatch);

                        var name = document.createElement("span");
                        name.textContent = String(entry.name);
                        row.appendChild(name);

                        var value = document.createElement("strong");
                        value.className = "kw-chart-tooltip__value";
                        value.textContent = formatChartValue(
                            entry.values[index],
                            seriesUsesIntegerValues(entry)
                        ) + (entry.unit ? " " + String(entry.unit) : "");
                        row.appendChild(value);

                        tooltip.appendChild(row);
                    });

                    tooltip.hidden = false;
                    var leftPercent = width ? (pt.x / width) * 100 : 50;
                    var topPercent = height ? (Math.min(pt.y, baselineY - 40) / height) * 100 : 35;
                    tooltip.style.left = Math.min(Math.max(leftPercent, 20), 80) + "%";
                    tooltip.style.top = Math.max(topPercent, 18) + "%";
                }

                function clearHighlight() {
                    crosshair.classList.remove("is-visible");
                    pointNodes.forEach(function (node) { node.classList.remove("is-active"); });
                    barNodes.forEach(function (node) { if (node) node.classList.remove("is-active"); });
                    tooltip.hidden = true;
                }

                // Invisible full-column hit zones for effortless hover crosshair
                labels.forEach(function (_label, index) {
                    var hitRect = buildSvgElement("rect", {
                        x: (padding.left + slotWidth * index).toFixed(2),
                        y: padding.top,
                        width: slotWidth.toFixed(2),
                        height: plotHeight,
                        class: "kw-chart-hit"
                    });
                    hitRect.addEventListener("mouseenter", function () { highlightIndex(index); });
                    hitRect.addEventListener("mouseleave", clearHighlight);
                    svg.appendChild(hitRect);
                });

                // Focusable points on top for keyboard + click precision
                primaryPoints.forEach(function (point, index) {
                    var circle = buildSvgElement("circle", {
                        cx: point.x.toFixed(2),
                        cy: point.y.toFixed(2),
                        r: "4",
                        class: "kw-chart-point",
                        style: "fill:" + primaryColor,
                        tabindex: "0",
                        role: "img",
                        "aria-label": labels[index] + ": " +
                            formatChartValue(point.value, primaryInteger) +
                            (primarySeries.unit ? " " + String(primarySeries.unit) : "")
                    });

                    circle.addEventListener("mouseenter", function () { highlightIndex(index); });
                    circle.addEventListener("mouseleave", clearHighlight);
                    circle.addEventListener("focus", function () { highlightIndex(index); });
                    circle.addEventListener("blur", clearHighlight);
                    circle.addEventListener("keydown", function (event) {
                        if (event.key === "Escape") clearHighlight();
                    });
                    svg.appendChild(circle);
                    pointNodes[index] = circle;
                });

                container.innerHTML = "";
                container.appendChild(svg);
                container.appendChild(tooltip);
            }

            function scheduleRender() {
                if (renderTimer) window.cancelAnimationFrame(renderTimer);
                renderTimer = window.requestAnimationFrame(render);
            }

            render();
            rerenders.push(scheduleRender);

            if (window.ResizeObserver) {
                var observer = new ResizeObserver(function () {
                    var nextSize = container.clientWidth + "x" + container.clientHeight;
                    if (nextSize === lastSize) return;
                    lastSize = nextSize;
                    scheduleRender();
                });
                lastSize = container.clientWidth + "x" + container.clientHeight;
                observer.observe(container);
            } else {
                window.addEventListener("resize", scheduleRender);
            }
        });

        if (rerenders.length) {
            document.addEventListener("kw:themechange", function () {
                rerenders.forEach(function (fn) { fn(); });
            });
        }
    }

    /* ---------------------------------------------------------------------
       Custom CSV file dropzone
       --------------------------------------------------------------------- */
    function initFileDrops() {
        document.querySelectorAll("[data-file-drop]").forEach(function (drop) {
            var input = drop.querySelector('input[type="file"]');
            var nameNode = drop.querySelector("[data-file-name]");
            var metaNode = drop.querySelector("[data-file-meta]");
            var errorNode = drop.querySelector("[data-file-error]");
            var clearBtn = drop.querySelector("[data-file-clear]");
            if (!input) return;

            function formatSize(bytes) {
                if (bytes < 1024) return bytes + " B";
                if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
                return (bytes / (1024 * 1024)).toFixed(2) + " MB";
            }

            function validate() {
                var file = input.files && input.files[0];
                if (!file) {
                    drop.classList.remove("has-file");
                    if (nameNode) nameNode.textContent = "Belum ada file dipilih";
                    if (metaNode) metaNode.textContent = "CSV maksimal 5 MB dan 2.000 baris.";
                    if (clearBtn) clearBtn.hidden = true;
                    if (errorNode) {
                        errorNode.hidden = true;
                        errorNode.textContent = "";
                    }
                    input.setCustomValidity("");
                    return true;
                }

                var error = "";
                if (!/\.csv$/i.test(file.name)) {
                    error = "Format file harus .csv.";
                } else if (file.size > 5 * 1024 * 1024) {
                    error = "Ukuran file melebihi 5 MB.";
                }

                drop.classList.toggle("has-file", !error);
                if (nameNode) nameNode.textContent = file.name;
                if (metaNode) metaNode.textContent = formatSize(file.size);
                if (clearBtn) clearBtn.hidden = false;
                if (errorNode) {
                    errorNode.hidden = !error;
                    errorNode.textContent = error;
                }
                input.setCustomValidity(error);
                return !error;
            }

            input.addEventListener("change", validate);

            if (clearBtn) {
                clearBtn.addEventListener("click", function (event) {
                    event.preventDefault();
                    event.stopPropagation();
                    input.value = "";
                    validate();
                });
            }

            drop.addEventListener("click", function (event) {
                if (event.target === input) return;
                if (event.target.closest("[data-file-clear]")) return;
                if (event.target.closest("label[for]")) return;
                event.preventDefault();
                input.click();
            });

            ["dragenter", "dragover"].forEach(function (name) {
                drop.addEventListener(name, function (event) {
                    event.preventDefault();
                    drop.classList.add("is-dragging");
                });
            });

            ["dragleave", "drop"].forEach(function (name) {
                drop.addEventListener(name, function (event) {
                    event.preventDefault();
                    drop.classList.remove("is-dragging");
                });
            });

            drop.addEventListener("drop", function (event) {
                if (!event.dataTransfer || !event.dataTransfer.files.length) return;
                input.files = event.dataTransfer.files;
                validate();
            });

            validate();
        });
    }

    /* ---------------------------------------------------------------------
       Misc: password visibility, keyboard search shortcut, HTMX lifecycle
       --------------------------------------------------------------------- */
    function initPasswordToggles() {
        document.querySelectorAll("[data-toggle-password]").forEach(function (button) {
            button.addEventListener("click", function () {
                var input = document.getElementById(button.dataset.togglePassword);
                if (!input) return;
                var willShow = input.type === "password";
                input.type = willShow ? "text" : "password";
                var label = willShow ? "Sembunyikan kata sandi" : "Tampilkan kata sandi";
                button.setAttribute("aria-label", label);
                button.setAttribute("title", label);
                button.setAttribute("aria-pressed", String(willShow));
                if (!button.querySelector("svg")) {
                    button.textContent = willShow ? "Sembunyikan" : "Tampilkan";
                }
            });
        });
    }

    /* ---------------------------------------------------------------------
       Apple Spotlight Command Palette (Ctrl+K / Cmd+K / /)
       --------------------------------------------------------------------- */
    function initSpotlight() {
        var modal = document.querySelector("[data-spotlight]");
        var isMac = /mac|iphone|ipad|ipod/i.test(navigator.platform || navigator.userAgent || "");

        // Render OS-appropriate shortcut keycap (bespoke SVG cmd icon on macOS, crisp "Ctrl" on Windows/Linux)
        document.querySelectorAll("[data-shortcut-mod]").forEach(function (node) {
            if (isMac) {
                node.innerHTML = '<svg class="kw-keycap__svg" aria-hidden="true"><use href="#icon-cmd-key"></use></svg>';
            } else {
                node.textContent = "Ctrl";
            }
        });

        var searchInput = document.getElementById("global-search");
        if (!modal) {
            if (!searchInput) return;
            document.addEventListener("keydown", function (event) {
                if (isTypingTarget(event.target) || hasOpenModal()) return;
                if (event.key === "/" || ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k")) {
                    if (searchInput.offsetParent === null) return;
                    event.preventDefault();
                    searchInput.focus();
                    searchInput.select();
                }
            });
            return;
        }

        var input = modal.querySelector("[data-spotlight-input]");
        var resultsBox = modal.querySelector("[data-spotlight-results]");
        var searchUrl = modal.dataset.searchUrl || "/pencarian/";
        var profileUrl = modal.dataset.profileUrl || "/profil/";
        var settingsUrl = modal.dataset.settingsUrl || "/pengaturan/";
        var lastFocused = null;
        var currentItems = [];
        var selectedIndex = 0;

        function collectNavEntries() {
            var links = Array.prototype.slice.call(document.querySelectorAll("#kw-sidebar .kw-nav-link"));
            return links.map(function (link) {
                var labelEl = link.querySelector(".kw-nav-link__label");
                var useEl = link.querySelector("use");
                var groupEl = link.closest(".kw-nav-group");
                var groupLabel = groupEl && groupEl.querySelector(".kw-nav-group__label");
                return {
                    group: "Navigasi Cepat",
                    title: (labelEl ? labelEl.textContent : link.textContent || "").trim(),
                    sub: (groupLabel ? groupLabel.textContent.trim() + " · " : "") + link.getAttribute("href"),
                    icon: (useEl && (useEl.getAttribute("href") || useEl.getAttribute("xlink:href"))) || "#icon-arrow-right",
                    badge: link.getAttribute("aria-current") === "page" ? "Aktif" : "Buka",
                    run: function () {
                        window.location.href = link.getAttribute("href");
                    }
                };
            });
        }

        function buildWorkspaceActions() {
            var isLight = currentTheme() === "light";
            var isCollapsed = doc.classList.contains("kw-sidebar-collapsed");
            return [
                {
                    group: "Tindakan Workspace",
                    title: isLight ? "Aktifkan Mode Gelap (Obsidian)" : "Aktifkan Mode Terang (Alabaster)",
                    sub: "Ganti tampilan warna antarmuka secara instan",
                    icon: isLight ? "#icon-moon" : "#icon-sun",
                    badge: "Tema",
                    run: function () {
                        applyTheme(isLight ? "dark" : "light");
                        close(true);
                    }
                },
                {
                    group: "Tindakan Workspace",
                    title: isCollapsed ? "Bentangkan Navigasi Sidebar" : "Ciutkan Navigasi Sidebar",
                    sub: "Sesuaikan lebar panel navigasi di sisi kiri",
                    icon: "#icon-sidebar",
                    badge: "Tampilan",
                    run: function () {
                        var btn = document.querySelector("[data-sidebar-collapse]");
                        if (btn) btn.click();
                        close(true);
                    }
                },
                {
                    group: "Tindakan Workspace",
                    title: "Profil Saya",
                    sub: "Lihat identitas akun, peran aktif, dan email",
                    icon: "#icon-user",
                    badge: "Akun",
                    run: function () {
                        window.location.href = profileUrl;
                    }
                },
                {
                    group: "Tindakan Workspace",
                    title: "Pengaturan Tampilan",
                    sub: "Atur tema gelap/terang dan preferensi lokal",
                    icon: "#icon-settings",
                    badge: "Akun",
                    run: function () {
                        window.location.href = settingsUrl;
                    }
                }
            ];
        }

        function renderResults(rawQuery) {
            var q = String(rawQuery || "").trim();
            var ql = q.toLowerCase();
            var entries = [];

            if (q) {
                entries.push({
                    group: "Pencarian Global",
                    title: 'Cari "' + q + '" di seluruh KataWarga',
                    sub: "Telusuri ulasan, cluster topik, user story, dan sprint backlog",
                    icon: "#icon-search",
                    badge: "↵ Cari",
                    run: function () {
                        window.location.href = searchUrl + "?q=" + encodeURIComponent(q);
                    }
                });
            }

            var navItems = collectNavEntries();
            var actionItems = buildWorkspaceActions();

            navItems.concat(actionItems).forEach(function (item) {
                if (!ql || (item.title + " " + item.sub).toLowerCase().indexOf(ql) !== -1) {
                    entries.push(item);
                }
            });

            currentItems = entries;
            selectedIndex = 0;
            resultsBox.textContent = "";

            if (!entries.length) {
                var empty = document.createElement("div");
                empty.className = "kw-spotlight__empty";
                empty.textContent = 'Tidak ada perintah yang cocok untuk "' + q + '".';
                resultsBox.appendChild(empty);
                return;
            }

            var groups = {};
            var groupOrder = [];
            entries.forEach(function (item, idx) {
                if (!groups[item.group]) {
                    groups[item.group] = [];
                    groupOrder.push(item.group);
                }
                groups[item.group].push({ item: item, idx: idx });
            });

            groupOrder.forEach(function (groupName) {
                var section = document.createElement("div");
                section.className = "kw-spotlight__group";

                var heading = document.createElement("p");
                heading.className = "kw-spotlight__group-label";
                heading.textContent = groupName;
                section.appendChild(heading);

                groups[groupName].forEach(function (pair) {
                    var item = pair.item;
                    var btn = document.createElement("button");
                    btn.type = "button";
                    btn.className = "kw-spotlight__item" + (pair.idx === 0 ? " is-selected" : "");
                    btn.setAttribute("role", "option");
                    btn.setAttribute("aria-selected", pair.idx === 0 ? "true" : "false");
                    btn.dataset.spotlightIdx = String(pair.idx);

                    var iconWrap = document.createElement("span");
                    iconWrap.className = "kw-spotlight__item-icon";
                    iconWrap.setAttribute("aria-hidden", "true");
                    iconWrap.innerHTML = '<svg><use href="' + item.icon + '"></use></svg>';

                    var body = document.createElement("span");
                    body.className = "kw-spotlight__item-body";

                    var title = document.createElement("span");
                    title.className = "kw-spotlight__item-title";
                    title.textContent = item.title;

                    var sub = document.createElement("span");
                    sub.className = "kw-spotlight__item-sub";
                    sub.textContent = item.sub;

                    body.appendChild(title);
                    body.appendChild(sub);

                    var badge = document.createElement("span");
                    badge.className = "kw-spotlight__item-badge";
                    badge.textContent = item.badge || "";

                    btn.appendChild(iconWrap);
                    btn.appendChild(body);
                    btn.appendChild(badge);

                    btn.addEventListener("mouseenter", function () {
                        setSelected(pair.idx);
                    });
                    btn.addEventListener("click", function () {
                        item.run();
                    });

                    section.appendChild(btn);
                });

                resultsBox.appendChild(section);
            });
        }

        function setSelected(nextIndex) {
            if (!currentItems.length) return;
            selectedIndex = (nextIndex + currentItems.length) % currentItems.length;
            resultsBox.querySelectorAll("[data-spotlight-idx]").forEach(function (node) {
                var active = Number(node.dataset.spotlightIdx) === selectedIndex;
                node.classList.toggle("is-selected", active);
                node.setAttribute("aria-selected", String(active));
                if (active && typeof node.scrollIntoView === "function") {
                    node.scrollIntoView({ block: "nearest" });
                }
            });
        }

        function open(initialQuery) {
            lastFocused = document.activeElement;
            closeAllDropdowns(null);
            modal.classList.add("is-open");
            modal.setAttribute("aria-hidden", "false");
            document.body.style.overflow = "hidden";
            if (input) {
                input.value = typeof initialQuery === "string" ? initialQuery : (searchInput ? searchInput.value : "");
                renderResults(input.value);
                window.requestAnimationFrame(function () {
                    input.focus();
                    input.select();
                });
            }
        }

        function close(restoreFocus) {
            if (!modal.classList.contains("is-open")) return;
            modal.classList.remove("is-open");
            modal.setAttribute("aria-hidden", "true");
            document.body.style.overflow = "";
            if (restoreFocus && lastFocused && typeof lastFocused.focus === "function") {
                lastFocused.focus({ preventScroll: true });
            }
        }

        document.querySelectorAll("[data-spotlight-open]").forEach(function (trigger) {
            trigger.addEventListener("click", function (event) {
                event.preventDefault();
                open();
            });
        });

        modal.querySelectorAll("[data-spotlight-close]").forEach(function (closer) {
            closer.addEventListener("click", function (event) {
                event.preventDefault();
                close(true);
            });
        });

        if (input) {
            input.addEventListener("input", function () {
                renderResults(input.value);
            });

            input.addEventListener("keydown", function (event) {
                if (event.key === "Escape") {
                    event.preventDefault();
                    close(true);
                    return;
                }
                if (event.key === "ArrowDown") {
                    event.preventDefault();
                    setSelected(selectedIndex + 1);
                    return;
                }
                if (event.key === "ArrowUp") {
                    event.preventDefault();
                    setSelected(selectedIndex - 1);
                    return;
                }
                if (event.key === "Enter") {
                    event.preventDefault();
                    var picked = currentItems[selectedIndex];
                    if (picked && typeof picked.run === "function") {
                        picked.run();
                    } else if (input.value.trim()) {
                        window.location.href = searchUrl + "?q=" + encodeURIComponent(input.value.trim());
                    }
                }
            });
        }

        document.addEventListener("keydown", function (event) {
            var isCombo = (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k";
            if (isCombo) {
                event.preventDefault();
                if (modal.classList.contains("is-open")) {
                    close(true);
                } else {
                    open();
                }
                return;
            }

            if (event.key === "/" && !isTypingTarget(event.target) && !hasOpenModal()) {
                event.preventDefault();
                open("");
            }
        });
    }

    function initHtmxIntegration() {
        if (!window.htmx) return;

        function htmxTarget(elt) {
            var selector = elt.getAttribute("hx-target");
            if (!selector) return null;
            try {
                return document.querySelector(selector);
            } catch (error) {
                return null;
            }
        }

        function restoreFromHtmxEvent(event) {
            var elt = (event.detail && event.detail.elt) || event.target;
            if (!elt) return;

            // Only restore submitters that have data-kw-loading="1" to avoid enabling non-loading buttons
            if (elt.tagName === "FORM") {
                delete elt.dataset.kwSubmitting;
                elt.querySelectorAll('[data-kw-loading="1"]').forEach(function (btn) {
                    restoreSubmitter(btn);
                });
            } else {
                restoreSubmitter(elt);
                if (elt.form) {
                    delete elt.form.dataset.kwSubmitting;
                    elt.form.querySelectorAll('[data-kw-loading="1"]').forEach(function (btn) {
                        restoreSubmitter(btn);
                    });
                }
            }

            var indicator = elt.querySelector ? elt.querySelector("[data-htmx-indicator]") : null;
            if (indicator) indicator.hidden = true;
            var target = htmxTarget(elt);
            if (target) target.setAttribute("aria-busy", "false");
        }

        document.body.addEventListener("htmx:beforeRequest", function (event) {
            var indicator = event.detail.elt.querySelector("[data-htmx-indicator]");
            if (indicator) indicator.hidden = false;
            var target = htmxTarget(event.detail.elt);
            if (target) target.setAttribute("aria-busy", "true");
        });

        document.body.addEventListener("htmx:afterRequest", restoreFromHtmxEvent);
        document.body.addEventListener("htmx:responseError", restoreFromHtmxEvent);
        document.body.addEventListener("htmx:sendError", restoreFromHtmxEvent);
        document.body.addEventListener("htmx:timeout", restoreFromHtmxEvent);
    }

    function boot() {
        initTheme();
        initDesktopSidebarCollapse();
        initDropdowns();
        initSidebar();
        initModals();
        initToasts();
        initForms();
        initBoardTabs();
        initViewSwitchers();
        initMasterDetail();
        initAirbnbFilters();
        initPipelineDrawer();
        initCharts();
        initFileDrops();
        initPasswordToggles();
        initSpotlight();
        initHtmxIntegration();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", boot);
    } else {
        boot();
    }
})();
