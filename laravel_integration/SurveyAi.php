<?php

namespace App\Livewire\Survey;

use App\Models\ChannelTemplate;
use App\Models\Option;
use App\Models\Question;
use App\Models\Survey;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Str;
use Livewire\Attributes\On;
use Livewire\Component;

class SurveyAi extends Component
{
    public $surveyId;

    public $questions;

    public $typeOfSurvey;

    public $chatOn = false;

    public $isTyping = false;

    public $isTemplateMore = true;

    public $steps = [];

    public $currentStep = 0;

    public $chatMessages = [];

    public $directChat = [];

    public $finalAnswers = [];

    public $detectedContext = [
        'industry' => '',
        'survey_type' => '',
        'audience' => '',
        'purpose' => '',
        'touchpoint' => '',
    ];

    public $activeIndex = null;

    public $chatFlag = '';

    public $focusArea = '';

    public $selectedTemplate = null;

    public $url;

    public $purpose;

    public $showCustomizeModal = false;

    public $customizeFocusArea = '';

    public $customizeAction = 'add';

    public $customizeComplexity = 'moderate';

    public $customizeRemoveInput = '';

    public $customizeScaleAction = 'no';

    public $customizeMsgIndex = null;

    public $showEditContextModal = false;

    public $editIndustry = '';

    public $editSurveyType = '';

    public $editAudience = '';

    public $editPurpose = '';

    public $editTouchpoint = '';

    public $regenCounts = [];

    public function mount()
    {
        // $this->url = "http://192.168.15.52:5000";
        // $this->url = "https://surveyai.qdegrees.com";
        $this->url = 'https://ai-surveycreate.qdegrees.com';
        $this->resetChat();
        $cached = Cache::get($this->getCacheKey());

        if ($cached) {
            $this->steps = $cached['steps'] ?? [];
            $this->chatMessages = $cached['chatMessages'] ?? [];
            $this->finalAnswers = $cached['finalAnswers'] ?? [];
            $this->directChat = $cached['directChat'] ?? [];
            $this->detectedContext = $cached['detectedContext'] ?? [
                'industry' => '',
                'survey_type' => '',
                'audience' => '',
                'purpose' => '',
                'touchpoint' => '',
            ];
            $this->currentStep = $cached['currentStep'] ?? 0;
            $this->selectedTemplate = $cached['selectedTemplate'] ?? null;
            $this->chatOn = $cached['chatOn'] ?? false;
            $this->typeOfSurvey = $cached['typeOfSurvey'] ?? null;
            $this->activeIndex = $cached['activeIndex'] ?? null;
            $this->chatFlag = $cached['chatFlag'] ?? '';
            $this->focusArea = $cached['focusArea'] ?? '';
            $this->regenCounts = $cached['regenCounts'] ?? [];
        }
        if (request()->get('reset')) {
            $this->resetChat();
        }
    }

    public function parsedInputs()
    {
        $data = [
            'user_input' => trim(implode(' ', $this->directChat)),
            'industry' => $this->detectedContext['industry'] ?? '',
            'audience' => $this->detectedContext['audience'] ?? '',
            'purpose' => $this->detectedContext['purpose'] ?? '',
            'touchpoint' => $this->detectedContext['touchpoint'] ?? '',
            'survey_type' => $this->detectedContext['survey_type'] ?? '',
        ];

        foreach ($this->steps as $index => $step) {
            $key = $step['id'] ?? null;           // "audience", "purpose", "touchpoint", "survey_type"
            $value = $this->finalAnswers[$index + 1] ?? '';

            if ($key && $value !== '') {
                if ($key === 'survey_type' && stripos($value, 'general') !== false) {
                    $value = 'general';
                }
                $data[$key] = $value;
            }
        }

        return $data;
    }

    #[On('resetSurveyAiChat')]
    public function resetChat()
    {
        Cache::forget($this->getCacheKey());

        $this->reset([
            'steps',
            'chatMessages',
            'finalAnswers',
            'directChat',
            'detectedContext',
            'currentStep',
            'selectedTemplate',
            'chatOn',
            'typeOfSurvey',
            'activeIndex',
            'chatFlag',
            'focusArea',
            'purpose',
            'isTyping',
            'isTemplateMore',
            'showCustomizeModal',
            'customizeFocusArea',
            'customizeAction',
            'customizeComplexity',
            'customizeRemoveInput',
            'customizeScaleAction',
            'customizeMsgIndex',
            'showEditContextModal',
            'editIndustry',
            'editSurveyType',
            'editAudience',
            'editPurpose',
            'editTouchpoint',
            'regenCounts',
        ]);
    }

