document.addEventListener("DOMContentLoaded", () => {
    const medsList = document.getElementById("medsList");
    const addMedForm = document.getElementById("addMedForm");
    const chatContainer = document.getElementById("chatContainer");
    const chatForm = document.getElementById("chatForm");
    const userInput = document.getElementById("userInput");

    // Load Medications List on start
    async function loadMedications() {
        try {
            const resp = await fetch("/api/meds");
            const meds = await resp.json();
            
            if (meds.length === 0) {
                medsList.innerHTML = `
                    <div class="empty-state">
                        <i class="fa-solid fa-prescription-bottle-medical"></i>
                        <p>No medications logged yet. Add your first med below.</p>
                    </div>
                `;
                return;
            }

            medsList.innerHTML = meds.map(med => `
                <div class="med-card">
                    <div class="med-info">
                        <h4>${escapeHTML(med.name)}</h4>
                        <p><i class="fa-solid fa-square-check text-emerald"></i> ${escapeHTML(med.dosage)} &bull; ${escapeHTML(med.frequency)}</p>
                    </div>
                    <button class="med-delete-btn" onclick="deleteMedication('${escapeHTML(med.name)}')">
                        <i class="fa-solid fa-trash-can"></i>
                    </button>
                </div>
            `).join("");
        } catch (err) {
            console.error("Failed to load medications", err);
        }
    }

    // Add Medication Handler
    addMedForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const name = document.getElementById("medName").value.strip ? document.getElementById("medName").value.strip() : document.getElementById("medName").value;
        const dosage = document.getElementById("medDosage").value;
        const frequency = document.getElementById("medFrequency").value;

        try {
            const resp = await fetch("/api/meds", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ name, dosage, frequency })
            });
            const data = await resp.json();
            if (data.status === "success") {
                addMedForm.reset();
                loadMedications();
                // Send automated system query to let the agent review interaction conflicts!
                checkInteractionsAutomatically();
            } else {
                alert(data.message || "Failed to add medication");
            }
        } catch (err) {
            console.error("Error adding med", err);
        }
    });

    // Delete Medication Handler (Exposed globally to trigger from card button)
    window.deleteMedication = async (name) => {
        try {
            const resp = await fetch(`/api/meds/${encodeURIComponent(name)}`, {
                method: "DELETE"
            });
            const data = await resp.json();
            if (data.status === "success") {
                loadMedications();
            }
        } catch (err) {
            console.error("Error deleting med", err);
        }
    };

    // Automatically trigger interaction check on inventory modification
    async function checkInteractionsAutomatically() {
        const resp = await fetch("/api/meds");
        const meds = await resp.json();
        if (meds.length >= 2) {
            const names = meds.map(m => m.name);
            const prompt = `Check for potential interactions between these medications: ${names.join(", ")}`;
            appendMessage("system", "Checking drug-drug interactions automatically for new inventory...", false);
            sendChatMessage(prompt);
        }
    }

    // Append Message to Chat Container
    function appendMessage(sender, text, sanitized = false) {
        const isUser = sender === "user";
        const isWarning = text.includes("WARNING") || text.includes("ALERT") || text.includes("CRITICAL");
        
        const msgDiv = document.createElement("div");
        msgDiv.className = `message ${isUser ? 'user-message' : 'system-message'}`;
        
        let piiIndicator = "";
        if (isUser && sanitized) {
            piiIndicator = `<div class="pii-info-indicator"><i class="fa-solid fa-user-shield text-emerald"></i> Sanitized input sent to model</div>`;
        }

        msgDiv.innerHTML = `
            <div class="message-avatar">
                <i class="fa-solid ${isUser ? 'fa-user' : 'fa-robot'}"></i>
            </div>
            <div class="message-content ${isWarning ? 'warning-message' : ''}">
                <p>${escapeHTML(text).replace(/\n/g, '<br>')}</p>
                ${piiIndicator}
            </div>
        `;
        
        chatContainer.appendChild(msgDiv);
        chatContainer.scrollTop = chatContainer.scrollHeight;
        return msgDiv;
    }

    // Send Chat Message to FastAPI
    async function sendChatMessage(message, userMsgElement = null) {
        // Show loader
        const loaderDiv = document.createElement("div");
        loaderDiv.className = "message system-message chat-loader";
        loaderDiv.innerHTML = `
            <div class="message-avatar"><i class="fa-solid fa-spinner fa-spin"></i></div>
            <div class="message-content"><p>SafeMed is thinking...</p></div>
        `;
        chatContainer.appendChild(loaderDiv);
        chatContainer.scrollTop = chatContainer.scrollHeight;

        try {
            const resp = await fetch("/api/chat", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ message })
            });
            
            if (resp.status !== 200) {
                const errData = await resp.json().catch(() => ({}));
                const errMsg = errData.detail || "Connection to health concierge failed.";
                loaderDiv.remove();
                appendMessage("assistant", `Error: ${errMsg}`);
                return;
            }

            const data = await resp.json();
            loaderDiv.remove();
            
            if (data && data.response) {
                appendMessage("assistant", data.response, data.sanitized);
                
                // Toggle PII Shield active glow in header and chat badge
                if (data.sanitized) {
                    const secBadge = document.querySelector(".security-badge");
                    const toggleIndicator = document.querySelector(".shield-toggle-indicator");
                    if (secBadge) secBadge.classList.add("pii-active-glow");
                    if (toggleIndicator) toggleIndicator.classList.add("pii-active-glow");
                    
                    // Add shield icon indicator in the user bubble
                    if (userMsgElement) {
                        const contentDiv = userMsgElement.querySelector(".message-content");
                        if (contentDiv && !contentDiv.querySelector(".pii-info-indicator")) {
                            const piiDiv = document.createElement("div");
                            piiDiv.className = "pii-info-indicator";
                            piiDiv.innerHTML = `<i class="fa-solid fa-user-shield text-emerald"></i> Sanitized input sent to model`;
                            contentDiv.appendChild(piiDiv);
                        }
                    }
                    
                    setTimeout(() => {
                        if (secBadge) secBadge.classList.remove("pii-active-glow");
                        if (toggleIndicator) toggleIndicator.classList.remove("pii-active-glow");
                    }, 4000);
                }
                
                // Refresh medications list automatically in case a new medication was scheduled
                loadMedications();
            } else {
                appendMessage("assistant", "I encountered an error. Please verify your Gemini API key is configured correctly.");
            }
        } catch (err) {
            loaderDiv.remove();
            appendMessage("assistant", "Error: Connection to health concierge failed.");
            console.error(err);
        }
    }

    // Chat Form Submit Handler
    chatForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const val = userInput.value.trim ? userInput.value.trim() : userInput.value;
        if (!val) return;

        const userMsgEl = appendMessage("user", val);
        userInput.value = "";
        sendChatMessage(val, userMsgEl);
    });

    // Helper for suggested queries
    window.sendSuggestion = (text) => {
        const userMsgEl = appendMessage("user", text);
        sendChatMessage(text, userMsgEl);
    };

    // HTML escape utility
    function escapeHTML(str) {
        return str.replace(/[&<>'"]/g, 
            tag => ({
                '&': '&amp;',
                '<': '&lt;',
                '>': '&gt;',
                "'": '&#39;',
                '"': '&quot;'
            }[tag] || tag)
        );
    }

    // Initial Load
    loadMedications();
});
