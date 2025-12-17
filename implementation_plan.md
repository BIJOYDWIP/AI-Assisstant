# AI Web Automation Platform - Implementation Plan

## Executive Summary

Build a production-ready web platform that uses Gemini AI to analyze websites, generate Playwright automation scripts, execute tasks, and self-correct on failures - all with live visualization.

---

## User Review Required

> [!IMPORTANT]
> **Technology Stack Decision**: Recommending **Python (FastAPI)** for backend due to:
> - Superior AI/ML library ecosystem
> - Native async support for concurrent automation
> - Better Playwright Python bindings for complex scenarios
> - Easier Gemini API integration

> [!WARNING]
> **API Rate Limits**: Gemini free tier has 60 requests/minute limit. Plan includes queuing mechanism.

> [!CAUTION]
> **Security Risk**: Executing AI-generated code requires sandboxing. Proposed solution: Docker containers per execution.

---

## 1. System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         FRONTEND (Next.js)                       │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────────┐ │
│  │ URL Input│  │Task Panel│  │ Live View│  │ Execution History│ │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────────┬─────────┘ │
└───────┼─────────────┼─────────────┼─────────────────┼───────────┘
        │             │             │                 │
        ▼             ▼             ▼                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                    API GATEWAY (FastAPI)                         │
│  /analyze  │  /execute  │  /stream  │  /history  │  /scripts    │
└──────┬──────────────────────────────────────────────────────────┘
       │
       ├──────────────┬──────────────┬──────────────┐
       ▼              ▼              ▼              ▼
┌────────────┐ ┌────────────┐ ┌────────────┐ ┌────────────┐
│ AI Service │ │ Crawler    │ │ Playwright │ │ Storage    │
│ (Gemini)   │ │ Engine     │ │ Executor   │ │ Service    │
└────────────┘ └────────────┘ └────────────┘ └────────────┘
       │              │              │              │
       └──────────────┴──────────────┴──────────────┘
                              │
                              ▼
                    ┌──────────────────┐
                    │   PostgreSQL     │
                    │   + Redis Cache  │
                    └──────────────────┘
```

### Component Responsibilities

| Component | Responsibility |
|-----------|----------------|
| **Frontend** | User interface, live preview iframe, WebSocket connection |
| **API Gateway** | Route requests, auth, rate limiting, request validation |
| **AI Service** | Gemini integration, prompt management, response parsing |
| **Crawler Engine** | Website crawling, DOM extraction, structure analysis |
| **Playwright Executor** | Script execution, screenshot capture, video recording |
| **Storage Service** | CRUD operations, versioning, caching |

---

## 2. Data Models

### 2.1 Website Profile
```sql
CREATE TABLE website_profiles (
    id UUID PRIMARY KEY,
    url VARCHAR(2048) NOT NULL,
    domain VARCHAR(255) NOT NULL,
    crawl_status ENUM('pending','crawling','complete','failed'),
    dom_structure JSONB,
    auth_required BOOLEAN DEFAULT false,
    auth_type VARCHAR(50),
    confidence_score DECIMAL(3,2),
    last_crawled_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);
```

### 2.2 Playwright Scripts
```sql
CREATE TABLE playwright_scripts (
    id UUID PRIMARY KEY,
    website_id UUID REFERENCES website_profiles(id),
    version INTEGER DEFAULT 1,
    task_description TEXT,
    script_code TEXT NOT NULL,
    selectors JSONB,
    status ENUM('draft','validated','deprecated'),
    success_rate DECIMAL(5,2),
    created_at TIMESTAMP DEFAULT NOW()
);
```

### 2.3 Execution History
```sql
CREATE TABLE execution_history (
    id UUID PRIMARY KEY,
    script_id UUID REFERENCES playwright_scripts(id),
    status ENUM('running','success','failed','retrying'),
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    error_message TEXT,
    screenshots JSONB,
    video_path VARCHAR(512),
    retry_count INTEGER DEFAULT 0
);
```

### 2.4 Selector Mappings
```sql
CREATE TABLE selector_mappings (
    id UUID PRIMARY KEY,
    website_id UUID REFERENCES website_profiles(id),
    element_purpose VARCHAR(100),
    primary_selector VARCHAR(500),
    fallback_selectors JSONB,
    last_validated_at TIMESTAMP,
    failure_count INTEGER DEFAULT 0
);
```

---

## 3. AI Prompting Strategy

### 3.1 Website Analysis Prompt
```
SYSTEM: You are a web automation expert. Analyze the provided DOM structure.

