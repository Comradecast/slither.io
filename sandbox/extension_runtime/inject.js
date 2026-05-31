(function () {
  const RUNTIME_KEY = "__ZEUS_SLITHER_RUNTIME__";

  if (window[RUNTIME_KEY] && typeof window[RUNTIME_KEY].dispose === "function") {
    window[RUNTIME_KEY].dispose();
  }

  const runtime = {
    ws: null,
    sendInterval: null,
    behaviorMode: localStorage.getItem("zeus_behavior_mode") || "normal",
    recording: false,
    disposed: false,
    listeners: [],
  };

  function sendControlState(reason) {
    if (!runtime.ws || runtime.ws.readyState !== WebSocket.OPEN) {
      return;
    }
    runtime.ws.send(JSON.stringify({
      type: "control_state",
      reason,
      behavior_mode: runtime.behaviorMode,
      recording: runtime.recording,
    }));
  }

  function setBehaviorMode(mode) {
    runtime.behaviorMode = mode;
    localStorage.setItem("zeus_behavior_mode", mode);
    sendControlState("behavior_mode");
  }

  function setRecording(recording) {
    if (runtime.recording === recording) {
      return;
    }
    runtime.recording = recording;
    sendControlState("recording_toggle");
  }

  function onKeyDown(event) {
    if (event.repeat) {
      return;
    }
    if (event.code === "F2") {
      event.preventDefault();
      event.stopPropagation();
      setBehaviorMode(runtime.behaviorMode === "shadow" ? "normal" : "shadow");
      return;
    }
    if (event.code === "F3") {
      event.preventDefault();
      event.stopPropagation();
      setRecording(!runtime.recording);
    }
  }

  function connect() {
    if (runtime.ws) {
      runtime.ws.close();
    }
    runtime.ws = new WebSocket("ws://localhost:8765");
    runtime.ws.addEventListener("open", () => sendControlState("connect"));
    runtime.ws.addEventListener("message", (event) => {
      window.__ZEUS_LAST_DECISION__ = event.data;
    });
  }

  function addListener(target, type, handler, options) {
    target.addEventListener(type, handler, options);
    runtime.listeners.push({ target, type, handler, options });
  }

  runtime.dispose = function dispose() {
    runtime.disposed = true;
    if (runtime.sendInterval) {
      clearInterval(runtime.sendInterval);
      runtime.sendInterval = null;
    }
    for (const listener of runtime.listeners) {
      listener.target.removeEventListener(listener.type, listener.handler, listener.options);
    }
    runtime.listeners = [];
    if (runtime.ws) {
      runtime.ws.close();
      runtime.ws = null;
    }
  };

  addListener(window, "keydown", onKeyDown, true);
  connect();
  runtime.sendInterval = setInterval(() => sendControlState("heartbeat"), 1000);
  window[RUNTIME_KEY] = runtime;
}());
