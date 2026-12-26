#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
use rand::RngCore;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{fs, io::{Read, Write}, net::TcpListener, path::{Path, PathBuf}, process::{Child, Command, Stdio}, sync::{Arc, Mutex}, time::Duration};
use tauri::{AppHandle, Manager, State, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

type Result<T> = std::result::Result<T, String>;
fn err(e: impl std::fmt::Display) -> String { e.to_string() }

#[derive(Clone, Deserialize, Serialize)]
struct Module { id: String, label: String, required: bool, sha256: String, size: u64, url: String }
#[derive(Serialize)]
struct ModuleStatus { #[serde(flatten)] module: Module, installed: bool }
#[derive(Default)]
struct Backend { child: Option<Child>, origin: String, token: String }
struct Inner {
    modules: Vec<Module>, root: PathBuf, home: PathBuf, backend: Mutex<Backend>,
    operation: Mutex<()>, progress: Mutex<String>, nav: Arc<Mutex<String>>,
}
type Shared = Arc<Inner>;

fn random_token() -> String { let mut bytes = [0u8; 32]; rand::thread_rng().fill_bytes(&mut bytes); hex::encode(bytes) }
fn module_path(s: &Inner, m: &Module) -> PathBuf { s.root.join("modules").join(&m.id).join(&m.sha256) }
fn installed(s: &Inner, m: &Module) -> bool { fs::read_to_string(module_path(s,m).join(".verified")).ok().as_deref() == Some(m.sha256.as_str()) }
fn component(s: &Inner, id: &str) -> Option<PathBuf> { s.modules.iter().find(|m|m.id==id && installed(s,m)).map(|m|module_path(s,m)) }
fn progress(s: &Inner, message: &str) { *s.progress.lock().unwrap() = message.into(); }
fn setup_origin(u: &tauri::Url) -> bool { u.port().is_none() && (((u.scheme()=="http" || u.scheme()=="https") && u.host_str()==Some("tauri.localhost")) || (u.scheme()=="tauri" && u.host_str()==Some("localhost"))) }
fn allowed(w: &WebviewWindow, s: &Inner, setup_only: bool) -> Result<()> {
    let u = w.url().map_err(err)?;
    if w.label()!="main" { return Err("Janela inválida.".into()); }
    if setup_origin(&u) { return Ok(()); }
    let expected = s.nav.lock().unwrap().clone();
    if !setup_only && !expected.is_empty() && u.origin().ascii_serialization()==expected { return Ok(()); }
    Err("Origem não autorizada.".into())
}
fn zip_hash(file: &Path) -> Result<String> {
    let mut f=fs::File::open(file).map_err(err)?; let mut h=Sha256::new(); let mut buf=[0u8;65536];
    loop { let n=f.read(&mut buf).map_err(err)?; if n==0 {break;} h.update(&buf[..n]); }
    Ok(hex::encode(h.finalize()))
}
fn install(s: &Inner, m: &Module) -> Result<()> {
    if installed(s,m) {return Ok(());}
    if m.sha256.len()!=64 || !m.sha256.bytes().all(|b|b.is_ascii_hexdigit()) || !m.url.starts_with("https://github.com/EdTonatto/alem-da-letra/releases/download/") {return Err("Manifesto inválido.".into());}
    let target=module_path(s,m); let parent=target.parent().ok_or("Diretório inválido")?;
    fs::create_dir_all(parent).map_err(err)?;
    let tmp=parent.join(format!(".install-{}",random_token())); fs::create_dir(&tmp).map_err(err)?;
    let result=(|| -> Result<()> {
        let archive=tmp.join("package.zip"); let staging=tmp.join("files"); fs::create_dir(&staging).map_err(err)?;
        let local=s.root.join("packages").join(format!("{}.zip",m.id));
        if local.is_file() { progress(s,&format!("Verificando pacote local: {}",m.label)); fs::copy(local,&archive).map_err(err)?; }
        else {
            progress(s,&format!("Baixando {}",m.label));
            let client=reqwest::blocking::Client::builder().timeout(Duration::from_secs(1800)).build().map_err(err)?;
            let mut response=client.get(&m.url).send().map_err(err)?.error_for_status().map_err(err)?;
            let mut f=fs::File::create(&archive).map_err(err)?; let mut count=0u64; let mut buf=[0u8;65536];
            loop { let n=response.read(&mut buf).map_err(err)?; if n==0 {break;} count+=n as u64;
                if count>m.size {return Err("Download maior que o manifesto.".into());} f.write_all(&buf[..n]).map_err(err)?;
                progress(s,&format!("{} — {} / {} MB",m.label,count/1_000_000,m.size/1_000_000)); }
        }
        if fs::metadata(&archive).map_err(err)?.len()!=m.size || zip_hash(&archive)?!=m.sha256 {return Err(format!("SHA-256 inválido: {}. Baixe novamente o pacote oficial.",m.label));}
        progress(s,&format!("Extraindo {}",m.label));
        let mut z=zip::ZipArchive::new(fs::File::open(&archive).map_err(err)?).map_err(err)?;
        for i in 0..z.len() {
            let mut entry=z.by_index(i).map_err(err)?;
            let rel=entry.enclosed_name().ok_or("Caminho inválido no ZIP")?.to_path_buf();
            if entry.unix_mode().map(|x|x&0o170000==0o120000).unwrap_or(false) {return Err("Link simbólico no ZIP.".into());}
            let path=staging.join(rel);
            if entry.is_dir() {fs::create_dir_all(&path).map_err(err)?;} else {
                fs::create_dir_all(path.parent().ok_or("Caminho inválido")?).map_err(err)?;
                let mut out=fs::File::create(&path).map_err(err)?; std::io::copy(&mut entry,&mut out).map_err(err)?;
            }
        }
        fs::write(staging.join(".verified"),&m.sha256).map_err(err)?;
        if target.exists() {fs::remove_dir_all(&target).map_err(err)?;}
        fs::rename(staging,&target).map_err(err)?;
        Ok(())
    })();
    let _=fs::remove_dir_all(&tmp); result
}
#[tauri::command]
fn modules(window: WebviewWindow, state: State<Shared>) -> Result<Vec<ModuleStatus>> {
    allowed(&window,&state,true)?;
    Ok(state.modules.iter().map(|m|ModuleStatus{module:m.clone(),installed:installed(&state,m)}).collect())
}
#[tauri::command]
fn installation_progress(window: WebviewWindow, state: State<Shared>) -> Result<String> {
    allowed(&window,&state,true)?; Ok(state.progress.lock().unwrap().clone())
}
#[tauri::command]
async fn install_modules(window: WebviewWindow, state: State<'_,Shared>, ids: Vec<String>) -> Result<()> {
    allowed(&window,&state,true)?; let s=state.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let _lock=s.operation.try_lock().map_err(|_|"Outra operação em andamento.")?;
        if s.modules.is_empty() {return Err("Manifesto não gerado. Use um build oficial.".into());}
        if ids.iter().any(|id|!s.modules.iter().any(|m|&m.id==id)){return Err("Componente desconhecido.".into());}
        for m in &s.modules {if m.required || ids.contains(&m.id) {install(&s,m)?;}}
        progress(&s,"Componentes prontos."); Ok(())
    }).await.map_err(err)?
}
fn hidden(command: &mut Command) -> &mut Command {
    #[cfg(windows)] {use std::os::windows::process::CommandExt; command.creation_flags(0x08000000);}
    command
}
fn stop(s: &Inner) {
    let mut b=s.backend.lock().unwrap();
    if let Some(mut child)=b.child.take(){
        #[cfg(windows)] {let _=hidden(Command::new("taskkill").args(["/PID",&child.id().to_string(),"/T","/F"])).status();}
        let _=child.kill(); let _=child.wait();
    }
    b.origin.clear(); b.token.clear(); s.nav.lock().unwrap().clear();
}
fn busy(s: &Inner) -> bool {
    let b=s.backend.lock().unwrap(); if b.child.is_none(){return false;}
    let client=match reqwest::blocking::Client::builder().timeout(Duration::from_secs(2)).build(){Ok(v)=>v,Err(_)=>return true};
    for route in ["/api/jobs","/api/video/projects","/api/quiz/projects","/api/ranking/projects","/api/media/jobs","/api/social/activity"] {
        let response=client.get(format!("{}{}",b.origin,route)).header("X-Studio-Session",&b.token).header("X-Studio-Client","local").send();
        let rows=match response.and_then(|r|r.error_for_status()).and_then(|r|r.text()){Ok(v)=>v,Err(_)=>return true};
        let rows:serde_json::Value=match serde_json::from_str(&rows){Ok(v)=>v,Err(_)=>return true};
        if rows.as_array().map(|a|a.iter().any(|v|matches!(v["status"].as_str(),Some("queued"|"running"|"analyzing"|"rendering"|"uploading")))).unwrap_or(true){return true;}
    }
    false
}
fn detect_browser() -> Option<PathBuf> {
    for var in ["PROGRAMFILES(X86)","PROGRAMFILES","LOCALAPPDATA"] {
        if let Some(base)=std::env::var_os(var) {for rel in ["Microsoft/Edge/Application/msedge.exe","Google/Chrome/Application/chrome.exe"] {let p=PathBuf::from(&base).join(rel); if p.is_file(){return Some(p);}}}
    } None
}
fn start(s: &Inner, app: &AppHandle) -> Result<String> {
    if s.modules.is_empty() || s.modules.iter().any(|m|m.required && !installed(s,m)) {return Err("Instale os componentes obrigatórios.".into());}
    let core=component(s,"core").ok_or("Runtime ausente")?;
    let media=component(s,"media").ok_or("FFmpeg ausente")?;
    let renderer=component(s,"renderer").ok_or("Renderizador ausente")?;
    let chromium=component(s,"chromium");
    let browser=detect_browser();
    if chromium.is_none() && browser.is_none(){return Err("Nenhum Edge/Chrome detectado. Instale o navegador reserva.".into());}
    let backend=app.path().resource_dir().map_err(err)?.join("backend");
    #[cfg(windows)] {
        let output=hidden(Command::new("tasklist").args(["/NH","/FI","IMAGENAME eq Alem da Letra Studio.exe"])).output().map_err(err)?;
        if String::from_utf8_lossy(&output.stdout).to_lowercase().contains("alem da letra studio.exe") {return Err("Feche a edição Electron antes de abrir o Studio Modular.".into());}
    }
    let port=loop{let p=TcpListener::bind("127.0.0.1:0").map_err(err)?.local_addr().map_err(err)?.port();if p!=8768{break p;}};
    let token=random_token(); let bootstrap=random_token(); let origin=format!("http://127.0.0.1:{port}");
    let mut paths=vec![renderer]; let mut bin=vec![media];
    if let Some(p)=component(s,"transcription"){paths.push(p);}
    if let Some(p)=component(s,"import-tools"){paths.push(p.join("Lib"));bin.push(p.join("bin"));}
    if let Some(p)=std::env::var_os("PATH"){bin.extend(std::env::split_paths(&p));}
    let mut command=Command::new(core.join("python.exe"));
    command.arg("-u").arg(backend.join("launcher.py")).current_dir(&backend)
      .env("STUDIO_HOME",&s.home).env("STUDIO_PORT",port.to_string()).env("STUDIO_TOKEN",&token)
      .env("STUDIO_TAURI_BOOTSTRAP",&bootstrap).env("STUDIO_MODULE_PATHS",std::env::join_paths(paths).map_err(err)?)
      .env("HF_HOME",s.home.join("models")).env("PYTHONIOENCODING","utf-8")
      .env("PATH",std::env::join_paths(bin).map_err(err)?).env_remove("STUDIO_CHROMIUM").env_remove("PLAYWRIGHT_BROWSERS_PATH")
      .env("STUDIO_MODULAR","1").env("STUDIO_MODULAR_EXE",std::env::current_exe().map_err(err)?)
      .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    if let Some(p)=chromium{command.env("PLAYWRIGHT_BROWSERS_PATH",p);} else if let Some(p)=browser{command.env("STUDIO_CHROMIUM",p);}
    let child=hidden(&mut command).spawn().map_err(err)?;
    {let mut b=s.backend.lock().unwrap();b.child=Some(child);b.origin=origin.clone();b.token=token.clone();}
    let client=reqwest::blocking::Client::builder().timeout(Duration::from_secs(2)).build().map_err(err)?;
    for _ in 0..150 {
        if client.get(format!("{origin}/api/desktop/health")).header("X-Studio-Session",&token).send().map(|r|r.status().is_success()).unwrap_or(false){
            *s.nav.lock().unwrap()=origin.clone();return Ok(format!("{origin}/desktop/bootstrap?ticket={bootstrap}"));
        }
        if s.backend.lock().unwrap().child.as_mut().map(|c|c.try_wait().ok().flatten().is_some()).unwrap_or(true){break;}
        std::thread::sleep(Duration::from_millis(300));
    }
    stop(s);Err("Backend não iniciou. Verifique os componentes e se a biblioteca está livre.".into())
}
#[tauri::command]
async fn open_studio(window: WebviewWindow, state: State<'_,Shared>, app: AppHandle) -> Result<()> {
    allowed(&window,&state,true)?;let s=state.inner().clone();
    let url=tauri::async_runtime::spawn_blocking(move||{
        let _lock=s.operation.try_lock().map_err(|_|"Outra operação em andamento.")?;
        if busy(&s){return Err("Aguarde os trabalhos em andamento.".into());} stop(&s);start(&s,&app)
    }).await.map_err(err)??;
    window.navigate(url.parse().map_err(err)?).map_err(err)
}
#[tauri::command]
async fn component_manager(window: WebviewWindow,state:State<'_,Shared>) -> Result<()> {
    allowed(&window,&state,false)?;let s=state.inner().clone();
    tauri::async_runtime::spawn_blocking(move|| -> Result<()> {
        let _lock=s.operation.try_lock().map_err(|_|"Outra operação em andamento.")?;
        if busy(&s){return Err("Aguarde os trabalhos em andamento.".into());} stop(&s);Ok(())
    }).await.map_err(err)??;
    window.navigate("http://tauri.localhost/index.html".parse().map_err(err)?).map_err(err)
}
#[tauri::command]
async fn restart_studio(window:WebviewWindow,state:State<'_,Shared>,app:AppHandle) -> Result<()> {
    allowed(&window,&state,false)?;let s=state.inner().clone();
    let url=tauri::async_runtime::spawn_blocking(move||{
        let _lock=s.operation.try_lock().map_err(|_|"Outra operação em andamento.")?;
        if busy(&s){return Err("Aguarde os trabalhos em andamento.".into());} stop(&s);start(&s,&app)
    }).await.map_err(err)??;
    window.navigate(url.parse().map_err(err)?).map_err(err)
}
#[tauri::command]
async fn choose_legacy(window:WebviewWindow,state:State<'_,Shared>,app:AppHandle) -> Result<Option<String>> {
    use tauri_plugin_dialog::DialogExt;
    allowed(&window,&state,false)?;
    tauri::async_runtime::spawn_blocking(move||Ok(app.dialog().file().blocking_pick_folder().map(|p|p.to_string()))).await.map_err(err)?
}
#[tauri::command]
fn external_link(window:WebviewWindow,state:State<Shared>,url:String) -> Result<()> {
    allowed(&window,&state,false)?;
    let u:tauri::Url=url.parse().map_err(err)?;
    if u.scheme()!="https" {return Err("Somente links HTTPS.".into());}
    #[cfg(windows)] {Command::new("rundll32.exe").args(["url.dll,FileProtocolHandler",&url]).spawn().map_err(err)?;}
    Ok(())
}
fn choose_home(app:&AppHandle)->Result<PathBuf>{
    if let Some(p)=std::env::var_os("STUDIO_SMOKE_HOME"){return Ok(p.into());}
    if let Some(base)=std::env::var_os("APPDATA"){
        let candidates=["alem-da-letra-studio","Alem da Letra Studio","Além da Letra Studio"];
        for name in candidates {let p=PathBuf::from(&base).join(name);if p.join("data").exists()||p.join("credentials.bin").exists(){return Ok(p);}}
    }
    app.path().app_data_dir().map_err(err)
}
fn keep_running(s:&Inner)->bool{
    fs::read_to_string(s.home.join("mobile-preferences.json")).ok().and_then(|x|serde_json::from_str::<serde_json::Value>(&x).ok()).and_then(|x|x["keepRunning"].as_bool()).unwrap_or(false)
}
fn main(){
    tauri::Builder::default()
      .plugin(tauri_plugin_single_instance::init(|app,_,_|{if let Some(w)=app.get_webview_window("main"){let _=w.show();let _=w.set_focus();}}))
      .plugin(tauri_plugin_dialog::init())
      .invoke_handler(tauri::generate_handler![modules,installation_progress,install_modules,open_studio,component_manager,restart_studio,choose_legacy,external_link])
      .setup(|app|{
        let root=if let Some(p)=std::env::var_os("STUDIO_SMOKE_ROOT"){PathBuf::from(p)}else{app.path().app_local_data_dir()?};let home=choose_home(app.handle()).map_err(std::io::Error::other)?;
        fs::create_dir_all(&root)?;fs::create_dir_all(&home)?;
        let modules:Vec<Module>=serde_json::from_str(include_str!("../modules.json"))?;
        let nav=Arc::new(Mutex::new(String::new()));let nav_check=nav.clone();
        let s=Arc::new(Inner{modules,root,home,backend:Mutex::new(Backend::default()),operation:Mutex::new(()),progress:Mutex::new(String::new()),nav});
        app.manage(s.clone());
        let background=std::env::args().any(|a|a=="--background");
        let smoke=std::env::args().any(|a|a=="--smoke-test");
        let w=WebviewWindowBuilder::new(app,"main",WebviewUrl::App("index.html".into())).visible(!background&&!smoke).title("Além da Letra Studio Modular").inner_size(1440.0,900.0).min_inner_size(880.0,620.0)
          .on_navigation(move|u|{let current=nav_check.lock().unwrap();setup_origin(u)||(!current.is_empty()&&u.origin().ascii_serialization()==*current)})
          .build()?;
        let show=tauri::menu::MenuItem::with_id(app,"show","Abrir Studio",true,None::<&str>)?;
        let quit=tauri::menu::MenuItem::with_id(app,"quit","Sair",true,None::<&str>)?;
        let menu=tauri::menu::Menu::with_items(app,&[&show,&quit])?;
        let mut tray=tauri::tray::TrayIconBuilder::new().menu(&menu).tooltip("Além da Letra Studio Modular").on_menu_event(|app,event|{
            if event.id.as_ref()=="show"{if let Some(w)=app.get_webview_window("main"){let _=w.show();let _=w.set_focus();}}
            if event.id.as_ref()=="quit" {
                let s = app.state::<Shared>();
                let should_exit = {
                    if let Ok(_operation) = s.operation.try_lock() {
                        if !busy(&s) {
                            stop(&s);
                            true
                        } else {
                            false
                        }
                    } else {
                        false
                    }
                };
                if should_exit {
                    app.exit(0);
                }
            }
        });
        if let Some(icon)=app.default_window_icon(){tray=tray.icon(icon.clone());} tray.build(app)?;
        let ss=s.clone();let ww=w.clone();
        w.on_window_event(move|event|{if let tauri::WindowEvent::CloseRequested{api,..}=event{
            if keep_running(&ss){api.prevent_close();let _=ww.hide();}
            else if let Ok(_operation)=ss.operation.try_lock(){if busy(&ss){api.prevent_close();}else{stop(&ss);}}
            else{api.prevent_close();}
        }});
        if smoke {
            let handle=app.handle().clone();let ss=s.clone();
            tauri::async_runtime::spawn_blocking(move||{
                let result=(||->Result<()>{
                    for m in &ss.modules {install(&ss,m)?;}
                    start(&ss,&handle)?;
                    let token=ss.backend.lock().unwrap().token.clone();
                    let origin=ss.backend.lock().unwrap().origin.clone();
                    let client=reqwest::blocking::Client::builder().timeout(Duration::from_secs(5)).build().map_err(err)?;
                    for (route,checks) in [("/api/video/status",vec!["whisper","ffmpeg"]),("/api/media/status",vec!["ready"]),("/api/mobile/admin",vec!["available"])] {
                        let body=client.get(format!("{origin}{route}")).header("X-Studio-Session",&token).header("X-Studio-Client","local").send().map_err(err)?.error_for_status().map_err(err)?.text().map_err(err)?;
                        let value:serde_json::Value=serde_json::from_str(&body).map_err(err)?;
                        if checks.iter().any(|k|value[*k].as_bool()!=Some(true)){return Err(format!("Smoke check failed: {route}"));}
                    }
                    Ok(())
                })(); stop(&ss);
                if let Err(e)=&result{let _=fs::write(ss.root.join("smoke-error.txt"),e);}
                handle.exit(if result.is_ok(){0}else{1});
            });
        }else if s.modules.iter().all(|m|!m.required||installed(&s,m))&&!s.modules.is_empty(){
            let handle=app.handle().clone();let ss=s.clone();let ww=w.clone();
            tauri::async_runtime::spawn_blocking(move||{
                let _op=ss.operation.lock().unwrap();
                match start(&ss,&handle){
                    Ok(url)=>{if let Ok(url)=url.parse(){let _=ww.navigate(url);}},
                    Err(e)=>{progress(&ss,&e);let _=ww.show();}
                }
            });
        }
        Ok(())
      })
      .build(tauri::generate_context!()).expect("Erro ao inicializar Studio Modular")
      .run(|app,event|{if let tauri::RunEvent::Exit=event{stop(&app.state::<Shared>());}});
}
