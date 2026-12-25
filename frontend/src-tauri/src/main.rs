#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::TcpListener;
use std::sync::Mutex;
use tauri::{Manager, RunEvent, State};
use tauri_plugin_shell::process::CommandChild;
use tauri_plugin_shell::ShellExt;

struct SidecarState(Mutex<Option<CommandChild>>);
struct ApiPortState(u16);

fn pick_available_port() -> u16 {
    if TcpListener::bind(("127.0.0.1", 8000)).is_ok() {
        return 8000;
    }
    TcpListener::bind(("127.0.0.1", 0))
        .and_then(|listener| listener.local_addr())
        .map(|addr| addr.port())
        .unwrap_or(8000)
}

#[tauri::command]
fn get_api_port(port: State<'_, ApiPortState>) -> u16 {
    port.0
}

fn main() {
    let api_port = pick_available_port();

    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(SidecarState(Mutex::new(None)))
        .manage(ApiPortState(api_port))
        .invoke_handler(tauri::generate_handler![get_api_port])
        .setup(move |app| {
            // Transmet le port alloué à la fenêtre principale avant les premiers appels API
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.eval(&format!("window.__AURA_API_PORT__ = {};", api_port));
            }

            // Lancement automatique du sidecar Python compilé (aura-engine) sur 127.0.0.1:<api_port>
            if let Ok(sidecar_cmd) = app.shell().sidecar("aura-engine") {
                // Le sidecar surveille ce PID et s'arrête dès que l'application disparaît
                let sidecar_cmd = sidecar_cmd
                    .env("AURA_PARENT_PID", std::process::id().to_string())
                    .env("AURA_PORT", api_port.to_string());
                if let Ok((_rx, child)) = sidecar_cmd.spawn() {
                    let state = app.state::<SidecarState>();
                    if let Ok(mut guard) = state.0.lock() {
                        *guard = Some(child);
                    };
                }
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("Erreur lors de l'initialisation de Tauri")
        .run(|app_handle, event| {
            if let RunEvent::Exit = event {
                // Extinction propre du processus Python sidecar à la fermeture de la fenêtre
                let state = app_handle.state::<SidecarState>();
                if let Ok(mut guard) = state.0.lock() {
                    if let Some(child) = guard.take() {
                        let _ = child.kill();
                    }
                };
            }
        });
}
