//! 运行结束的通知由 agent 发送。没能开始的运行和意外退出的 agent 发不出来，由这里运行 agent/notice.py 发送。

use std::io::Write;
use std::process::{Command, Stdio};

/// 地址相当于密码，而命令行别的程序也能看到，所以只从标准输入传。返回的原因里没有地址
fn send(mut command: Command, address: &str, title: &str, message: &str) -> Result<(), String> {
    let mut child = command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| e.to_string())?;
    let asked = serde_json::json!({ "address": address, "title": title, "message": message });
    let mut input = child.stdin.take().ok_or("no stdin")?;
    let written = input.write_all(asked.to_string().as_bytes());
    drop(input);
    let output = child.wait_with_output().map_err(|e| e.to_string())?;
    written.map_err(|e| e.to_string())?;
    let why = String::from_utf8_lossy(&output.stdout).trim().to_string();
    match (why.is_empty(), output.status.success()) {
        (true, true) => Ok(()),
        (true, false) => Err(output.status.to_string()),
        (false, _) => Err(why),
    }
}

#[tauri::command(async)]
pub fn send_notice(address: String, title: String, message: String) -> Result<(), String> {
    let command = crate::remote::python(&["-I", "-B", "agent/notice.py"])?;
    send(command, &address, &title, &message)
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;

    fn run(script: &str) -> Result<(), String> {
        let mut command = Command::new("sh");
        command.args(["-c", script]);
        send(command, "https://ntfy.sh/secret", "标题", "原因")
    }

    #[test]
    fn the_script_reads_the_notice_from_stdin_and_prints_why_it_failed() {
        let asked = run("cat").unwrap_err();
        assert_eq!(
            serde_json::from_str::<serde_json::Value>(&asked).unwrap(),
            serde_json::json!({ "address": "https://ntfy.sh/secret", "title": "标题", "message": "原因" })
        );
        assert_eq!(run("cat > /dev/null"), Ok(()));
        assert!(run("cat > /dev/null; exit 3").unwrap_err().contains('3'));
    }
}
