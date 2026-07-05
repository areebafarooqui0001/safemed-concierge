# SafeMed Concierge 🛡️💊

**SafeMed Concierge** is a secure, personal medication safety and reminder companion built using the Google **Agent Development Kit (ADK) 2.0**. It helps users track active medications, query the **OpenFDA Database** for dangerous drug-drug interactions, and structure intake schedules, all while guaranteeing patient data privacy via an on-device **PII Sanitizer Shield**.

---

## Architecture Diagram

```mermaid
graph TD
    User([User Chat Input]) --> PII[PII Sanitizer Shield]
    PII -->|Sanitized Prompt| Root[Root Health Concierge Agent]
    
    Root -->|Delegate Interactions| IntAgent[Interaction Specialist Agent]
    IntAgent -->|Query API| FDA[OpenFDA API / Local Database]
    FDA -->|Return Warn Signals| IntAgent
    IntAgent -->|Synthesized Warnings| Root
    
    Root -->|Delegate Scheduling| SchedAgent[Medication Scheduler Agent]
    SchedAgent -->|Write reminder JSON| Disk[(medications.json)]
    Disk -->|Update UI Inventory| User
    
    Root -->|Friendly Response| User
```

---

## Core Features & Course Concepts Demonstrated

### 1. Multi-Agent System (ADK 2.0)
The app decomposes health concierge tasks into specialized, isolated agents:
*   **Root Concierge Agent**: Manages conversation history, routes queries, and interfaces with the user.
*   **Interaction Specialist Agent**: Analyzes drug names and invokes database checks.
*   **Scheduler Agent**: Translates raw conversational time strings (e.g., *"every night at 10 PM"*) into structured schedule objects.

### 2. Live OpenFDA API Integration
The agent interacts with the official **OpenFDA adverse events API** dynamically to detect warning signals for co-administered medications and combines it with a high-fidelity local critical contraindication dictionary.

### 3. Comprehensive Security Guardrails
*   **PII Sanitizer Shield**: An on-device pre-processor regex pipeline that automatically redacts emails, phone numbers, and full names before sending inputs to public LLMs.
*   **Schema Enforcement**: Tool inputs are validated via strict Pydantic structures (`MedicationScheduleInput`, `InteractionCheckInput`) to prevent prompt injection or type corruption.
*   **Static Scanning**: Pre-commit hooks verify formatting (`ruff`), spelling (`codespell`), types (`ty`), and inspect code for hardcoded secrets (`semgrep`).

### 4. Premium Responsive UI
*   A sleek dark-theme web dashboard using **CSS Glassmorphism** and vibrant accents.
*   Interactive forms to add/remove medications with real-time UI updates.
*   Alert modals with pulse warning markers showing detected drug conflicts.

---

## Project Structure

```
├── app/
│   ├── frontend/
│   │   ├── index.html     # Web dashboard layout
│   │   ├── style.css      # Custom glassmorphic styling
│   │   └── app.js         # Frontend controller and API adapter
│   ├── agent.py           # ADK 2.0 Agents and Tool Definitions
│   └── web_app.py         # FastAPI backend server
├── tests/
│   └── test_safemed.py    # Pytest test suite for PII and validations
├── pyproject.toml         # Dependency configurations
└── README.md
```

---

## Installation & Setup

1. **Prerequisites**: Ensure you have [uv](https://github.com/astral-sh/uv) installed.

2. **Sync Dependencies**:
   ```bash
   uv sync --extra lint --dev
   ```

3. **Export API Key**:
   Ensure your Gemini API Key is loaded in your environment:
   *   **PowerShell**:
       ```powershell
       $env:GEMINI_API_KEY="your-gemini-api-key"
       ```
   *   **Bash**:
       ```bash
       export GEMINI_API_KEY="your-gemini-api-key"
       ```

4. **Run Server**:
   ```bash
   uv run uvicorn app.web_app:app --reload
   ```
   Open your browser and navigate to `http://127.0.0.1:8000` to interact with your agent!

---

## Verification & Testing

### Run Security Test Suite
Verify PII redaction and validation schemas:
```bash
uv run pytest
```

### Run Linter Checks
Ensure all files conform to styling, typing, and formatting gates:
```bash
agents-cli lint
```
