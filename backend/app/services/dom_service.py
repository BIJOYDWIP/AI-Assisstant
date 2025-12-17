"""
DOM Service - Day 2
===================
Handles DOM hashing and change detection.
Day 2: Detection only, NO auto-fix.
Day 3 will add healing logic.
"""

import hashlib
from typing import Dict, Any, Optional, Tuple
from bs4 import BeautifulSoup
import re
from datetime import datetime

from app.models.scripts import DOMHashResult, DOMChangeStatus


class DOMService:
    """
    Service for DOM hashing and change detection.
    
    Day 2 Scope:
    - Generate DOM hash
    - Compare hashes
    - Flag changes (NO fixing)
    """
    
    def __init__(self):
        self.hash_algorithm = "sha256"
    
    def generate_dom_hash(self, html: str) -> str:
        """
        Generate a stable hash of DOM structure.
        
        Normalizes the HTML to reduce false positives from:
        - Whitespace changes
        - Dynamic content (timestamps, session IDs)
        - Inline styles
        """
        
        # Clean and normalize HTML
        normalized = self._normalize_html(html)
        
        # Generate hash
        hash_obj = hashlib.sha256(normalized.encode('utf-8'))
        return hash_obj.hexdigest()
    
    def generate_structure_hash(self, html: str) -> str:
        """
        Generate a hash of DOM structure only (tags and hierarchy).
        More stable than full content hash.
        """
        
        soup = BeautifulSoup(html, 'lxml')
        
        # Extract structure only
        structure = self._extract_structure(soup.body if soup.body else soup)
        
        # Hash the structure
        hash_obj = hashlib.sha256(structure.encode('utf-8'))
        return hash_obj.hexdigest()
    
    def compare_hashes(
        self, 
        current_hash: str, 
        baseline_hash: str
    ) -> DOMHashResult:
        """
        Compare current DOM hash with baseline.
        Returns comparison result with change status.
        """
        
        matches = current_hash == baseline_hash
        
        if matches:
            status = DOMChangeStatus.UNCHANGED
            severity = None
            details = None
        else:
            status = DOMChangeStatus.CHANGED
            # For Day 2, we just flag the change
            # Day 3 will analyze the actual differences
            severity = "unknown"
            details = "DOM hash mismatch detected. Analysis pending."
        
        return DOMHashResult(
            current_hash=current_hash,
            baseline_hash=baseline_hash,
            matches=matches,
            change_status=status,
            change_severity=severity,
            change_details=details
        )
    
    def check_dom_changed(
        self, 
        current_html: str, 
        baseline_hash: str
    ) -> Tuple[bool, str, DOMHashResult]:
        """
        Check if DOM has changed from baseline.
        
        Returns: (changed: bool, current_hash: str, result: DOMHashResult)
        """
        
        current_hash = self.generate_dom_hash(current_html)
        result = self.compare_hashes(current_hash, baseline_hash)
        
        return (not result.matches, current_hash, result)
    
    def _normalize_html(self, html: str) -> str:
        """
        Normalize HTML for stable hashing.
        Removes dynamic content that changes on each load.
        """
        
        soup = BeautifulSoup(html, 'lxml')
        
        # Remove elements that are typically dynamic
        for element in soup(['script', 'style', 'noscript', 'iframe', 'svg']):
            element.decompose()
        
        # Remove comments
        for comment in soup.find_all(string=lambda text: isinstance(text, str) and '<!--' in str(text)):
            comment.extract()
        
        # Remove dynamic attributes
        dynamic_attrs = [
            'data-timestamp', 'data-session', 'data-csrf', 'data-token',
            'data-nonce', 'data-random', 'data-uuid', 'data-id'
        ]
        
        for attr in dynamic_attrs:
            for element in soup.find_all(attrs={attr: True}):
                del element[attr]
        
        # Normalize class attributes (remove random-looking classes)
        for element in soup.find_all(class_=True):
            classes = element.get('class', [])
            stable_classes = [c for c in classes if not self._is_random_class(c)]
            if stable_classes:
                element['class'] = stable_classes
            else:
                del element['class']
        
        # Remove dynamic IDs
        for element in soup.find_all(id=True):
            if self._is_random_id(element.get('id', '')):
                del element['id']
        
        # Get text representation
        text = str(soup)
        
        # Normalize whitespace
        text = re.sub(r'\s+', ' ', text)
        text = text.strip()
        
        return text
    
    def _extract_structure(self, element, depth: int = 0) -> str:
        """
        Extract DOM structure (tags only, no content).
        """
        
        if element.name is None:
            return ""
        
        parts = [f"{'  ' * depth}<{element.name}>"]
        
        for child in element.children:
            if hasattr(child, 'name') and child.name:
                parts.append(self._extract_structure(child, depth + 1))
        
        parts.append(f"{'  ' * depth}</{element.name}>")
        
        return '\n'.join(parts)
    
    def _is_random_class(self, class_name: str) -> bool:
        """Check if class name looks random/dynamic."""
        
        if not class_name:
            return False
        
        # Patterns that suggest random classes
        patterns = [
            r'^[a-f0-9]{8,}$',           # Long hex string
            r'^[A-Za-z]{1,3}[0-9]{4,}$', # Short prefix + numbers
            r'^_[a-z0-9]{6,}$',           # Underscore + random
            r'^\d+$',                      # Pure numbers
            r'^css-[a-z0-9]+$',           # CSS-in-JS patterns
            r'^sc-[a-zA-Z]+$',            # Styled components
        ]
        
        for pattern in patterns:
            if re.match(pattern, class_name):
                return True
        
        return False
    
    def _is_random_id(self, id_value: str) -> bool:
        """Check if ID looks random/dynamic."""
        
        if not id_value:
            return False
        
        patterns = [
            r'^[a-f0-9]{8,}$',
            r'^[a-f0-9-]{36}$',  # UUID
            r'^\d{10,}$',        # Timestamp-like
            r'^_[a-z0-9]{6,}$',
        ]
        
        for pattern in patterns:
            if re.match(pattern, id_value):
                return True
        
        return False
    
    def extract_stable_selectors(
        self, 
        html: str, 
        page_analysis: Dict[str, Any]
    ) -> Dict[str, Dict[str, Any]]:
        """
        Extract stable selectors from page analysis.
        Used when creating a baseline.
        """
        
        stable_selectors = {}
        
        # Extract from forms
        for form in page_analysis.get('forms', []):
            purpose = form.get('purpose', 'form')
            
            # Form submit button
            if form.get('submit_selector'):
                stable_selectors[f"{purpose}_submit"] = {
                    "purpose": f"{purpose}_submit",
                    "primary_selector": form['submit_selector'],
                    "fallback_selectors": [],
                    "selector_type": "css"
                }
            
            # Form fields
            for field in form.get('fields', []):
                field_key = f"{purpose}_{field.get('name', 'field')}"
                stable_selectors[field_key] = {
                    "purpose": field_key,
                    "primary_selector": field.get('selector', ''),
                    "fallback_selectors": [],
                    "selector_type": "css",
                    "element_tag": "input",
                    "element_text": field.get('label')
                }
        
        # Extract from interactive elements
        for element in page_analysis.get('interactive_elements', []):
            purpose = element.get('purpose', element.get('text', 'element'))
            if purpose and element.get('selector'):
                key = purpose.lower().replace(' ', '_')[:30]
                stable_selectors[key] = {
                    "purpose": key,
                    "primary_selector": element['selector'],
                    "fallback_selectors": [],
                    "selector_type": "css",
                    "element_tag": element.get('type'),
                    "element_text": element.get('text')
                }
        
        return stable_selectors


# Singleton instance
dom_service = DOMService()
