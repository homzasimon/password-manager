const byId = id => document.getElementById(id);
let tabId, origin, port, pending, idleTimer;

function locked(message = "") {
  clearTimeout(idleTimer);
  if (port) {
    const previous = port;
    port = null;
    previous.disconnect();
  }
  if (pending) {
    pending.reject(new Error("Vault locked."));
    pending = null;
  }
  byId("master").value = "";
  byId("account").replaceChildren();
  byId("accounts").hidden = true;
  byId("unlock").hidden = false;
  byId("status").textContent = message;
}

function connect() {
  const current = chrome.runtime.connectNative("com.homzasimon.password_manager");
  port = current;
  current.onMessage.addListener(reply => {
    if (port !== current || !pending) return;
    const request = pending;
    pending = null;
    if (reply.ok) request.resolve(reply);
    else request.reject(new Error(reply.error));
  });
  current.onDisconnect.addListener(() => {
    const error = chrome.runtime.lastError;
    if (port !== current) return;
    port = null;
    const message = error ? "Could not reach the vault. Check the browser-install registration." : "Vault locked.";
    if (pending) {
      pending.reject(new Error(message));
      pending = null;
    }
    locked(message);
  });
}

function request(message) {
  return new Promise((resolve, reject) => {
    if (pending) return reject(new Error("A request is already in progress."));
    pending = { resolve, reject };
    try {
      port.postMessage(message);
    } catch (error) {
      pending = null;
      reject(error);
    }
  });
}

byId("unlock").addEventListener("submit", async event => {
  event.preventDefault();
  const button = byId("unlock").querySelector("button");
  if (!origin || button.disabled) return;
  button.disabled = true;
  byId("status").textContent = "";
  try {
    if (!port) connect();
    const response = request({ action: "unlock", origin, vault: byId("vault").value, master: byId("master").value });
    byId("master").value = "";
    const { accounts, timeout } = await response;
    byId("account").replaceChildren(...accounts.map(a => new Option(a.username || "(no username)", a.id)));
    byId("unlock").hidden = true;
    byId("accounts").hidden = false;
    byId("fill").disabled = accounts.length === 0;
    byId("status").textContent = accounts.length ? "" : "No saved login for this website.";
    idleTimer = setTimeout(() => locked("Locked after inactivity."), timeout * 1000);
  } catch (error) {
    byId("status").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

byId("fill").addEventListener("click", async () => {
  const button = byId("fill");
  button.disabled = true;
  try {
    const [active] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (active?.id !== tabId || new URL(active.url).origin !== origin) {
      locked("The active website changed. Reopen the extension.");
      return;
    }
    const login = await request({ action: "fill", origin, id: byId("account").value });
    const [result] = await chrome.scripting.executeScript({
      target: { tabId }, func: fillLogin, args: [origin, login.username, login.password]
    });
    locked(result.result);
  } catch (error) {
    locked(error.message);
  } finally {
    button.disabled = false;
  }
});
byId("lock").addEventListener("click", () => locked("Vault locked."));
chrome.tabs.query({ active: true, currentWindow: true }).then(([tab]) => {
  const url = new URL(tab.url);
  if (url.protocol !== "https:") throw new Error();
  tabId = tab.id;
  origin = url.origin;
  byId("origin").textContent = origin;
  byId("master").focus();
}).catch(() => {
  byId("unlock").hidden = true;
  byId("status").textContent = "Open an HTTPS website to use your saved logins.";
});
