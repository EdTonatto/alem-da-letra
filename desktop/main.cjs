"use strict";
const {app,BrowserWindow,dialog,ipcMain,session,shell,safeStorage,Menu,Tray}=require("electron");
const {autoUpdater}=require("electron-updater");
const {spawn,spawnSync}=require("node:child_process");
const fs=require("node:fs");
const path=require("node:path");
const net=require("node:net");
const crypto=require("node:crypto");
const dotenv=require("dotenv");
const {validateSettings,readSettings,writeSettings,importData}=require("./settings.cjs");
app.enableSandbox();
if(process.platform==="win32")app.setAppUserModelId("com.alemdaletra.studio");
const smoke=process.argv.includes("--smoke-test");
if(smoke&&process.env.STUDIO_SMOKE_HOME)app.setPath("userData",process.env.STUDIO_SMOKE_HOME);
let win,child,origin,token,closing=false,home,checkBusy=false,tray;
let mobilePrefs={keepRunning:false,startLogin:false};
function loadMobilePrefs(){
  try{const p=JSON.parse(fs.readFileSync(path.join(home,"mobile-preferences.json"),"utf8"));
    mobilePrefs={keepRunning:p.keepRunning===true,startLogin:p.startLogin===true&&process.platform==="win32"&&app.isPackaged};
  }catch(_){}
}
function setMobilePrefs(values){
  if(!values||typeof values.keepRunning!=="boolean"||typeof values.startLogin!=="boolean")throw Error("Preferências inválidas.");
  const startLogin=values.startLogin&&process.platform==="win32"&&app.isPackaged;
  const next={keepRunning:values.keepRunning||startLogin,startLogin};
  if(process.platform==="win32"&&app.isPackaged)app.setLoginItemSettings({openAtLogin:startLogin,args:["--background"]});
  const file=path.join(home,"mobile-preferences.json");
  fs.writeFileSync(file+".tmp",JSON.stringify(next),{mode:0o600});fs.renameSync(file+".tmp",file);
  mobilePrefs=next;return mobilePrefs;
}
function showWindow(){if(!win||win.isDestroyed())return;if(win.isMinimized())win.restore();win.show();win.focus();}
async function quitFromTray(){
  if(closing||checkBusy)return;checkBusy=true;
  try{showWindow();if(await allowStop()){closing=true;app.quit();}}finally{checkBusy=false;}
}
function createTray(icon){
  tray=new Tray(icon);tray.setToolTip("Além da Letra Studio");
  tray.setContextMenu(Menu.buildFromTemplate([{label:"Abrir Studio",click:showWindow},{label:"Sair (encerrar backend)",click:quitFromTray}]));
  tray.on("double-click",showWindow);
}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function freePort(){return new Promise((resolve,reject)=>{const s=net.createServer();s.once("error",reject);s.listen(0,"127.0.0.1",()=>{const p=s.address().port;s.close(()=>resolve(p));});});}
async function get(route){const r=await fetch(origin+route,{headers:{"X-Studio-Session":token,"X-Studio-Client":"local"},signal:AbortSignal.timeout(3000)});if(!r.ok)throw Error("Backend indisponível.");return r.json();}
async function isBusy(){
  try{const lists=await Promise.all(["/api/jobs","/api/video/projects","/api/quiz/projects","/api/media/jobs","/api/social/activity"].map(get));return lists.flat().some(j=>["queued","running","analyzing","rendering","uploading"].includes(j.status));}
  catch(_){return true;}
}
async function allowStop(){if(!await isBusy())return true;return dialog.showMessageBoxSync(win||undefined,{type:"warning",buttons:["Continuar","Cancelar"],defaultId:1,cancelId:1,message:"Pode haver trabalho em andamento. Encerrar agora interrompe a execução. Continuar?"})===0;}
function stopBackend(){
  if(!child||child.exitCode!==null)return;
  if(process.platform==="win32")spawnSync("taskkill",["/PID",String(child.pid),"/T","/F"],{windowsHide:true,timeout:10000});
  else child.kill("SIGTERM");
  child=null;
}
async function startBackend(){
  const packaged=app.isPackaged,root=packaged?path.join(process.resourcesPath,"backend"):path.resolve(__dirname,"..");
  const runtime=path.join(process.resourcesPath,"runtime");
  const python=packaged?path.join(runtime,"python","python.exe"):process.env.STUDIO_PYTHON||path.join(root,".venv",process.platform==="win32"?"Scripts/python.exe":"bin/python");
  if(!fs.existsSync(python))throw Error("Runtime Python não encontrado.");
  let port=await freePort();
  while(port===8768)port=await freePort();
  origin="http://127.0.0.1:"+port;token=crypto.randomBytes(32).toString("hex");
  const env={...process.env,...readSettings(home,safeStorage),STUDIO_HOME:home,STUDIO_PORT:String(port),STUDIO_TOKEN:token,
    HF_HOME:path.join(home,"models"),PYTHONIOENCODING:"utf-8",PATH:(packaged?path.join(runtime,"bin")+path.delimiter:"")+process.env.PATH};
  if(packaged)env.PLAYWRIGHT_BROWSERS_PATH=path.join(runtime,"chromium");
  // The child never receives Electron's own control flags.
  delete env.ELECTRON_RUN_AS_NODE;
  child=spawn(python,["-u",path.join(root,"run.py"),"--desktop"],{cwd:root,env,windowsHide:true,stdio:["ignore","ignore","pipe"]});
  let failed=false;child.once("error",()=>failed=true);
  child.stderr.on("data",()=>{}); // Do not persist secrets from third-party diagnostics.
  for(let i=0;i<300;i++){
    if(failed||child.exitCode!==null)throw Error("O backend encerrou durante a inicialização.");
    try{if((await get("/api/desktop/health")).desktop)return;}catch(_){}
    await sleep(300);
  }
  throw Error("O backend não iniciou a tempo.");
}
function trusted(event){if(!win||event.sender!==win.webContents||event.senderFrame!==win.webContents.mainFrame||!event.senderFrame.url.startsWith(origin+"/"))throw Error("Origem não autorizada.");}
function restart(){closing=true;app.relaunch();app.quit();}
function external(url){try{const u=new URL(url);if(u.protocol==="https:")shell.openExternal(u.href);}catch(_){}}
function createWindow(){
  const ses=session.fromPartition("persist:studio");
  ses.webRequest.onBeforeSendHeaders({urls:[origin+"/*"]},(details,cb)=>cb({requestHeaders:{...details.requestHeaders,"X-Studio-Session":token}}));
  ses.setPermissionRequestHandler((contents,permission,cb,details)=>cb(contents===win?.webContents&&permission==="media"&&details.requestingUrl?.startsWith(origin+"/")&&details.mediaTypes?.every(t=>t==="audio")));
  // Permit clipboard writes initiated by the existing local page.
  ses.setPermissionCheckHandler((contents,permission,requestingOrigin,details)=>contents===win?.webContents&&requestingOrigin===origin&&(permission==="clipboard-sanitized-write"||(permission==="media"&&details.mediaType!=="video")));
  const icon=app.isPackaged?path.join(process.resourcesPath,"backend","static","app-icon.png"):path.resolve(__dirname,"..","static","app-icon.png");
  win=new BrowserWindow({icon,width:1440,height:900,minWidth:880,minHeight:620,backgroundColor:"#101017",show:false,title:"Além da Letra Studio",
    webPreferences:{session:ses,preload:path.join(__dirname,"preload.cjs"),nodeIntegration:false,contextIsolation:true,sandbox:true,webSecurity:true}});
  win.webContents.setWindowOpenHandler(({url})=>{external(url);return {action:"deny"};});
  win.webContents.on("will-navigate",(event,url)=>{if(!url.startsWith(origin+"/")){event.preventDefault();external(url);}});
  win.webContents.on("will-redirect",(event,url)=>{if(!url.startsWith(origin+"/"))event.preventDefault();});
  win.on("close",async event=>{if(closing)return;event.preventDefault();if(mobilePrefs.keepRunning&&tray){win.hide();return;}if(checkBusy)return;checkBusy=true;try{if(await allowStop()){closing=true;win.close();}}finally{checkBusy=false;}});
  win.once("ready-to-show",()=>{if(!process.argv.includes("--background")||!mobilePrefs.keepRunning)win.show();});
  createTray(icon);
  win.loadURL(origin+"/");
}
async function updateCheck(){
  if(!app.isPackaged){dialog.showMessageBoxSync(win,{message:"Atualizações disponíveis apenas na versão instalada."});return;}
  try{await autoUpdater.checkForUpdates();}catch(_){dialog.showMessageBoxSync(win,{message:"Não foi possível consultar as atualizações. Confira a página de Releases."});}
}
function configureUpdates(){
  autoUpdater.autoDownload=false;autoUpdater.autoInstallOnAppQuit=false;
  autoUpdater.on("error",()=>{});
  autoUpdater.on("update-available",async info=>{
    if(dialog.showMessageBoxSync(win,{type:"info",buttons:["Baixar","Depois"],cancelId:1,message:"Nova versão "+info.version+" disponível."})===0){
      try{await autoUpdater.downloadUpdate();}catch(_){dialog.showMessageBoxSync(win,{message:"Falha ao baixar a atualização."});}
    }
  });
  autoUpdater.on("update-downloaded",async()=>{if(dialog.showMessageBoxSync(win,{buttons:["Instalar agora","Depois"],cancelId:1,message:"Atualização pronta. Instalar?"})===0&&await allowStop()){closing=true;stopBackend();autoUpdater.quitAndInstall(false,true);}});
  if(app.isPackaged&&!process.argv.includes("--background"))setTimeout(()=>autoUpdater.checkForUpdates().catch(()=>{}),12000);
}
function registerIPC(){
  ipcMain.handle("studio:mobile-preferences",event=>{trusted(event);return mobilePrefs;});
  ipcMain.handle("studio:set-mobile-preferences",(event,values)=>{trusted(event);return setMobilePrefs(values);});
  ipcMain.handle("studio:settings",async(event,values)=>{trusted(event);if(await isBusy())throw Error("Aguarde os trabalhos atuais antes de alterar chaves.");writeSettings(home,safeStorage,{...readSettings(home,safeStorage),...validateSettings(values)});setTimeout(restart,500);return true;});
  ipcMain.handle("studio:data",event=>{trusted(event);return shell.openPath(home);});
  ipcMain.handle("studio:updates",event=>{trusted(event);return updateCheck();});
  ipcMain.handle("studio:import",async event=>{
    trusted(event);
    if(await isBusy())throw Error("Aguarde os trabalhos atuais.");
    const lists=await Promise.all(["/api/jobs","/api/video/projects","/api/quiz/projects","/api/media/jobs"].map(get));
    if(lists.some(x=>x.length))throw Error("Importação só é permitida em uma biblioteca desktop vazia. Seus dados atuais não foram alterados.");
    const result=await dialog.showOpenDialog(win,{title:"Selecione a pasta do Studio antigo (fechado)",properties:["openDirectory"]});
    if(result.canceled)return false;
    if(dialog.showMessageBoxSync(win,{buttons:["Importar cópia","Cancelar"],cancelId:1,message:"Feche o Studio antigo antes de continuar. Serão copiados os projetos e as configurações; os arquivos originais ficam intactos."})!==0)return false;
    const source=result.filePaths[0],envFile=path.join(source,".env");
    const imported=fs.existsSync(envFile)?validateSettings(dotenv.parse(fs.readFileSync(envFile))):{};
    const settings={...imported,...readSettings(home,safeStorage)};
    // Validate encryption before touching the data library.
    if(!safeStorage.isEncryptionAvailable())throw Error("Armazenamento seguro indisponível.");
    stopBackend();
    try{importData(source,home);writeSettings(home,safeStorage,settings);restart();return true;}
    catch(e){dialog.showErrorBox("Importação não concluída","Os arquivos de origem foram preservados. "+e.message);restart();return false;}
  });
}
if(!smoke&&!app.requestSingleInstanceLock())app.quit();
else{
  app.on("second-instance",showWindow);
  app.on("before-quit",()=>{closing=true;if(tray){tray.destroy();tray=null;}stopBackend();});
  app.on("window-all-closed",()=>app.quit());
  app.whenReady().then(async()=>{
    home=app.getPath("userData");fs.mkdirSync(home,{recursive:true});loadMobilePrefs();
    await startBackend();
    if(smoke){const s=await get("/api/video/status"),m=await get("/api/media/status");if(!s.ffmpeg||!s.whisper||!m.ready)throw Error("Dependências ausentes");const mobile=await get("/api/mobile/admin");if(!mobile.available)throw Error("Porta de teste mobile indisponível.");const denied=await fetch("http://127.0.0.1:8768/api/jobs",{headers:{"X-Studio-Session":token}});if(denied.status!==403)throw Error("Entrada mobile não bloqueou acesso sem pareamento.");stopBackend();app.exit(0);return;}
    registerIPC();createWindow();configureUpdates();
    Menu.setApplicationMenu(Menu.buildFromTemplate([{label:"Studio",submenu:[{label:"Buscar atualizações",click:updateCheck},{label:"Abrir pasta de dados",click:()=>shell.openPath(home)},{label:"Sair",click:quitFromTray}]},{label:"Editar",submenu:[{role:"undo"},{role:"redo"},{role:"cut"},{role:"copy"},{role:"paste"},{role:"selectAll"}]}]));
  }).catch(e=>{stopBackend();if(!smoke)dialog.showErrorBox("Não foi possível abrir o Studio",String(e.message));app.exit(1);});
}
