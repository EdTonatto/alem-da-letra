"use strict";
const {contextBridge,ipcRenderer}=require("electron");
contextBridge.exposeInMainWorld("studioDesktop",Object.freeze({
  saveSettings:values=>ipcRenderer.invoke("studio:settings",values),
  importLegacy:()=>ipcRenderer.invoke("studio:import"),
  openData:()=>ipcRenderer.invoke("studio:data"),
  checkUpdates:()=>ipcRenderer.invoke("studio:updates")
}));
