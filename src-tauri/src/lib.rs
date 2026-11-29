mod agent;
mod keys;
mod paths;
mod setup;

use tauri::Manager;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(agent::AgentProc::default())
        .invoke_handler(tauri::generate_handler![
            setup::env_status,
            setup::env_install,
            setup::env_remove,
            agent::agent_start,
            agent::agent_send,
            agent::agent_stop,
            keys::set_api_key,
            keys::has_api_key,
            keys::key_kind,
            keys::get_invite_code,
            keys::delete_api_key,
        ])
        .build(tauri::generate_context!())
        .expect("error while running the app");

    app.run(|handle, event| {
        // don't leave the Python engine running after the window closes
        if let tauri::RunEvent::Exit = event {
            handle.state::<agent::AgentProc>().stop();
        }
    });
}