    public function genrateQuestionFlow($surveyType)
    {
        $surveyType = trim($surveyType);
        if (empty($surveyType)) {
            $this->js("toastr.error('Please enter a valid survey topic or query.')");

            return;
        }

        // instant UI updates
        $this->isTyping = true;
        $this->typeOfSurvey = $surveyType;
        $this->chatOn = true;

        $this->finalAnswers = [];
        $this->chatMessages = [];
        $this->steps = [];
        $this->currentStep = 0;
        $this->finalAnswers[] = $surveyType;

        // defer the API call
        $this->dispatch('fetchFlowFromApi', surveyType: $surveyType);
        $this->persistState();
    }

    #[On('fetchFlowFromApi')]
    public function fetchFlowFromApi($surveyType)
    {
        $surveyType = trim($surveyType);
        if (empty($surveyType)) {
            $this->isTyping = false;
            $this->js("toastr.error('Survey query cannot be empty.')");

            return;
        }

        try {
            // Step 1: Parameter Analysis Engine (/generate_question_flow)
            $inputs = $this->parsedInputs();

            $response = Http::timeout(30)->post($this->url.'/generate_question_flow', [
                'user_input' => $inputs['user_input'] ?: $surveyType,
                'industry' => $inputs['industry'],
                'survey_type' => $inputs['survey_type'],
                'audience' => $inputs['audience'],
                'purpose' => $inputs['purpose'],
                'touchpoint' => $inputs['touchpoint'],
            ]);
            if (! $response->successful()) {
                $this->isTyping = false;
                $this->js("toastr.error('Failed to fetch question flow from server.')");

                return;
            }

            $data = $response->json();
            if (! is_array($data)) {
                $this->isTyping = false;
                $this->js("toastr.error('Invalid response received from server.')");

                return;
            }

            // Persist any fields already detected by the AI from the user's prompt
            $this->detectedContext = [
                'industry' => $data['detected_industry'] ?? '',
                'survey_type' => $data['detected_survey_type'] ?? '',
                'audience' => $data['detected_audience'] ?? '',
                'purpose' => $data['detected_purpose'] ?? '',
                'touchpoint' => $data['detected_touchpoint'] ?? '',
            ];

            if (! empty($data['is_invalid']) && ! empty($data['invalid_message'])) {
                $this->chatMessages[] = [
                    'type' => 'ai',
                    'question' => $data['invalid_message'],
                    'options' => [],
                ];
            } elseif (! empty($data['summary_text'])) {
                $this->chatMessages[] = [
                    'type' => 'ai',
                    'question' => strip_tags(str_replace(['<br/>', '<br>', '• '], ["\n", "\n", '• '], $data['summary_text'])),
                    'options' => [],
                ];
            } elseif (! empty($data['is_greeting']) && ! empty($data['greeting_message'])) {
                if (empty($this->chatMessages)) {
                    $this->chatMessages[] = [
                        'type' => 'ai',
                        'question' => $data['greeting_message'],
                        'options' => [],
                    ];
                }
            }

            // If all details were detected or skip_questions is true, ask user to confirm or edit before generating
            if (! empty($data['all_detected']) || ! empty($data['skip_questions'])) {
                $this->showConfirmationStep(false);

                return;
            }

            $this->steps = collect($data['question_flow'] ?? [])
                ->filter(fn ($item) => is_array($item) && isset($item['options']) && isset($item['q']))
                ->values()
                ->toArray();

            $this->isTyping = false;

            if (! empty($this->steps)) {
                $this->addAiMessage($this->steps[0]);
            } else {
                $this->generateSurvey();
            }
        } catch (\Exception $e) {
            $this->isTyping = false;
            $this->js("toastr.error('Server connection error. Please try again.')");
        }
    }

    protected function getCacheKey()
    {
        $userId = Auth::id() ?? 'guest';

        return "survey_ai_state:{$userId}:{$this->surveyId}";
    }

    protected function persistState()
    {
        $state = [
            'steps' => $this->steps,
            'chatMessages' => $this->chatMessages,
            'finalAnswers' => $this->finalAnswers,
            'directChat' => $this->directChat,
            'detectedContext' => $this->detectedContext,
            'currentStep' => $this->currentStep,
            'selectedTemplate' => $this->selectedTemplate,
            'chatOn' => $this->chatOn,
            'typeOfSurvey' => $this->typeOfSurvey,
            'activeIndex' => $this->activeIndex,
            'chatFlag' => $this->chatFlag,
            'focusArea' => $this->focusArea,
            'regenCounts' => $this->regenCounts,
        ];

        Cache::put(
            $this->getCacheKey(),
            $state,
            now()->addMinutes(60) // TTL: auto-expire after 1 hour
        );
    }

