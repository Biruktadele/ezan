const path = require("path");
const fs = require("fs");
const { pathToFileURL } = require("url");
const { app, BrowserWindow, ipcMain, net, protocol, session, shell } = require("electron");
const { getSystemTelemetry } = require("./systemMonitor.cjs");
const { startAiChatStream, cancelAiChatStream } = require("./aiChat.cjs");
const { sendVoiceRequest, disposeVoiceWorker } = require("./voiceBridge.cjs");
const { ensureBackendServices, disposeBackendServices, httpJson } = require("./backendBridge.cjs");

const DIST_DIR = path.resolve(__dirname, "..", "dist");
const ICON_PATH = path.resolve(__dirname, "..", "..", "gui", "assets", "jarvis.png");
const DEV_URL = process.env.ELECTRON_DEV_URL || "";

// Register app:// as a privileged, secure origin so ES modules, Three.js
// ColladaLoader, textures, and localStorage work identically to http://
// without opening any local network port.
protocol.registerSchemesAsPrivileged([
  {
    scheme: "app",
    privileges: {
      standard: true,
      secure: true,
      supportFetchAPI: true,
      corsEnabled: true,
      stream: true,
    },
  },
]);

// GPU & Wayland tuning for Arch Linux + Hyprland (Intel Iris Xe / NVIDIA RTX 4070)
app.commandLine.appendSwitch("ignore-gpu-blocklist");
app.commandLine.appendSwitch("enable-webgl");
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");
if (process.env.WAYLAND_DISPLAY && !process.env.ELECTRON_FORCE_X11) {
  app.commandLine.appendSwitch("ozone-platform-hint", "auto");
  app.commandLine.appendSwitch("disable-features", "Vulkan");
}

// Single-instance lock so launching the HUD twice focuses the existing window
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
}

let mainWindow = null;

function registerAppProtocol() {
  protocol.handle("app", (request) => {
    const reqUrl = new URL(request.url);
    let relPath = decodeURIComponent(reqUrl.pathname || "/");
    if (relPath === "/" || relPath === "") {
      relPath = "/index.html";
    }

    const safeTarget = path.resolve(DIST_DIR, "." + relPath);
    if (!safeTarget.startsWith(DIST_DIR + path.sep) && safeTarget !== DIST_DIR) {
      return new Response("Forbidden", { status: 403 });
    }

    if (!fs.existsSync(safeTarget) || fs.statSync(safeTarget).isDirectory()) {
      const fallback = path.join(DIST_DIR, "index.html");
      return net.fetch(pathToFileURL(fallback).toString());
    }

    return net.fetch(pathToFileURL(safeTarget).toString());
  });
}

function createWindow() {
  const windowOptions = {
    width: 1480,
    height: 880,
    minWidth: 1024,
    minHeight: 680,
    title: "EZAN — Mark-VII HUD",
    backgroundColor: "#02060d",
    autoHideMenuBar: true,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  };

  if (fs.existsSync(ICON_PATH)) {
    windowOptions.icon = ICON_PATH;
  }

  mainWindow = new BrowserWindow(windowOptions);
  mainWindow.removeMenu();

  mainWindow.once("ready-to-show", () => {
    mainWindow.show();
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });

  // Open external http(s) links in the default OS browser instead of inside the HUD
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("http://") || url.startsWith("https://")) {
      if (!DEV_URL || !url.startsWith(DEV_URL)) {
        shell.openExternal(url);
        return { action: "deny" };
      }
    }
    return { action: "allow" };
  });

  // Handy desktop HUD shortcuts: F11 fullscreen, F12 / Ctrl+Shift+I DevTools
  mainWindow.webContents.on("before-input-event", (event, input) => {
    if (input.type !== "keyDown") return;
    if (input.key === "F11") {
      event.preventDefault();
      mainWindow.setFullScreen(!mainWindow.isFullScreen());
    } else if (input.key === "F12" || (input.control && input.shift && input.key.toLowerCase() === "i")) {
      event.preventDefault();
      mainWindow.webContents.toggleDevTools();
    } else if (input.control && input.key.toLowerCase() === "r") {
      event.preventDefault();
      mainWindow.webContents.reload();
    }
  });

  if (DEV_URL) {
    mainWindow.loadURL(DEV_URL);
  } else {
    mainWindow.loadURL("app://ezan/index.html");
  }
}

ipcMain.handle("jarvis:toggle-fullscreen", () => {
  if (!mainWindow) return false;
  const next = !mainWindow.isFullScreen();
  mainWindow.setFullScreen(next);
  return next;
});

ipcMain.handle("jarvis:is-fullscreen", () => {
  return mainWindow ? mainWindow.isFullScreen() : false;
});

ipcMain.handle("jarvis:get-system-telemetry", () => {
  return getSystemTelemetry();
});

ipcMain.handle("jarvis:ai-chat-start", (event, payload) => {
  startAiChatStream(event.sender, payload);
  return true;
});

ipcMain.handle("jarvis:ai-chat-cancel", (_event, requestId) => {
  return cancelAiChatStream(requestId);
});

ipcMain.handle("jarvis:voice-transcribe", (_event, wavBase64) => {
  return sendVoiceRequest("transcribe", { wavBase64 }, 45000);
});

ipcMain.handle("jarvis:voice-speak", (_event, text) => {
  return sendVoiceRequest("speak", { text }, 30000);
});

ipcMain.handle("jarvis:voice-status", () => {
  return sendVoiceRequest("ping", {}, 5000);
});

ipcMain.handle("jarvis:backend-messages", () => httpJson("GET", "/api/messages"));
ipcMain.handle("jarvis:backend-sessions", () => httpJson("GET", "/api/sessions"));
ipcMain.handle("jarvis:backend-new-session", () => httpJson("POST", "/api/sessions/new"));
ipcMain.handle("jarvis:backend-restore-session", (_e, sessionId) =>
  httpJson("POST", "/api/sessions/restore", { session_id: sessionId })
);

app.on("second-instance", () => {
  if (!mainWindow) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.focus();
});

app.whenReady().then(() => {
  // Allow camera/microphone access exclusively for the local JARVIS HUD origin
  session.defaultSession.setPermissionRequestHandler((webContents, permission, callback) => {
    const requestingUrl = webContents?.getURL() || "";
    const isTrustedOrigin =
      requestingUrl.startsWith("app://ezan") ||
      requestingUrl.startsWith("app://jarvis") ||
      (DEV_URL && requestingUrl.startsWith(DEV_URL));
    if (isTrustedOrigin && (permission === "media" || permission === "mediaKeySystem")) {
      callback(true);
      return;
    }
    callback(false);
  });

  ensureBackendServices();
  if (!DEV_URL) {
    registerAppProtocol();
  }
  createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on("window-all-closed", () => {
  disposeVoiceWorker();
  disposeBackendServices();
  if (process.platform !== "darwin") {
    app.quit();
  }
});
