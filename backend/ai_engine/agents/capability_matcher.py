
from dataclasses import dataclass, field

from ai_engine.agents.schemas import SUPPORTED_AGENT_TYPES


class CapabilityMatchingError(Exception):
    """Raised when agent capability matching fails."""


CAPABILITY_KEYWORDS = {
    "general_assistance": [
        "general assistance",
        "general task",
        "help me",
        "help with",
        "assistant",
        "کمک",
        "راهنمایی",
        "دستیار",
        "وظیفه عمومی",
    ],
    "question_answering": [
        "answer",
        "answer question",
        "question answering",
        "explain",
        "what is",
        "چیست",
        "توضیح بده",
        "پاسخ بده",
        "جواب بده",
        "سوال",
        "سؤال",
    ],
    "reasoning": [
        "reasoning",
        "logical reasoning",
        "analyze the problem",
        "solve the problem",
        "استدلال",
        "تحلیل مسئله",
        "حل مسئله",
        "منطق",
    ],
    "research": [
        "research",
        "investigate",
        "find information",
        "gather information",
        "تحقیق",
        "پژوهش",
        "بررسی کن",
        "اطلاعات جمع آوری",
        "اطلاعات جمع‌آوری",
    ],
    "source_evaluation": [
        "evaluate sources",
        "source evaluation",
        "reliable sources",
        "verify sources",
        "اعتبار منابع",
        "ارزیابی منابع",
        "منابع معتبر",
        "بررسی منابع",
    ],
    "fact_checking": [
        "fact check",
        "fact-checking",
        "verify facts",
        "check accuracy",
        "راستی آزمایی",
        "راستی‌آزمایی",
        "صحت سنجی",
        "صحت‌سنجی",
        "بررسی صحت",
    ],
    "summarization": [
        "summarize",
        "summary",
        "make a summary",
        "خلاصه",
        "خلاصه کن",
        "جمع بندی",
        "جمع‌بندی",
    ],
    "code_generation": [
        "write code",
        "generate code",
        "coding",
        "programming",
        "develop software",
        "python code",
        "write a function",
        "کدنویسی",
        "کد بنویس",
        "تولید کد",
        "برنامه نویسی",
        "برنامه‌نویسی",
        "پایتون",
        "تابع بنویس",
        "توسعه نرم افزار",
        "توسعه نرم‌افزار",
    ],
    "debugging": [
        "debug",
        "debugging",
        "fix a bug",
        "fix this error",
        "troubleshoot code",
        "رفع باگ",
        "اشکال زدایی",
        "اشکال‌زدایی",
        "خطای کد",
        "رفع خطا",
        "باگ",
    ],
    "code_review": [
        "code review",
        "review code",
        "inspect code",
        "بررسی کد",
        "بازبینی کد",
        "بازنگری کد",
    ],
    "refactoring": [
        "refactor",
        "refactoring",
        "improve code structure",
        "بهینه سازی ساختار کد",
        "بهینه‌سازی ساختار کد",
        "بازنویسی کد",
        "رفکتور",
    ],
    "testing": [
        "write tests",
        "unit test",
        "testing",
        "test coverage",
        "تست نویسی",
        "تست‌نویسی",
        "آزمون نرم افزار",
        "آزمون نرم‌افزار",
        "تست واحد",
    ],
    "documentation": [
        "documentation",
        "write documentation",
        "technical documentation",
        "مستندات",
        "مستندسازی",
        "مستندات فنی",
    ],
    "content_writing": [
        "write content",
        "content writing",
        "write an article",
        "create an article",
        "blog post",
        "تولید محتوا",
        "محتوا بنویس",
        "مقاله بنویس",
        "نوشتن مقاله",
        "پست وبلاگ",
    ],
    "content_editing": [
        "edit content",
        "proofread",
        "rewrite text",
        "improve writing",
        "ویرایش متن",
        "بازنویسی متن",
        "اصلاح متن",
        "ویراستاری",
    ],
    "translation": [
        "translate",
        "translation",
        "translate this text",
        "ترجمه",
        "ترجمه کن",
        "متن را ترجمه",
    ],
    "social_media": [
        "social media",
        "social network",
        "instagram post",
        "linkedin post",
        "tweet",
        "شبکه اجتماعی",
        "اینستاگرام",
        "لینکدین",
        "توییتر",
        "پست شبکه اجتماعی",
    ],
    "marketing": [
        "marketing",
        "digital marketing",
        "campaign",
        "advertising",
        "بازاریابی",
        "دیجیتال مارکتینگ",
        "تبلیغات",
        "کمپین تبلیغاتی",
    ],
    "copywriting": [
        "copywriting",
        "sales copy",
        "persuasive writing",
        "متن تبلیغاتی",
        "کپی رایتینگ",
        "کپی‌رایتینگ",
        "متن فروش",
    ],
    "data_analysis": [
        "data analysis",
        "analyze data",
        "analyze dataset",
        "data analytics",
        "تحلیل داده",
        "آنالیز داده",
        "تحلیل دیتاست",
        "داده کاوی",
        "داده‌کاوی",
    ],
    "data_processing": [
        "data processing",
        "clean data",
        "data cleaning",
        "process dataset",
        "پردازش داده",
        "پاکسازی داده",
        "پاک‌سازی داده",
        "تمیز کردن داده",
    ],
    "machine_learning": [
        "machine learning",
        "train a model",
        "ml model",
        "predictive model",
        "یادگیری ماشین",
        "مدل یادگیری ماشین",
        "آموزش مدل",
        "مدل پیش بینی",
        "مدل پیش‌بینی",
    ],
    "statistics": [
        "statistics",
        "statistical analysis",
        "statistical modeling",
        "آمار",
        "تحلیل آماری",
        "مدل سازی آماری",
        "مدل‌سازی آماری",
    ],
    "data_visualization": [
        "data visualization",
        "visualize data",
        "create chart",
        "create graph",
        "نمودار",
        "بصری سازی داده",
        "بصری‌سازی داده",
        "نمایش تصویری داده",
    ],
    "file_reading": [
        "read file",
        "read document",
        "extract file content",
        "خواندن فایل",
        "خواندن سند",
        "محتوای فایل",
    ],
    "file_writing": [
        "create file",
        "write file",
        "generate document",
        "ساخت فایل",
        "ایجاد فایل",
        "تولید فایل",
        "نوشتن فایل",
    ],
    "file_organization": [
        "organize files",
        "manage files",
        "file management",
        "مدیریت فایل",
        "مرتب سازی فایل",
        "مرتب‌سازی فایل",
        "سازماندهی فایل",
    ],
    "task_automation": [
        "automate task",
        "task automation",
        "automate process",
        "automatically execute",
        "خودکارسازی",
        "اتوماسیون",
        "خودکار انجام بده",
        "انجام خودکار",
    ],
    "workflow_automation": [
        "workflow automation",
        "automate workflow",
        "workflow",
        "فرایند کاری",
        "فرآیند کاری",
        "اتوماسیون گردش کار",
        "گردش کار",
    ],
    "scheduling": [
        "schedule",
        "schedule a task",
        "reminder",
        "run at",
        "زمان بندی",
        "زمان‌بندی",
        "یادآوری",
        "یادآور",
        "سر ساعت",
        "در ساعت",
    ],
    "web_search": [
        "web search",
        "search the web",
        "search online",
        "internet search",
        "جستجو در وب",
        "جست‌وجو در وب",
        "جستجو در اینترنت",
        "جست‌وجو در اینترنت",
        "جستجوی اینترنتی",
    ],
    "web_browsing": [
        "browse website",
        "browse the web",
        "visit website",
        "web browsing",
        "مرور وب",
        "مرور سایت",
        "باز کردن سایت",
        "وب گردی",
        "وب‌گردی",
    ],
    "web_navigation": [
        "navigate website",
        "navigate web page",
        "click through website",
        "پیمایش سایت",
        "ناوبری وب",
        "کار با صفحات وب",
    ],
    "email_drafting": [
        "write email",
        "draft email",
        "compose email",
        "email message",
        "نوشتن ایمیل",
        "متن ایمیل",
        "پیش نویس ایمیل",
        "پیش‌نویس ایمیل",
    ],
    "messaging": [
        "send message",
        "write message",
        "messaging",
        "پیام ارسال",
        "ارسال پیام",
        "نوشتن پیام",
        "پیام رسانی",
        "پیام‌رسانی",
    ],
    "communication": [
        "communication",
        "communicate",
        "professional communication",
        "ارتباطات",
        "ارتباط حرفه ای",
        "ارتباط حرفه‌ای",
    ],
}


