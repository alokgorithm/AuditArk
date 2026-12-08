/// Per-session secret shared with the backend. The backend rejects requests
/// without it, so other programs and web pages can't use the local API.
struct ApiToken(String);

#[derive(Clone, serde::Serialize)]
struct ApiConfigSnapshot {
    token: String,
    port: u16,
    packaged: bool,
    spawn_error: Option<String>,
}

struct ApiConfigState(std::sync::Mutex<ApiConfigSnapshot>);

#[tauri::command]
fn get_api_config(state: tauri::State<ApiConfigState>) -> ApiConfigSnapshot {
    state.0.lock().map(|g| g.clone()).unwrap_or_else(|_| ApiConfigSnapshot {
        token: String::new(),
        port: 8741,
        packaged: false,
        spawn_error: Some("Failed to read desktop API configuration".to_string()),
    })
}

fn pick_free_port() -> u16 {
    std::net::TcpListener::bind("127.0.0.1:0")
        .and_then(|listener| listener.local_addr())
        .map(|addr| addr.port())
        .unwrap_or(8741)
}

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

/// The spawned backend. Killed explicitly on app exit (Tauri does not reliably
/// drop managed state when the process exits), and also tied to a Windows Job
/// Object so the OS kills it even if this app crashes or is force-closed.
struct BackendProcess(std::sync::Mutex<Option<std::process::Child>>);

impl BackendProcess {
    fn kill(&self) {
        if let Ok(mut guard) = self.0.lock() {
            if let Some(mut child) = guard.take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

impl Drop for BackendProcess {
    fn drop(&mut self) {
        self.kill();
    }
}

/// Put the child in a job object that kills it when our last handle to the
/// job closes, i.e. when this process ends for any reason. The job handle is
/// intentionally never closed by us.
#[cfg(windows)]
fn bind_child_to_app_lifetime(child: &std::process::Child) -> Result<(), String> {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };
    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if job.is_null() {
            return Err(format!("CreateJobObjectW failed: {}", std::io::Error::last_os_error()));
        }
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const core::ffi::c_void,
            std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        ) == 0
        {
            return Err(format!("SetInformationJobObject failed: {}", std::io::Error::last_os_error()));
        }
        if AssignProcessToJobObject(job, child.as_raw_handle() as _) == 0 {
            return Err(format!("AssignProcessToJobObject failed: {}", std::io::Error::last_os_error()));
        }
    }
    Ok(())
}

#[cfg(not(windows))]
fn bind_child_to_app_lifetime(_child: &std::process::Child) -> Result<(), String> {
    Ok(()) // the backend's own parent-PID watchdog covers other platforms
}

struct LogDir(std::sync::Mutex<Option<std::path::PathBuf>>);

/// Open the folder holding backend.log, for the "engine problem" screens.
#[tauri::command]
fn open_logs_dir(state: tauri::State<LogDir>) -> Result<String, String> {
    let dir = state
        .0
        .lock()
        .map_err(|_| "log dir lock poisoned".to_string())?
        .clone()
        .ok_or_else(|| "Log folder is not known yet".to_string())?;
    #[cfg(windows)]
    let opener = "explorer";
    #[cfg(target_os = "macos")]
    let opener = "open";
    #[cfg(all(unix, not(target_os = "macos")))]
    let opener = "xdg-open";
    std::process::Command::new(opener)
        .arg(&dir)
        .spawn()
        .map_err(|e| format!("Could not open {:?}: {}", dir, e))?;
    Ok(dir.to_string_lossy().into_owned())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let api_token = generate_api_token();
    let api_config = ApiConfigState(std::sync::Mutex::new(ApiConfigSnapshot {
        token: api_token.clone(),
        port: 8741,
        packaged: false,
        spawn_error: None,
    }));

    tauri::Builder::default()
        .manage(ApiToken(api_token.clone()))
        .manage(api_config)
        .manage(LogDir(std::sync::Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![get_api_token, get_api_config, open_logs_dir])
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
            if let Ok(mut d) = app.state::<LogDir>().0.lock() {
                *d = Some(log_dir.clone());
            }

            if backend_exe.exists() {
                // Allocate a free ephemeral loopback port so stale backend processes or
                // dev servers on 8741 cannot hijack the packaged desktop session.
                let port = pick_free_port();
                if let Ok(mut cfg) = app.state::<ApiConfigState>().0.lock() {
                    cfg.port = port;
                    cfg.packaged = true;
                }

                let mut cmd = Command::new(&backend_exe);
                cmd.env("RPP_DATA_DIR", data_dir.to_str().unwrap_or(""))
                   .env("RPP_PORT", port.to_string())
                   .env("RPP_API_TOKEN", &api_token)
                   // Lets the backend exit on its own if this app dies.
                   .env("RPP_PARENT_PID", std::process::id().to_string())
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
                                let _ = writeln!(f, "\n===== AuditArk backend started on port {} (unix time {}) =====", port, unix_time());
                            }
                        }
                        if let Some(stdout) = child.stdout.take() {
                            spawn_log_reader(stdout, log.clone());
                        }
                        if let Some(stderr) = child.stderr.take() {
                            spawn_log_reader(stderr, log.clone());
                        }

                        if let Err(e) = bind_child_to_app_lifetime(&child) {
                            // Not fatal: exit handler + backend watchdog still apply.
                            eprintln!("Could not bind backend to app lifetime: {}", e);
                            if let Some(log) = &log {
                                if let Ok(mut f) = log.lock() {
                                    let _ = writeln!(f, "WARN: {}", e);
                                }
                            }
                        }

                        app.manage(BackendProcess(Mutex::new(Some(child))));
                    }
                    Err(e) => {
                        let msg = format!("Failed to start backend: {}\nPath: {:?}", e, backend_exe);
                        eprintln!("{}", msg);
                        let _ = std::fs::write(&log_file, &msg);
                        if let Ok(mut cfg) = app.state::<ApiConfigState>().0.lock() {
                            cfg.spawn_error = Some(msg);
                        }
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
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app, event| {
            // Stop the backend when the app exits, so it can't linger on and
            // serve the next session with a stale token.
            if let tauri::RunEvent::Exit = event {
                use tauri::Manager;
                if let Some(backend) = app.try_state::<BackendProcess>() {
                    backend.kill();
                }
            }
        });
}
