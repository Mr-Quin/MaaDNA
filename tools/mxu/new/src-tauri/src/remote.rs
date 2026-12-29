//! 连到别的电脑的事都由 src/remote/client.py 做，这里只负责运行它、转达请求。
//! 它的输入管道关闭后，它会断开连接并退出。MXU 退出时管道也会关闭。

use std::io::{BufRead, BufReader, Write};
use std::path::Path;
use std::process::{Child, ChildStdout, Command, Stdio};
use std::sync::Mutex;

use serde_json::{json, Value};

struct Client {
    child: Child,
    output: BufReader<ChildStdout>,
}

/// 在 MaaDNA 的文件夹里运行自带的 Python
pub fn python(args: &[&str]) -> Result<Command, String> {
    let folder = crate::commands::utils::get_exe_directory()?;
    let python = if cfg!(windows) {
        "python/python.exe"
    } else {
        "python/bin/python3"
    };
    let mut command = Command::new(folder.join(python));
    command.args(args).current_dir(&folder);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    Ok(command)
}

impl Client {
    fn start() -> Result<Self, String> {
        let mut child = python(&["-B", "-m", "src.remote.client"])?
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|e| e.to_string())?;
        let output = child.stdout.take().ok_or("no stdout")?;
        Ok(Self {
            child,
            output: BufReader::new(output),
        })
    }

    fn ask(&mut self, line: &str) -> Result<Value, String> {
        let input = self.child.stdin.as_mut().ok_or("no stdin")?;
        writeln!(input, "{line}").map_err(|e| e.to_string())?;
        let mut said = String::new();
        self.output
            .read_line(&mut said)
            .map_err(|e| e.to_string())?;
        serde_json::from_str(&said).map_err(|e| e.to_string())
    }
}

static CLIENT: Mutex<Option<Client>> = Mutex::new(None);

/// 有没有添加过远程电脑。没有时不用启动客户端
fn any_saved() -> bool {
    let home = if cfg!(windows) { "USERPROFILE" } else { "HOME" };
    std::env::var_os(home).is_none_or(|home| {
        Path::new(&home)
            .join(".config/MaaDNA/machines.json")
            .exists()
    })
}

#[tauri::command(async)]
pub fn remote_call(call: String, asked: Value) -> Result<Value, String> {
    let mut client = CLIENT.lock().map_err(|e| e.to_string())?;
    if client.is_none() {
        if call == "state" && !any_saved() {
            return Ok(json!({ "machines": [], "link": { "state": "idle", "name": "" } }));
        }
        *client = Some(Client::start()?);
    }
    let line = json!({ "call": call, "asked": asked }).to_string();
    let said = client.as_mut().ok_or("not started")?.ask(&line);
    if said.is_err() {
        // 下次请求时重新启动
        if let Some(mut broken) = client.take() {
            let _ = broken.child.kill();
            let _ = broken.child.wait();
        }
    }
    let mut said = said?;
    match said["error"].as_str() {
        Some(error) => Err(error.to_string()),
        None => Ok(said["ok"].take()),
    }
}

/// 断开连接。改为控制本机后不留着客户端：它运行时，本机的 MaaDNA 不能更新
#[tauri::command(async)]
pub fn remote_close() -> Result<(), String> {
    let closing = CLIENT.lock().map_err(|e| e.to_string())?.take();
    if let Some(mut client) = closing {
        drop(client.child.stdin.take());
        std::thread::spawn(move || client.child.wait());
    }
    Ok(())
}