    protected function showConfirmationStep(bool $includeSummary = true)
    {
        $inputs = $this->parsedInputs();
        $this->detectedContext = [
            'industry' => $inputs['industry'] ?? '',
            'survey_type' => $inputs['survey_type'] ?? '',
            'audience' => $inputs['audience'] ?? '',
            'purpose' => $inputs['purpose'] ?? '',
            'touchpoint' => $inputs['touchpoint'] ?? '',
        ];

        if ($includeSummary) {
            $lines = array_filter([
                ! empty($this->detectedContext['industry']) ? "• Industry: {$this->detectedContext['industry']}" : null,
                ! empty($this->detectedContext['survey_type']) ? '• Survey Type: '.strtoupper($this->detectedContext['survey_type']) : null,
                ! empty($this->detectedContext['audience']) ? "• Target Audience: {$this->detectedContext['audience']}" : null,
                ! empty($this->detectedContext['purpose']) ? "• Survey Purpose: {$this->detectedContext['purpose']}" : null,
                ! empty($this->detectedContext['touchpoint']) ? "• Touchpoint / Channel: {$this->detectedContext['touchpoint']}" : null,
            ]);
            if (! empty($lines)) {
                $this->chatMessages[] = [
                    'type' => 'ai',
                    'question' => implode("\n", $lines),
                    'options' => [],
                ];
            }
        }

        $this->steps = [[
            'id' => 'confirm_detected',
            'q' => 'Confirm Survey Details: Please review the details before generating your survey.',
            'options' => ['Generate Survey', 'Edit Details'],
        ]];
        $this->currentStep = 0;
        $this->isTyping = false;
        $this->addAiMessage($this->steps[0]);
        $this->persistState();
    }

    public function addAiMessage($step)
    {
        if (empty($step['q'])) {
            return;
        }
        $this->chatMessages[] = [
            'type' => 'ai',
            'question' => $step['q'],
            'options' => $step['options'] ?? [],
        ];
    }

    public function addUserMessage($answer)
    {
        $this->chatMessages[] = [
            'type' => 'user',
            'answer' => $answer,
        ];
    }

    public function answerOption($option)
    {
        if (empty($option)) {
            return;
        }
        if ($this->activeIndex !== null) {
            foreach ($this->chatMessages as &$msg) {
                if ($msg['type'] === 'ai') {
                    $msg['options'] = [];
                }
            }
            unset($msg);
            $this->isTyping = true;
            $this->generateMore($option);

            return;
        }
        $this->handleUserAnswer($option, true);
        $this->persistState();
    }

    public function handleUserAnswer($answer, $isOptionClick = false)
    {
        $answer = trim($answer);
        if (empty($answer)) {
            $this->js("toastr.error('Answer cannot be empty.')");

            return;
        }

        try {
            // Handle confirmation step when all 5 fields were auto-detected
            if (isset($this->steps[$this->currentStep]) && ($this->steps[$this->currentStep]['id'] ?? '') === 'confirm_detected') {
                foreach ($this->chatMessages as &$msg) {
                    if ($msg['type'] === 'ai') {
                        $msg['options'] = [];
                    }
                }
                unset($msg);
                $this->addUserMessage($answer);

                if (stripos($answer, 'edit') !== false) {
                    $this->steps = [];
                    $this->isTyping = false;
                    $this->persistState();
                    $this->openEditContextModal();

                    return;
                }

                $this->steps = [];
                $this->isTyping = true;
                $this->generateSurvey();

                return;
            }

            // Validate typed answers and fetch dynamic next_options (purposes / touchpoints)
            if (isset($this->steps[$this->currentStep])) {
                $currentStepData = $this->steps[$this->currentStep];
                $stepOptions = $currentStepData['options'] ?? [];
                $stepId = $currentStepData['id'] ?? 'purpose';
                $inputs = $this->parsedInputs();

                $normalizedType = $inputs['survey_type'];
                if ($stepId === 'survey_type') {
                    $normalizedType = stripos($answer, 'general') !== false ? 'general' : strtolower($answer);
                }

                try {
                    $valResponse = Http::timeout(15)->post($this->url.'/validate_input', [
                        'user_input' => $answer,
                        'question_id' => $stepId,
                        'industry' => $stepId === 'industry' ? $answer : ($inputs['industry'] ?? ''),
                        'survey_type' => $normalizedType,
                        'audience' => $stepId === 'audience' ? $answer : $inputs['audience'],
                        'purpose' => $stepId === 'purpose' ? $answer : $inputs['purpose'],
                        'original_user_input' => $inputs['user_input'] ?: $this->typeOfSurvey,
                    ]);

                    if ($valResponse->successful()) {
                        $valData = $valResponse->json();
                        if (! $isOptionClick && isset($valData['is_valid']) && $valData['is_valid'] === false) {
                            $this->isTyping = false;
                            $reasonMsg = $valData['message'] ?? $valData['reason'] ?? "⚠️ \"{$answer}\" is not a valid answer for this step. Please select an option or enter a descriptive answer.";
                            $this->addUserMessage($answer);

                            // Clear options from previous messages so buttons aren't duplicated
                            foreach ($this->chatMessages as &$msg) {
                                if ($msg['type'] === 'ai') {
                                    $msg['options'] = [];
                                }
                            }
                            unset($msg);

                            $this->chatMessages[] = [
                                'type' => 'ai',
                                'question' => $reasonMsg,
                                'options' => $valData['options'] ?? $stepOptions,
                            ];
                            $this->persistState();

                            return;
                        }

                        if (! empty($valData['next_options']) && isset($this->steps[$this->currentStep + 1])) {
                            $this->steps[$this->currentStep + 1]['options'] = $valData['next_options'];
                        }
                    }
                } catch (\Exception $e) {
                    // On connection timeout or error, continue gracefully
                }
            }

            $this->finalAnswers[] = $answer;
            $this->addUserMessage($answer);

            // Clear options from all previous messages
            foreach ($this->chatMessages as &$msg) {
                if ($msg['type'] === 'ai') {
                    $msg['options'] = [];
                }
            }
            unset($msg);

            $this->currentStep++;

            if (isset($this->steps[$this->currentStep])) {
                $this->addAiMessage($this->steps[$this->currentStep]);

                return;
            }

            $this->showConfirmationStep(true);
        } catch (\Exception $th) {
            $this->isTyping = false;
        }
    }

