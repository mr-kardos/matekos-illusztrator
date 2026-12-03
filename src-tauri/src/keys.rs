//! The Anthropic API key, kept in the OS keychain – never in a plain file.

// Change per app: the keychain entry is "<SERVICE> / <USER>" (keep SERVICE = the app identifier).
const SERVICE: &str = "hu.matekos.illusztrator";
const USER: &str = "anthropic-api-key";

fn entry() -> Result<keyring::Entry, String> {
    keyring::Entry::new(SERVICE, USER).map_err(|e| e.to_string())
}

/// Keychain first; the ANTHROPIC_API_KEY variable is a fallback for development builds only. An installed app
/// never takes it: many computers have one for other programs (Claude Code…), and then a revoked code could not
/// be replaced (the app found "a key" and never showed the sign-in window).
pub fn get_key() -> Option<String> {
    let stored = entry().ok().and_then(|e| e.get_password().ok()).filter(|k| !k.is_empty());
    if cfg!(debug_assertions) {
        stored.or_else(|| std::env::var("ANTHROPIC_API_KEY").ok().filter(|k| !k.is_empty()))
    } else {
        stored
    }
}

#[tauri::command]
pub fn set_api_key(key: String) -> Result<(), String> {
    entry()?.set_password(key.trim()).map_err(|e| e.to_string())
}

#[tauri::command]
pub fn has_api_key() -> bool {
    get_key().is_some()
}

/// Invite codes for the shared-key proxy (proxy/) start with this; anything else is an Anthropic key.
// Must match CODE_PREFIX in proxy/src/index.js and admin.mjs, and INVITE_PREFIX in src/main.js.
pub const INVITE_PREFIX: &str = "mi_";

/// "invite", "own" or "none" – the window shows the right labels without seeing the secret.
#[tauri::command]
pub fn key_kind() -> &'static str {
    match get_key() {
        Some(k) if k.starts_with(INVITE_PREFIX) => "invite",
        Some(_) => "own",
        None => "none",
    }
}

/// The stored invite code (for the budget readout in Settings). Never returns a real API key.
#[tauri::command]
pub fn get_invite_code() -> Option<String> {
    get_key().filter(|k| k.starts_with(INVITE_PREFIX))
}

#[tauri::command]
pub fn delete_api_key() -> Result<(), String> {
    match entry()?.delete_credential() {
        Ok(()) | Err(keyring::Error::NoEntry) => Ok(()),
        Err(e) => Err(e.to_string()),
    }
}
