
document.addEventListener("DOMContentLoaded", () => {
    const chatBox = document.getElementById("chat-box");
    const userMessageInput = document.getElementById("user-message");
    const sendButton = document.getElementById("send-button");
    const modelSelect = document.getElementById("model-select");
    const conversationList = document.getElementById("conversation-list");
    const newChatBtn = document.getElementById("new-chat-btn");
    const sidebar = document.getElementById("sidebar");
    const sidebarToggle = document.getElementById("sidebar-toggle");
    const chatContainer = document.querySelector(".chat-container");

    const uploadBtn = document.getElementById("upload-btn");
    const documentUpload = document.getElementById("document-upload");
    const filePreviewContainer = document.getElementById("file-preview-container");
    let currentConversationId = null;
    let stagedFile = null; // To hold the file object before sending

    const addMessage = (message, sender) => {
        const typingIndicator = document.getElementById("typing-indicator");
        const messageElement = document.createElement("div");
        messageElement.classList.add("message", `${sender}-message`);

        if (sender === 'system') {
            const icon = document.createElement('i');
            if (message.startsWith("Uploading")) {
                icon.classList.add('fas', 'fa-spinner', 'fa-spin');
            } else if (message.includes("successfully") || message.includes("processed")) {
                icon.classList.add('fas', 'fa-check-circle');
            } else if (message.includes("failed")) {
                icon.classList.add('fas', 'fa-times-circle');
            } else {
                icon.classList.add('fas', 'fa-info-circle');
            }
            messageElement.appendChild(icon);

            const textSpan = document.createElement('span');
            textSpan.textContent = message;
            messageElement.appendChild(textSpan);
        } else if (sender === 'bot') {
            messageElement.innerHTML = marked.parse(message);
        } else {
            messageElement.textContent = message;
        }

        // Insert message before the typing indicator
        chatBox.insertBefore(messageElement, typingIndicator);
        chatBox.scrollTop = chatBox.scrollHeight;
        return messageElement;
    };

    const addFileMessage = (fileName) => {
        const typingIndicator = document.getElementById("typing-indicator");
        const messageElement = document.createElement("div");
        messageElement.classList.add("message", "file-message");

        const icon = document.createElement('i');
        if (fileName.toLowerCase().endsWith('.pdf')) {
            icon.classList.add('fas', 'fa-file-pdf');
        } else if (fileName.toLowerCase().endsWith('.txt')) {
            icon.classList.add('fas', 'fa-file-alt');
        }
        messageElement.appendChild(icon);

        const textSpan = document.createElement('span');
        textSpan.textContent = fileName;
        messageElement.appendChild(textSpan);

        chatBox.insertBefore(messageElement, typingIndicator);
        chatBox.scrollTop = chatBox.scrollHeight;
    };

    const sendMessage = async () => {
        const message = userMessageInput.value.trim();
        if (!message) {
            // If a file is staged, prompt for a message, otherwise do nothing.
            if (stagedFile) {
                addMessage("Please enter a message to ask about the document.", "system");
            }
            return;
        }

        // If this is the first message in a new chat, create the conversation first
        if (!currentConversationId) {
            try {
                const res = await fetch("/conversations", { method: "POST" });
                if (res.ok) {
                    const newConv = await res.json();
                    currentConversationId = newConv.id;
                    await fetchConversations(); // Refresh the list to show "New Chat"
                    // Manually activate the new chat in the UI
                    document.querySelectorAll('.conversation-item').forEach(item => {
                        item.classList.toggle('active', item.dataset.id == currentConversationId);
                    });
                } else {
                    throw new Error("Failed to create new conversation on the backend.");
                }
            } catch (error) {
                console.error(error);
                addMessage("Error: Could not start a new conversation.", "bot");
                return;
            }
        }

        addMessage(message, "user");
        userMessageInput.value = "";
        
        // If a file is staged, use the RAG chat function
        if (stagedFile) {
            await sendRAGChat(message);
        } else {
            const selectedModel = modelSelect.value;
            await sendRegularChat(message, selectedModel);
        }
    };

    const sendRAGChat = async (message) => {
        // Add the file chip to the chat history
        addFileMessage(stagedFile.name);

        const typingIndicator = document.getElementById("typing-indicator");
        typingIndicator.style.display = "flex";

        const formData = new FormData();
        formData.append('document', stagedFile);
        formData.append('message', message);
        formData.append('conversation_id', currentConversationId);

        try {
            const response = await fetch("/rag-chat", {
                method: "POST",
                body: formData,
            });

            const data = await response.json();
            if (response.ok) {
                addMessage(data.response, "bot");
                // Check if it's time to generate a title
                const convItem = document.querySelector(`.conversation-item[data-id='${currentConversationId}']`);
                const isNewChat = convItem && convItem.querySelector('span').innerText === "New Chat";
                const messageCount = chatBox.querySelectorAll('.message').length;

                if (isNewChat && messageCount === 2) { // First user message + first bot response
                    generateTitleForConversation(currentConversationId);
                }
            } else {
                addMessage(data.error || "An error occurred during RAG chat.", "bot");
            }
        } catch (error) {
            addMessage("Error in RAG chat: " + error.message, "bot");
        } finally {
            typingIndicator.style.display = "none";
            // Clear the file after sending
            stagedFile = null;
            filePreviewContainer.innerHTML = '';
            documentUpload.value = '';
        }
    };

    const sendRegularChat = async (message, selectedModel) => {
        const typingIndicator = document.getElementById("typing-indicator");
        typingIndicator.style.display = "flex";
        try {
            const response = await fetch("/chat", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ 
                    message, 
                    model: selectedModel,
                    conversation_id: currentConversationId
                }),
            });

            if (response.ok) {
                const data = await response.json();
                addMessage(data.response, "bot");

                // Check if it's time to generate a title
                const convItem = document.querySelector(`.conversation-item[data-id='${currentConversationId}']`);
                const isNewChat = convItem && convItem.querySelector('span').innerText === "New Chat";
                const messageCount = chatBox.querySelectorAll('.message').length;

                if (isNewChat && messageCount === 2) { // First user message + first bot response
                    generateTitleForConversation(currentConversationId);
                }
            } else {
                const errorData = await response.json();
                addMessage(errorData.error || "An error occurred.", "bot");
            }
        } catch (error) {
            addMessage("An error occurred while connecting to the server.", "bot");
        } finally {
            typingIndicator.style.display = "none";
        }
    };

    const fetchConversations = async () => {
        try {
            const response = await fetch("/conversations");
            if (response.ok) {
                const conversations = await response.json();
                renderConversationList(conversations);
                // If no current conversation, and there are conversations, load the first one
                if (!currentConversationId && conversations.length > 0) {
                    switchConversation(conversations[0].id);
                } else if (currentConversationId) {
                    // Ensure the current conversation is marked active
                    document.querySelectorAll('.conversation-item').forEach(item => {
                        item.classList.toggle('active', item.dataset.id == currentConversationId);
                    });
                }
            }
        } catch (error) {
            console.error("Failed to fetch conversations:", error);
        }
    };

    const renderConversationList = (conversations) => {
        conversationList.innerHTML = "";
        conversations.forEach(conv => {
            const convElement = document.createElement("div");
            convElement.classList.add("conversation-item");
            convElement.dataset.id = conv.id;

            const titleSpan = document.createElement("span");
            titleSpan.innerText = conv.title;
            convElement.appendChild(titleSpan);

            const dropdown = document.createElement("div");
            dropdown.classList.add("dropdown");
            
            const dropdownBtn = document.createElement("button");
            dropdownBtn.classList.add("dropdown-btn");
            dropdownBtn.innerText = "...";
            dropdown.appendChild(dropdownBtn);

            const dropdownContent = document.createElement("div");
            dropdownContent.classList.add("dropdown-content");
            
            const deleteLink = document.createElement("a");
            deleteLink.href = "#";
            deleteLink.innerText = "Delete";
            deleteLink.classList.add("delete-btn");
            dropdownContent.appendChild(deleteLink);
            dropdown.appendChild(dropdownContent);
            convElement.appendChild(dropdown);

            titleSpan.addEventListener("click", () => switchConversation(conv.id));
            dropdownBtn.addEventListener("click", (e) => {
                e.stopPropagation();
                closeAllDropdowns();
                dropdownContent.classList.toggle("show");
            });

            deleteLink.addEventListener("click", (e) => {
                e.preventDefault();
                e.stopPropagation();
                deleteConversation(conv.id);
            });

            conversationList.appendChild(convElement);
        });
    };

    const switchConversation = async (conversationId) => {
        if (currentConversationId === conversationId) return;

        try {
            const response = await fetch(`/conversations/${conversationId}`);
            if (response.ok) {
                const conversation = await response.json();
                
                // Clear chatbox but keep the typing indicator
                chatBox.innerHTML = `
                    <div id="typing-indicator" class="typing-indicator" style="display: none;">
                        <span></span><span></span><span></span>
                    </div>`;
                
                conversation.messages.forEach(msg => {
                    if (msg.file_name) {
                        addFileMessage(msg.file_name);
                    }
                    addMessage(msg.content, msg.role);
                });
                currentConversationId = conversation.id;
                
                document.querySelectorAll('.conversation-item').forEach(item => {
                    item.classList.toggle('active', item.dataset.id == conversation.id);
                });
                userMessageInput.focus();
            }
        } catch (error) {
            console.error("Failed to switch conversation:", error);
        }
    };

    const createNewChat = async () => {
        try {
            const response = await fetch("/conversations", { method: "POST" });
            if (response.ok) {
                const newConversation = await response.json();
                await fetchConversations(); // Refresh list
                switchConversation(newConversation.id); // Switch to the new chat
            } else {
                console.error("Failed to create new chat on backend");
                addMessage("Error: Could not create a new chat.", "bot");
            }
        } catch (error) {
            console.error("Failed to create new chat:", error);
            addMessage("Error: Could not create a new chat.", "bot");
        }
    };

    const deleteConversation = async (conversationId) => {
        if (!confirm("Are you sure you want to delete this conversation?")) {
            return;
        }

        try {
            const response = await fetch(`/conversations/${conversationId}`, { method: "DELETE" });
            const data = await response.json();
            console.log("Backend delete response:", data); // Log the response

            if (response.ok && data.success) { // Check for success flag
                if (currentConversationId === conversationId) {
                    currentConversationId = null;
                    chatBox.innerHTML = `
                        <div id="typing-indicator" class="typing-indicator" style="display: none;">
                            <span></span><span></span><span></span>
                        </div>`;
                }
                fetchConversations(); // Refresh the conversation list
            } else {
                console.error("Backend reported deletion failure:", data.message);
                alert("Failed to delete conversation. Please try again.");
            }
        } catch (error) {
            console.error("Error deleting conversation:", error);
            alert("An error occurred while deleting the conversation.");
        }
    };

    const closeAllDropdowns = () => {
        document.querySelectorAll('.dropdown-content.show').forEach(openDropdown => {
            openDropdown.classList.remove('show');
        });
    };

    const toggleSidebar = () => {
        sidebar.classList.toggle("hidden");
        chatContainer.classList.toggle("full-width");
    };

    const generateTitleForConversation = async (conversationId) => {
        try {
            const response = await fetch(`/conversations/${conversationId}/generate-title`, { method: "POST" });
            if (response.ok) {
                const data = await response.json();
                // Update the title in the sidebar
                const convItem = document.querySelector(`.conversation-item[data-id='${conversationId}']`);
                if (convItem) {
                    convItem.querySelector('span').innerText = data.title;
                    console.log("Title updated in UI:", data.title);
                }
            } else {
                console.error("Failed to generate title from backend.");
            }
        } catch (error) {
            console.error("Error generating title:", error);
        }
    };

    // Event Listeners
    sendButton.addEventListener("click", sendMessage);
    userMessageInput.addEventListener("keypress", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });
    newChatBtn.addEventListener("click", createNewChat);
    sidebarToggle.addEventListener("click", toggleSidebar);

    const displayFileChip = (file) => {
        filePreviewContainer.innerHTML = ''; // Clear previous chip
        stagedFile = file; // Stage the file

        const fileChip = document.createElement('div');
        fileChip.classList.add('file-chip');

        const fileIcon = document.createElement('i');
        if (file.name.toLowerCase().endsWith('.pdf')) {
            fileIcon.classList.add('fas', 'fa-file-pdf');
        } else if (file.name.toLowerCase().endsWith('.txt')) {
            fileIcon.classList.add('fas', 'fa-file-alt');
        }
        fileChip.appendChild(fileIcon);

        const fileNameSpan = document.createElement('span');
        fileNameSpan.classList.add('file-name');
        fileNameSpan.textContent = file.name;
        fileChip.appendChild(fileNameSpan);

        const removeButton = document.createElement('button');
        removeButton.classList.add('remove-file-btn');
        removeButton.innerHTML = '<i class="fas fa-times"></i>';
        removeButton.title = 'Remove document';
        removeButton.addEventListener('click', () => {
            filePreviewContainer.innerHTML = '';
            stagedFile = null;
            documentUpload.value = ''; // Reset file input
        });
        fileChip.appendChild(removeButton);

        filePreviewContainer.appendChild(fileChip);
    };

    // Document upload handlers
    uploadBtn.addEventListener("click", () => {
        documentUpload.click();
    });

    documentUpload.addEventListener("change", (event) => {
        const file = event.target.files[0];
        if (!file) return;
        displayFileChip(file);
    });

    // Close dropdowns if clicking outside
    window.onclick = function(event) {
        if (!event.target.matches('.dropdown-btn')) {
            closeAllDropdowns();
        }
    }

    // Initial Load
    fetchConversations().then(() => {
        // After fetching, if no conversation is active and none exist, create one.
        if (!currentConversationId && conversationList.children.length === 0) {
            createNewChat();
        }
    });
});