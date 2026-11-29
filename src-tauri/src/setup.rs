//! First-run setup: installs a private Python and the bundled engine, then proves it works.
//!
//! Steps (each reported to the window as a `setup-progress` event):
//!   python   – uv downloads a standalone Python 3.12 and makes a virtual environment
//!   packages – the bundled engine (engine/, with its dependencies) is installed into it
//!   test     – `python -m mi_engine.selftest` must print {"type":"result","ok":true}
//!
//! When only the app was updated (version differs from env.json), `packages` and `test` run again,
//! so engine changes reach installed apps automatically. Add your own steps (extra downloads,
//! models, LaTeX…) between `packages` and `test`, and list them in STEPS in src/main.js.

use crate::paths;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::io::{BufRead, BufReader};
use std::path::Path;
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc;
use tauri::{AppHandle, Emitter};

/// Bump to force a full reinstall (new Python version, changed venv layout…).
const SCHEMA: u32 = 1;
/// The engine's package name in engine/pyproject.toml.
const ENGINE_PACKAGE: &str = "mi-engine";

#[derive(Serialize, Deserialize, Default, Clone)]
pub struct EnvInfo {
    pub schema: u32,
    pub app_version: String,
}

pub fn read_env() -> Option<EnvInfo> {
    let text = std::fs::read_to_string(paths::env_file()).ok()?;
    serde_json::from_str(&text).ok()
}

#[derive(Serialize)]
pub struct EnvStatus {
    /// Everything installed and tested.
    ready: bool,
    /// Installed, but by an older app version: only the engine needs a refresh.
    engine_outdated: bool,
    env_dir: String,
}

#[tauri::command]
pub fn env_status(app: AppHandle) -> EnvStatus {
    let info = read_env();
    let installed = info.as_ref().map(|i| i.schema == SCHEMA).unwrap_or(false) && paths::venv_python().exists();
    let outdated = installed && info.map(|i| i.app_version != app.package_info().version.to_string()).unwrap_or(false);
    EnvStatus {
        ready: installed && !outdated,
        engine_outdated: outdated,
        env_dir: paths::env_dir().to_string_lossy().into(),
    }
}

#[derive(Serialize, Clone)]
struct Progress<'a> {
    step: &'a str,
    /// "running" | "done" | "error" | "log"
    state: &'a str,
    msg: Option<String>,
    pct: Option<f64>,
}

fn report(app: &AppHandle, step: &str, state: &str, msg: Option<String>, pct: Option<f64>) {
    let _ = app.emit("setup-progress", Progress { step, state, msg, pct });
}

/// Runs a command, forwarding every output line to `on_line`. Returns the last lines on failure.
/// stdin is the null device: a child that inherits a pipe nobody writes to can hang on Windows.
fn run(mut cmd: Command, mut on_line: impl FnMut(&str)) -> Result<(), String> {
    cmd.stdout(Stdio::piped()).stderr(Stdio::piped()).stdin(Stdio::null());
    let mut child = cmd.spawn().map_err(|e| format!("Nem sikerült elindítani: {e}"))?;
    let (tx, rx) = mpsc::channel::<String>();
    let out = child.stdout.take().unwrap();
    let err = child.stderr.take().unwrap();
    let tx2 = tx.clone();
    let t1 = std::thread::spawn(move || {
        for line in BufReader::new(out).lines().map_while(Result::ok) {
            let _ = tx.send(line);
        }
    });
    let t2 = std::thread::spawn(move || {
        for line in BufReader::new(err).lines().map_while(Result::ok) {
            let _ = tx2.send(line);
        }
    });
    let mut tail: Vec<String> = Vec::new();
    for line in rx {
        on_line(&line);
        tail.push(line);
        if tail.len() > 30 {
            tail.remove(0);
        }
    }
    let _ = (t1.join(), t2.join());
    let status = child.wait().map_err(|e| e.to_string())?;
    if status.success() { Ok(()) } else { Err(tail.join("\n")) }
}

fn copy_dir(src: &Path, dst: &Path) -> std::io::Result<()> {
    std::fs::create_dir_all(dst)?;
    for entry in std::fs::read_dir(src)? {
        let entry = entry?;
        let name = entry.file_name();
        if name == "__pycache__" || name.to_string_lossy().ends_with(".egg-info") {
            continue;
        }
        let target = dst.join(&name);
        if entry.file_type()?.is_dir() {
            copy_dir(&entry.path(), &target)?;
        } else {
            std::fs::copy(entry.path(), target)?;
        }
    }
    Ok(())
}

