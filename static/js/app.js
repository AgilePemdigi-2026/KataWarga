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
        doc.classList.add("kw-theme-switching");
        doc.classList.remove("light", "dark");
        doc.classList.add(next);
        doc.setAttribute("data-theme", next);
        safeStorageSet(THEME_KEY, next);
        syncThemeControls(next);
        if (document.body) {
            document.body.style.colorScheme = next;
            void document.body.offsetHeight;
        }
        document.dispatchEvent(new CustomEvent("kw:themechange", { detail: { theme: next } }));
        window.requestAnimationFrame(function () {
            window.requestAnimationFrame(function () {
                doc.classList.remove("kw-theme-switching");
            });
        });
    }

    function initTheme() {
        var stored = safeStorageGet(THEME_KEY);
        var initial = stored === "light" || stored === "dark" ? stored : "dark";
        if (!doc.classList.contains(initial)) {
            doc.classList.remove("light", "dark");
            doc.classList.add(initial);
        }
        doc.setAttribute("data-theme", initial);
        if (document.body) {
            document.body.style.colorScheme = initial;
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
       Upgraded Dependency-Free Dual-Axis Combo Chart & Period Switcher
       - Synchronized 6-gridline dual axes (Sentimen 0-5 | User Story)
       - spanGaps: false contiguous runs + isolated dots
       - Top-rounded bar <path>s, 9-layer Z-order, direct labels & collision guard
       - Async range switching (7D/1M/6M/1Y) with AbortController + theme reactivity
       --------------------------------------------------------------------- */
    var chartUid = 0;

    function buildSvgElement(name, attributes) {
        var element = document.createElementNS("http://www.w3.org/2000/svg", name);
        Object.keys(attributes || {}).forEach(function (key) {
            element.setAttribute(key, String(attributes[key]));
        });
        return element;
    }

    function parseOptionalNumber(rawVal) {
        if (rawVal === null || rawVal === undefined || rawVal === "") return null;
        var num = Number(rawVal);
        return Number.isFinite(num) ? num : null;
    }

    function clampNumber(value, min, max) {
        return Math.max(min, Math.min(max, value));
    }

    function findChartSeries(payload, key, fallbackIndex) {
        var list = payload && Array.isArray(payload.series) ? payload.series : [];
        for (var i = 0; i < list.length; i++) {
            if (list[i] && list[i].key === key) return list[i];
        }
        return list[fallbackIndex] || null;
    }

    function splitContiguousRuns(points) {
        var runs = [];
        var current = [];
        for (var i = 0; i < points.length; i++) {
            if (points[i]) {
                current.push(points[i]);
            } else if (current.length) {
                runs.push(current);
                current = [];
            }
        }
        if (current.length) runs.push(current);
        return runs;
    }

    function buildSmoothPath(points, minY, maxY) {
        if (!points.length) return "";
        if (points.length === 1) return "M " + points[0].x.toFixed(2) + " " + points[0].y.toFixed(2);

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
            cp1y = clampNumber(cp1y, minY, maxY);
            cp2y = clampNumber(cp2y, minY, maxY);

            d += " C " +
                cp1x.toFixed(2) + " " + cp1y.toFixed(2) + ", " +
                cp2x.toFixed(2) + " " + cp2y.toFixed(2) + ", " +
                p2.x.toFixed(2) + " " + p2.y.toFixed(2);
        }
        return d;
    }

    function buildRoundedTopBarPath(x, top, width, bottom, radius) {
        var right = x + width;
        var r = Math.max(0, Math.min(radius, width / 2, bottom - top));
        return (
            "M " + x.toFixed(2) + " " + bottom.toFixed(2) +
            " L " + x.toFixed(2) + " " + (top + r).toFixed(2) +
            " A " + r.toFixed(2) + " " + r.toFixed(2) + " 0 0 1 " + (x + r).toFixed(2) + " " + top.toFixed(2) +
            " L " + (right - r).toFixed(2) + " " + top.toFixed(2) +
            " A " + r.toFixed(2) + " " + r.toFixed(2) + " 0 0 1 " + right.toFixed(2) + " " + (top + r).toFixed(2) +
            " L " + right.toFixed(2) + " " + bottom.toFixed(2) + " Z"
        );
    }

    function selectVisibleLabelMask(values, isValidFn, slotWidth, xFor, mode) {
        var mask = new Array(values.length);
        for (var i = 0; i < mask.length; i++) mask[i] = false;

        if (slotWidth >= 28) {
            for (var j = 0; j < values.length; j++) {
                if (isValidFn(values[j])) mask[j] = true;
            }
            return mask;
        }

        if (mode === "stories") {
            if (slotWidth < 12) return mask;
            var acceptedBarX = [];
            for (var b = 0; b < values.length; b++) {
                if (!isValidFn(values[b])) continue;
                var bx = xFor(b);
                var barCrowded = acceptedBarX.some(function (ax) {
                    return Math.abs(bx - ax) < 24;
                });
                if (!barCrowded) {
                    mask[b] = true;
                    acceptedBarX.push(bx);
                }
            }
            return mask;
        }

        if (slotWidth < 14) return mask;

        // Narrow slots (14 <= slotWidth < 28): keep key extrema & endpoints >= 28px apart
        var validIndices = [];
        var maxIdx = -1;
        var minIdx = -1;
        for (var k = 0; k < values.length; k++) {
            if (!isValidFn(values[k])) continue;
            validIndices.push(k);
            if (maxIdx === -1 || values[k] > values[maxIdx]) maxIdx = k;
            if (minIdx === -1 || values[k] < values[minIdx]) minIdx = k;
        }
        if (!validIndices.length) return mask;

        var firstIdx = validIndices[0];
        var lastIdx = validIndices[validIndices.length - 1];
        var candidates = [maxIdx, minIdx, firstIdx, lastIdx];
        var acceptedX = [];

        candidates.forEach(function (idx) {
            if (idx < 0 || mask[idx]) return;
            var cx = xFor(idx);
            var crowded = acceptedX.some(function (ax) {
                return Math.abs(cx - ax) < 28;
            });
            if (!crowded) {
                mask[idx] = true;
                acceptedX.push(cx);
            }
        });

        return mask;
    }

    function initCharts() {
        document.querySelectorAll("[data-dashboard-chart]").forEach(function (card) {
            var endpoint = card.dataset.chartEndpoint || "";
            var chartPanel = card.querySelector("[data-chart-panel]");
            var emptyPanel = card.querySelector("[data-chart-empty]");
            var emptyTextNode = card.querySelector("[data-chart-empty-text]");
            var container = card.querySelector("[data-chart-canvas]") ||
                card.querySelector("[data-chart-source]") ||
                card.querySelector(".kw-chart");
            var avgPill = card.querySelector("[data-chart-avg-pill]");
            var avgValueNode = card.querySelector("[data-chart-avg-value]");
            var avgStarNode = card.querySelector("[data-chart-avg-star]");
            var periodGroup = card.querySelector("[data-chart-periods]");
            var periodButtons = periodGroup
                ? Array.prototype.slice.call(periodGroup.querySelectorAll("[data-chart-range]"))
                : [];
            var liveStatusNode = card.querySelector("[data-chart-live-status]");
            var errorNode = card.querySelector("[data-chart-error]");

            if (!container) return;

            function buttonRange(btn) {
                return String(btn.dataset.chartRange || "").trim().toUpperCase();
            }

            var initialPayload = null;
            if (container.dataset.chartSource) {
                var source = document.getElementById(container.dataset.chartSource);
                if (source) {
                    try {
                        initialPayload = JSON.parse(source.textContent);
                    } catch (error) {
                        initialPayload = null;
                    }
                }
            }

            var activeBtn = periodButtons.find(function (btn) {
                return btn.classList.contains("is-active") || btn.getAttribute("aria-pressed") === "true";
            }) || periodButtons[0] || null;

            var state = {
                payload: initialPayload,
                committedRange: String(
                    (initialPayload && initialPayload.range) ||
                    (activeBtn && buttonRange(activeBtn)) ||
                    "6M"
                ).toUpperCase(),
                controller: null,
                requestSeq: 0,
                hasError: false
            };

            var renderTimer = null;
            var lastSize = "";
            var gradId = "kw-chart-grad-" + (++chartUid);
            var observer = null;
            var onResize = null;

            function setActiveButton(rangeKey) {
                periodButtons.forEach(function (btn) {
                    var active = buttonRange(btn) === rangeKey;
                    btn.classList.toggle("is-active", active);
                    btn.setAttribute("aria-pressed", String(active));
                });
            }

            function updateAvgPill(payload) {
                var avg = parseOptionalNumber(payload ? payload.avg_rating : null);
                var periodLabel = (payload && payload.period_label) ? String(payload.period_label) : "";
                var hasAvg = avg !== null;
                if (avgStarNode) {
                    if (hasAvg) {
                        avgStarNode.removeAttribute("hidden");
                    } else {
                        avgStarNode.setAttribute("hidden", "");
                    }
                }
                if (hasAvg) {
                    var formatted = avg.toFixed(1);
                    if (avgValueNode) avgValueNode.textContent = formatted;
                    if (avgPill) {
                        avgPill.setAttribute(
                            "aria-label",
                            "Rata-rata rating " + (periodLabel ? periodLabel + ": " : "") + formatted + " dari 5"
                        );
                    }
                } else {
                    if (avgValueNode) avgValueNode.textContent = "—";
                    if (avgPill) avgPill.setAttribute("aria-label", "Rata-rata rating belum tersedia");
                }
            }

            function render() {
                var payload = state.payload;
                if (!payload || payload.has_data === false) return;
                if (chartPanel && chartPanel.hidden) return;

                var labels = Array.isArray(payload.labels) ? payload.labels : [];
                var tooltipLabels = Array.isArray(payload.tooltip_labels) ? payload.tooltip_labels : labels;
                var sentimentSeries = findChartSeries(payload, "sentiment", 0);
                var storySeries = findChartSeries(payload, "stories", 1);
                if (!labels.length || !sentimentSeries) return;

                var colCount = labels.length;
                var sentRaw = Array.isArray(sentimentSeries.values) ? sentimentSeries.values : [];
                var storyRaw = storySeries && Array.isArray(storySeries.values) ? storySeries.values : [];

                var sentimentValues = [];
                var storyValues = [];
                var maxUserStory = 0;

                for (var idx = 0; idx < colCount; idx++) {
                    var sVal = parseOptionalNumber(sentRaw[idx]);
                    sentimentValues.push(sVal === null ? null : clampNumber(sVal, 0, 5));

                    var bVal = parseOptionalNumber(storyRaw[idx]);
                    var safeStory = bVal === null ? 0 : Math.max(0, Math.round(bVal));
                    storyValues.push(safeStory);
                    if (safeStory > maxUserStory) maxUserStory = safeStory;
                }

                // Synchronized 5-interval (6-line) dual axes
                var rightMax = Math.max(5, Math.ceil(maxUserStory / 5) * 5);
                var rightStep = rightMax / 5;

                var width = Math.max(container.clientWidth || 0, 240);
                var height = Math.max(container.clientHeight || 0, 225);
                var padding = {
                    top: 40,
                    right: Math.max(36, 16 + String(rightMax).length * 8),
                    bottom: 34,
                    left: 34
                };
                var plotWidth = Math.max(width - padding.left - padding.right, 100);
                var plotHeight = Math.max(height - padding.top - padding.bottom, 100);
                var baselineY = padding.top + plotHeight;

                var slotWidth = plotWidth / Math.max(colCount, 1);
                var barWidth = Math.max(slotWidth >= 14 ? 12 : 5, Math.min(32, slotWidth * 0.72));

                function xFor(index) {
                    return colCount === 1
                        ? padding.left + plotWidth / 2
                        : padding.left + slotWidth * index + slotWidth / 2;
                }

                function yForSentiment(value) {
                    return baselineY - (clampNumber(value, 0, 5) / 5) * plotHeight;
                }

                function yForStories(value) {
                    return baselineY - (Math.max(0, value) / rightMax) * plotHeight;
                }

                var sentimentColor = cssVar("--kw-chart-sentiment", "#A78BFA");
                var sentimentStopColor = cssVar("--kw-chart-sentiment-stop", sentimentColor);
                var areaOpacity = cssVar("--kw-chart-area-opacity", "0.24");
                var storyColor = cssVar("--kw-chart-story", "#34D399");
                var ariaLabel = payload.aria_label || "Grafik tren sentimen dan user story";

                var svg = buildSvgElement("svg", {
                    viewBox: "0 0 " + width + " " + height,
                    role: "img",
                    "aria-label": ariaLabel
                });

                var titleEl = buildSvgElement("title", {});
                titleEl.textContent = ariaLabel;
                svg.appendChild(titleEl);

                // Vertical gradient definition for sentiment area fill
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
                    "stop-color": sentimentStopColor,
                    "stop-opacity": areaOpacity
                }));
                gradient.appendChild(buildSvgElement("stop", {
                    offset: "100%",
                    "stop-color": sentimentStopColor,
                    "stop-opacity": "0.0"
                }));
                defs.appendChild(gradient);
                svg.appendChild(defs);

                // Exact 9-layer back-to-front <g> hierarchy
                var layerAxes = buildSvgElement("g", { class: "kw-chart-layer-axes" });
                var layerCrosshair = buildSvgElement("g", { class: "kw-chart-layer-crosshair" });
                var layerBars = buildSvgElement("g", { class: "kw-chart-layer-bars" });
                var layerBarLabels = buildSvgElement("g", { class: "kw-chart-layer-bar-labels" });
                var layerArea = buildSvgElement("g", { class: "kw-chart-layer-area" });
                var layerLine = buildSvgElement("g", { class: "kw-chart-layer-line" });
                var layerPoints = buildSvgElement("g", { class: "kw-chart-layer-points" });
                var layerSentLabels = buildSvgElement("g", { class: "kw-chart-layer-sent-labels" });
                var layerHits = buildSvgElement("g", { class: "kw-chart-layer-hits" });

                svg.appendChild(layerAxes);
                svg.appendChild(layerCrosshair);
                svg.appendChild(layerBars);
                svg.appendChild(layerBarLabels);
                svg.appendChild(layerArea);
                svg.appendChild(layerLine);
                svg.appendChild(layerPoints);
                svg.appendChild(layerSentLabels);
                svg.appendChild(layerHits);

                // Layer 1: Color-coded dual axis titles, 6 synchronized gridlines & ticks, thinned X ticks
                var leftTitle = buildSvgElement("text", {
                    x: padding.left,
                    y: 14,
                    "text-anchor": "start",
                    class: "kw-chart-axis-title kw-chart-axis-title--left"
                });
                leftTitle.textContent = "Sentimen";
                layerAxes.appendChild(leftTitle);

                var rightTitle = buildSvgElement("text", {
                    x: width - padding.right,
                    y: 14,
                    "text-anchor": "end",
                    class: "kw-chart-axis-title kw-chart-axis-title--right"
                });
                rightTitle.textContent = "User Story";
                layerAxes.appendChild(rightTitle);

                for (var gridIdx = 0; gridIdx <= 5; gridIdx++) {
                    var gy = baselineY - (gridIdx / 5) * plotHeight;
                    layerAxes.appendChild(buildSvgElement("line", {
                        x1: padding.left.toFixed(2),
                        x2: (width - padding.right).toFixed(2),
                        y1: gy.toFixed(2),
                        y2: gy.toFixed(2),
                        class: gridIdx === 0 ? "kw-chart-grid kw-chart-grid--baseline" : "kw-chart-grid"
                    }));

                    var leftTick = buildSvgElement("text", {
                        x: (padding.left - 10).toFixed(2),
                        y: (gy + 4).toFixed(2),
                        "text-anchor": "end",
                        class: "kw-chart-axis kw-chart-axis--left"
                    });
                    leftTick.textContent = String(gridIdx);
                    layerAxes.appendChild(leftTick);

                    var rightTick = buildSvgElement("text", {
                        x: (width - padding.right + 10).toFixed(2),
                        y: (gy + 4).toFixed(2),
                        "text-anchor": "start",
                        class: "kw-chart-axis kw-chart-axis--right"
                    });
                    rightTick.textContent = String(gridIdx * rightStep);
                    layerAxes.appendChild(rightTick);
                }

                var minLabelStepPx = colCount > 15 ? 58 : (colCount > 8 ? 30 : 40);
                var xTickStep = Math.max(1, Math.ceil(minLabelStepPx / slotWidth));
                var tickIndexSet = {};
                if (xTickStep <= 1 || colCount <= 2) {
                    for (var tIdx = 0; tIdx < colCount; tIdx++) {
                        tickIndexSet[tIdx] = true;
                    }
                } else {
                    var tickIntervals = Math.max(1, Math.floor((colCount - 1) / xTickStep));
                    for (var stepIdx = 0; stepIdx <= tickIntervals; stepIdx++) {
                        tickIndexSet[Math.round((stepIdx * (colCount - 1)) / tickIntervals)] = true;
                    }
                }
                labels.forEach(function (labelText, i) {
                    if (!tickIndexSet[i]) return;

                    var xLabel = buildSvgElement("text", {
                        x: xFor(i).toFixed(2),
                        y: (height - 10).toFixed(2),
                        "text-anchor": "middle",
                        class: "kw-chart-axis"
                    });
                    xLabel.textContent = String(labelText);
                    layerAxes.appendChild(xLabel);
                });

                // Layer 2: Crosshair
                var crosshair = buildSvgElement("line", {
                    x1: padding.left.toFixed(2),
                    x2: padding.left.toFixed(2),
                    y1: padding.top.toFixed(2),
                    y2: baselineY.toFixed(2),
                    class: "kw-chart-crosshair"
                });
                layerCrosshair.appendChild(crosshair);

                // Precompute column coordinates & direct label visibility / collision positions
                var barNodes = new Array(colCount);
                var pointNodes = new Array(colCount);
                var sentimentPoints = new Array(colCount);
                var barTops = new Array(colCount);
                var barHeights = new Array(colCount);

                for (var c = 0; c < colCount; c++) {
                    var cx = xFor(c);
                    var sv = sentimentValues[c];
                    sentimentPoints[c] = sv === null
                        ? null
                        : { index: c, x: cx, y: yForSentiment(sv), value: sv };

                    var bv = storyValues[c];
                    if (bv > 0) {
                        var bh = Math.max(4, baselineY - yForStories(bv));
                        barHeights[c] = bh;
                        barTops[c] = baselineY - bh;
                    } else {
                        barHeights[c] = 0;
                        barTops[c] = null;
                    }
                }

                var sentLabelMask = selectVisibleLabelMask(
                    sentimentValues,
                    function (v) { return v !== null; },
                    slotWidth,
                    xFor,
                    "sentiment"
                );
                var storyLabelMask = selectVisibleLabelMask(
                    storyValues,
                    function (v) { return v > 0; },
                    slotWidth,
                    xFor,
                    "stories"
                );

                // Layer 3 & 4: Bars (top-rounded <path> when > 0) + Bar data labels (with collision guard)
                // Layer 8 positions computed alongside for same-column vertical separation
                var sentLabelYByCol = new Array(colCount);

                for (var i = 0; i < colCount; i++) {
                    var colX = xFor(i);
                    var sPt = sentimentPoints[i];
                    var bVal = storyValues[i];
                    var barTopY = barTops[i];
                    var barH = barHeights[i];
                    var sentVisible = Boolean(sentLabelMask[i]);
                    var barVisible = Boolean(storyLabelMask[i]);

                    var sentLabelY = sPt ? (sPt.y - 11) : null;
                    var barLabelY = barTopY !== null ? (barTopY - 7) : null;

                    if (barVisible && sPt && barTopY !== null) {
                        var dotY = sPt.y;
                        var topBarLabelY = sentVisible
                            ? Math.min(barTopY - 7, sentLabelY - 13)
                            : Math.min(barTopY - 7, dotY - 14);

                        if (
                            Math.abs(barLabelY - dotY) < 14 ||
                            (sentVisible && Math.abs(barLabelY - sentLabelY) < 14)
                        ) {
                            if (dotY <= barTopY + 8) {
                                var insideY = barH >= 22 ? Math.max(barTopY + 14, dotY + 16) : Infinity;
                                if (insideY <= baselineY - 6) {
                                    barLabelY = insideY;
                                } else if (topBarLabelY >= padding.top - 10) {
                                    barLabelY = topBarLabelY;
                                } else if (sentVisible && dotY + 18 <= baselineY) {
                                    sentLabelY = dotY + 16;
                                }
                            } else if (sentVisible) {
                                if (dotY + 18 <= baselineY) {
                                    sentLabelY = dotY + 16;
                                } else {
                                    barLabelY = Math.min(barTopY - 7, sentLabelY - 13);
                                }
                            }
                        }
                    }

                    sentLabelYByCol[i] = sentLabelY;

                    if (bVal > 0 && barTopY !== null) {
                        var barPath = buildSvgElement("path", {
                            d: buildRoundedTopBarPath(
                                colX - barWidth / 2,
                                barTopY,
                                barWidth,
                                baselineY,
                                6
                            ),
                            class: "kw-chart-bar"
                        });
                        layerBars.appendChild(barPath);
                        barNodes[i] = barPath;

                        if (storyLabelMask[i] && barLabelY !== null) {
                            var barText = buildSvgElement("text", {
                                x: colX.toFixed(2),
                                y: barLabelY.toFixed(2),
                                class: "kw-chart-data-label kw-chart-data-label--stories"
                            });
                            barText.textContent = String(Math.round(bVal));
                            layerBarLabels.appendChild(barText);
                        }
                    }
                }

                // Layer 5 & 6: Contiguous non-null sentiment runs >= 2 (spanGaps: false)
                var runs = splitContiguousRuns(sentimentPoints);
                runs.forEach(function (run) {
                    if (run.length < 2) return;
                    var smoothLine = buildSmoothPath(run, padding.top, baselineY);
                    var firstPt = run[0];
                    var lastPt = run[run.length - 1];
                    var areaPath = smoothLine +
                        " L " + lastPt.x.toFixed(2) + " " + baselineY.toFixed(2) +
                        " L " + firstPt.x.toFixed(2) + " " + baselineY.toFixed(2) + " Z";

                    layerArea.appendChild(buildSvgElement("path", {
                        d: areaPath,
                        class: "kw-chart-area",
                        fill: "url(#" + gradId + ")"
                    }));

                    layerLine.appendChild(buildSvgElement("path", {
                        d: smoothLine,
                        class: "kw-chart-line"
                    }));
                });

                // Layer 7 & 8: Marker dots (including isolated 1-point runs) & sentiment labels
                for (var pIdx = 0; pIdx < colCount; pIdx++) {
                    var pt = sentimentPoints[pIdx];
                    if (!pt) continue;

                    var circle = buildSvgElement("circle", {
                        cx: pt.x.toFixed(2),
                        cy: pt.y.toFixed(2),
                        r: "4.5",
                        class: "kw-chart-point"
                    });
                    layerPoints.appendChild(circle);
                    pointNodes[pIdx] = circle;

                    if (sentLabelMask[pIdx] && sentLabelYByCol[pIdx] !== null) {
                        var sentText = buildSvgElement("text", {
                            x: pt.x.toFixed(2),
                            y: sentLabelYByCol[pIdx].toFixed(2),
                            class: "kw-chart-data-label kw-chart-data-label--sentiment"
                        });
                        sentText.textContent = pt.value.toFixed(1);
                        layerSentLabels.appendChild(sentText);
                    }
                }

                // XSS-safe tooltip (constructed solely via DOM nodes & textContent)
                var tooltip = document.createElement("div");
                tooltip.className = "kw-chart-tooltip";
                tooltip.hidden = true;

                function highlightIndex(index) {
                    var cx = xFor(index);
                    crosshair.setAttribute("x1", cx.toFixed(2));
                    crosshair.setAttribute("x2", cx.toFixed(2));
                    crosshair.classList.add("is-visible");

                    pointNodes.forEach(function (node, idx) {
                        if (!node) return;
                        var active = idx === index;
                        node.classList.toggle("is-active", active);
                        node.setAttribute("r", active ? "6" : "4.5");
                    });
                    barNodes.forEach(function (node, idx) {
                        if (node) node.classList.toggle("is-active", idx === index);
                    });

                    tooltip.textContent = "";
                    var heading = document.createElement("strong");
                    heading.className = "kw-chart-tooltip__title";
                    heading.textContent = String(tooltipLabels[index] || labels[index] || "");
                    tooltip.appendChild(heading);

                    // Sentimen row
                    var sRow = document.createElement("div");
                    sRow.className = "kw-chart-tooltip__row";
                    var sSwatch = document.createElement("span");
                    sSwatch.className = "kw-chart-tooltip__swatch";
                    sSwatch.style.background = sentimentColor;
                    sRow.appendChild(sSwatch);
                    var sName = document.createElement("span");
                    sName.textContent = String(sentimentSeries.name || "Rata-rata sentimen");
                    sRow.appendChild(sName);
                    var sValNode = document.createElement("strong");
                    var sVal = sentimentValues[index];
                    if (sVal === null) {
                        sValNode.className = "kw-chart-tooltip__value kw-chart-tooltip__value--muted";
                        sValNode.textContent = "— (belum ada ulasan)";
                    } else {
                        sValNode.className = "kw-chart-tooltip__value";
                        sValNode.textContent = sVal.toFixed(1) + " / 5";
                    }
                    sRow.appendChild(sValNode);
                    tooltip.appendChild(sRow);

                    // User Story row
                    var bRow = document.createElement("div");
                    bRow.className = "kw-chart-tooltip__row";
                    var bSwatch = document.createElement("span");
                    bSwatch.className = "kw-chart-tooltip__swatch";
                    bSwatch.style.background = storyColor;
                    bRow.appendChild(bSwatch);
                    var bName = document.createElement("span");
                    bName.textContent = String((storySeries && storySeries.name) || "User Story dibuat");
                    bRow.appendChild(bName);
                    var bValNode = document.createElement("strong");
                    bValNode.className = "kw-chart-tooltip__value";
                    bValNode.textContent = String(Math.round(storyValues[index])) + " story";
                    bRow.appendChild(bValNode);
                    tooltip.appendChild(bRow);

                    // Measure & clamp inside container bounds; flip below if near top edge
                    tooltip.style.visibility = "hidden";
                    tooltip.hidden = false;
                    var tipW = tooltip.offsetWidth || 184;
                    var tipH = tooltip.offsetHeight || 74;
                    var clampWidth = container.clientWidth || width;
                    var halfW = tipW / 2;
                    var minCenter = halfW + 8;
                    var maxCenter = Math.max(minCenter, clampWidth - halfW - 8);
                    var clampedCenter = clampNumber(cx * (clampWidth / width), minCenter, maxCenter);

                    var dotY = sentimentPoints[index] ? sentimentPoints[index].y : null;
                    var barTopY = barTops[index];
                    var anchorY = (dotY !== null && barTopY !== null)
                        ? Math.min(dotY, barTopY)
                        : (dotY !== null ? dotY : (barTopY !== null ? barTopY : baselineY - 30));

                    var topPx = (anchorY - tipH - 12 < 0)
                        ? Math.min(height - tipH - 6, anchorY + 14)
                        : (anchorY - tipH - 12);

                    tooltip.style.left = clampedCenter.toFixed(1) + "px";
                    tooltip.style.top = Math.max(4, topPx).toFixed(1) + "px";
                    tooltip.style.visibility = "";
                }

                function clearHighlight() {
                    crosshair.classList.remove("is-visible");
                    pointNodes.forEach(function (node) {
                        if (!node) return;
                        node.classList.remove("is-active");
                        node.setAttribute("r", "4.5");
                    });
                    barNodes.forEach(function (node) {
                        if (node) node.classList.remove("is-active");
                    });
                    tooltip.hidden = true;
                }

                // Layer 9: Full-column hit zones & keyboard-focusable column targets
                var focusableHits = [];
                for (var hIdx = 0; hIdx < colCount; hIdx++) {
                    (function (colIdx) {
                        var hitAttrs = {
                            x: (padding.left + slotWidth * colIdx).toFixed(2),
                            y: padding.top.toFixed(2),
                            width: slotWidth.toFixed(2),
                            height: plotHeight.toFixed(2),
                            class: "kw-chart-hit"
                        };

                        var hasBucketData = sentimentValues[colIdx] !== null || storyValues[colIdx] > 0;
                        if (hasBucketData) {
                            var labelFull = String(tooltipLabels[colIdx] || labels[colIdx] || "");
                            var sentTextDesc = sentimentValues[colIdx] === null
                                ? "belum ada ulasan"
                                : sentimentValues[colIdx].toFixed(1) + " dari 5";
                            hitAttrs.tabindex = "0";
                            hitAttrs.role = "img";
                            hitAttrs["aria-label"] = labelFull + ": sentimen " + sentTextDesc +
                                ", " + Math.round(storyValues[colIdx]) + " user story";
                        }

                        var hitRect = buildSvgElement("rect", hitAttrs);
                        hitRect.addEventListener("mouseenter", function () { highlightIndex(colIdx); });
                        hitRect.addEventListener("click", function () { highlightIndex(colIdx); });
                        hitRect.addEventListener("mouseleave", clearHighlight);

                        if (hasBucketData) {
                            focusableHits.push(hitRect);
                            hitRect.addEventListener("focus", function () { highlightIndex(colIdx); });
                            hitRect.addEventListener("blur", clearHighlight);
                            hitRect.addEventListener("keydown", function (event) {
                                if (event.key === "Escape") {
                                    clearHighlight();
                                    return;
                                }
                                if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
                                    var pos = focusableHits.indexOf(hitRect);
                                    if (pos === -1 || focusableHits.length < 2) return;
                                    event.preventDefault();
                                    var nextPos = event.key === "ArrowRight"
                                        ? (pos + 1) % focusableHits.length
                                        : (pos - 1 + focusableHits.length) % focusableHits.length;
                                    focusableHits[nextPos].focus();
                                }
                            });
                        }

                        layerHits.appendChild(hitRect);
                    })(hIdx);
                }

                svg.addEventListener("mouseleave", clearHighlight);

                container.innerHTML = "";
                container.appendChild(svg);
                container.appendChild(tooltip);
                lastSize = container.clientWidth + "x" + container.clientHeight;
            }

            function onThemeChange() {
                if (!card.isConnected) {
                    teardown();
                    return;
                }
                if (state.payload && state.payload.has_data !== false && (!chartPanel || !chartPanel.hidden)) {
                    scheduleRender();
                }
            }

            function teardown() {
                if (renderTimer) {
                    window.cancelAnimationFrame(renderTimer);
                    renderTimer = null;
                }
                if (state.controller) {
                    state.controller.abort();
                    state.controller = null;
                }
                if (observer) {
                    observer.disconnect();
                    observer = null;
                }
                if (onResize) {
                    window.removeEventListener("resize", onResize);
                    onResize = null;
                }
                document.removeEventListener("kw:themechange", onThemeChange);
                window.removeEventListener("pagehide", teardown);
            }

            function scheduleRender() {
                if (!card.isConnected) {
                    teardown();
                    return;
                }
                if (renderTimer) window.cancelAnimationFrame(renderTimer);
                renderTimer = window.requestAnimationFrame(function () {
                    renderTimer = null;
                    if (!card.isConnected) {
                        teardown();
                        return;
                    }
                    render();
                });
            }

            function applyPayload(nextPayload) {
                if (!nextPayload || typeof nextPayload !== "object") return;
                var rangeKey = String(nextPayload.range || state.committedRange).toUpperCase();
                state.payload = nextPayload;
                state.committedRange = rangeKey;
                setActiveButton(rangeKey);
                updateAvgPill(nextPayload);

                if (errorNode) {
                    errorNode.hidden = true;
                    errorNode.textContent = "";
                }

                var labels = Array.isArray(nextPayload.labels) ? nextPayload.labels : [];
                var sentSeries = findChartSeries(nextPayload, "sentiment", 0);
                var storySeries = findChartSeries(nextPayload, "stories", 1);
                var inferredHasData = Boolean(
                    labels.length && (
                        (sentSeries && Array.isArray(sentSeries.values) && sentSeries.values.some(function (v) {
                            return parseOptionalNumber(v) !== null;
                        })) ||
                        (storySeries && Array.isArray(storySeries.values) && storySeries.values.some(function (v) {
                            var n = parseOptionalNumber(v);
                            return n !== null && n > 0;
                        }))
                    )
                );
                var hasData = nextPayload.has_data !== undefined ? Boolean(nextPayload.has_data) : inferredHasData;

                if (!hasData) {
                    if (chartPanel) chartPanel.hidden = true;
                    if (emptyPanel) emptyPanel.hidden = false;
                    if (emptyTextNode && nextPayload.empty_message) {
                        emptyTextNode.textContent = String(nextPayload.empty_message);
                    }
                    container.innerHTML = "";
                    lastSize = "0x0";
                    if (liveStatusNode) {
                        liveStatusNode.textContent = String(
                            nextPayload.empty_message || "Belum ada data grafik untuk periode ini."
                        );
                    }
                    return;
                }

                if (emptyPanel) emptyPanel.hidden = true;
                if (chartPanel) chartPanel.hidden = false;
                lastSize = "";
                render();
                if (liveStatusNode) {
                    liveStatusNode.textContent = String(
                        nextPayload.aria_label || "Grafik diperbarui."
                    );
                }
            }

            function selectRange(targetRange) {
                var rangeKey = String(targetRange || "").trim().toUpperCase();
                if (!rangeKey || !endpoint || typeof window.fetch !== "function") return;
                if (rangeKey === state.committedRange && !state.hasError && !state.controller) return;

                if (state.controller) {
                    state.controller.abort();
                }

                var controller = typeof window.AbortController === "function" ? new window.AbortController() : null;
                state.controller = controller;
                var reqSeq = ++state.requestSeq;

                setActiveButton(rangeKey);
                if (errorNode) {
                    errorNode.hidden = true;
                    errorNode.textContent = "";
                }
                card.setAttribute("aria-busy", "true");
                card.classList.add("is-loading");

                var separator = endpoint.indexOf("?") === -1 ? "?" : "&";
                var url = endpoint + separator + "range=" + encodeURIComponent(rangeKey);

                window.fetch(url, {
                    method: "GET",
                    headers: {
                        "X-Requested-With": "XMLHttpRequest",
                        "Accept": "application/json"
                    },
                    credentials: "same-origin",
                    signal: controller ? controller.signal : undefined
                }).then(function (response) {
                    var ct = response.headers ? (response.headers.get("content-type") || "") : "";
                    if (response.redirected || ct.indexOf("application/json") === -1) {
                        var sessionError = new Error("Sesi login berakhir. Muat ulang halaman untuk masuk kembali.");
                        sessionError.isSessionExpired = true;
                        throw sessionError;
                    }
                    if (!response.ok) {
                        throw new Error("HTTP " + response.status);
                    }
                    return response.json();
                }).then(function (json) {
                    if (reqSeq !== state.requestSeq) return;
                    state.controller = null;
                    state.hasError = false;
                    card.setAttribute("aria-busy", "false");
                    card.classList.remove("is-loading");
                    applyPayload(json);
                }).catch(function (error) {
                    if (reqSeq !== state.requestSeq) {
                        return;
                    }
                    state.controller = null;
                    card.setAttribute("aria-busy", "false");
                    card.classList.remove("is-loading");
                    setActiveButton(state.committedRange);

                    if (error && error.name === "AbortError") {
                        return;
                    }

                    state.hasError = true;
                    var msg = (error && error.isSessionExpired)
                        ? error.message
                        : "Gagal memuat data periode grafik.";
                    if (errorNode) {
                        errorNode.textContent = msg;
                        errorNode.hidden = false;
                    }
                    if (liveStatusNode) {
                        liveStatusNode.textContent = msg;
                    }
                });
            }

            if (periodButtons.length) {
                periodButtons.forEach(function (btn, btnIdx) {
                    btn.addEventListener("click", function (event) {
                        event.preventDefault();
                        selectRange(buttonRange(btn));
                    });

                    btn.addEventListener("keydown", function (event) {
                        var nextIdx = -1;
                        if (event.key === "ArrowRight") {
                            nextIdx = (btnIdx + 1) % periodButtons.length;
                        } else if (event.key === "ArrowLeft") {
                            nextIdx = (btnIdx - 1 + periodButtons.length) % periodButtons.length;
                        } else if (event.key === "Home") {
                            nextIdx = 0;
                        } else if (event.key === "End") {
                            nextIdx = periodButtons.length - 1;
                        }
                        if (nextIdx !== -1) {
                            event.preventDefault();
                            periodButtons[nextIdx].focus();
                        }
                    });
                });
            }

            if (state.payload && state.payload.has_data !== false && (!chartPanel || !chartPanel.hidden)) {
                render();
            }

            if (window.ResizeObserver) {
                observer = new ResizeObserver(function () {
                    if (!card.isConnected) {
                        teardown();
                        return;
                    }
                    if (chartPanel && chartPanel.hidden) return;
                    var nextSize = container.clientWidth + "x" + container.clientHeight;
                    if (nextSize === lastSize) return;
                    lastSize = nextSize;
                    scheduleRender();
                });
                lastSize = container.clientWidth + "x" + container.clientHeight;
                observer.observe(container);
            } else {
                onResize = function () {
                    if (!card.isConnected) {
                        teardown();
                        return;
                    }
                    if (!chartPanel || !chartPanel.hidden) scheduleRender();
                };
                window.addEventListener("resize", onResize);
            }

            document.addEventListener("kw:themechange", onThemeChange);
            window.addEventListener("pagehide", teardown);
        });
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
                    var iconSvg = buildSvgElement("svg", {});
                    iconSvg.appendChild(buildSvgElement("use", { href: item.icon }));
                    iconWrap.appendChild(iconSvg);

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
