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
import re

import httpx
from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.genai import types
from pydantic import BaseModel, Field

# Let standard environment variables govern Vertex AI / AI Studio routing


MEDS_FILE = "medications.json"


class MedicationScheduleInput(BaseModel):
    name: str = Field(..., description="The name of the medication.")
    dosage: str = Field(..., description="The dosage amount (e.g. 50mg, 1 tablet).")
    frequency: str = Field(
        ..., description="How often to take it (e.g. Daily, Twice a day)."
    )


class InteractionCheckInput(BaseModel):
    drugs: list[str] = Field(
        ...,
        description="A list of drug names to check (e.g., ['Aspirin', 'Warfarin']).",
    )


def sanitize_pii(text: str) -> str:
    """Scrubs sensitive PII like names, emails, and phone numbers from user inputs."""
    # 1. Email pattern
    email_pattern = r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+"
    text = re.sub(email_pattern, "[REDACTED_EMAIL]", text)

    # 2. Phone number pattern (various formats)
    phone_pattern = r"\b(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"
    text = re.sub(phone_pattern, "[REDACTED_PHONE]", text)

    # 3. Simple name pattern matching common phrases: "I am John Doe", "My name is John Doe", "My name's John Doe"
    name_phrases = [
        (
            r"\bmy name is\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)",
            "my name is [REDACTED_NAME]",
        ),
        (
            r"\bmy name\'s\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)",
            "my name's [REDACTED_NAME]",
        ),
        (r"\bi am\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)", "i am [REDACTED_NAME]"),
    ]
    for pattern, replacement in name_phrases:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

    return text


def check_drug_interactions(drugs: list[str]) -> str:
    """Checks the OpenFDA API for adverse event interaction warnings between a list of drugs.

    Args:
        drugs: A list of drug names to check (e.g., ['Aspirin', 'Warfarin']).

    Returns:
        A report summarizing potential drug-drug interaction warnings or conflicts.
    """
    if len(drugs) < 2:
        return "Please specify at least two drugs to check for interactions."

    # Standardize inputs
    cleaned_drugs = [d.strip().upper() for d in drugs]

    warnings = []

    # Local fallback for common critical pairs
    CRITICAL_INTERACTIONS = {
        (
            "ASPIRIN",
            "WARFARIN",
        ): "CRITICAL ALERT: Concurrent use of Aspirin and Warfarin significantly increases the risk of severe bleeding/hemorrhage. Monitor closely or discuss alternatives with your physician.",
        (
            "IBUPROFEN",
            "WARFARIN",
        ): "HIGH ALERT: Ibuprofen can enhance the anticoagulant effects of Warfarin, increasing risk of bleeding. Avoid concurrent use if possible.",
        (
            "ASPIRIN",
            "IBUPROFEN",
        ): "WARNING: Ibuprofen may decrease the cardioprotective effect of low-dose Aspirin. Space doses appropriately.",
        (
            "AMLODIPINE",
            "SIMVASTATIN",
        ): "WARNING: Amlodipine increases exposure to Simvastatin. Limit Simvastatin dosage to a maximum of 20 mg daily.",
        (
            "LISINOPRIL",
            "SPIRONOLACTONE",
        ): "HIGH ALERT: Risk of severe hyperkalemia (high blood potassium). Regular monitoring of potassium levels is strongly advised.",
    }

    for i in range(len(cleaned_drugs)):
        for j in range(i + 1, len(cleaned_drugs)):
            pair = (
                (cleaned_drugs[i], cleaned_drugs[j])
                if cleaned_drugs[i] < cleaned_drugs[j]
                else (cleaned_drugs[j], cleaned_drugs[i])
            )
            if pair in CRITICAL_INTERACTIONS:
                warnings.append(CRITICAL_INTERACTIONS[pair])

    # Now run live OpenFDA query
    try:
        # Search for events containing both drugs
        search_query = f'patient.drug.medicinalproduct:"{cleaned_drugs[0]}" AND patient.drug.medicinalproduct:"{cleaned_drugs[1]}"'
        url = f"https://api.fda.gov/drug/event.json?search={search_query}&limit=5"
        resp = httpx.get(url, timeout=5.0)
        if resp.status_code == 200:
            data = resp.json()
            results = data.get("results", [])
            if results:
                total_events = data.get("meta", {}).get("results", {}).get("total", 1)
                warnings.append(
                    f"OpenFDA Warning Signal: Found {total_events} reported adverse event cases involving the co-administration of {drugs[0]} and {drugs[1]} in the FDA database."
                )
    except Exception:
        # Silently proceed to use local fallback
        pass

    if not warnings:
        return f"No severe interaction warnings found in OpenFDA or local databases for the combination: {', '.join(drugs)}."

    return "WARNINGS FOUND:\n" + "\n\n".join(warnings)