    #[On('generateSurveyFromClient')]
    public function generateSurveyFromClient()
    {
        $this->generateSurvey();
    }

    #[On('processUserTypedJs')]
    public function processUserTyped($input)
    {
        $input = trim($input);
        if (empty($input)) {
            $this->js("toastr.error('Please enter a valid message.')");

            return;
        }

        $this->isTemplateMore = false;
        $this->directChat[] = $input;
        $this->isTyping = true;
        $this->dispatch('callGenerateFlow', input: $input);
        $this->persistState();
    }

    #[On('callGenerateFlow')]
    public function callGenerateFlow($input)
    {
        $input = trim($input);
        if (empty($input)) {
            $this->isTyping = false;
            $this->js("toastr.error('Input cannot be empty.')");

            return;
        }

        if ($this->activeIndex !== null) {
            $this->generateMore($input);

            return;
        }

        if (! $this->chatOn) {
            $this->genrateQuestionFlow($input);

            return;
        }
        $this->handleUserAnswer($input);
        $this->isTyping = false;
    }

    public function generateSurvey()
    {
        try {
            if ($this->chatFlag) {
                $inputs = $this->parsedInputs();
                $existingTemplates = $this->activeIndex !== null
                    ? ($this->chatMessages[$this->activeIndex]['templates'] ?? [])
                    : [];
                $context = [
                    'original_user_input' => $inputs['user_input'],
                    'detected_industry' => $inputs['industry'] ?? '',
                    'detected_survey_type' => $inputs['survey_type'] ?: ($this->typeOfSurvey ?? 'general'),
                    'detected_audience' => $inputs['audience'],
                    'detected_purpose' => $inputs['purpose'] ?: $this->purpose,
                    'detected_touchpoint' => $inputs['touchpoint'],
                ];

                $response = Http::timeout(45)->post($this->url.'/generate_more_surveys', [
                    'focus_area' => $this->focusArea,
                    'industry' => $inputs['industry'] ?? '',
                    'survey_type' => $inputs['survey_type'] ?: ($this->typeOfSurvey ?? 'general'),
                    'context' => $context,
                    'existing_templates' => $existingTemplates,
                ]);
                if (! $response->successful()) {
                    $this->isTyping = false;
                    $resJson = $response->json();
                    $errorMsg = $resJson['message'] ?? $resJson['error'] ?? 'Failed to generate template variations.';

                    $this->chatMessages[] = [
                        'type' => 'ai',
                        'question' => $errorMsg,
                        'options' => [],
                    ];
                    $this->persistState();

                    return;
                }

                $resData = $response->json();
                $new = $resData['templates'] ?? $resData['surveys'] ?? [];
                $this->chatFlag = '';
                $this->activeIndex = null;
            } else {
                $inputs = $this->parsedInputs();
                $purposeVal = $inputs['purpose'] ?: 'Overall Experience';
                $touchpointVal = $inputs['touchpoint'] ?: 'Website';
                $surveyTypeVal = $inputs['survey_type'] ?: 'general';

                $response = Http::timeout(45)->post($this->url.'/generate_survey', [
                    'user_input' => $inputs['user_input'] ?: $this->typeOfSurvey,
                    'industry' => $inputs['industry'] ?? '',
                    'survey_type' => $surveyTypeVal,
                    'audience' => $inputs['audience'] ?: 'Users',
                    'purpose' => $purposeVal,
                    'touchpoint' => $touchpointVal,
                    'topic' => "{$purposeVal} for {$touchpointVal}",
                ]);

                if (! $response->successful()) {
                    $this->isTyping = false;
                    $resJson = $response->json();
                    $errorMsg = $resJson['message'] ?? $resJson['error'] ?? 'Failed to generate survey templates.';

                    $this->chatMessages[] = [
                        'type' => 'ai',
                        'question' => $errorMsg,
                        'options' => [],
                    ];
                    $this->persistState();

                    return;
                }

                $resData = $response->json();
                $new = $resData['templates'] ?? $resData['surveys'] ?? [];
            }

            $this->isTyping = false;

            if (empty($new) || ! is_array($new)) {
                $errorMsg = 'No valid survey templates received from AI server.';
                $this->chatMessages[] = [
                    'type' => 'ai',
                    'question' => $errorMsg,
                    'options' => [],
                ];
                $this->persistState();

                return;
            }

            $this->isTemplateMore = true;

            $this->chatMessages[] = [
                'type' => 'templates',
                'templates' => $new,
                'preview' => 0,
                'selected' => $new[0] ?? null,
            ];

            $this->selectedTemplate = $new[0] ?? null;
            $this->persistState();
        } catch (\Exception $e) {
            $this->isTyping = false;
            $this->js("toastr.error('Template generation error. Please try again.')");
        }
    }