AGENT_KEYWORD_HINTS = {
    "general": [
        "general",
        "assistant",
        "help",
        "question",
        "دستیار",
        "کمک",
        "راهنمایی",
    ],
    "research": [
        "research",
        "investigate",
        "source",
        "fact",
        "تحقیق",
        "پژوهش",
        "منبع",
    ],
    "coding": [
        "code",
        "coding",
        "python",
        "programming",
        "debug",
        "کد",
        "کدنویسی",
        "پایتون",
        "برنامه نویسی",
        "برنامه‌نویسی",
    ],
    "content": [
        "content",
        "article",
        "writing",
        "translation",
        "محتوا",
        "مقاله",
        "نوشتن",
        "ترجمه",
    ],
    "social_media": [
        "social",
        "instagram",
        "linkedin",
        "marketing",
        "شبکه اجتماعی",
        "اینستاگرام",
        "لینکدین",
        "بازاریابی",
    ],
    "data_analysis": [
        "data",
        "dataset",
        "machine learning",
        "statistics",
        "داده",
        "دیتاست",
        "یادگیری ماشین",
        "آمار",
    ],
    "file_management": [
        "file",
        "document",
        "folder",
        "فایل",
        "سند",
        "پوشه",
    ],
    "automation": [
        "automation",
        "workflow",
        "schedule",
        "reminder",
        "اتوماسیون",
        "گردش کار",
        "زمان بندی",
        "زمان‌بندی",
        "یادآوری",
    ],
    "browser": [
        "browser",
        "website",
        "web",
        "internet",
        "مرورگر",
        "وب",
        "سایت",
        "اینترنت",
    ],
    "communication": [
        "email",
        "message",
        "communication",
        "ایمیل",
        "پیام",
        "ارتباط",
    ],
}


