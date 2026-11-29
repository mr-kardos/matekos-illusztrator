//! Runs the Python engine (`python -m mi_engine.bridge`) and relays JSON lines
//! between it and the window: window → `agent_send` → stdin, stdout → `agent-event`.
//!
//! The engine gets the secret from the keychain as ANTHROPIC_API_KEY. When the secret is an invite
//! code (`mi_…`), it also gets ANTHROPIC_BASE_URL = the shared-key proxy, and the Anthropic SDK
//! talks to the proxy instead of Anthropic. The Python code doesn't need to know about it.

use crate::{keys, paths, setup};
use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, ChildStdin, Stdio};
use std::sync::Mutex;
use tauri::{AppHandle, Emitter, State};

#[derive(Default)]
pub struct AgentProc(Mutex<Option<(Child, ChildStdin)>>);

impl AgentProc {
    /// Asks the engine to cancel, closes its input, and only kills it if it hasn't exited
    /// within 2 seconds.
    pub fn stop(&self) {
        if let Some((mut child, mut stdin)) = self.0.lock().unwrap().take() {
            let _ = stdin.write_all(b"{\"cmd\": \"cancel\"}\n").and_then(|_| stdin.flush());
            drop(stdin);
            for _ in 0..20 {
                if let Ok(Some(_)) = child.try_wait() {
                    return;
                }
                std::thread::sleep(std::time::Duration::from_millis(100));
            }
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

/// (Re)starts the engine and returns its process id; events of an older engine
/// can be told apart by their `pid`. Errors: "no_api_key", "env_not_ready" or a message.
/// `proxy_url` is the shared-key proxy, used only when the stored secret is an invite code.
#[tauri::command]
pub fn agent_start(app: AppHandle, state: State<AgentProc>, model: Option<String>,
                   proxy_url: Option<String>) -> Result<u32, String> {
    state.stop();
    let key = keys::get_key().ok_or("no_api_key")?;
    let base_url = if key.starts_with(keys::INVITE_PREFIX) {
        Some(proxy_url.filter(|u| u.starts_with("https://") || u.starts_with("http://127.0.0.1"))
            .ok_or("Nincs beállítva a közös szerver címe (PROXY_URL).")?)
    } else {
        None
    };
    setup::read_env().ok_or("env_not_ready")?;
    let python = paths::venv_python();
    if !python.exists() {
        return Err("env_not_ready".into());
    }
    let mut cmd = paths::python_command(&app, &python);
    cmd.args(["-m", "mi_engine.bridge"])
        .env("ANTHROPIC_API_KEY", key)
        .env_remove("ANTHROPIC_AUTH_TOKEN")
        // Windows: the engine must never inherit a stdin it doesn't read (see CLAUDE.md);
        // here stdin is our own pipe, which the engine does read.
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    match base_url {
        Some(u) => cmd.env("ANTHROPIC_BASE_URL", u.trim_end_matches('/')),
        None => cmd.env_remove("ANTHROPIC_BASE_URL"),
    };
    if let Some(m) = model.filter(|m| !m.is_empty()) {
        cmd.env("APP_ENGINE_MODEL", m);
    }
    let mut child = cmd.spawn().map_err(|e| format!("A motor nem indult el: {e}"))?;
    let pid = child.id();
    let stdin = child.stdin.take().ok_or("no stdin")?;
    let stdout = child.stdout.take().ok_or("no stdout")?;
    let stderr = child.stderr.take().ok_or("no stderr")?;

    let a = app.clone();
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            let ev = serde_json::from_str::<Value>(&line).unwrap_or_else(|_| json!({"type": "log", "line": line}));
            let _ = a.emit("agent-event", ev);
        }
        let _ = a.emit("agent-event", json!({"type": "exited", "pid": pid}));
    });
    let a = app.clone();
    std::thread::spawn(move || {
        for line in BufReader::new(stderr).lines().map_while(Result::ok) {
            let _ = a.emit("agent-event", json!({"type": "stderr", "line": line}));
        }
    });
    *state.0.lock().unwrap() = Some((child, stdin));
    Ok(pid)
}

/// Sends one command object to the engine.
#[tauri::command]
pub fn agent_send(state: State<AgentProc>, msg: Value) -> Result<(), String> {
    let mut guard = state.0.lock().unwrap();
    let (_, stdin) = guard.as_mut().ok_or("not_running")?;
    let line = serde_json::to_string(&msg).map_err(|e| e.to_string())?;
    stdin.write_all(line.as_bytes()).and_then(|_| stdin.write_all(b"\n")).and_then(|_| stdin.flush())
        .map_err(|e| format!("not_running: {e}"))
}

#[tauri::command]
pub fn agent_stop(state: State<AgentProc>) {
    state.stop();
}
