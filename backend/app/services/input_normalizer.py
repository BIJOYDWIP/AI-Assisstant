"""
Input Normalizer Service
========================
Normalizes user input into valid URLs and structures.

Handles:
- Short names: "google" → "https://www.google.com"
- Domain-only: "example.com" → "https://example.com"
- Full URLs: passed through with validation
"""

from typing import List, Dict, Optional
from urllib.parse import urlparse
import re

from app.models.control_panel import NormalizedWebsite


# =============================================================================
# KNOWN WEBSITE SHORTCUTS
# =============================================================================

WEBSITE_SHORTCUTS = {
    # Search engines
    "google": "https://www.google.com",
    "bing": "https://www.bing.com",
    "duckduckgo": "https://duckduckgo.com",
    "yahoo": "https://www.yahoo.com",
    
    # Social media
    "linkedin": "https://www.linkedin.com",
    "twitter": "https://twitter.com",
    "x": "https://twitter.com",
    "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com",
    "tiktok": "https://www.tiktok.com",
    "reddit": "https://www.reddit.com",
    "pinterest": "https://www.pinterest.com",
    
    # Professional
    "github": "https://github.com",
    "gitlab": "https://gitlab.com",
    "stackoverflow": "https://stackoverflow.com",
    "medium": "https://medium.com",
    
    # E-commerce
    "amazon": "https://www.amazon.com",
    "ebay": "https://www.ebay.com",
    "etsy": "https://www.etsy.com",
    
    # Communication
    "whatsapp": "https://web.whatsapp.com",
    "telegram": "https://web.telegram.org",
    "slack": "https://slack.com",
    "discord": "https://discord.com",
    
    # Productivity
    "notion": "https://www.notion.so",
    "trello": "https://trello.com",
    "asana": "https://app.asana.com",
    
    # Other
    "youtube": "https://www.youtube.com",
    "netflix": "https://www.netflix.com",
    "spotify": "https://open.spotify.com",
}


class InputNormalizerService:
    """
    Normalizes user inputs into valid, actionable data.
    """
    
    def __init__(self):
        self.shortcuts = WEBSITE_SHORTCUTS
    
    def normalize_websites(self, inputs: List[str]) -> List[NormalizedWebsite]:
        """
        Normalize a list of website inputs.
        
        Each input can be:
        - A shortcut: "google", "linkedin"
        - A domain: "example.com"
        - A full URL: "https://example.com/path"
        
        Returns list of NormalizedWebsite objects.
        """
        
        results = []
        
        for raw_input in inputs:
            normalized = self.normalize_single_website(raw_input)
            results.append(normalized)
        
        return results
    
    def normalize_single_website(self, raw_input: str) -> NormalizedWebsite:
        """
        Normalize a single website input.
        """
        
        # Clean input
        cleaned = raw_input.strip().lower()
        
        if not cleaned:
            return NormalizedWebsite(
                original_input=raw_input,
                normalized_url="",
                domain="",
                is_valid=False,
                error="Empty input"
            )
        
        # Check if it's a known shortcut
        if cleaned in self.shortcuts:
            url = self.shortcuts[cleaned]
            domain = self._extract_domain(url)
            return NormalizedWebsite(
                original_input=raw_input,
                normalized_url=url,
                domain=domain,
                is_valid=True
            )
        
        # Check if it's already a full URL
        if cleaned.startswith(("http://", "https://")):
            if self._is_valid_url(cleaned):
                domain = self._extract_domain(cleaned)
                return NormalizedWebsite(
                    original_input=raw_input,
                    normalized_url=cleaned,
                    domain=domain,
                    is_valid=True
                )
            else:
                return NormalizedWebsite(
                    original_input=raw_input,
                    normalized_url="",
                    domain="",
                    is_valid=False,
                    error="Invalid URL format"
                )
        
        # Assume it's a domain, add https://
        if self._looks_like_domain(cleaned):
            url = f"https://{cleaned}"
            if self._is_valid_url(url):
                domain = self._extract_domain(url)
                return NormalizedWebsite(
                    original_input=raw_input,
                    normalized_url=url,
                    domain=domain,
                    is_valid=True
                )
        
        # Try adding www. prefix
        if not cleaned.startswith("www."):
            url = f"https://www.{cleaned}"
            if self._is_valid_url(url) and "." in cleaned:
                domain = self._extract_domain(url)
                return NormalizedWebsite(
                    original_input=raw_input,
                    normalized_url=url,
                    domain=domain,
                    is_valid=True
                )
        
        # Invalid input
        return NormalizedWebsite(
            original_input=raw_input,
            normalized_url="",
            domain="",
            is_valid=False,
            error=f"Could not normalize '{raw_input}' into a valid URL"
        )
    
    def _is_valid_url(self, url: str) -> bool:
        """Check if a URL is valid."""
        try:
            result = urlparse(url)
            return all([result.scheme, result.netloc])
        except:
            return False
    
    def _extract_domain(self, url: str) -> str:
        """Extract domain from URL."""
        try:
            parsed = urlparse(url)
            return parsed.netloc
        except:
            return ""
    
    def _looks_like_domain(self, s: str) -> bool:
        """Check if a string looks like a domain."""
        # Must have at least one dot
        if "." not in s:
            return False
        
        # Basic domain pattern
        pattern = r'^[a-zA-Z0-9][a-zA-Z0-9-_.]*\.[a-zA-Z]{2,}$'
        return bool(re.match(pattern, s))
    
    def parse_multiple_websites(self, text: str) -> List[str]:
        """
        Parse a multi-line or comma-separated website list.
        """
        
        # Split by newlines, commas, or semicolons
        separators = ["\n", ",", ";"]
        items = [text]
        
        for sep in separators:
            new_items = []
            for item in items:
                new_items.extend(item.split(sep))
            items = new_items
        
        # Clean and filter
        cleaned = [item.strip() for item in items if item.strip()]
        
        return cleaned


# Singleton instance
input_normalizer = InputNormalizerService()
