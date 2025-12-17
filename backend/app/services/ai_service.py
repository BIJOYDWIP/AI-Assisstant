"""
Gemini AI Service - JSON-Only Output
=====================================
This service ONLY accepts JSON action plans from Gemini.
NO executable code is allowed from AI at any point.

All prompts enforce the locked ActionPlan schema.
Schema Version: 1.0.0
"""

import google.generativeai as genai
from typing import Dict, Any, Optional, List
import json
import re
from datetime import datetime

from app.core.config import get_settings
from app.models.actions import (
    ActionPlan, Action, ActionType, PageReadyCheck,
    ACTION_PLAN_EXAMPLE, validate_ai_response, contains_code_patterns
)

settings = get_settings()


class AIResponseValidationError(Exception):
    """Raised when AI response fails validation."""
    pass


class GeminiService:
    """
    Service for interacting with Google Gemini AI.
    
    SECURITY: All outputs are strictly JSON action plans.
    NO code generation is allowed.
    """
    
    def __init__(self):
        genai.configure(api_key=settings.gemini_api_key)
        self.model = genai.GenerativeModel('gemini-pro')
        self.schema_version = "1.0.0"
    
    # =========================================================================
    # WEBSITE ANALYSIS (unchanged - returns analysis, not actions)
    # =========================================================================
    
    async def analyze_website(self, dom_html: str, url: str) -> Dict[str, Any]:
        """Analyze website DOM structure and extract information."""
        
        prompt = f"""You are a web automation expert. Analyze the provided DOM structure.

WEBSITE URL: {url}

DOM HTML (truncated if large):
{dom_html[:15000]}

OUTPUT (JSON only, no markdown, no code):
{{
  "page_type": "login|dashboard|form|listing|checkout|article|other",
  "title": "page title",
  "interactive_elements": [
    {{"type": "button|link|input", "text": "", "selector": "", "purpose": ""}}
  ],
  "forms": [
    {{
      "purpose": "login|signup|search|contact|other",
      "action": "form action url",
      "fields": [
        {{"name": "", "type": "text|email|password|select|checkbox", "required": true, "selector": "", "label": ""}}
      ],
      "submit_selector": ""
    }}
  ],
  "navigation": [
    {{"text": "", "href": "", "selector": ""}}
  ],
  "auth_state": "logged_in|logged_out|unknown",
  "key_actions": ["list of main actions possible on this page"]
}}

RULES:
- Use data-testid first, then aria-label, then id, then stable CSS selectors
- Never use dynamic classes or random IDs (classes with random strings)
- Prefer role-based selectors when possible
- Keep selectors as simple and stable as possible
- ONLY output valid JSON, absolutely NO code, NO functions, NO scripts"""

        try:
            response = self.model.generate_content(prompt)
            result = self._parse_json_response(response.text)
            
            # Validate no code in response
            if contains_code_patterns(response.text):
                return {"error": "AI response contained code patterns", "blocked": True}
            
            return result
        except Exception as e:
            return {"error": str(e), "raw_response": response.text if 'response' in locals() else None}
    
    # =========================================================================
    # TASK TO ACTION PLAN (NEW - JSON-ONLY)
    # =========================================================================
    
    async def generate_action_plan(
        self,
        url: str,
        task: str,
        page_analysis: Dict[str, Any],
        available_selectors: Optional[Dict[str, str]] = None
    ) -> ActionPlan:
        """
        Generate an ActionPlan from a natural language task.
        
        RETURNS: ActionPlan (validated JSON schema)
        NEVER RETURNS: Code, scripts, or executable content
        """
        
        selectors_context = ""
        if available_selectors:
            selectors_context = f"\nAVAILABLE SELECTORS:\n{json.dumps(available_selectors, indent=2)}"
        
        schema_example = json.dumps(ACTION_PLAN_EXAMPLE, indent=2)
        
        prompt = f"""You are a web automation planner. Create an action plan for the given task.

WEBSITE: {url}
USER TASK: {task}

PAGE ANALYSIS:
{json.dumps(page_analysis, indent=2)}
{selectors_context}

=== CRITICAL INSTRUCTIONS ===

1. You MUST output ONLY a JSON action plan
2. You MUST NOT output any code (no Python, no JavaScript, no functions)
3. You MUST follow the exact schema below
4. You MUST set a confidence score (0.0 to 1.0) based on how well you understand the task

=== REQUIRED OUTPUT SCHEMA (version 1.0.0) ===

{{
  "confidence": 0.85,
  "reasoning": "Brief explanation of the plan",
  "page_ready_checks": [
    {{
      "id": "unique-id",
      "type": "selector_exists|url_contains|title_contains|network_idle",
      "value": "selector or string to check",
      "timeout_ms": 10000,
      "description": "What this check ensures"
    }}
  ],
  "actions": [
    {{
      "id": "unique-id",
      "type": "goto|click|fill|select|hover|scroll|wait|wait_for_selector|wait_for_navigation|assert_visible|assert_text|assert_url|screenshot",
      "selector": "CSS selector or null",
      "value": "input value or null",
      "timeout_ms": 5000,
      "optional": false,
      "description": "What this action does",
      "fallback_selectors": ["alternative1", "alternative2"]
    }}
  ],
  "warnings": ["any potential issues"],
  "requires_auth": false,
  "schema_version": "1.0.0"
}}

=== ACTION TYPES ===
- goto: Navigate to URL (value = URL)
- click: Click element (selector required)
- fill: Fill input field (selector + value required)
- select: Select dropdown option (selector + value required)
- hover: Hover over element (selector required)
- scroll: Scroll to element (selector required)
- wait: Wait fixed time (timeout_ms)
- wait_for_selector: Wait for element (selector required)
- wait_for_navigation: Wait for page load
- assert_visible: Assert element is visible (selector required)
- assert_text: Assert text content (selector + value required)
- assert_url: Assert URL contains (value required)
- screenshot: Take screenshot (value = filename)

=== SELECTOR RULES ===
- Prefer data-testid, aria-label, role-based selectors
- Use [name="field"] for form fields
- Use button:has-text("Text") for buttons
- Avoid dynamic class names

=== CONFIDENCE SCORING ===
- 0.9-1.0: Task is clear, selectors are stable, high certainty
- 0.7-0.9: Task is understood, some selector uncertainty
- 0.5-0.7: Task is ambiguous or selectors may be unstable
- 0.0-0.5: Cannot reliably complete task

=== EXAMPLE OUTPUT ===
{schema_example}

OUTPUT ONLY VALID JSON. NO CODE. NO MARKDOWN. NO EXPLANATIONS."""

        try:
            response = self.model.generate_content(prompt)
            response_text = response.text
            
            # SECURITY CHECK: Reject any code patterns
            if contains_code_patterns(response_text):
                raise AIResponseValidationError(
                    "AI response contained forbidden code patterns. "
                    "This response has been blocked for security."
                )
            
            # Parse JSON
            parsed = self._parse_json_response(response_text)
            
            if "error" in parsed:
                raise AIResponseValidationError(f"Failed to parse AI response: {parsed['error']}")
            
            # Validate against schema
            action_plan = validate_ai_response(parsed)
            
            return action_plan
            
        except AIResponseValidationError:
            raise
        except Exception as e:
            # Return a blocked plan on error
            return ActionPlan(
                confidence=0.0,
                reasoning=f"AI generation failed: {str(e)}",
                actions=[Action(id="error", type=ActionType.SCREENSHOT, value="error_state")],
                warnings=[str(e)],
                schema_version=self.schema_version
            )
    
    # =========================================================================
    # SELECTOR REPAIR (JSON-ONLY - for Day 3)
    # =========================================================================
    
    async def repair_selector(
        self,
        failing_selector: str,
        error_message: str,
        dom_changes: Dict[str, Any],
        similar_elements: List[str]
    ) -> Dict[str, Any]:
        """
        Repair a failing selector. Returns JSON only, no code.
        
        This is used by the healing service on Day 3.
        """
        
        prompt = f"""You are a web automation selector repair specialist.

FAILING SELECTOR: {failing_selector}
ERROR: {error_message}

DOM CHANGES DETECTED:
{json.dumps(dom_changes, indent=2)}

SIMILAR ELEMENTS FOUND:
{json.dumps(similar_elements, indent=2)}

=== CRITICAL: OUTPUT JSON ONLY ===

{{
  "analysis": "Brief explanation of what changed",
  "recommended_selector": "new CSS selector that should work",
  "fallback_selectors": ["alternative1", "alternative2"],
  "confidence": 0.75,
  "selector_type": "css|xpath|role|text"
}}

=== RULES ===
1. OUTPUT ONLY JSON - No code, no functions, no scripts
2. Prefer stable selectors (data-testid, aria-label, role)
3. Avoid selectors with dynamic classes
4. Set confidence based on certainty (0.0 to 1.0)

OUTPUT ONLY VALID JSON."""

        try:
            response = self.model.generate_content(prompt)
            
            # Security check
            if contains_code_patterns(response.text):
                return {
                    "error": "Response contained code patterns",
                    "confidence": 0.0,
                    "blocked": True
                }
            
            return self._parse_json_response(response.text)
            
        except Exception as e:
            return {"error": str(e), "confidence": 0.0}
    
    # =========================================================================
    # LEGACY METHODS (DEPRECATED - will be removed)
    # =========================================================================
    
    async def generate_playwright_script(self, *args, **kwargs) -> Dict[str, Any]:
        """
        DEPRECATED: This method generated code. Use generate_action_plan instead.
        """
        raise DeprecationWarning(
            "generate_playwright_script is deprecated. "
            "Use generate_action_plan for JSON-only action plans."
        )
    
    async def repair_script(self, *args, **kwargs) -> Dict[str, Any]:
        """
        DEPRECATED: This method generated code. Use repair_selector instead.
        """
        raise DeprecationWarning(
            "repair_script is deprecated. "
            "Use repair_selector for JSON-only selector repairs."
        )
    
    async def map_task_to_actions(self, task: str, page_analysis: Dict[str, Any]) -> Dict[str, Any]:
        """
        Map natural language task to action plan.
        Redirects to generate_action_plan.
        """
        plan = await self.generate_action_plan(
            url="",
            task=task,
            page_analysis=page_analysis
        )
        return plan.model_dump()
    
    # =========================================================================
    # HELPERS
    # =========================================================================
    
    def _parse_json_response(self, text: str) -> Dict[str, Any]:
        """Parse JSON from AI response, handling markdown code blocks."""
        
        # Remove markdown code blocks if present
        text = text.strip()
        if text.startswith("```"):
            # Remove ```json or ``` at start and ``` at end
            text = re.sub(r'^```(?:json)?\s*', '', text)
            text = re.sub(r'\s*```$', '', text)
        
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            # Try to find JSON object in text
            match = re.search(r'\{[\s\S]*\}', text)
            if match:
                try:
                    return json.loads(match.group())
                except:
                    pass
            return {"error": f"Failed to parse JSON: {str(e)}", "raw_text": text[:500]}


# Singleton instance
gemini_service = GeminiService()