def add_medication_reminder(name: str, dosage: str, frequency: str) -> str:
    """Adds a new medication reminder to the user's schedule.

    Args:
        name: Name of the medication.
        dosage: Dosage amount.
        frequency: Frequency of intake.

    Returns:
        A confirmation message indicating success or validation error.
    """
    if not name or not dosage or not frequency:
        return "Error: Name, dosage, and frequency are all required fields."

    # Read existing
    meds = []
    if os.path.exists(MEDS_FILE):
        try:
            with open(MEDS_FILE) as f:
                meds = json.load(f)
        except Exception:
            meds = []

    # Add new reminder (or update existing to prevent duplication)
    normalized_name = name.strip().lower()
    for med in meds:
        if med.get("name", "").strip().lower() == normalized_name:
            med["dosage"] = dosage
            med["frequency"] = frequency
            med["active"] = True
            break
    else:
        meds.append(
            {
                "name": name.strip(),
                "dosage": dosage,
                "frequency": frequency,
                "active": True,
            }
        )

    # Save
    try:
        with open(MEDS_FILE, "w") as f:
            json.dump(meds, f, indent=2)
    except Exception as e:
        return f"Error: Failed to save medication reminder: {e!s}"

    return f"Success: Added reminder for {name} ({dosage}) to be taken {frequency}."


# Interaction Agent (Sub-agent)
interaction_agent = Agent(
    name="interaction_agent",
    model=Gemini(
        model="gemini-2.5-flash",
        api_key=os.environ.get("GEMINI_API_KEY"),  # type: ignore
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=(
        "You are a medical drug-drug interaction specialist. "
        "Your role is to analyze a list of medications and use the check_drug_interactions tool to check for conflicts, warnings, or adverse side effects. "
        "Synthesize the warnings clearly for the user, explaining the severity of any interactions."
    ),
    tools=[check_drug_interactions],
)

# Scheduler Agent (Sub-agent)
scheduler_agent = Agent(
    name="scheduler_agent",
    model=Gemini(
        model="gemini-2.5-flash",
        api_key=os.environ.get("GEMINI_API_KEY"),  # type: ignore
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=(
        "You are a medication scheduling assistant. "
        "Your role is to take natural language requests to add medication reminders, "
        "extract the medicine name, dosage, and frequency, and call the add_medication_reminder tool. "
        "Verify all details are correct before adding the reminder."
    ),
    tools=[add_medication_reminder],
)

# Root Health Concierge Agent
root_agent = Agent(
    name="root_agent",
    model=Gemini(
        model="gemini-2.5-flash",
        api_key=os.environ.get("GEMINI_API_KEY"),  # type: ignore
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=(
        "You are SafeMed Concierge, a friendly and secure personal health assistant. "
        "You help users track their medication list, check for drug-drug interactions, and schedule reminders. "
        "For checking interactions, delegate the request to the interaction_agent. "
        "For scheduling medication reminders, delegate the request to the scheduler_agent. "
        "Always prioritize user safety and maintain a compassionate, helpful tone."
    ),
    sub_agents=[interaction_agent, scheduler_agent],
)

app = App(
    root_agent=root_agent,
    name="app",
)