    public function generateMore($input)
    {
        $input = trim($input);
        if (empty($input)) {
            $this->js("toastr.error('Please enter a focus area.')");

            return;
        }

        $this->focusArea = $input;
        $this->chatMessages[] = [
            'type' => 'user',
            'answer' => $input,
        ];

        $this->dispatch('generateMoreQueued');
        $this->persistState();
    }

    #[On('generateMoreQueued')]
    public function runGenerateMore()
    {
        $this->generateSurvey();
    }

    public function generateMoreLoad($msgIndex)
    {
        $selected = $this->chatMessages[$msgIndex]['selected'] ?? null;

        if (! $selected) {
            $this->js("toastr.error('No template selected.')");

            return;
        }
        $this->purpose = $selected['purpose'] ?? '';
        $this->activeIndex = $msgIndex;
        $this->chatMessages[] = [
            'type' => 'ai',
            'question' => 'Choose a focus area below or type your own and press Enter:',
            'options' => [
                'Detailed feedback',
                'Ease of use',
                'Speed & quality',
                'Customer support',
            ],
        ];
        $this->chatFlag = 'Please type in focus area for explanation of your survey details and press Enter';
        $this->persistState();
    }

    public function selectTemplate($msgIndex, $templateIndex)
    {
        if (! isset($this->chatMessages[$msgIndex]['templates'][$templateIndex])) {
            $this->js("toastr.error('Invalid template index.')");

            return;
        }

        $this->chatMessages[$msgIndex]['preview'] = $templateIndex;
        $this->chatMessages[$msgIndex]['selected'] =
            $this->chatMessages[$msgIndex]['templates'][$templateIndex];

        $this->selectedTemplate = $this->chatMessages[$msgIndex]['selected'];
        $this->persistState();
    }

    public function openCustomizeModal($msgIndex)
    {
        if (! isset($this->chatMessages[$msgIndex]['selected']) || empty($this->chatMessages[$msgIndex]['selected'])) {
            $this->js("toastr.error('Please select a template to customize.')");

            return;
        }

        $this->customizeMsgIndex = $msgIndex;
        $this->customizeFocusArea = '';
        $this->customizeAction = 'add';
        $this->customizeComplexity = 'moderate';
        $this->customizeRemoveInput = '';
        $this->customizeScaleAction = 'no';
        $this->showCustomizeModal = true;
    }

    public function closeCustomizeModal()
    {
        $this->showCustomizeModal = false;
    }

    public function openEditContextModal()
    {
        $inputs = $this->parsedInputs();
        $this->editIndustry = $inputs['industry'] ?: '';
        $this->editSurveyType = $inputs['survey_type'] ?: 'general';
        $this->editAudience = $inputs['audience'] ?: '';
        $this->editPurpose = $inputs['purpose'] ?: '';
        $this->editTouchpoint = $inputs['touchpoint'] ?: '';
        $this->showEditContextModal = true;
    }

    public function closeEditContextModal()
    {
        $this->showEditContextModal = false;
    }

