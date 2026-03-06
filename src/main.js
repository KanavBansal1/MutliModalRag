import './style.css';

document.addEventListener('DOMContentLoaded', () => {
  // Elements
  const sidebar = document.getElementById('sidebar');
  const toggleBtn = document.getElementById('toggleSidebarBtn');
  const closeBtn = document.getElementById('closeSidebarBtn');
  const chatInput = document.getElementById('chatInput');
  const sendBtn = document.getElementById('sendBtn');
  const chatMessages = document.getElementById('chatMessages');
  const heroSection = document.getElementById('heroSection');
  const suggestions = document.querySelectorAll('.chip');
  const uploadZone = document.getElementById('uploadZone');
  const pdfUploadInput = document.getElementById('pdfUploadInput');
  const micBtn = document.querySelector('.mic-btn');
  const newSessionBtn = document.querySelector('.new-chat-btn');

  // Session state tracking
  let isNewSession = true;
  let currentSessionId = 'session-' + Date.now();

  // Sidebar Logic
  const toggleSidebar = () => {
    if (window.innerWidth <= 768) {
      sidebar.classList.toggle('mobile-open');
    } else {
      sidebar.classList.toggle('collapsed');
    }
  };

  toggleBtn.addEventListener('click', toggleSidebar);
  closeBtn.addEventListener('click', () => {
    sidebar.classList.remove('mobile-open');
    sidebar.classList.add('collapsed');
  });

  // Auto-resize textarea
  chatInput.addEventListener('input', function () {
    this.style.height = 'auto';
    this.style.height = (this.scrollHeight) + 'px';
    if (this.value.trim() === '') {
      this.style.height = 'auto';
    }
  });

  // Chat handling
  const addUserMessage = (text) => {
    if (!text.trim()) return;

    // Hide hero section on first message
    if (heroSection) {
      heroSection.style.display = 'none';
      chatMessages.style.display = 'flex';
    }

    // --- NEW LOGIC: Add chat topic to sidebar if it's a new session ---
    if (isNewSession) {
      isNewSession = false;
      const historyList = document.getElementById('historyList');
      const mainHeaderTitle = document.getElementById('mainHeaderTitle');

      if (historyList && mainHeaderTitle) {
        // Generate a short title from the text (max ~25 chars + ...)
        let shortText = text.trim();
        if (shortText.length > 25) {
          // split by words, take first few
          const words = shortText.split(/\s+/);
          shortText = words.slice(0, 5).join(" ") + (words.length > 5 ? "..." : "");
          // if it's STILL too long because of giant words, just hard truncate
          if (shortText.length > 30) {
            shortText = shortText.substring(0, 27) + "...";
          }
        }

        mainHeaderTitle.textContent = shortText;

        const currentActive = historyList.querySelectorAll('.history-item.active');
        currentActive.forEach(item => item.classList.remove('active'));

        const newItemHTML = `
          <li class="history-item active">
            <i class="fa-regular fa-comment"></i>
            <span>${shortText}</span>
          </li>
        `;
        historyList.insertAdjacentHTML('afterbegin', newItemHTML);
      }
    }

    const msgHTML = `
      <div class="message user">
        <div class="avatar">
          <img src="https://ui-avatars.com/api/?name=User&background=0D8ABC&color=fff&size=24" alt="user" style="border-radius:50%">
        </div>
        <div class="message-content">
          ${text.replace(/\n/g, '<br>')}
        </div>
      </div>
    `;

    chatMessages.insertAdjacentHTML('beforeend', msgHTML);
    scrollToBottom();

    // Call AI Backend
    fetchAIResponse(text);
  };

  const fetchAIResponse = async (userMessage) => {
    // Add typing indicator
    const typingId = 'typing-' + Date.now();
    const typingHTML = `
      <div class="message ai" id="${typingId}">
        <div class="avatar">
          <i class="fa-solid fa-robot"></i>
        </div>
        <div class="message-content" style="padding: 0.5rem 1rem;">
          <div class="typing-dots">
            <span></span><span></span><span></span>
          </div>
        </div>
      </div>
    `;
    chatMessages.insertAdjacentHTML('beforeend', typingHTML);
    scrollToBottom();

    try {
      const response = await fetch('http://localhost:8000/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          message: userMessage,
          session_id: currentSessionId
        })
      });

      const data = await response.json();
      document.getElementById(typingId).remove();

      if (!response.ok) {
        throw new Error(data.detail || 'Server responded with an error');
      }

      let citationsHTML = '';
      if (data.citations && data.citations.length > 0) {
        citationsHTML = '<div class="citations-container"><p style="font-size: 0.8rem; color: var(--text-secondary); margin-bottom: 0.5rem; margin-top: 1rem;"><i class="fa-solid fa-book"></i> Sources:</p><div class="citations" style="display: flex; gap: 0.5rem; flex-wrap: wrap;">';

        // Use a Set to ensure unique source filenames being displayed
        const uniqueSources = new Set();
        data.citations.forEach((cit, idx) => {
          if (!uniqueSources.has(cit.source)) {
            uniqueSources.add(cit.source);
            citationsHTML += `<span class="chip" style="font-size: 0.75rem; padding: 0.2rem 0.5rem; background: rgba(0,229,255,0.1); border-color: var(--accent-primary);" title="${cit.content.replace(/"/g, '&quot;')}">${cit.source}</span>`;
          }
        });
        citationsHTML += '</div></div>';
      }

      const msgHTML = `
        <div class="message ai">
          <div class="avatar">
            <i class="fa-solid fa-robot"></i>
          </div>
          <div class="message-content">
            ${marked.parse(data.response)}
            ${citationsHTML}
          </div>
        </div>
      `;
      chatMessages.insertAdjacentHTML('beforeend', msgHTML);
    } catch (error) {
      if (document.getElementById(typingId)) {
        document.getElementById(typingId).remove();
      }
      const msgHTML = `
        <div class="message ai">
          <div class="avatar" style="background: var(--error)">
            <i class="fa-solid fa-triangle-exclamation"></i>
          </div>
          <div class="message-content" style="border: 1px solid var(--error)">
            <strong>Connection error:</strong> ${error.message}. Please ensure the FastAPI backend is running on port 8000 and your GROQ_API_KEY is set in the <code>.env</code> file.
          </div>
        </div>
      `;
      chatMessages.insertAdjacentHTML('beforeend', msgHTML);
    }
    scrollToBottom();
  };

  const scrollToBottom = () => {
    const container = document.getElementById('chatContainer');
    container.scrollTo({
      top: container.scrollHeight,
      behavior: 'smooth'
    });
  };

  // Event Listeners
  sendBtn.addEventListener('click', () => {
    const text = chatInput.value;
    if (text.trim()) {
      addUserMessage(text);
      chatInput.value = '';
      chatInput.style.height = 'auto';
    }
  });

  chatInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendBtn.click();
    }
  });

  suggestions.forEach(chip => {
    chip.addEventListener('click', (e) => {
      addUserMessage(e.target.textContent);
    });
  });

  if (newSessionBtn) {
    newSessionBtn.addEventListener('click', () => {
      isNewSession = true;
      currentSessionId = 'session-' + Date.now();

      // Reset the Main Header
      const mainHeaderTitle = document.getElementById('mainHeaderTitle');
      if (mainHeaderTitle) {
        mainHeaderTitle.textContent = 'No Document Selected';
      }

      // Clear the chat container
      if (chatMessages) chatMessages.innerHTML = '';
      // Show the hero section again
      if (heroSection) heroSection.style.display = 'flex';
      // Clear input
      chatInput.value = '';
      chatInput.style.height = 'auto';
      // If on mobile, typing "New Session" should close sidebar
      if (window.innerWidth <= 768 && sidebar) {
        sidebar.classList.remove('mobile-open');
      }
    });
  }

  // Generate Notes Logic
  const generateNotesBtn = document.getElementById('generateNotesBtn');
  if (generateNotesBtn) {
    generateNotesBtn.addEventListener('click', async () => {
      // Add a visual user message
      addUserMessage("Please generate short notes for the document I just uploaded.");

      // Override the typing indicator logic for this specific button click
      // We already called addUserMessage which triggered a normal /chat request.
      // So let's add a specific notes request in parallel.
      // A better approach is to not call addUserMessage but rather inject the UI for notes directly.

      // Remove the last message and typing indicator that was just added by the fake addUserMessage
      const msgs = document.querySelectorAll('.message');
      if (msgs.length >= 2) {
        msgs[msgs.length - 1].remove(); // removes typing
        msgs[msgs.length - 2].remove(); // removes fake user message
      }

      // Add a specialized user message without triggering chat
      if (heroSection) {
        heroSection.style.display = 'none';
        chatMessages.style.display = 'flex';
      }

      const userMsgHTML = `
        <div class="message user">
          <div class="avatar">
            <img src="https://ui-avatars.com/api/?name=User&background=0D8ABC&color=fff&size=24" alt="user" style="border-radius:50%">
          </div>
          <div class="message-content">
            Please generate short notes for the uploaded document.
          </div>
        </div>
      `;
      chatMessages.insertAdjacentHTML('beforeend', userMsgHTML);

      // Add typing indicator
      const typingId = 'typing-notes-' + Date.now();
      const typingHTML = `
        <div class="message ai" id="${typingId}">
          <div class="avatar" style="background: var(--accent-primary)">
            <i class="fa-solid fa-file-signature"></i>
          </div>
          <div class="message-content" style="padding: 0.5rem 1rem;">
            <div class="typing-dots">
              <span></span><span></span><span></span>
            </div>
            <small style="margin-left: 10px; color: var(--text-secondary)">Generating notes...</small>
          </div>
        </div>
      `;
      chatMessages.insertAdjacentHTML('beforeend', typingHTML);
      scrollToBottom();

      try {
        const response = await fetch('http://localhost:8000/generate-notes', {
          method: 'POST'
        });

        const data = await response.json();
        document.getElementById(typingId).remove();

        if (!response.ok) {
          throw new Error(data.detail || 'Server responded with an error');
        }

        const msgHTML = `
          <div class="message ai">
            <div class="avatar" style="background: var(--accent-primary)">
               <i class="fa-solid fa-file-signature"></i>
            </div>
            <div class="message-content">
              ${marked.parse(data.response)}
            </div>
          </div>
        `;
        chatMessages.insertAdjacentHTML('beforeend', msgHTML);
      } catch (error) {
        if (document.getElementById(typingId)) {
          document.getElementById(typingId).remove();
        }
        const msgHTML = `
          <div class="message ai">
            <div class="avatar" style="background: var(--error)">
              <i class="fa-solid fa-triangle-exclamation"></i>
            </div>
            <div class="message-content" style="border: 1px solid var(--error)">
              <strong>Error generating notes:</strong> ${error.message}
            </div>
          </div>
        `;
        chatMessages.insertAdjacentHTML('beforeend', msgHTML);
      }
      scrollToBottom();
    });
  }

  // Voice Input Logic
  let recognition = null;
  if (micBtn) {
    if ('webkitSpeechRecognition' in window || 'SpeechRecognition' in window) {
      const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
      recognition = new SpeechRecognition();
      recognition.continuous = false;
      recognition.interimResults = true;
      recognition.lang = 'en-US';

      let isRecording = false;
      let finalTranscript = '';

      micBtn.addEventListener('click', () => {
        if (isRecording) {
          recognition.stop();
          return;
        }

        // Start from empty or append with a space if there's already text
        finalTranscript = chatInput.value ? chatInput.value + ' ' : '';
        try {
          recognition.start();
        } catch (e) {
          console.error("Could not start speech recognition:", e);
        }
      });

      recognition.onstart = () => {
        isRecording = true;
        micBtn.classList.add('recording');
      };

      recognition.onresult = (event) => {
        let interimTranscript = '';
        for (let i = event.resultIndex; i < event.results.length; ++i) {
          if (event.results[i].isFinal) {
            finalTranscript += event.results[i][0].transcript;
          } else {
            interimTranscript += event.results[i][0].transcript;
          }
        }
        chatInput.value = finalTranscript + interimTranscript;

        // Auto-resize the textarea
        chatInput.style.height = 'auto';
        chatInput.style.height = chatInput.scrollHeight + 'px';
      };

      recognition.onerror = (event) => {
        console.error('Speech recognition error', event.error);
        isRecording = false;
        micBtn.classList.remove('recording');

        if (event.error === 'not-allowed') {
          alert('Microphone access was denied. Please check your browser settings.');
        }
      };

      recognition.onend = () => {
        isRecording = false;
        micBtn.classList.remove('recording');
      };
    } else {
      micBtn.addEventListener('click', () => {
        alert("Voice input is not supported in this browser. Please try Chrome, Edge, or Safari.");
      });
      micBtn.style.opacity = '0.5';
      micBtn.style.cursor = 'not-allowed';
    }
  }

  // File Upload Logic
  if (uploadZone && pdfUploadInput) {
    uploadZone.addEventListener('click', () => pdfUploadInput.click());

    uploadZone.addEventListener('dragover', (e) => {
      e.preventDefault();
      uploadZone.style.borderColor = 'var(--accent-primary)';
      uploadZone.style.background = 'rgba(0, 229, 255, 0.05)';
    });

    uploadZone.addEventListener('dragleave', (e) => {
      e.preventDefault();
      uploadZone.style.borderColor = 'var(--border-glow)';
      uploadZone.style.background = 'rgba(0, 0, 0, 0.2)';
    });

    uploadZone.addEventListener('drop', (e) => {
      e.preventDefault();
      uploadZone.style.borderColor = 'var(--border-glow)';
      uploadZone.style.background = 'rgba(0, 0, 0, 0.2)';

      if (e.dataTransfer.files.length > 0) {
        handleFileUpload(e.dataTransfer.files[0]);
      }
    });

    pdfUploadInput.addEventListener('change', (e) => {
      if (e.target.files.length > 0) {
        handleFileUpload(e.target.files[0]);
      }
    });
  }

  const handleFileUpload = async (file) => {
    const isPDF = file.name.toLowerCase().endsWith('.pdf');
    const isImage = file.name.toLowerCase().match(/\.(png|jpg|jpeg)$/);
    if (!isPDF && !isImage) {
      alert("Please upload a PDF or Image file (.png, .jpg, .jpeg).");
      return;
    }

    const originalText = uploadZone.innerHTML;
    uploadZone.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i><br><span>Uploading & Processing...</span>`;

    const formData = new FormData();
    formData.append('file', file);

    try {
      const response = await fetch('http://localhost:8000/upload', {
        method: 'POST',
        body: formData
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || 'Upload failed');
      }

      uploadZone.innerHTML = `<i class="fa-solid fa-circle-check" style="color: var(--success)"></i><br><span>${file.name} Ready</span>`;

      // Auto-send a message to let the user know
      setTimeout(() => {
        const msgHTML = `
          <div class="message ai">
            <div class="avatar" style="background: var(--success)">
              <i class="fa-solid fa-book-open"></i>
            </div>
            <div class="message-content" style="border: 1px solid var(--success)">
              <strong>Document Processed!</strong><br>
              I have successfully ingested <code>${file.name}</code> into the knowledge base (${data.message.split('into ')[1] || 'ready for querying'}). You can now ask me questions about it!
            </div>
          </div>
        `;
        chatMessages.insertAdjacentHTML('beforeend', msgHTML);
        scrollToBottom();
      }, 500);

      // --- NEW LOGIC: Dynamic Sidebar & Header Update ---
      const historyList = document.getElementById('historyList');
      const mainHeaderTitle = document.getElementById('mainHeaderTitle');

      if (historyList && mainHeaderTitle) {
        // Update Title
        mainHeaderTitle.textContent = file.name;

        // Remove active class from existing items
        const currentActive = historyList.querySelectorAll('.history-item.active');
        currentActive.forEach(item => item.classList.remove('active'));

        // Determine icon based on type
        const iconClass = isImage
          ? "fa-regular fa-image"
          : "fa-regular fa-file-pdf";

        // Create new item
        const newItemHTML = `
          <li class="history-item active">
            <i class="${iconClass}"></i>
            <span>${file.name}</span>
          </li>
        `;

        // Prepend to list
        historyList.insertAdjacentHTML('afterbegin', newItemHTML);
      }

    } catch (error) {
      console.error("Upload error:", error);
      uploadZone.innerHTML = `<i class="fa-solid fa-triangle-exclamation" style="color: var(--error)"></i><br><span>Upload Failed</span>`;
      setTimeout(() => {
        uploadZone.innerHTML = originalText;
      }, 3000);
    }

    // Reset input
    pdfUploadInput.value = '';
  };
});
