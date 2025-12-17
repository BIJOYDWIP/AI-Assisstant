# AI Web Automation Platform

An AI-powered web automation platform that uses Gemini AI to analyze websites, generate Playwright automation scripts, and execute tasks with live visualization.

## Tech Stack

- **Backend**: Python FastAPI
- **Database**: MongoDB
- **AI**: Google Gemini API
- **Automation**: Playwright
- **Frontend**: Next.js

## Quick Start

### Prerequisites
- Python 3.11+
- Node.js 18+
- MongoDB (local or Atlas)

### Backend Setup
```bash
cd backend
python -m venv venv
venv\Scripts\activate  # Windows
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### Frontend Setup
```bash
cd frontend
npm install
npm run dev
```

## Environment Variables

Create `.env` file in backend folder:
```
GEMINI_API_KEY=your_api_key
MONGODB_URL=mongodb://localhost:27017
DATABASE_NAME=ai_automation
```

## Project Structure
```
├── backend/          # FastAPI server
├── frontend/         # Next.js app
├── docs/            # Documentation
└── scripts/         # Utility scripts
```