    public function submitEditContext()
    {
        $industry = trim($this->editIndustry);
        $audience = trim($this->editAudience);
        $purpose = trim($this->editPurpose);
        $touchpoint = trim($this->editTouchpoint);
        $surveyType = trim($this->editSurveyType) ?: 'general';

        if ($audience === '' || $purpose === '' || $touchpoint === '') {
            $this->js("toastr.error('Please fill in Audience, Purpose, and Touchpoint.')");

            return;
        }

        if (in_array(strtolower($audience), ['nps', 'csat', 'ces', 'general', 'general / not sure'], true)) {
            $this->js("toastr.error('Please enter a valid target audience (e.g., Customers, Users, Employees) — not a survey type.')");

            return;
        }

        $fieldsToValidate = ['audience' => $audience, 'purpose' => $purpose, 'touchpoint' => $touchpoint];
        if ($industry !== '') {
            $fieldsToValidate = ['industry' => $industry] + $fieldsToValidate;
        }

        foreach ($fieldsToValidate as $field => $val) {
            try {
                $valResp = Http::timeout(10)->post($this->url.'/validate_input', [
                    'user_input' => $val,
                    'question_id' => $field,
                    'industry' => $industry,
                    'survey_type' => $surveyType,
                    'audience' => $audience,
                    'purpose' => $purpose,
                ]);
                if ($valResp->successful()) {
                    $vd = $valResp->json();
                    if (isset($vd['is_valid']) && $vd['is_valid'] === false) {
                        $errMsg = addslashes($vd['message'] ?? "Invalid {$field}.");
                        $this->js("toastr.error('{$errMsg}')");

                        return;
                    }
                }
            } catch (\Exception $e) {
                // Backend /generate_survey will also validate
            }
        }

        $this->detectedContext = [
            'industry' => $industry,
            'survey_type' => $surveyType,
            'audience' => $audience,
            'purpose' => $purpose,
            'touchpoint' => $touchpoint,
        ];
        $this->steps = [];
        $this->finalAnswers = [$this->typeOfSurvey ?: "{$purpose} for {$touchpoint}"];
        $this->chatFlag = '';
        $this->activeIndex = null;
        $this->showEditContextModal = false;
        $this->isTyping = true;

        $this->chatMessages[] = [
            'type' => 'user',
            'answer' => "Updated details → {$surveyType} | {$audience} | {$purpose} | {$touchpoint}",
        ];

        $this->generateSurvey();
    }

    public function regenerateQuestion($msgIndex, $qIndex)
    {
        if (! isset($this->chatMessages[$msgIndex]['selected']['questions'][$qIndex])) {
            $this->js("toastr.error('Invalid question selected.')");

            return;
        }

        $previewIndex = $this->chatMessages[$msgIndex]['preview'] ?? 0;
        $regenKey = "{$msgIndex}:{$previewIndex}:{$qIndex}";
        $used = (int) ($this->regenCounts[$regenKey] ?? 0);

        if ($used >= 5) {
            $this->js("toastr.warning('Maximum 5 regenerations reached for this question.')");

            return;
        }

        $selectedTemplate = $this->chatMessages[$msgIndex]['selected'];

        try {
            $response = Http::timeout(25)->post($this->url.'/customize_selected_template', [
                'templates' => [$selectedTemplate],
                'choice' => 'Template 1',
                'action' => 'regenerate_question',
                'question_index' => (int) $qIndex,
            ]);

            if (! $response->successful()) {
                $this->js("toastr.error('Failed to regenerate question.')");

                return;
            }

            $resData = $response->json();
            $updated = $resData['selected_template'] ?? null;

            if (! empty($updated) && is_array($updated)) {
                $this->chatMessages[$msgIndex]['templates'][$previewIndex] = $updated;
                $this->chatMessages[$msgIndex]['selected'] = $updated;
                $this->selectedTemplate = $updated;
                $this->regenCounts[$regenKey] = $used + 1;
                $this->persistState();

                $remaining = 5 - ($used + 1);
                $this->js("toastr.success('Question regenerated! ({$remaining} left)')");
            } else {
                $this->js("toastr.error('Invalid response received while regenerating question.')");
            }
        } catch (\Exception $e) {
            $this->js("toastr.error('Error occurred while regenerating question.')");
        }
    }

