//! Private launcher. Compile twice to keep the GUI free of a console
//! while preserving stdout, stderr and the exit status in the CLI.
#![cfg_attr(not(console), windows_subsystem = "windows")]
use std::env;
use std::io;
use std::os::windows::process::CommandExt;
use std::process::Command;

#[cfg(not(console))]
#[link(name = "user32")]
extern "system" {
    fn MessageBoxW(
        owner: *mut std::ffi::c_void,
        text: *const u16,
        title: *const u16,
        flags: u32,
    ) -> i32;
}

fn error(message: &str) {
    #[cfg(console)]
    eprintln!("{message}");
    #[cfg(not(console))]
    {
        let title: Vec<_> = "Lanterne\0".encode_utf16().collect();
        let text: Vec<_> = message.encode_utf16().chain(Some(0)).collect();
        // SAFETY: both buffers are valid NUL-terminated UTF-16 until return.
        unsafe {
            MessageBoxW(std::ptr::null_mut(), text.as_ptr(), title.as_ptr(), 0x10);
        }
    }
}

fn start() -> io::Result<i32> {
    let exe = env::current_exe()?;
    let base = exe.parent().ok_or(io::ErrorKind::NotFound)?;
    let app = base.join("tools").join("desktop_launcher.py");
    let runtime = base.join("runtime");
    if !runtime.join("python314._pth").is_file() || !app.is_file() {
        return Err(io::ErrorKind::NotFound.into());
    }
    let mut child = Command::new(runtime.join("python.exe"));
    child.args(["-I", "-S", "-B", "-X", "utf8"]).arg(app);
    for key in [
        "TCL_LIBRARY",
        "TCLLIBPATH",
        "TCL_PACKAGE_PATH",
        "TCL_TM_PATH",
        "TK_LIBRARY",
        "PYTHONHOME",
        "PYTHONPATH",
    ] {
        child.env_remove(key);
    }
    child.args(env::args_os().skip(1));
    if !cfg!(console) {
        child.creation_flags(0x08000000);
    }
    Ok(child.status()?.code().unwrap_or(1))
}

fn main() {
    let code = match start() {
        Ok(value) => {
            if value != 0 && !cfg!(console) && !env::args_os().any(|arg| arg == "--diagnostic") {
                error("Le pupitre a quitté avec une erreur. Lancez Lanterne-CLI.exe --diagnostic --json pour vérifier le poste.");
            }
            value
        }
        Err(_) => {
            error("Démarrage impossible. Vérifiez que le dossier Lanterne est complet et le runtime Visual C++ x64 disponible.");
            1
        }
    };
    std::process::exit(code)
}
