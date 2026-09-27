/// Per-session secret shared with the backend. The backend rejects requests
/// without it, so other programs and web pages can't use the local API.
struct ApiToken(String);

fn generate_api_token() -> String {
    let mut bytes = [0u8; 32];
    getrandom::getrandom(&mut bytes).expect("failed to generate API token");
    bytes.iter().map(|b| format!("{:02x}", b)).collect()
}

#[tauri::command]
fn get_api_token(token: tauri::State<ApiToken>) -> String {
    token.0.clone()
}

const DATA_DIR_NAME: &str = "AuditArkData";
// Before the rebrand the app id was com.receiptprocessor.app.
const LEGACY_APP_DIR: &str = "com.receiptprocessor.app";
const LEGACY_DATA_DIR_NAME: &str = "ReceiptProcessorData";

/// Returns the data folder, moving data from the pre-rebrand location on first run.
/// If the move fails, keeps using the old folder so no data ever goes missing.
fn resolve_data_dir(app_local: &std::path::Path) -> std::path::PathBuf {
    let data_dir = app_local.join(DATA_DIR_NAME);
    if data_dir.exists() {
        return data_dir;
    }
    let legacy = match app_local.parent() {
        Some(parent) => parent.join(LEGACY_APP_DIR).join(LEGACY_DATA_DIR_NAME),
        None => return data_dir,
    };
    if !legacy.exists() {
        return data_dir;
    }
    let _ = std::fs::create_dir_all(app_local);
    match std::fs::rename(&legacy, &data_dir) {
        Ok(()) => data_dir,
        Err(e) => {
            eprintln!("Could not move legacy data folder {:?}: {} (using it in place)", legacy, e);
            legacy
        }
    }
}

fn unix_time() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

fn spawn_log_reader<R: std::io::Read + Send + 'static>(
    pipe: R,
    log: Option<std::sync::Arc<std::sync::Mutex<std::fs::File>>>,
) {
    use std::io::{BufRead, BufReader, Write};
    std::thread::spawn(move || {
        for line in BufReader::new(pipe).lines().map_while(Result::ok) {
            eprintln!("[backend] {}", line);
            if let Some(log) = &log {
                if let Ok(mut f) = log.lock() {
                    let _ = writeln!(f, "{}", line);
                }
            }
        }
    });
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let api_token = generate_api_token();

    tauri::Builder::default()
        .manage(ApiToken(api_token.clone()))
        .invoke_handler(tauri::generate_handler![get_api_token])
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .setup(move |app| {
            if cfg!(debug_assertions) {
                app.handle().plugin(
                    tauri_plugin_log::Builder::default()
                        .level(log::LevelFilter::Info)
                        .build(),
                )?;
            }

            // ── Resolve backend exe path ──
            use tauri::Manager;
            use std::process::{Command, Stdio};
            use std::sync::Mutex;
            use std::io::Write;

            let resource_dir = app
                .path()
                .resource_dir()
                .expect("failed to resolve resource dir");

            // Tauri encodes ../../ as _up_/_up_/ in bundled resources
            #[cfg(windows)]
            let backend_exe = resource_dir.join("_up_").join("_up_").join("backend").join("dist").join("backend").join("backend.exe");
            #[cfg(not(windows))]
            let backend_exe = resource_dir.join("_up_").join("_up_").join("backend").join("dist").join("backend").join("backend");

            // ── User data folder (%LOCALAPPDATA%\com.auditark.app\AuditArkData) ──
            let app_local = app
                .path()
                .app_local_data_dir()
                .expect("failed to resolve app local data dir");
            let data_dir = resolve_data_dir(&app_local);
            std::fs::create_dir_all(&data_dir).ok();

            // ── Log file for backend output ──
            let log_dir = app_local.join("logs");
            std::fs::create_dir_all(&log_dir).ok();
            let log_file = log_dir.join("backend.log");

            if backend_exe.exists() {
                let mut cmd = Command::new(&backend_exe);
                cmd.env("RPP_DATA_DIR", data_dir.to_str().unwrap_or(""))
                   .env("RPP_PORT", "8741")
                   .env("RPP_API_TOKEN", &api_token)
                   .stdout(Stdio::piped())
                   .stderr(Stdio::piped());

                // Hide the console window in release builds on Windows
                #[cfg(windows)]
                {
                    use std::os::windows::process::CommandExt;
                    const CREATE_NO_WINDOW: u32 = 0x08000000;
                    if !cfg!(debug_assertions) {
                        cmd.creation_flags(CREATE_NO_WINDOW);
                    }
                }

                match cmd.spawn() {
                    Ok(mut child) => {
                        // Stream backend stdout + stderr into the log file as they arrive.
                        // Both pipes must be drained, or the backend blocks once a pipe fills.
                        // Keep one previous log once the current one passes 5 MB.
                        if std::fs::metadata(&log_file).map(|m| m.len() > 5 * 1024 * 1024).unwrap_or(false) {
                            let _ = std::fs::rename(&log_file, log_dir.join("backend.old.log"));
                        }
                        let log = std::fs::OpenOptions::new()
                            .create(true)
                            .append(true)
                            .open(&log_file)
                            .ok()
                            .map(|f| std::sync::Arc::new(Mutex::new(f)));
                        if let Some(log) = &log {
                            if let Ok(mut f) = log.lock() {
                                let _ = writeln!(f, "\n===== AuditArk backend started (unix time {}) =====", unix_time());
                            }
                        }
                        if let Some(stdout) = child.stdout.take() {
                            spawn_log_reader(stdout, log.clone());
                        }
                        if let Some(stderr) = child.stderr.take() {
                            spawn_log_reader(stderr, log.clone());
                        }

                        struct BackendProcess(Mutex<std::process::Child>);
                        impl Drop for BackendProcess {
                            fn drop(&mut self) {
                                if let Ok(mut c) = self.0.lock() {
                                    let _ = c.kill();
                                    let _ = c.wait();
                                }
                            }
                        }

                        app.manage(BackendProcess(Mutex::new(child)));
                    }
                    Err(e) => {
                        let msg = format!("Failed to start backend: {}\nPath: {:?}", e, backend_exe);
                        eprintln!("{}", msg);
                        let _ = std::fs::write(&log_file, &msg);
                    }
                }
            } else {
                let msg = format!(
                    "Backend not found at {:?} — running in dev mode (start backend manually)",
                    backend_exe
                );
                eprintln!("{}", msg);
                let _ = std::fs::write(&log_file, &msg);
            }

            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