INPUT: {dom_html}

OUTPUT (JSON only):
{
  "page_type": "login|dashboard|form|listing|other",
  "interactive_elements": [...],
  "forms": [{
    "purpose": "string",
    "fields": [{"name": "", "type": "", "required": bool, "selector": ""}]
  }],
  "navigation": [...],
  "auth_state": "logged_in|logged_out|unknown"
}

RULES:
- Use data-testid first, then aria-label, then stable CSS selectors
- Never use dynamic classes or random IDs
- Flag elements with high DOM instability
```

### 3.2 Playwright Generation Prompt
```
SYSTEM: Generate Playwright Python code for the given task.

CONTEXT:
- Website: {url}
- DOM Analysis: {analysis}
- Previous Scripts: {existing_scripts}

TASK: {user_task}

OUTPUT (code only):
- Use page.locator() with getByRole/getByText when possible
- Include explicit waits (waitForLoadState, waitForSelector)
- Add try-catch with screenshot on failure
- Return structured result object

CONSTRAINTS:
- Max 50 lines of code
- No hardcoded credentials (use env vars)
- Include assertion comments
```

### 3.3 Script Repair Prompt
```
SYSTEM: Fix the failing Playwright script.

ORIGINAL SCRIPT: {script}
ERROR: {error_message}
CURRENT DOM: {current_dom}
ORIGINAL DOM: {original_dom}

ANALYSIS REQUIRED:
1. Identify what changed in DOM
2. Propose selector fix
3. Generate patched script

OUTPUT: {"analysis": "", "fixed_script": "", "confidence": 0.0-1.0}
```

### 3.4 Guardrails
- **Token limit**: Max 4000 tokens per response
- **JSON validation**: Strict schema validation before use
- **Code sandboxing**: Execute in isolated Docker container
- **Retry logic**: 3 attempts with exponential backoff
- **Human review**: Flag scripts with <0.7 confidence

---

## 4. Playwright Strategy

### 4.1 Selector Priority
1. `data-testid` attributes
2. `aria-label` / role-based (getByRole)
3. Text content (getByText)
4. Stable CSS selectors (no dynamic classes)
5. XPath (last resort)

### 4.2 Fallback Mechanism
```python
async def resilient_click(page, selectors: list[str]):
    for selector in selectors:
        try:
            await page.locator(selector).click(timeout=5000)
            return True
        except:
            continue
    raise SelectorFailure(selectors)
```

### 4.3 Auth Handling
- Store session cookies in encrypted format
- Detect auth walls via URL/DOM patterns
- Support: cookies, localStorage, OAuth (manual first-time auth)

### 4.4 Execution Modes
| Mode | Use Case |
|------|----------|
| Headless | Production, CI/CD |
| Headed | Debugging, user preview |
| Trace | Failure analysis |

### 4.5 Capture Strategy
- Screenshot on every action
- Video recording for full sessions
- Trace files for Playwright Trace Viewer

---

## 5. Live Preview Strategy

### Recommended: WebSocket + Screenshot Streaming

```
Frontend ←── WebSocket ←── Backend
   │                         │
   └── Receive base64 ───────┘
       screenshots at
       2-5 FPS