    public function submitCustomizeTemplate()
    {
        $focusArea = trim($this->customizeFocusArea);
        if (empty($focusArea)) {
            $this->js("toastr.error('Please enter a focus area or topic.')");

            return;
        }

        if ($this->customizeMsgIndex === null || ! isset($this->chatMessages[$this->customizeMsgIndex])) {
            $this->js("toastr.error('Invalid template selection.')");

            return;
        }

        $selectedTemplate = $this->chatMessages[$this->customizeMsgIndex]['selected'] ?? null;
        if (! $selectedTemplate || empty($selectedTemplate['questions'])) {
            $this->js("toastr.error('Selected template is invalid or empty.')");

            return;
        }

        if ($this->customizeAction === 'remove' && empty(trim($this->customizeRemoveInput))) {
            $this->js("toastr.error('Please specify what to remove.')");

            return;
        }

        $this->isTyping = true;

        try {
            $payload = [
                'templates' => [$selectedTemplate],
                'choice' => 'Template 1',
                'action' => $this->customizeAction,
                'focus_area' => $focusArea,
                'complexity' => $this->customizeComplexity,
                'remove_input' => trim($this->customizeRemoveInput),
                'scale_action' => $this->customizeScaleAction,
                'scale_changes' => (object) [],
            ];

            $response = Http::timeout(30)->post($this->url.'/customize_selected_template', $payload);
            if (! $response->successful()) {
                $this->isTyping = false;
                $this->js("toastr.error('Failed to customize template from server.')");

                return;
            }

            $resData = $response->json();

            $updatedSelected = $resData['selected_template'] ?? $resData['template'] ?? ($resData['templates'][0] ?? ($resData['surveys'][0] ?? null));

            if (! empty($updatedSelected) && is_array($updatedSelected)) {
                $previewIndex = $this->chatMessages[$this->customizeMsgIndex]['preview'] ?? 0;

                $this->chatMessages[$this->customizeMsgIndex]['templates'][$previewIndex] = $updatedSelected;
                $this->chatMessages[$this->customizeMsgIndex]['selected'] = $updatedSelected;
                $this->selectedTemplate = $updatedSelected;
            } elseif (! empty($resData['questions']) && is_array($resData['questions'])) {
                $this->chatMessages[$this->customizeMsgIndex]['selected']['questions'] = $resData['questions'];
                $previewIndex = $this->chatMessages[$this->customizeMsgIndex]['preview'] ?? 0;
                $this->chatMessages[$this->customizeMsgIndex]['templates'][$previewIndex]['questions'] = $resData['questions'];
                $this->selectedTemplate = $this->chatMessages[$this->customizeMsgIndex]['selected'];
            } else {
                $this->isTyping = false;
                $this->js("toastr.error('Invalid customization response received.')");

                return;
            }

            $this->isTyping = false;
            $this->showCustomizeModal = false;
            $this->js("toastr.success('Template customized successfully!')");
            $this->persistState();
        } catch (\Exception $e) {
            $this->isTyping = false;
            $this->js("toastr.error('Error occurred while customizing template.')");
        }
    }

    public function finalizeTemplate()
    {
        if (! $this->selectedTemplate || empty($this->selectedTemplate['questions'])) {
            $this->js("toastr.error('Please select a valid template with questions.')");

            return;
        }

        try {
            $response = Http::timeout(25)->post($this->url.'/finalize_template', [
                'final_template' => $this->selectedTemplate,
            ]);

            $this->questions = [];

            foreach ($this->selectedTemplate['questions'] as $q) {
                $this->questions[] = [
                    'question_text' => $q['question'] ?? 'Question',
                    'type' => $q['scale_type'] ?? 'text',
                    'scale' => $this->mapScale($q['scale_type'] ?? 'text'),
                    'design' => $this->mapDesign($q['scale_type'] ?? 'text'),
                    'options' => $q['options'] ?? [],
                    'rows' => $q['rows'] ?? [],
                    'columns' => $q['columns'] ?? [],
                ];
            }

            $this->saveSurvey();
        } catch (\Exception $e) {
            $this->js("toastr.error('Error finalizing template.')");
        }
    }

    public function mapScale($scale)
    {
        return match (strtolower($scale)) {
            'nps' => '1',
            'ces' => '5',
            'csat' => '5',
            'rating' => '5',
            default => 'text',
        };
    }

    public function mapDesign($scale)
    {
        return match (strtolower($scale)) {
            'nps' => 0,
            'ces' => 'emoji',
            'csat' => 'emoji',
            'rating' => 'star',
            default => 'text',
        };
    }

    public function saveSurvey()
    {
        if (empty($this->questions)) {
            $this->js("toastr.error('No questions found to save.')");

            return;
        }

        try {
            $surveyTitle = $this->selectedTemplate['title'] ?? 'Untitled Survey';
            $userId = Auth::id();

            $survey = Survey::create([
                'name' => $surveyTitle,
                'client_id' => getClientIdByUserId($userId),
                'client_user_id' => $userId,
                'is_template' => 'Ai',
            ]);

            $this->surveyId = $survey->id;
        } catch (\Exception $e) {
            $this->js("toastr.error('Failed to create survey record.')");

            return;
        }

        DB::beginTransaction();

        try {
            $order = 0;

            foreach ($this->questions as $q) {
                $order++;

                $question = Question::create([
                    'survey_id' => $this->surveyId,
                    'type' => $q['type'],
                    'sort_order' => $order,
                    'question' => $q['question_text'],
                    'scale' => $q['scale'],
                    'design' => $q['design'],
                    'slug' => Str::uuid(),
                ]);

                if (! empty($q['options'])) {
                    foreach ($q['options'] as $option) {
                        Option::create([
                            'question_id' => $question->id,
                            'option' => is_array($option) ? ($option['text'] ?? '') : $option,
                            'option_type' => $q['type'],
                            'image' => null,
                        ]);
                    }
                }
            }

            // create default channel templates
            $this->createDefaultChannelTemplates();

            DB::commit();

            return redirect()->route('create-survey', base64_encode($this->surveyId));
        } catch (\Exception $e) {
            DB::rollBack();
            $this->js("toastr.error('Failed to save survey questions.')");
        }
    }

