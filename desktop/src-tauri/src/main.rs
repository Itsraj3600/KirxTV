#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use tauri::WebviewWindow;

/// Enforces Windows anti-capture protection (WDA_EXCLUDEFROMCAPTURE = 0x00000011)
/// so screenshots, Snipping Tool, OBS, and Discord screen-share capture pure black
/// while the KirxTV video player is open.
#[tauri::command]
fn set_capture_protection(window: WebviewWindow, enabled: bool) -> Result<bool, String> {
    #[cfg(target_os = "windows")]
    {
        use windows_sys::Win32::UI::WindowsAndMessaging::{
            SetWindowDisplayAffinity, WDA_EXCLUDEFROMCAPTURE, WDA_NONE,
        };
        let hwnd = window.hwnd().map_err(|e| e.to_string())?;
        let affinity = if enabled {
            WDA_EXCLUDEFROMCAPTURE
        } else {
            WDA_NONE
        };
        let ok = unsafe { SetWindowDisplayAffinity(hwnd.0 as _, affinity) };
        if ok == 0 {
            return Err("SetWindowDisplayAffinity failed".to_string());
        }
        return Ok(enabled);
    }

    #[cfg(not(target_os = "windows"))]
    {
        let _ = window;
        Ok(enabled)
    }
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![set_capture_protection])
        .run(tauri::generate_context!())
        .expect("error while running KirxTV Desktop");
}