```

**Why not iframe?**
- Cross-origin restrictions
- Cookie/session isolation issues
- Security sandbox limitations

**Implementation:**
1. Playwright captures screenshot after each action
2. Base64 encode and send via WebSocket
3. Frontend renders in `<canvas>` element
4. Overlay click indicators and highlights

**Performance**: 720p screenshots at 5 FPS ≈ 2-3 Mbps

---

## 6. Phase-Wise Execution Plan

### PHASE 1: Foundation (Week 1)

#### Step 1.1: Backend Skeleton
```
Goal: Create FastAPI project with basic structure
Tools: Python 3.11+, FastAPI, uvicorn
Validation: Server starts on localhost:8000, /health returns 200
Expected Output: /backend folder with routes, services, models
Failure Recovery: Delete and re-scaffold
```

#### Step 1.2: Database Setup
```
Goal: PostgreSQL + Redis containers
Tools: Docker Compose
Validation: Can connect and run migrations
Expected Output: docker-compose.yml, initial migration
Failure Recovery: docker-compose down -v && up
```

#### Step 1.3: Frontend Skeleton
```
Goal: Next.js app with basic pages
Tools: Next.js 14, TypeScript
Validation: npm run dev shows homepage
Expected Output: /frontend folder with pages
Failure Recovery: Delete node_modules, reinstall
```

**Phase 1 Verification Checklist:**
- [ ] Backend /health returns 200
- [ ] Database accepts connections
- [ ] Frontend renders on localhost:3000
- [ ] All three communicate correctly

---

### PHASE 2: Core Engine (Week 2)

#### Step 2.1: Crawler Implementation
```
Goal: Crawl website, extract DOM structure
Validation: Returns structured JSON for google.com
Failure Recovery: Add retry logic, timeout handling
```

#### Step 2.2: AI Service Integration
```
Goal: Connect Gemini, test prompts
Validation: Analyze crawled DOM successfully
Failure Recovery: Fallback to mock responses for testing
```

#### Step 2.3: Playwright Generator
```
Goal: Generate scripts from AI analysis
Validation: Generated script runs without syntax errors
Failure Recovery: Log raw AI output for debugging
```

**Phase 2 Verification:**
- [ ] Can crawl 3 different website types
- [ ] AI returns valid JSON 95% of time
- [ ] Generated scripts pass syntax check

---

### PHASE 3: Execution Engine (Week 3)

#### Step 3.1: Script Runner
```
Goal: Execute Playwright in sandboxed environment
Validation: Run simple script, capture screenshots
Failure Recovery: Container restart, cleanup
```

#### Step 3.2: Screenshot Streaming
```
Goal: WebSocket stream to frontend
Validation: See live screenshots in UI
Failure Recovery: Reconnect logic
```

#### Step 3.3: Self-Healing Loop
```
Goal: Detect failure, repair script, retry
Validation: Intentionally break selector, observe fix
Failure Recovery: Max 3 retries, then human alert
```

**Phase 3 Verification:**
- [ ] Scripts execute in containers
- [ ] Live preview shows actions
- [ ] Self-healing fixes 70% of selector breaks

---

### PHASE 4: Polish & Harden (Week 4)

#### Step 4.1: Error Handling
#### Step 4.2: Rate Limiting
#### Step 4.3: Comprehensive Testing
#### Step 4.4: Documentation

---

## 7. Risk Analysis & Mitigations

| Risk | Detection | Mitigation |
|------|-----------|------------|
| AI hallucination | JSON schema validation fails | Strict schemas, retry with clearer prompt |
| Selector instability | Execution failure rate >30% | Multiple fallback selectors |
| Rate limiting | 429 responses | Queue with backoff |
| Memory leaks | Container memory >1GB | Auto-restart, cleanup |
| CORS issues | Console errors | Proper proxy config |

---

## 8. Testing Requirements

### Unit Tests
- AI response parser (mock responses)
- Selector extraction logic
- Script validator (syntax check)

### Integration Tests
- Crawl → Analyze → Generate → Execute pipeline
- WebSocket streaming stability
- Database CRUD operations

### E2E Tests
- User enters URL → sees live execution
- Script fails → auto-repairs → succeeds

---

## 9. Project Structure

```
Ai Assistant/
├── backend/
│   ├── app/
│   │   ├── api/           # FastAPI routes
│   │   ├── services/      # Business logic
│   │   ├── models/        # SQLAlchemy models
│   │   ├── core/          # Config, security
│   │   └── ai/            # Gemini integration
│   ├── tests/
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── app/           # Next.js pages
│   │   ├── components/
│   │   └── lib/           # API client
│   ├── package.json
│   └── Dockerfile
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Verification Questions

Before proceeding, please confirm:

1. **Backend Language**: Python (FastAPI) as recommended, or prefer Node.js?
2. **Database**: PostgreSQL acceptable, or prefer MongoDB?
3. **Deployment Target**: Local only initially, or need cloud (AWS/GCP/Vercel)?
4. **Gemini API Key**: Do you have one, or need setup instructions?
5. **Timeline**: Is 4-week phased approach acceptable?
