//! One shell per user account (S0176, BL-0100; ADR-0062 decision 3; ARCHITECTURE.md §5 "Plugins").
//!
//! Tauri's single-instance plugin keys on the app identifier: a second desktop launch finds the running shell, hands
//! it its arguments and working folder, and exits; the running shell then brings its window to the front.
//! The forwarded arguments are not read: the shell opens no file and takes no `--app-root` yet, so there is no path to
//! open and no other data folder to report (BL-0335 adds both, with "Finzytrack is already running with another data
//! folder."). The API process has its own guard, the app-instance lock (`app.platform.adapters.instance_lock`).
//!
//! **Limits** (the plugin's, 2.5.5): on macOS the channel is a Unix socket at a fixed path in `/tmp`, made with the
//! process's default permissions; another local account that made a socket there first could keep the app from
//! starting (the launch would hand it its arguments and exit). On Linux it is a D-Bus name on the session bus, on
//! Windows a named mutex and a window message. A hostile second account on the same machine is not defended
//! against here; nothing in the forward reads or writes user data.

use tauri::plugin::TauriPlugin;
use tauri::{AppHandle, Manager, Runtime};

/// The label of the shell's one window (`tauri.conf.json`'s first window, whose label Tauri sets to `main`).
pub const MAIN_WINDOW: &str = "main";

/// The single-instance plugin, whose callback only brings the window to the front.
pub fn plugin<R: Runtime>() -> TauriPlugin<R> {
    tauri_plugin_single_instance::init(|app, _args, _cwd| bring_to_front(app))
}

/// Shows the main window, out of the Dock or taskbar if it was minimized, and gives it the focus. A window that is
/// already gone (the shell closing) is left alone.
fn bring_to_front<R: Runtime>(app: &AppHandle<R>) {
    if let Some(window) = app.get_webview_window(MAIN_WINDOW) {
        // Each step is best effort: a refusal by the window system leaves the window where it was, nothing worse.
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

#[cfg(test)]
mod tests {
    use super::MAIN_WINDOW;

    /// The forward finds the window by its label: the configuration's one window must carry it (Tauri gives the
    /// first configured window the label `main` when the configuration names none).
    #[test]
    fn the_configured_window_is_the_one_the_forward_brings_to_the_front() {
        let config: serde_json::Value = serde_json::from_str(include_str!("../tauri.conf.json"))
            .expect("tauri.conf.json is JSON");
        let windows = config["app"]["windows"]
            .as_array()
            .expect("the configuration lists its windows");
        assert_eq!(windows.len(), 1, "one window, the one the forward shows");
        let label = windows[0]
            .get("label")
            .and_then(serde_json::Value::as_str)
            .unwrap_or("main");
        assert_eq!(label, MAIN_WINDOW);
    }
}
