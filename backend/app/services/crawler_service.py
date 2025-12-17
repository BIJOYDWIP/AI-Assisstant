import httpx
from bs4 import BeautifulSoup
from typing import Dict, Any, Optional, List
from urllib.parse import urljoin, urlparse
import asyncio
import re


class CrawlerService:
    """Service for crawling and analyzing websites."""
    
    def __init__(self):
        self.timeout = 30.0
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        }
    
    async def fetch_page(self, url: str) -> Dict[str, Any]:
        """Fetch a webpage and return its content."""
        
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            try:
                response = await client.get(url, headers=self.headers)
                response.raise_for_status()
                
                return {
                    "success": True,
                    "url": str(response.url),
                    "status_code": response.status_code,
                    "content": response.text,
                    "headers": dict(response.headers),
                }
            except httpx.HTTPError as e:
                return {
                    "success": False,
                    "error": str(e),
                    "url": url,
                }
    
    async def extract_dom_structure(self, html: str, url: str) -> Dict[str, Any]:
        """Extract structured DOM information from HTML."""
        
        soup = BeautifulSoup(html, 'lxml')
        
        # Remove script and style elements
        for element in soup(['script', 'style', 'noscript', 'iframe']):
            element.decompose()
        
        domain = urlparse(url).netloc
        
        structure = {
            "title": soup.title.string if soup.title else None,
            "meta": self._extract_meta(soup),
            "forms": self._extract_forms(soup),
            "buttons": self._extract_buttons(soup),
            "links": self._extract_links(soup, url),
            "inputs": self._extract_inputs(soup),
            "navigation": self._extract_navigation(soup),
            "main_content": self._extract_main_content(soup),
            "headings": self._extract_headings(soup),
            "tables": self._extract_tables(soup),
            "domain": domain,
        }
        
        return structure
    
    def _extract_meta(self, soup: BeautifulSoup) -> Dict[str, str]:
        """Extract meta tags."""
        meta = {}
        for tag in soup.find_all('meta'):
            name = tag.get('name') or tag.get('property', '')
            content = tag.get('content', '')
            if name and content:
                meta[name] = content
        return meta
    
    def _extract_forms(self, soup: BeautifulSoup) -> List[Dict[str, Any]]:
        """Extract form information."""
        forms = []
        for form in soup.find_all('form'):
            form_data = {
                "id": form.get('id'),
                "name": form.get('name'),
                "action": form.get('action', ''),
                "method": form.get('method', 'get').upper(),
                "selector": self._generate_selector(form),
                "fields": [],
            }
            
            # Extract form fields
            for field in form.find_all(['input', 'select', 'textarea']):
                field_data = {
                    "tag": field.name,
                    "type": field.get('type', 'text') if field.name == 'input' else field.name,
                    "name": field.get('name'),
                    "id": field.get('id'),
                    "placeholder": field.get('placeholder'),
                    "required": field.has_attr('required'),
                    "selector": self._generate_selector(field),
                }
                
                # Get associated label
                if field.get('id'):
                    label = soup.find('label', {'for': field.get('id')})
                    if label:
                        field_data['label'] = label.get_text(strip=True)
                
                form_data["fields"].append(field_data)
            
            # Find submit button
            submit = form.find(['button', 'input'], {'type': ['submit', 'button']})
            if submit:
                form_data["submit"] = {
                    "text": submit.get_text(strip=True) or submit.get('value', 'Submit'),
                    "selector": self._generate_selector(submit),
                }
            
            forms.append(form_data)
        
        return forms
    
    def _extract_buttons(self, soup: BeautifulSoup) -> List[Dict[str, Any]]:
        """Extract button elements."""
        buttons = []
        for btn in soup.find_all(['button', 'a', 'input'], class_=lambda x: x and 'btn' in str(x).lower()):
            buttons.append({
                "tag": btn.name,
                "text": btn.get_text(strip=True) or btn.get('value', ''),
                "type": btn.get('type'),
                "href": btn.get('href'),
                "selector": self._generate_selector(btn),
            })
        
        # Also get actual button elements
        for btn in soup.find_all('button'):
            if btn not in [b.get('element') for b in buttons]:
                buttons.append({
                    "tag": "button",
                    "text": btn.get_text(strip=True),
                    "type": btn.get('type', 'button'),
                    "selector": self._generate_selector(btn),
                })
        
        return buttons[:20]  # Limit to 20
    
    def _extract_links(self, soup: BeautifulSoup, base_url: str) -> List[Dict[str, Any]]:
        """Extract important links."""
        links = []
        for link in soup.find_all('a', href=True):
            href = link.get('href', '')
            text = link.get_text(strip=True)
            
            # Skip empty or anchor-only links
            if not href or href.startswith('#') or not text:
                continue
            
            # Make absolute URL
            full_url = urljoin(base_url, href)
            
            links.append({
                "text": text[:100],
                "href": full_url,
                "selector": self._generate_selector(link),
            })
        
        return links[:30]  # Limit to 30
    
    def _extract_inputs(self, soup: BeautifulSoup) -> List[Dict[str, Any]]:
        """Extract standalone input elements."""
        inputs = []
        for inp in soup.find_all(['input', 'textarea', 'select']):
            # Skip if inside a form (already captured)
            if inp.find_parent('form'):
                continue
            
            inputs.append({
                "tag": inp.name,
                "type": inp.get('type', 'text'),
                "name": inp.get('name'),
                "id": inp.get('id'),
                "placeholder": inp.get('placeholder'),
                "selector": self._generate_selector(inp),
            })
        
        return inputs
    
    def _extract_navigation(self, soup: BeautifulSoup) -> List[Dict[str, Any]]:
        """Extract navigation elements."""
        nav_items = []
        
        # Look for nav elements
        for nav in soup.find_all(['nav', 'header']):
            for link in nav.find_all('a', href=True):
                text = link.get_text(strip=True)
                if text:
                    nav_items.append({
                        "text": text,
                        "href": link.get('href'),
                        "selector": self._generate_selector(link),
                    })
        
        return nav_items[:15]
    
    def _extract_main_content(self, soup: BeautifulSoup) -> str:
        """Extract main content text (truncated)."""
        # Try to find main content area
        main = soup.find('main') or soup.find('article') or soup.find('div', {'id': 'content'}) or soup.body
        
        if main:
            text = main.get_text(separator=' ', strip=True)
            # Clean up whitespace
            text = re.sub(r'\s+', ' ', text)
            return text[:2000]  # Truncate
        
        return ""
    
    def _extract_headings(self, soup: BeautifulSoup) -> List[Dict[str, str]]:
        """Extract heading elements."""
        headings = []
        for h in soup.find_all(['h1', 'h2', 'h3']):
            text = h.get_text(strip=True)
            if text:
                headings.append({
                    "level": h.name,
                    "text": text[:200],
                    "selector": self._generate_selector(h),
                })
        return headings[:10]
    
    def _extract_tables(self, soup: BeautifulSoup) -> List[Dict[str, Any]]:
        """Extract table information."""
        tables = []
        for table in soup.find_all('table'):
            headers = [th.get_text(strip=True) for th in table.find_all('th')]
            row_count = len(table.find_all('tr'))
            tables.append({
                "headers": headers,
                "row_count": row_count,
                "selector": self._generate_selector(table),
            })
        return tables[:5]
    
    def _generate_selector(self, element) -> str:
        """Generate a stable CSS selector for an element."""
        
        # Priority 1: data-testid
        if element.get('data-testid'):
            return f'[data-testid="{element.get("data-testid")}"]'
        
        # Priority 2: id (if not random-looking)
        if element.get('id') and not self._is_random_string(element.get('id')):
            return f'#{element.get("id")}'
        
        # Priority 3: aria-label
        if element.get('aria-label'):
            return f'[aria-label="{element.get("aria-label")}"]'
        
        # Priority 4: name attribute
        if element.get('name'):
            return f'{element.name}[name="{element.get("name")}"]'
        
        # Priority 5: role + text combination
        if element.get('role'):
            text = element.get_text(strip=True)[:30]
            if text:
                return f'[role="{element.get("role")}"]:has-text("{text}")'
        
        # Priority 6: Stable class + tag
        classes = element.get('class', [])
        stable_classes = [c for c in classes if not self._is_random_string(c)]
        if stable_classes:
            return f'{element.name}.{".".join(stable_classes[:2])}'
        
        # Priority 7: Tag with text
        text = element.get_text(strip=True)[:30]
        if text:
            return f'{element.name}:has-text("{text}")'
        
        # Fallback: just the tag
        return element.name
    
    def _is_random_string(self, s: str) -> bool:
        """Check if a string looks like a random/dynamic ID."""
        if not s:
            return False
        
        # Check for common random patterns
        random_patterns = [
            r'[a-f0-9]{8,}',  # Long hex strings
            r'[A-Za-z]{1,3}\d{4,}',  # Short prefix + numbers
            r'_[a-z0-9]{6,}',  # Underscore + random
            r'^[0-9]+$',  # Pure numbers
        ]
        
        for pattern in random_patterns:
            if re.search(pattern, s):
                return True
        
        return False
    
    def get_clean_html(self, html: str) -> str:
        """Get cleaned HTML for AI analysis."""
        soup = BeautifulSoup(html, 'lxml')
        
        # Remove non-essential elements
        for element in soup(['script', 'style', 'noscript', 'svg', 'path', 'meta', 'link']):
            element.decompose()
        
        # Remove comments
        for comment in soup.find_all(string=lambda text: isinstance(text, str) and text.strip().startswith('<!--')):
            comment.extract()
        
        return str(soup)[:20000]  # Truncate for AI


# Singleton instance
crawler_service = CrawlerService()