    private function createDefaultChannelTemplates()
    {
        $survey = Survey::withoutGlobalScope('excludeTemplates')
            ->withoutGlobalScope('client_filter')
            ->findOrFail($this->surveyId);

        $common = [
            'user_id' => auth()->id(),
            'client_id' => getClientIdByUserId(auth()->id()),
            'client_user_id' => auth()->id(),
            'survey_id' => $this->surveyId,
            'external_template_id' => null,
        ];

        ChannelTemplate::updateOrCreate(
            [
                'survey_id' => $this->surveyId,
                'channel_type' => 'sms',
                'provider' => 'smsmenow',
                'template_name' => 'SMS Template',
            ],
            array_merge($common, [
                'channel_type' => 'sms',
                'provider' => 'smsmenow',
                'template_name' => 'SMS Template',
                'external_template_id' => 'N/A',
                'message' => 'Please take a quick moment to share your recent experience with QDegrees by clicking {$link}',
                'variables' => json_encode([
                    'link' => [
                        'original' => '$link',
                        'type' => 'dynamic',
                        'value' => 'survey_link',
                    ],
                ]),
            ])
        );

        ChannelTemplate::updateOrCreate(
            [
                'survey_id' => $this->surveyId,
                'channel_type' => 'whatsapp',
                'provider' => 'msg91whatsapp',
                'template_name' => 'survey_template_3',
            ],
            array_merge($common, [
                'channel_type' => 'whatsapp',
                'provider' => 'msg91whatsapp',
                'template_name' => 'survey_template_3',
                'external_template_id' => 'N/A',
                'message' => 'Your recent service interaction has been completed. Please provide feedback regarding your experience by visiting: Thank you for your time. {$link}',
                'variables' => json_encode([
                    'link' => [
                        'original' => '$link',
                        'type' => 'dynamic',
                        'value' => 'survey_link',
                    ],
                ]),
            ])
        );

        ChannelTemplate::updateOrCreate(
            [
                'survey_id' => $this->surveyId,
                'channel_type' => 'whatsappFlow',
                'provider' => 'msg91whatsappBot',
                'template_name' => 'whatsapp_flow_3',
            ],
            array_merge($common, [
                'channel_type' => 'whatsappFlow',
                'provider' => 'msg91whatsappBot',
                'template_name' => 'whatsapp_flow_3',
                'external_template_id' => 'N/A',
                'message' => 'You have received a feedback request from {{var_1}} regarding a recent interaction. Reply START to begin the survey. Thank you for your participation. {$link}',
                'variables' => json_encode([
                    'var_1' => [
                        'original' => 'var_1',
                        'type' => 'dynamic',
                        'value' => $survey->name,
                    ],
                    'link' => [
                        'original' => '$link',
                        'type' => 'dynamic',
                        'value' => 'survey_link',
                    ],
                ]),
            ])
        );

        ChannelTemplate::updateOrCreate(
            [
                'survey_id' => $this->surveyId,
                'channel_type' => 'email',
                'provider' => 'ses',
                'template_name' => "We'd Appreciate Your Feedback",
            ],
            array_merge($common, [
                'channel_type' => 'email',
                'provider' => 'ses',
                'template_name' => "We'd Appreciate Your Feedback",
                'external_template_id' => 'N/A',
                'message' => '<p>Hello User,</p><p>We would appreciate it if you could take a few moments to share your experience with us.</p><p>Your feedback will help us understand your experience and identify areas where we can improve our services.</p><p>Complete the survey using the link below:</p><p><a href="{$link}" style="background-color:#e8611a;color:#ffffff;display:inline-block;font-size:14px;font-weight:600;text-decoration:none;padding:10px 22px;border-radius:6px;">Share Your Feedback</a></p><p>Thank you for your time and valuable feedback.</p><p>Best regards,<br>SurveyCXM Team</p>',
                'variables' => json_encode([
                    'link' => [
                        'original' => '$link',
                        'type' => 'dynamic',
                        'value' => 'survey_link',
                    ],
                ]),
            ])
        );
    }

    public function render()
    {
        return view('livewire.survey.survey-ai');
    }
}
