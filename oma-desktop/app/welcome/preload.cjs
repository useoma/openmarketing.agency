/** The only calls the welcome window can make. The Console's windows get no bridge at all. */
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("oma", {
  onView: (show) => ipcRenderer.on("welcome:view", (_event, view) => show(view)),
  ready: () => ipcRenderer.send("welcome:ready"),
  register: (email) => ipcRenderer.invoke("welcome:register", email),
  act: (action) => ipcRenderer.send("welcome:act", action),
});
