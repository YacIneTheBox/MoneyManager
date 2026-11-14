#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::Mutex;
use tauri::{Manager, RunEvent};
use tauri_plugin_shell::process::CommandChild;
use tauri_plugin_shell::ShellExt;

struct SidecarState(Mutex<Option<CommandChild>>);

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(SidecarState(Mutex::new(None)))
        .setup(|app| {
            // Lancement automatique du sidecar Python compilé (aura-engine) sur 127.0.0.1:8000
            if let Ok(sidecar_cmd) = app.shell().sidecar("aura-engine") {
                // Le sidecar surveille ce PID et s'arrête dès que l'application disparaît
                let sidecar_cmd = sidecar_cmd.env("AURA_PARENT_PID", std::process::id().to_string());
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
