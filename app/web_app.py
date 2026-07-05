# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import json
import os

# Let standard environment variables govern Vertex AI / AI Studio routing
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from google.genai import types
from pydantic import BaseModel

from app.agent import (
    add_medication_reminder,
    check_drug_interactions,
    sanitize_pii,
)
from app.agent import (
    app as agent_app,
)

app = FastAPI(title="SafeMed Concierge API")

MEDS_FILE = "medications.json"


class ChatRequest(BaseModel):
    message: str


class MedicationItem(BaseModel):
    name: str
    dosage: str
    frequency: str


# Serve static frontend files
frontend_dir = os.path.join(os.path.dirname(__file__), "frontend")


@app.get("/")
def get_index():
    return FileResponse(os.path.join(frontend_dir, "index.html"))


@app.get("/style.css")
def get_css():
    return FileResponse(os.path.join(frontend_dir, "style.css"))


@app.get("/app.js")
def get_js():
    return FileResponse(os.path.join(frontend_dir, "app.js"))


@app.get("/api/meds")
def get_medications():
    if not os.path.exists(MEDS_FILE):
        return []
    try:
        with open(MEDS_FILE) as f:
            return json.load(f)
    except Exception:
        return []


@app.post("/api/meds")
def save_medication(item: MedicationItem):
    meds = []
    if os.path.exists(MEDS_FILE):
        try:
            with open(MEDS_FILE) as f:
                meds = json.load(f)
        except Exception:
            meds = []

    # Check if duplicate
    for m in meds:
        if m["name"].upper() == item.name.upper():
            return {
                "status": "error",
                "message": f"{item.name} is already in your list.",
            }

    meds.append(
        {
            "name": item.name,
            "dosage": item.dosage,
            "frequency": item.frequency,
            "active": True,
        }
    )

    with open(MEDS_FILE, "w") as f:
        json.dump(meds, f, indent=2)

    return {"status": "success", "meds": meds}


@app.delete("/api/meds/{name}")
def delete_medication(name: str):
    if not os.path.exists(MEDS_FILE):
        return {"status": "success", "message": "No meds list found."}

    try:
        with open(MEDS_FILE) as f:
            meds = json.load(f)
    except Exception:
        meds = []

    meds = [m for m in meds if m["name"].upper() != name.upper()]

    with open(MEDS_FILE, "w") as f:
        json.dump(meds, f, indent=2)

    return {"status": "success", "meds": meds}


@app.get("/api/diagnostics")
async def diagnostics():
    import os

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return {
            "status": "error",
            "message": "GEMINI_API_KEY environment variable is not set or empty.",
            "env_keys_present": [
                k for k in os.environ.keys() if "KEY" in k.upper() or "API" in k.upper()
            ],
        }

    key_masked = (
        api_key[:5] + "..." + api_key[-5:] if len(api_key) > 10 else "too short"
    )

    try:
        from google.genai import Client

        client = Client(api_key=api_key)
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents="say hello",
        )
        return {
            "status": "success",
            "message": "API key successfully connected to Google AI Studio!",
            "key_masked": key_masked,
            "response": resp.text,
        }
    except Exception as e:
        return {
            "status": "error",
            "message": f"Connection check failed: {e!s}",
            "key_masked": key_masked,
        }


@app.post("/api/chat")
async def chat_endpoint(req: ChatRequest):
    # Apply PII sanitization
    sanitized_input = sanitize_pii(req.message)

    try:
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService

        session_service = InMemorySessionService()
        session = session_service.create_session_sync(
            user_id="user123", app_name="safemed"
        )
        runner = Runner(
            agent=agent_app.root_agent,
            session_service=session_service,
            app_name="safemed",
        )

        message = types.Content(
            role="user", parts=[types.Part.from_text(text=sanitized_input)]
        )

        from google.adk.agents.run_config import RunConfig, StreamingMode

        events = list(
            runner.run(
                new_message=message,
                user_id="user123",
                session_id=session.id,
                run_config=RunConfig(streaming_mode=StreamingMode.SSE),
            )
        )

        response_text = ""
        for event in events:
            if event.author == "root_agent":
                if event.content and event.content.parts:
                    for part in event.content.parts:
                        if part.text:
                            response_text += part.text

        if response_text:
            return {
                "response": response_text,
                "sanitized": sanitized_input != req.message,
            }
        else:
            raise Exception("ADK runner yielded an empty response.")

    except Exception as adk_err:
        # Fallback: Directly call Gemini API client if ADK runner fails (e.g. due to credentials)
        api_key = os.environ.get("GEMINI_API_KEY")
        if api_key:
            try:
                from google.genai import Client

                client = Client(api_key=api_key)

                # We can inject our system instructions and let Gemini decide
                sys_instruction = (
                    "You are SafeMed Concierge, a friendly and secure personal health assistant. "
                    "You help users track their medication list, check for drug-drug interactions, and schedule reminders. "
                    "You have access to the following tool functions:\n"
                    "1. check_drug_interactions(drugs: list[str])\n"
                    "2. add_medication_reminder(name: str, dosage: str, frequency: str)\n"
                    "Call them if appropriate, otherwise answer the user directly. Always prioritize safety."
                )

                # Fetch medications list for context
                current_meds = []
                if os.path.exists(MEDS_FILE):
                    try:
                        with open(MEDS_FILE) as f:
                            current_meds = json.load(f)
                    except Exception:
                        pass

                prompt = (
                    f"User message: {sanitized_input}\n\n"
                    f"Current medications saved: {json.dumps(current_meds)}\n"
                )

                tool_output = ""
                if (
                    "schedule" in sanitized_input.lower()
                    or "add" in sanitized_input.lower()
                    or "remind" in sanitized_input.lower()
                ):
                    extract_prompt = (
                        f"Extract medication details from this sentence: '{sanitized_input}'. "
                        "Return JSON format with keys: name, dosage, frequency. If missing any, fill with reasonable defaults or empty strings."
                    )
                    extract_resp = client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=extract_prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json"
                        ),
                    )
                    try:
                        extracted = json.loads(extract_resp.text or "{}")
                        if (
                            extracted.get("name")
                            and extracted.get("dosage")
                            and extracted.get("frequency")
                        ):
                            tool_output = add_medication_reminder(
                                extracted["name"],
                                extracted["dosage"],
                                extracted["frequency"],
                            )
                    except Exception:
                        pass

                elif (
                    "interaction" in sanitized_input.lower()
                    or "conflict" in sanitized_input.lower()
                    or "safe" in sanitized_input.lower()
                ):
                    extract_prompt = (
                        f"Extract all drug names mentioned in this sentence: '{sanitized_input}'. "
                        "Return JSON format as a list of strings under the key 'drugs'."
                    )
                    extract_resp = client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=extract_prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json"
                        ),
                    )
                    try:
                        extracted = json.loads(extract_resp.text or "{}")
                        drugs_list = extracted.get("drugs", [])
                        if len(drugs_list) >= 2:
                            tool_output = check_drug_interactions(drugs_list)
                    except Exception:
                        pass

                # Get final response from Gemini
                final_prompt = prompt
                if tool_output:
                    final_prompt += f"\nTool output: {tool_output}\n\nSummarize this tool output for the user."

                resp = client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=final_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=sys_instruction
                    ),
                )
                return {
                    "response": resp.text,
                    "sanitized": sanitized_input != req.message,
                }
            except Exception as gemini_err:
                raise HTTPException(
                    status_code=500, detail=f"Gemini API error: {gemini_err!s}"
                )

        raise HTTPException(
            status_code=500, detail=f"ADK initialization failed: {adk_err!s}"
        )
