#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::Write;
use std::process::Command;
use tauri::{AppHandle, WebviewWindow};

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

/// Downloads the latest Windows NSIS installer to %TEMP%, verifies SHA-256,
/// launches the installer, and exits the running KirxTV Desktop app cleanly.
#[tauri::command]
fn download_and_install_update(
    app: AppHandle,
    url: String,
    expected_sha256: String,
) -> Result<(), String> {
    let resp = reqwest::blocking::get(&url).map_err(|e| format!("Download failed: {e}"))?;
    if !resp.status().is_success() {
        return Err(format!("Download HTTP {}", resp.status()));
    }
    let bytes = resp.bytes().map_err(|e| format!("Read failed: {e}"))?;

    if !expected_sha256.trim().is_empty() {
        let mut hasher = Sha256::new();
        hasher.update(&bytes);
        let actual = hex::encode(hasher.finalize());
        if !actual.eq_ignore_ascii_case(expected_sha256.trim()) {
            return Err("SHA-256 verification failed! Update aborted.".to_string());
        }
    }

    let out_path = std::env::temp_dir().join("KirxTV-Windows-Update-Setup.exe");
    let mut file = File::create(&out_path).map_err(|e| format!("Create temp file failed: {e}"))?;
    file.write_all(&bytes)
        .map_err(|e| format!("Write temp file failed: {e}"))?;
    drop(file);

    Command::new(&out_path)
        .spawn()
        .map_err(|e| format!("Failed to launch installer: {e}"))?;

    app.exit(0);
    Ok(())
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![
            set_capture_protection,
            download_and_install_update
        ])
        .run(tauri::generate_context!())
        .expect("error while running KirxTV Desktop");
}
