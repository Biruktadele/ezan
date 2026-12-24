const { contextBridge, ipcRenderer } = require("electron");

// Safe bridge exposed to the React HUD renderer.
// Backend IPC channels can be added here later when wiring Python/Ollama.
contextBridge.exposeInMainWorld("jarvisDesktop", {
  isElectron: true,
  platform: process.platform,
  versions: {
    electron: process.versions.electron,
    chrome: process.versions.chrome,
  },
  toggleFullscreen: () => ipcRenderer.invoke("jarvis:toggle-fullscreen"),
  isFullscreen: () => ipcRenderer.invoke("jarvis:is-fullscreen"),
  getSystemTelemetry: () => ipcRenderer.invoke("jarvis:get-system-telemetry"),
  startAiChat: (payload) => ipcRenderer.invoke("jarvis:ai-chat-start", payload),
  cancelAiChat: (requestId) => ipcRenderer.invoke("jarvis:ai-chat-cancel", requestId),
  onAiChatEvent: (handler) => {
    const listener = (_event, data) => handler(data);
    ipcRenderer.on("jarvis:ai-chat-event", listener);
    return () => ipcRenderer.removeListener("jarvis:ai-chat-event", listener);
  },
  transcribeVoice: (wavBase64) => ipcRenderer.invoke("jarvis:voice-transcribe", wavBase64),
  speakVoice: (text) => ipcRenderer.invoke("jarvis:voice-speak", text),
  getVoiceStatus: () => ipcRenderer.invoke("jarvis:voice-status"),
  getBackendMessages: () => ipcRenderer.invoke("jarvis:backend-messages"),
  listSessions: () => ipcRenderer.invoke("jarvis:backend-sessions"),
  newSession: () => ipcRenderer.invoke("jarvis:backend-new-session"),
  restoreSession: (sessionId) => ipcRenderer.invoke("jarvis:backend-restore-session", sessionId),
});
