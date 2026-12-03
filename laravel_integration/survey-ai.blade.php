<div class="container-fluid">
    @livewire('survey.survey-sidebar-new')
    <div class="dashboardMain mainSection d-flex flex-column h-100">
        @include('layouts.survey-nav-header')
        <div class="contentDiv d-flex justify-content-center overflow-hidden">
            {{-- previewShow --}}
            <div class="newChatLeft w-100 d-flex flex-column justify-content-center overflow-hidden align-items-start">
                <div class="maintxt d-flex flex-column w-100">
                    <div class="chatInner text-center d-flex flex-wrap ">
                        @if (!$chatOn)
                            <div class="w-100 my-auto">
                                <figure class="lottieFigure">
                                    <lottie-player src="{{ asset('ai-images/hand.json') }}" background="transparent"
                                        speed="1" style="width: 35px; height: 35px;margin: auto;" loop
                                        autoplay></lottie-player>
                                </figure>
                                <h1 class="mb-3">
                                    <b class="d-block">{{ __('Welcome !') }}</b>
                                    {{ __('Share what you\'re looking for,') }} <br>{{ __('and I’ll build it for you in a right way.') }}
                                </h1>
                                <p>{{ __('Use newly added prompts below to start a conversation') }}</p>
                            </div>
                        @endif
                        @if ($chatOn)
                            <div class="queryBody mt-4 w-100">
                                <div class="queryGroup">
                                    <div class="queryOut">
                                        <div class="d-flex align-items-center gap-2 justify-content-end w-100">
                                            <div class="queryTxt">
                                                <h4>{{ $typeOfSurvey }}</h4>
                                            </div>
                                            <div class="profile">
                                                <img src="{{ asset('ai-images/user-1.png') }}" alt="">
                                            </div>
                                        </div>
                                    </div>
                                    <div class="queryBody text-start">
                                        @foreach ($chatMessages as $index => $chat)
                                            @if ($chat['type'] === 'ai')
                                                <div class="queryIn ">
                                                    <div class="profile">
                                                        <img src="{{ asset('ai-images/cxm.png') }}" alt="">
                                                    </div>
                                                    <div>
                                                        <div class="queryTxt mb-2">
                                                            <p> {{ $chat['question'] }}</p>
                                                        </div>

                                                        @if (!empty($chat['options']))
                                                            <div class="queryTxt">
                                                                <div
                                                                    class="d-flex flex-wrap align-items-center gap-2 questionButton">
                                                                    @foreach ($chat['options'] as $opt)
                                                                        @if (strtolower(trim($opt)) === 'other')
                                                                            <button type="button" class="option-btn"
                                                                                onclick="selectOtherOption()"
                                                                                @if (count($chat['options']) === 1) disabled @endif>
                                                                                {{ $opt }}
                                                                            </button>
                                                                        @else
                                                                            <button type="button" class="option-btn"
                                                                                wire:click="answerOption(@js($opt))"
                                                                                @if (count($chat['options']) === 1) disabled @endif>
                                                                                {{ $opt }}
                                                                            </button>
                                                                        @endif
                                                                    @endforeach
                                                                </div>
                                                            </div>
                                                        @endif
                                                    </div>
                                                </div>
                                            @endif

                                            @if ($chat['type'] === 'user')
                                                <div class="queryOut">
                                                    <div
                                                        class="d-flex align-items-center gap-2 justify-content-end w-100">
                                                        <div class="queryTxt">
                                                            {{ $chat['answer'] }}
                                                        </div>
                                                        <div class="profile">
                                                            <img src="{{ asset('ai-images/user-1.png') }}"
                                                                alt="">
                                                        </div>
                                                    </div>
                                                </div>
                                            @endif

                                            @if ($chat['type'] === 'templates')
                                                <div class="surveyQBox text-start p-3 mt-3 mb-3">

                                                    <div
                                                        class="d-inline-block align-items-center questionButton questionTabbing mb-3 w-auto p-0">
                                                        @foreach ($chat['templates'] as $tempIndex => $template)
                                                            <button type="button"
                                                                class="option-btn pt-1 me-4 {{ $chat['preview'] == $tempIndex ? 'active' : '' }}"
                                                                wire:click="selectTemplate({{ $index }}, {{ $tempIndex }})">
                                                                {{ $template['title'] }}
                                                            </button>
                                                        @endforeach
                                                    </div>

                                                    @if ($chat['selected'])
                                                        <div class="questionCard text-start bg-light border-0">
                                                            <h3 class="fw-bold">{{ $chat['selected']['title'] }}</h3>

                                                            <p><strong>{{ __('Purpose:') }}</strong>
                                                                {{ $chat['selected']['purpose'] }}</p>
                                                            <p><strong>{{ __('Duration:') }}</strong>
                                                                {{ $chat['selected']['duration'] }}</p>

                                                            <div style="margin-top:8px">
                                                                @foreach ($chat['selected']['questions'] as $qIndex => $q)
                                                                    @php
                                                                        $regenKey = $index . ':' . ($chat['preview'] ?? 0) . ':' . $qIndex;
                                                                        $regenUsed = $regenCounts[$regenKey] ?? 0;
                                                                        $regenLeft = max(0, 5 - $regenUsed);
                                                                    @endphp
                                                                    <div
                                                                        class="question-row d-flex align-items-center justify-content-between mb-3">
                                                                        <label>{{ $q['question'] }}</label>
                                                                        <div class="d-flex align-items-center gap-2" style="margin-left:12px">
                                                                            <span class="badge bg-light text-dark">
                                                                                {{ strtoupper($q['scale_type']) }}
                                                                            </span>
                                                                            <button type="button"
                                                                                class="btn btn-sm btn-outline-secondary py-0 px-2"
                                                                                wire:click="regenerateQuestion({{ $index }}, {{ $qIndex }})"
                                                                                wire:loading.attr="disabled"
                                                                                wire:target="regenerateQuestion({{ $index }}, {{ $qIndex }})"
                                                                                title="{{ $regenLeft > 0 ? __('Rewrite this question') . ' (' . $regenLeft . '/5 left)' : __('Limit reached (5/5)') }}"
                                                                                @if ($regenUsed >= 5) disabled @endif>
                                                                                ↻ <small class="text-muted">{{ $regenUsed }}/5</small>
                                                                            </button>
                                                                        </div>
                                                                    </div>
                                                                @endforeach
                                                            </div>
                                                            <div class="d-flex gap-2 flex-wrap">

                                                                <!-- Finalize Button -->
                                                                <button type="button" class="btn orangeBtn"
                                                                    wire:click="finalizeTemplate"
                                                                    wire:loading.attr="disabled"
                                                                    wire:target="finalizeTemplate">

                                                                    <span wire:loading.remove
                                                                        wire:target="finalizeTemplate">
                                                                        Finalize Template
                                                                    </span>

                                                                    <span wire:loading wire:target="finalizeTemplate">
                                                                        <span
                                                                            class="spinner-border spinner-border-sm"></span>
                                                                        {{ __('Processing...') }}
                                                                    </span>
                                                                </button>

                                                                <!-- Customize Template Button -->
                                                                <button type="button"
                                                                    wire:click="openCustomizeModal({{ $index }})"
                                                                    class="btn btn-outline-warning text-dark border-warning fw-semibold"
                                                                    wire:loading.attr="disabled">
                                                                    <i class="fa fa-sliders me-1"></i> Customize Template
                                                                </button>

                                                                <!-- Generate More Button -->
                                                                <button
                                                                    wire:click="generateMoreLoad({{ $index }})"
                                                                    class="btn btn-secondary"
                                                                    wire:loading.attr="disabled"
                                                                    wire:target="generateMoreLoad({{ $index }})">

                                                                    <span wire:loading.remove
                                                                        wire:target="generateMoreLoad({{ $index }})">
                                                                        {{ __('Generate More') }}
                                                                    </span>

                                                                    <span wire:loading
                                                                        wire:target="generateMoreLoad({{ $index }})">
                                                                        <span
                                                                            class="spinner-border spinner-border-sm"></span>
                                                                        {{ __('Generating...') }}
                                                                    </span>
                                                                </button>

                                                                <!-- Edit Details (Touchpoint / Audience / Purpose) Button -->
                                                                <button type="button"
                                                                    wire:click="openEditContextModal"
                                                                    class="btn btn-outline-secondary fw-semibold"
                                                                    wire:loading.attr="disabled">
                                                                    <i class="fa fa-pen me-1"></i> {{ __('Edit Details') }}
                                                                </button>

                                                            </div>
                                                        </div>
                                                    @endif
                                                </div>
                                            @endif
                                        @endforeach
                                    </div>
                                    @if ($isTyping)
                                        <div class="queryIn">
                                            <div class="profile">
                                                <img src="{{ asset('ai-images/cxm.png') }}" alt="">
                                            </div>
                                            <div class="queryTxt mb-2">
                                                <div class="d-flex" style="min-width:32px;padding-top:2px">
                                                    <span class="typing-loader"></span>
                                                </div>
                                            </div>
                                        </div>
                                    @endif
                                </div>
                            </div>
                        @endif
                    </div>
                </div>
                <div class="entertxt d-flex align-items-center gap-2 mt-auto flex-row">
                    <div class="position-relative d-flex align-items-center gap-2 w-100">
                        <input type="text" id="userTypedInput" class="form-control"
                            placeholder="{{ __('Ask me anything...') }}" />

                        <button type="button" class="sendBtn orangeBtn" onclick="sendTypedMessage()">
                            {{ __('Send') }} <img src="{{ asset('ai-images/send-white-icon.svg') }}" alt="" width="16">
                        </button>
                    </div>
                    @if ($chatOn)
                        <button type="button" class="btn btn-secondary text-nowrap " onclick="startNewChat()"
                            title="{{ __('Start a new chat') }}">
                            {{ __('New chat') }}
                        </button>
                    @endif

                </div>

            </div>
        </div>
    </div>

    @if ($showCustomizeModal)
        <div class="modal fade show d-block" tabindex="-1" style="background: rgba(0,0,0,0.5); z-index: 1055;">
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content shadow-lg border-0 rounded-3">
                    <div class="modal-header bg-light">
                        <h5 class="modal-title fw-bold text-dark">
                            <i class="fa fa-sliders me-2 text-warning"></i>Customize Template
                        </h5>
                        <button type="button" class="btn-close" wire:click="closeCustomizeModal"></button>
                    </div>
                    <div class="modal-body text-start p-4">
                        <div class="mb-3">
                            <label class="form-label fw-bold small text-secondary">{{ __('Focus Area / Topic') }} <span class="text-danger">*</span></label>
                            <input type="text" class="form-control" wire:model.defer="customizeFocusArea" placeholder="{{ __('e.g. Pricing & Billing, Customer Support') }}" required>
                        </div>
                        <div class="mb-3">
                            <label class="form-label fw-bold small text-secondary">{{ __('Action') }}</label>
                            <select class="form-select" wire:model.live="customizeAction">
                                <option value="add">{{ __('Add Questions') }}</option>
                                <option value="remove">Remove Questions</option>
                                <option value="edit">{{ __('Refine / Edit Questions') }}</option>
                            </select>
                        </div>
                        <div class="mb-3">
                            <label class="form-label fw-bold small text-secondary">{{ __('Complexity / Tone') }}</label>
                            <select class="form-select" wire:model.defer="customizeComplexity">
                                <option value="simple">{{ __('Simple (Easy & Straightforward)') }}</option>
                                <option value="moderate">{{ __('Moderate (Balanced & Thoughtful)') }}</option>
                                <option value="detailed">{{ __('Detailed (Analytical & In-Depth)') }}</option>
                            </select>
                        </div>
                        @if($customizeAction === 'remove')
                            <div class="mb-3">
                                <label class="form-label fw-bold small text-secondary">Details of Question to Remove <span class="text-danger">*</span></label>
                                <input type="text" class="form-control" wire:model.defer="customizeRemoveInput" placeholder="e.g. Remove open-ended feedback question">
                            </div>
                        @endif
                        <div class="mb-3">
                            <label class="form-label fw-bold small text-secondary">{{ __('Scale Modification') }}</label>
                            <select class="form-select" wire:model.defer="customizeScaleAction">
                                <option value="no">{{ __('No Scale Change') }}</option>
                                <option value="yes">{{ __('Modify Scale Types') }}</option>
                            </select>
                        </div>
                    </div>
                    <div class="modal-footer bg-light border-0">
                        <button type="button" class="btn btn-secondary px-3" wire:click="closeCustomizeModal">{{ __('Cancel') }}</button>
                        <button type="button" class="btn orangeBtn px-4" wire:click="submitCustomizeTemplate" wire:loading.attr="disabled">
                            <span wire:loading.remove wire:target="submitCustomizeTemplate">
                                {{ __('Apply Customization') }}
                            </span>
                            <span wire:loading wire:target="submitCustomizeTemplate">
                                <span class="spinner-border spinner-border-sm me-1"></span> {{ __('Processing...') }}
                            </span>
                        </button>
                    </div>
                </div>
            </div>
        </div>
    @endif

    @if ($showEditContextModal)
        <div class="modal fade show d-block" tabindex="-1" style="background: rgba(0,0,0,0.5); z-index: 1055;">
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content shadow-lg border-0 rounded-3">
                    <div class="modal-header bg-light">
                        <h5 class="modal-title fw-bold text-dark">
                            <i class="fa fa-pen me-2 text-warning"></i>{{ __('Edit Survey Details') }}
                        </h5>
                        <button type="button" class="btn-close" wire:click="closeEditContextModal"></button>
                    </div>
                    <div class="modal-body text-start p-4">
                        <div class="mb-3">
                            <label class="form-label fw-bold small text-secondary">{{ __('Industry') }}</label>
                            <input type="text" class="form-control" maxlength="50" wire:model.defer="editIndustry" placeholder="{{ __('e.g. Healthcare, E-commerce, IT, Banking') }}">
                        </div>
                        <div class="mb-3">
                            <label class="form-label fw-bold small text-secondary">{{ __('Survey Type') }}</label>
                            <select class="form-select" wire:model.defer="editSurveyType">
                                <option value="nps">NPS</option>
                                <option value="csat">CSAT</option>
                                <option value="ces">CES</option>
                                <option value="general">General / Not sure</option>
                            </select>
                        </div>
                        <div class="mb-3">
                            <label class="form-label fw-bold small text-secondary">{{ __('Target Audience') }} <span class="text-danger">*</span></label>
                            <input type="text" class="form-control" wire:model.defer="editAudience" placeholder="{{ __('e.g. Customers, Users, Employees, Patients') }}" required>
                        </div>
                        <div class="mb-3">
                            <label class="form-label fw-bold small text-secondary">{{ __('Survey Purpose / Topic') }} <span class="text-danger">*</span></label>
                            <input type="text" class="form-control" wire:model.defer="editPurpose" placeholder="{{ __('e.g. Overall Experience, Brand Loyalty') }}" required>
                        </div>
                        <div class="mb-3">
                            <label class="form-label fw-bold small text-secondary">{{ __('Touchpoint / Channel') }} <span class="text-danger">*</span></label>
                            <input type="text" class="form-control" wire:model.defer="editTouchpoint" placeholder="{{ __('e.g. Mobile app, Website, Checkout process') }}" required>
                        </div>
                    </div>
                    <div class="modal-footer bg-light border-0">
                        <button type="button" class="btn btn-secondary px-3" wire:click="closeEditContextModal">{{ __('Cancel') }}</button>
                        <button type="button" class="btn orangeBtn px-4" wire:click="submitEditContext" wire:loading.attr="disabled">
                            <span wire:loading.remove wire:target="submitEditContext">
                                {{ __('Regenerate Templates') }}
                            </span>
                            <span wire:loading wire:target="submitEditContext">
                                <span class="spinner-border spinner-border-sm me-1"></span> {{ __('Generating...') }}
                            </span>
                        </button>
                    </div>
                </div>
            </div>
        </div>
    @endif

    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/notiflix/dist/notiflix-3.2.7.min.css">
    <script src="https://cdn.jsdelivr.net/npm/notiflix/dist/notiflix-3.2.7.min.js"></script>

    <script>
        Notiflix.Confirm.init({
            titleColor: '#f47321',
            okButtonBackground: '#f47321',
            okButtonColor: '#f8f8f8',
            okButtonFontSize: '15px'
        });

        function startNewChat() {
            Notiflix.Confirm.show(
                'Start a new chat?',
                'This will clear the current conversation.',
                'Yes, start fresh',
                'Cancel',
                function() {
                    Livewire.dispatch('resetSurveyAiChat');
                    const input = document.getElementById('userTypedInput');
                    if (input) input.value = '';
                }
            );
        }
    </script>
    <script>
        function selectOtherOption() {
            const input = document.getElementById('userTypedInput');
            if (input) {
                input.placeholder = 'Please specify your answer…';
                input.focus();
            }
        }

        function sendTypedMessage() {
            const input = document.getElementById('userTypedInput');
            const value = input ? input.value : '';

            if (!value || !value.trim()) {
                if (typeof toastr !== 'undefined') {
                    toastr.warning('Please type a valid message');
                } else {
                    Livewire.dispatch('jsWarning', {
                        message: 'Please type something'
                    });
                }
                return;
            }

            Livewire.dispatch('processUserTypedJs', {
                input: value.trim()
            });

            if (input) {
                input.value = '';
                input.placeholder = '{{ __('Ask me anything...') }}';
            }
        }

        document.getElementById('userTypedInput')
            ?.addEventListener('keydown', function(e) {
                if (e.key === 'Enter') sendTypedMessage();
            });

        document.addEventListener('livewire:init', () => {
            Livewire.on('clarificationCompleted', () => {
                Livewire.dispatch('generateSurveyFromClient');
            });
            Livewire.on('jsWarning', (data) => {
                const msg = data?.message || (typeof data === 'string' ? data : 'Warning');
                if (typeof toastr !== 'undefined') {
                    toastr.warning(msg);
                }
            });
        });
    </script>
    <script>
        (function() {
            const DEBUG = true;
            const DELAY_AFTER_UPDATE = 60;
            const INTERVAL_FALLBACK = false;

            function log(...args) {
                if (DEBUG) console.log('[autoscroll]', ...args);
            }

            function isVerticallyScrollable(el) {
                if (!el) return false;
                const style = window.getComputedStyle(el);
                const overflowY = style.overflowY;
                const scrollable = (overflowY === 'auto' || overflowY === 'scroll' || overflowY === 'overlay');
                return scrollable && el.scrollHeight > el.clientHeight + 1;
            }

            function findScrollableAncestor(el) {
                if (!el) return null;
                let cur = el;
                while (cur && cur !== document.documentElement) {
                    if (isVerticallyScrollable(cur)) return cur;
                    cur = cur.parentElement;
                }
                if (isVerticallyScrollable(document.body)) return document.body;
                if (isVerticallyScrollable(document.documentElement)) return document.documentElement;
                return null;
            }

            const CANDIDATE_SELECTORS = [
                ".queryGroup .queryBody.text-start",
                ".queryBody.mt-4 .queryBody.text-start",
                ".queryGroup .queryBody",
                ".queryBody.text-start",
                ".queryGroup",
                ".contentDiv",
                ".mainDiv",
                "#chatScrollBox"
            ];

            function locateChatElement() {
                for (const sel of CANDIDATE_SELECTORS) {
                    try {
                        const el = document.querySelector(sel);
                        if (el) {
                            log('Found candidate element for selector', sel, el);
                            return el;
                        }
                    } catch (e) {}
                }
                const possible = document.querySelectorAll(".queryIn, .queryOut");
                if (possible && possible.length) {
                    const el = possible[0].closest("div");
                    log("Fallback found via .queryIn/.queryOut, element:", el);
                    return el;
                }
                return null;
            }

            function debugElement(el) {
                if (!el) {
                    log("debugElement: el is null");
                    return;
                }
                const rect = el.getBoundingClientRect();
                const style = window.getComputedStyle(el);
                log("DEBUG ELEMENT:", el);
                log(" - selector hint:", el.tagName.toLowerCase(), el.className);
                log(" - clientHeight:", el.clientHeight, "scrollHeight:", el.scrollHeight, "scrollTop:", el.scrollTop);
                log(" - rect:", rect);
                log(" - overflowY:", style.overflowY, "overflow:", style.overflow);
            }

            function scrollElementToBottom(el, smooth = true) {
                if (!el) return false;
                try {
                    if (typeof el.scrollTo === "function") {
                        el.scrollTo({
                            top: el.scrollHeight,
                            behavior: smooth ? "smooth" : "auto"
                        });
                    } else {
                        el.scrollTop = el.scrollHeight;
                    }
                    log("scrollElementToBottom called on", el);
                    return true;
                } catch (e) {
                    el.scrollTop = el.scrollHeight;
                    log("scrollElementToBottom fallback assignment used", el);
                    return false;
                }
            }

            function performAutoScroll() {
                const msgEl = locateChatElement();
                if (!msgEl) {
                    log("performAutoScroll: no message element found");
                    return;
                }
                debugElement(msgEl);

                const scrollable = findScrollableAncestor(msgEl);
                if (scrollable) {
                    debugElement(scrollable);
                    scrollElementToBottom(scrollable, true);
                    setTimeout(() => {
                        scrollElementToBottom(scrollable, false);
                    }, 120);
                    log("Auto-scrolled ancestor:", scrollable);
                } else {
                    log("No scrollable ancestor found for message element. Trying window scroll.");
                    window.scrollTo({
                        top: document.body.scrollHeight,
                        behavior: "smooth"
                    });
                    log("Tried window.scrollTo");
                }
            }

            function attachLivewireHooks() {
                if (!window.Livewire) {
                    log("Livewire not present yet");
                    return;
                }
                try {
                    if (typeof Livewire.hook === 'function') {
                        Livewire.hook("request", (req) => {
                            const uri = req?.uri ?? req?.options?.url ?? req?.options?.uri ?? "(no-uri)";
                            log("Livewire.request ->", uri);
                        });

                        Livewire.hook("message.processed", (message, component) => {
                            log("Livewire.message.processed ->", message?.name ?? message);
                            setTimeout(performAutoScroll, DELAY_AFTER_UPDATE);
                        });

                        log("Livewire hooks attached");
                    } else {
                        log("Livewire.hook not available");
                    }
                } catch (e) {
                    console.error("[autoscroll] error attaching hooks", e);
                }
            }

            function attachMutationObserver() {
                const root = document.querySelector(".queryGroup") || document.body;
                if (!root) {
                    log("No root found for MutationObserver");
                    return;
                }

                const observer = new MutationObserver((mutations) => {
                    let added = false;
                    for (const m of mutations) {
                        if (m.addedNodes && m.addedNodes.length) {
                            added = true;
                            break;
                        }
                    }
                    if (added) {
                        log("MutationObserver detected added nodes under", root);
                        setTimeout(performAutoScroll, 40);
                    }
                });

                observer.observe(root, {
                    childList: true,
                    subtree: true
                });
                log("MutationObserver attached to", root);
            }

            document.addEventListener("livewire:update", () => {
                log("DOM event livewire:update received");
                setTimeout(performAutoScroll, DELAY_AFTER_UPDATE);
            });

            document.addEventListener("livewire:init", () => {
                log("livewire:init received");
                attachLivewireHooks();
                attachMutationObserver();
            });

            if (window.Livewire) {
                attachLivewireHooks();
                attachMutationObserver();
            }

            if (INTERVAL_FALLBACK) {
                setInterval(() => {
                    log("Interval fallback scroll running");
                    performAutoScroll();
                }, 3000);
            }

            window.__performAutoScroll = performAutoScroll;
            window.__locateChatElement = locateChatElement;
            window.__findScrollableAncestor = findScrollableAncestor;
            log("Auto-scroll debug helper initialized. Call window.__performAutoScroll() to force run.");
        })();
    </script>

</div>
