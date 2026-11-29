//! One shell per user account (S0176, BL-0100; ADR-0062 decision 3; ARCHITECTURE.md §5 "Plugins").
//!
//! Tauri's single-instance plugin keys on the app identifier: a second desktop launch finds the running shell, hands
//! it its arguments and working folder, and exits; the running shell then brings its window to the front.
//! The forwarded arguments are not read: the shell opens no file and takes no `--app-root` yet, so there is no path to
//! open and no other data folder to report (BL-0335 adds both, with "Finzytrack is already running with another data
//! folder."). The API process has its own guard, the app-instance lock (`app.platform.adapters.instance_lock`).
//!
//! **Limits** (the plugin's, 2.5.5): on macOS the channel is a Unix socket at one fixed path for every account,
//! `/tmp/com_finzytrack_desktop_si.sock`, made with the process's default permissions (mode 0755). So: another
//! account that made a socket there first could keep the app from starting (the launch would hand it its arguments and
//! exit); while another account's Finzytrack runs, this account's connect fails (`EACCES`) and the plugin launches
//! normally, with no forward; and a launch that reaches another account's listener sends it its working folder and
//! arguments. All of these are setups ADR-0062 marks unsupported (another OS account). On Linux the channel is a
//! D-Bus name on the session bus, on Windows a named mutex and a window message. A hostile second account on the same
//! machine is not defended against here; nothing in the forward reads or writes user data.

use tauri::plugin::TauriPlugin;
use tauri::{AppHandle, Manager, Runtime, WebviewWindow};

/// The label of the shell's one window (`tauri.conf.json`'s first window, whose label Tauri sets to `main`).
pub const MAIN_WINDOW: &str = "main";

/// The single-instance plugin, whose callback only brings the window to the front: the forwarded arguments and
/// working folder are dropped.
pub fn plugin<R: Runtime>() -> TauriPlugin<R> {
    tauri_plugin_single_instance::init(|app, _args, _cwd| bring_to_front(app))
}

fn bring_to_front<R: Runtime>(app: &AppHandle<R>) {
    front(app.get_webview_window(MAIN_WINDOW).as_ref());
}

/// The three window calls the forward makes.
trait Front {
    fn unminimize(&self);
    fn show(&self);
    fn set_focus(&self);
}

impl<R: Runtime> Front for WebviewWindow<R> {
    // Each step is best effort: a refusal by the window system leaves the window where it was, nothing worse.
    fn unminimize(&self) {
        let _ = WebviewWindow::unminimize(self);
    }
    fn show(&self) {
        let _ = WebviewWindow::show(self);
    }
    fn set_focus(&self) {
        let _ = WebviewWindow::set_focus(self);
    }
}

/// Shows the main window, out of the Dock or taskbar if it was minimized, and gives it the focus. A window that is
/// already gone (the shell closing) is left alone.
fn front<W: Front>(window: Option<&W>) {
    if let Some(window) = window {
        window.unminimize();
        window.show();
        window.set_focus();
    }
}

#[cfg(test)]
mod tests {
    use super::{front, Front, MAIN_WINDOW};
    use std::cell::RefCell;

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

    #[derive(Default)]
    struct Recorded(RefCell<Vec<&'static str>>);

    impl Front for Recorded {
        fn unminimize(&self) {
            self.0.borrow_mut().push("unminimize");
        }
        fn show(&self) {
            self.0.borrow_mut().push("show");
        }
        fn set_focus(&self) {
            self.0.borrow_mut().push("set_focus");
        }
    }

    #[test]
    fn the_forward_unminimizes_shows_and_focuses_the_window_and_nothing_else() {
        let window = Recorded::default();
        front(Some(&window));
        assert_eq!(*window.0.borrow(), ["unminimize", "show", "set_focus"]);
        front::<Recorded>(None); // the window already gone: nothing to do, no panic
    }

    /// Source-level checks (S0176 verifier F2): the plugin's builder and callback need a running Tauri app, which a
    /// unit test does not have, so these read the source. The callback drops the forwarded arguments and working
    /// folder, and the plugin is registered on the builder before anything else (Tauri's rule for this plugin, so a
    /// second launch exits before `smoke::attach` or the window is built).
    #[test]
    fn the_callback_drops_the_forwarded_arguments() {
        let source = include_str!("instance.rs");
        let code = &source[..source
            .find("#[cfg(test)]")
            .expect("the tests are at the end")];
        let call = "tauri_plugin_single_instance::init(|app, _args, _cwd| bring_to_front(app))";
        assert!(code.contains(call), "the callback passes only the app on");
        assert_eq!(
            code.matches("tauri_plugin_single_instance::init(").count(),
            1
        );
    }

    #[test]
    fn the_plugin_is_registered_first() {
        let main = include_str!("main.rs");
        let builder = main
            .find("tauri::Builder::default()")
            .expect("main builds the app");
        let plugin = main
            .find(".plugin(instance::plugin())")
            .expect("main registers the single-instance plugin");
        let smoke = main
            .find("smoke::attach(builder)")
            .expect("main attaches the smoke test");
        let between = &main[builder..plugin];
        assert_eq!(
            between, "tauri::Builder::default()",
            "nothing comes between the builder and the plugin"
        );
        assert!(plugin < smoke);
        assert_eq!(main.matches(".plugin(").count(), 1, "one plugin today");
    }
}
