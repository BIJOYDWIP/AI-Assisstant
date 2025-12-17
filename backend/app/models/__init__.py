# Models module exports
from app.models.schemas import (
    WebsiteProfile,
    PlaywrightScript,
    SelectorMapping,
    ExecutionHistory,
    ErrorLog,
    CrawlStatus,
    ScriptStatus,
    ExecutionStatus,
)

# Action schema exports (LOCKED - Day 1)
from app.models.actions import (
    Action,
    ActionType,
    ActionPlan,
    PageReadyCheck,
    ExecutionMode,
    DryRunResult,
    DryRunActionResult,
    get_execution_mode,
    get_block_reason,
    validate_ai_response,
    contains_code_patterns,
    CONFIDENCE_THRESHOLD_BLOCK,
    CONFIDENCE_THRESHOLD_DRY_RUN,
)

# Script models (Day 2)
from app.models.scripts import (
    BaselineScript,
    BaselineStatus,
    TaskScript,
    TaskScriptStatus,
    StableSelector,
    ExecutionRecord,
    DOMHashResult,
    DOMChangeStatus,
    generate_task_hash,
)

# Healing models (Day 3)
from app.models.healing import (
    FailureType,
    HealingAttempt,
    HealingResult,
    SelectorRepairResponse,
    classify_failure,
    is_healable_failure,
    should_apply_healing,
    HEALING_MAX_ATTEMPTS,
    HEALING_MIN_CONFIDENCE,
    HEALABLE_FAILURES,
)

# Control Panel models
from app.models.control_panel import (
    AccessLevel,
    DepthLevel,
    ControlPanelRequest,
    ControlPanelResponse,
    NormalizedWebsite,
    is_action_allowed,
    get_blocked_actions,
)

__all__ = [
    # Schema models
    "WebsiteProfile",
    "PlaywrightScript",
    "SelectorMapping",
    "ExecutionHistory",
    "ErrorLog",
    "CrawlStatus",
    "ScriptStatus",
    "ExecutionStatus",
    # Action models (LOCKED - Day 1)
    "Action",
    "ActionType",
    "ActionPlan",
    "PageReadyCheck",
    "ExecutionMode",
    "DryRunResult",
    "DryRunActionResult",
    "get_execution_mode",
    "get_block_reason",
    "validate_ai_response",
    "contains_code_patterns",
    "CONFIDENCE_THRESHOLD_BLOCK",
    "CONFIDENCE_THRESHOLD_DRY_RUN",
    # Script models (Day 2)
    "BaselineScript",
    "BaselineStatus",
    "TaskScript",
    "TaskScriptStatus",
    "StableSelector",
    "ExecutionRecord",
    "DOMHashResult",
    "DOMChangeStatus",
    "generate_task_hash",
    # Healing models (Day 3)
    "FailureType",
    "HealingAttempt",
    "HealingResult",
    "SelectorRepairResponse",
    "classify_failure",
    "is_healable_failure",
    "should_apply_healing",
    "HEALING_MAX_ATTEMPTS",
    "HEALING_MIN_CONFIDENCE",
    "HEALABLE_FAILURES",
    # Control Panel models
    "AccessLevel",
    "DepthLevel",
    "ControlPanelRequest",
    "ControlPanelResponse",
    "NormalizedWebsite",
    "is_action_allowed",
    "get_blocked_actions",
]

