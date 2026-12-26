fn main() {
    let commands = &["modules", "installation_progress", "install_modules", "open_studio",
        "component_manager", "restart_studio", "choose_legacy", "external_link"];
    tauri_build::try_build(tauri_build::Attributes::new()
        .app_manifest(tauri_build::AppManifest::new().commands(commands)))
        .expect("failed to build Tauri app manifest");
}