@dataclass
class AgentMatch:
    agent_type: str
    name: str
    score: float
    matched_capabilities: list[str] = field(default_factory=list)
    missing_capabilities: list[str] = field(default_factory=list)
    matched_keywords: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    available: bool = False
    requires_confirmation: bool = False

    def to_dict(self):
        return {
            "agent_type": self.agent_type,
            "name": self.name,
            "score": round(self.score, 2),
            "matched_capabilities": list(self.matched_capabilities),
            "missing_capabilities": list(self.missing_capabilities),
            "matched_keywords": list(self.matched_keywords),
            "reasons": list(self.reasons),
            "available": self.available,
            "requires_confirmation": self.requires_confirmation,
        }


class CapabilityMatcher:
    """Matches tasks to agents using capabilities and keywords."""

    MAX_TASK_LENGTH = 10000
    MAX_CAPABILITIES = 50
    MAX_CAPABILITY_LENGTH = 80

    DEFAULT_MIN_SCORE = 35.0
    DEFAULT_MIN_COVERAGE = 0.60
    DEFAULT_TOP_K = 5

    def __init__(self, registry):
        if registry is None:
            raise CapabilityMatchingError(
                "An AgentRegistry instance is required."
            )

        self.registry = registry

    @staticmethod
    def _normalize_text(value):
        return " ".join(value.lower().strip().split())

    @classmethod
    def _contains_phrase(cls, text, phrase):
        phrase = cls._normalize_text(phrase)
        return bool(phrase) and phrase in text

    def infer_required_capabilities(self, task_description):
        if not isinstance(task_description, str):
            raise CapabilityMatchingError(
                "Task description must be a string."
            )

        if len(task_description) > self.MAX_TASK_LENGTH:
            raise CapabilityMatchingError(
                "Task description exceeds the maximum length."
            )

        text = self._normalize_text(task_description)

        if not text:
            return ["general_assistance"]

        inferred = []

        for capability, phrases in CAPABILITY_KEYWORDS.items():
            if any(
                self._contains_phrase(text, phrase)
                for phrase in phrases
            ):
                inferred.append(capability)

        return inferred

    @classmethod
    def _normalize_required_capabilities(cls, capabilities):
        if capabilities is None:
            return None

        if isinstance(capabilities, (str, bytes)):
            raise CapabilityMatchingError(
                "required_capabilities must be a collection, not a string."
            )

        try:
            values = list(capabilities)
        except TypeError as exc:
            raise CapabilityMatchingError(
                "required_capabilities must be iterable."
            ) from exc

        if len(values) > cls.MAX_CAPABILITIES:
            raise CapabilityMatchingError(
                "Too many required capabilities."
            )

        normalized = []

        for capability in values:
            if not isinstance(capability, str):
                raise CapabilityMatchingError(
                    "Each capability must be a string."
                )

            capability = capability.strip().lower()

            if not capability:
                raise CapabilityMatchingError(
                    "Capabilities cannot be empty."
                )

            if len(capability) > cls.MAX_CAPABILITY_LENGTH:
                raise CapabilityMatchingError(
                    "Capability name is too long."
                )

            if capability not in CAPABILITY_KEYWORDS:
                raise CapabilityMatchingError(
                    f"Unknown capability: {capability}"
                )

            if capability not in normalized:
                normalized.append(capability)

        return normalized

    @staticmethod
    def _validate_options(min_score, min_coverage, top_k):
        if (
            isinstance(min_score, bool)
            or not isinstance(min_score, (int, float))
            or not 0 <= min_score <= 100
        ):
            raise CapabilityMatchingError(
                "min_score must be between 0 and 100."
            )

        if (
            isinstance(min_coverage, bool)
            or not isinstance(min_coverage, (int, float))
            or not 0 <= min_coverage <= 1
        ):
            raise CapabilityMatchingError(
                "min_coverage must be between 0 and 1."
            )

        if type(top_k) is not int or top_k < 1:
            raise CapabilityMatchingError(
                "top_k must be a positive integer."
            )

    def _get_agent_definitions(self):
        try:
            definitions = self.registry.list_agents(
                enabled_only=False
            )
        except TypeError:
            definitions = self.registry.list_agents()
        except Exception as exc:
            raise CapabilityMatchingError(
                "Could not retrieve agent definitions."
            ) from exc

        if not isinstance(definitions, list):
            raise CapabilityMatchingError(
                "AgentRegistry.list_agents() must return a list."
            )

        return definitions

    def _get_agent_handler(self, agent_type):
        try:
            return self.registry.get_handler(agent_type)
        except Exception:
            return None

    @staticmethod
    def _get_agent_field(agent, field_name, default=None):
        if isinstance(agent, dict):
            return agent.get(field_name, default)

        return getattr(agent, field_name, default)

    @classmethod
    def _get_agent_capabilities(cls, agent):
        capabilities = cls._get_agent_field(
            agent,
            "capabilities",
            [],
        )

        if not isinstance(capabilities, (list, tuple, set)):
            return []

        normalized = []

        for capability in capabilities:
            if isinstance(capability, str):
                value = capability.strip().lower()

                if value and value not in normalized:
                    normalized.append(value)

        return normalized

    @staticmethod
    def _get_agent_type(agent):
        value = CapabilityMatcher._get_agent_field(
            agent,
            "agent_type",
        )

        if not isinstance(value, str):
            return None

        value = value.strip().lower()
        return value or None

    def _calculate_keyword_score(self, task_description, agent_type):
        text = self._normalize_text(task_description)
        hints = AGENT_KEYWORD_HINTS.get(agent_type, [])

        matched = [
            hint
            for hint in hints
            if self._contains_phrase(text, hint)
        ]

        if not hints:
            return 0.0, []

        score = min(
            100.0,
            len(matched) / len(hints) * 100.0,
        )

        return score, matched

    def rank(
        self,
        task_description,
        required_capabilities=None,
        include_unavailable=False,
        min_score=0,
        top_k=DEFAULT_TOP_K,
    ):
        if not isinstance(task_description, str):
            raise CapabilityMatchingError(
                "Task description must be a string."
            )

        if len(task_description) > self.MAX_TASK_LENGTH:
            raise CapabilityMatchingError(
                "Task description exceeds the maximum length."
            )

        if type(include_unavailable) is not bool:
            raise CapabilityMatchingError(
                "include_unavailable must be a boolean."
            )

        self._validate_options(
            min_score=min_score,
            min_coverage=self.DEFAULT_MIN_COVERAGE,
            top_k=top_k,
        )

        explicit = self._normalize_required_capabilities(
            required_capabilities
        )

        if explicit is not None:
            required = explicit
        else:
            required = self.infer_required_capabilities(
                task_description
            )

        if not required:
            required = ["general_assistance"]

        definitions = self._get_agent_definitions()
        matches = []

        for agent in definitions:
            agent_type = self._get_agent_type(agent)

            if not agent_type:
                continue

            if agent_type not in SUPPORTED_AGENT_TYPES:
                continue

            enabled = bool(
                self._get_agent_field(
                    agent,
                    "enabled",
                    False,
                )
            )

            handler = self._get_agent_handler(agent_type)
            available = enabled and handler is not None

            if not available and not include_unavailable:
                continue

            capabilities = self._get_agent_capabilities(agent)

            matched_capabilities = [
                capability
                for capability in required
                if capability in capabilities
            ]

            missing_capabilities = [
                capability
                for capability in required
                if capability not in capabilities
            ]

            if not matched_capabilities:
                continue

            coverage = len(matched_capabilities) / len(required)

            keyword_score, matched_keywords = (
                self._calculate_keyword_score(
                    task_description,
                    agent_type,
                )
            )

            score = (
                coverage * 85.0
                + keyword_score * 0.15
            )

            if score < min_score:
                continue

            reasons = [
                f"Capability coverage: {coverage:.0%}",
                f"Keyword relevance: {keyword_score:.0f}%",
            ]

            if not enabled:
                reasons.append("Agent is disabled.")

            if handler is None:
                reasons.append("Agent has no registered handler.")

            matches.append(
                AgentMatch(
                    agent_type=agent_type,
                    name=self._get_agent_field(
                        agent,
                        "name",
                        agent_type,
                    ),
                    score=score,
                    matched_capabilities=matched_capabilities,
                    missing_capabilities=missing_capabilities,
                    matched_keywords=matched_keywords,
                    reasons=reasons,
                    available=available,
                    requires_confirmation=bool(
                        self._get_agent_field(
                            agent,
                            "requires_confirmation",
                            False,
                        )
                    ),
                ).to_dict()
            )

        matches.sort(
            key=lambda item: (
                item["available"],
                item["score"],
                len(item["matched_capabilities"]),
            ),
            reverse=True,
        )

        return {
            "matches": matches[:top_k],
            "required_capabilities": required,
            "candidate_count": len(matches),
        }

    def match(
        self,
        task_description,
        required_capabilities=None,
        min_score=DEFAULT_MIN_SCORE,
        min_coverage=DEFAULT_MIN_COVERAGE,
        top_k=DEFAULT_TOP_K,
        include_unavailable=False,
    ):
        if not isinstance(task_description, str):
            raise CapabilityMatchingError(
                "Task description must be a string."
            )

        if len(task_description) > self.MAX_TASK_LENGTH:
            raise CapabilityMatchingError(
                "Task description exceeds the maximum length."
            )

        if type(include_unavailable) is not bool:
            raise CapabilityMatchingError(
                "include_unavailable must be a boolean."
            )

        self._validate_options(
            min_score=min_score,
            min_coverage=min_coverage,
            top_k=top_k,
        )

        inferred = self.infer_required_capabilities(
            task_description
        )

        explicit = self._normalize_required_capabilities(
            required_capabilities
        )

        # Explicit capabilities take precedence over inference.
        if explicit is not None:
            required = explicit
        else:
            required = inferred

        if not required:
            required = ["general_assistance"]

        ranking = self.rank(
            task_description=task_description,
            required_capabilities=required,
            include_unavailable=include_unavailable,
            min_score=0,
            top_k=50,
        )

        candidates = ranking["matches"]
        eligible = []

        for candidate in candidates:
            coverage = (
                len(candidate["matched_capabilities"])
                / len(required)
            )

            if coverage < min_coverage:
                continue

            if candidate["score"] < min_score:
                continue

            eligible.append(candidate)

        # Prefer executable agents.
        available_candidates = [
            candidate
            for candidate in eligible
            if candidate["available"]
        ]

        if available_candidates:
            selected = available_candidates[0]
        elif include_unavailable and eligible:
            # Return an unavailable suggestion, not an executable agent.
            selected = eligible[0]
        else:
            selected = None

        if selected is not None:
            selection_status = "matched"
        else:
            selection_status = "no_suitable_agent"

        alternatives = [
            candidate
            for candidate in eligible
            if (
                selected is None
                or candidate["agent_type"] != selected["agent_type"]
            )
        ][:top_k]

        return {
            "selection_status": selection_status,
            "selected": selected,
            "alternatives": alternatives,
            "required_capabilities": required,
            "inferred_capabilities": inferred,
            "candidate_count": ranking["candidate_count"],
        }