fn install(app: &AppHandle, full: bool) -> Result<(), String> {
    let env = paths::env_dir();
    std::fs::create_dir_all(&env).map_err(|e| format!("Nem hozható létre: {} ({e})", env.display()))?;
    let uv = paths::uv();
    if !uv.exists() {
        return Err(format!("A telepítő hiányos: nem található a uv ({})", uv.display()));
    }
    let python = paths::venv_python();
    let mut info = read_env().unwrap_or_default();
    let full = full || !python.exists() || info.schema != SCHEMA;

    // 1. Python
    if full {
        report(app, "python", "running", Some("Python letöltése…".into()), None);
        // a half-finished earlier attempt must not confuse uv: start the private Python from scratch
        for dir in ["python", "venv"] {
            let _ = std::fs::remove_dir_all(env.join(dir));
        }
        let mut cmd = paths::python_command(app, &uv);
        // --no-bin: keep python3.12.exe out of the user's ~/.local/bin; only the app uses this Python
        cmd.args(["python", "install", "3.12", "--no-bin"]);
        run(cmd, |l| report(app, "python", "log", Some(l.into()), None))?;
        let mut cmd = paths::python_command(app, &uv);
        cmd.arg("venv").arg(env.join("venv"))
            .args(["--python", "3.12", "--managed-python", "--clear"]);
        run(cmd, |l| report(app, "python", "log", Some(l.into()), None))?;
        report(app, "python", "done", None, None);
    }

    // 2. Engine (copied out of the app bundle first: building writes into the source folder,
    //    and the bundle may be read-only)
    report(app, "packages", "running", Some("A motor telepítése…".into()), None);
    let src = env.join("engine-src");
    let _ = std::fs::remove_dir_all(&src);
    copy_dir(&paths::engine_resource(app), &src).map_err(|e| format!("A motor másolása nem sikerült: {e}"))?;
    let mut cmd = paths::python_command(app, &uv);
    // --reinstall-package: the engine's own version number rarely changes, so without it uv
    // may keep the old engine files. Third-party dependencies stay cached.
    cmd.args(["pip", "install", "--reinstall-package", ENGINE_PACKAGE, "--refresh-package", ENGINE_PACKAGE, "--python"])
        .arg(&python).arg(&src);
    run(cmd, |l| report(app, "packages", "log", Some(l.into()), None))?;
    report(app, "packages", "done", None, None);

    // 3. Self-test
    report(app, "test", "running", Some("Ellenőrzés…".into()), None);
    let mut cmd = paths::python_command(app, &python);
    cmd.args(["-m", "mi_engine.selftest"]);
    let mut result: Option<Value> = None;
    let outcome = run(cmd, |l| match serde_json::from_str::<Value>(l) {
        Ok(v) if v["type"] == "result" => result = Some(v),
        _ => report(app, "test", "log", Some(l.into()), None),
    });
    match result {
        Some(v) if v["ok"] == true => {}
        Some(v) => return Err(format!("Az ellenőrzés nem sikerült:\n{}", v["error"].as_str().unwrap_or(""))),
        None => return Err(outcome.err().unwrap_or_else(|| "Az ellenőrzés nem sikerült".into())),
    }
    report(app, "test", "done", None, None);

    info.schema = SCHEMA;
    info.app_version = app.package_info().version.to_string();
    let json = serde_json::to_string_pretty(&info).unwrap_or_default();
    std::fs::write(paths::env_file(), json).map_err(|e| e.to_string())?;
    Ok(())
}

/// `full`: reinstall everything (repair); otherwise only what is missing or outdated.
#[tauri::command]
pub async fn env_install(app: AppHandle, full: bool) -> Result<(), String> {
    // one install at a time (a reloaded window could otherwise start a second one into the same folder)
    if INSTALLING.swap(true, Ordering::SeqCst) {
        return Err("Már fut egy telepítés; várd meg, amíg befejeződik.".into());
    }
    let handle = app.clone();
    let result = tauri::async_runtime::spawn_blocking(move || install(&handle, full))
        .await
        .map_err(|e| e.to_string())
        .and_then(|r| r);
    INSTALLING.store(false, Ordering::SeqCst);
    result.inspect_err(|e| report(&app, "error", "error", Some(e.clone()), None))
}

static INSTALLING: AtomicBool = AtomicBool::new(false);

/// Deletes the whole private environment. The user's documents are kept.
#[tauri::command]
pub async fn env_remove(state: tauri::State<'_, crate::agent::AgentProc>) -> Result<(), String> {
    state.stop();
    let dir = paths::env_dir();
    tauri::async_runtime::spawn_blocking(move || std::fs::remove_dir_all(dir))
        .await
        .map_err(|e| e.to_string())?
        .or_else(|e| if e.kind() == std::io::ErrorKind::NotFound { Ok(()) } else { Err(e.to_string()) })
}
