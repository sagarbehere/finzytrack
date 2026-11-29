//! The Finzytrack desktop shell (ADR-0007). An empty window over the frontend bundle, `--smoke-test` for packaged
//! builds (`smoke`), and one shell per user account (`instance`, S0176); the sidecar and updater arrive with their
//! slices.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod instance;
mod smoke;

fn main() {
    // Tauri's rule for this plugin: registered first, so a second launch exits before it builds anything else.
    let builder = tauri::Builder::default().plugin(instance::plugin());
    let builder = if std::env::args().skip(1).any(|a| a == smoke::FLAG) {
        smoke::attach(builder)
    } else {
        builder
    };
    builder
        .run(tauri::generate_context!())
        .expect("the Tauri runtime failed to start");
}
