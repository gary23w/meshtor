//! Exercise the real CLI with synthetic input. No test bootstraps Tor or calls a proxy.

use std::io::Write;
use std::process::{Command, Stdio};

fn run(args: &[&str], input: &str, status: i32) -> String {
    let mut child = Command::new(env!("CARGO_BIN_EXE_meshtor"))
        .args(args)
        .env("MESHTOR_DIAG", "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(input.as_bytes())
        .unwrap();
    let output = child.wait_with_output().unwrap();
    assert_eq!(output.status.code(), Some(status));
    let mut text = String::from_utf8(output.stdout).unwrap();
    text.push_str(&String::from_utf8(output.stderr).unwrap());
    text
}

#[test]
fn invalid_invites_and_missing_passwords_do_not_echo_input() {
    let password = meshtor::generate_password();
    let input = format!("private-invalid-id\r\n{password}\r\n");
    let args = ["connect", "-", "-", "--socks", "127.0.0.1:1"];
    let output = run(&args, &input, 1);
    assert!(output.contains(".onion"));
    assert!(!output.contains(&password) && !output.contains("private-invalid-id"));
    let output = run(&args, "private-invalid-id\n", 2);
    assert!(output.contains("network password"));
}

#[cfg(feature = "tor")]
#[test]
fn redirected_output_and_diagnostics_hide_rotation_secrets() {
    let seed = meshtor::rotate::generate_seed();
    let id = meshtor::rotate::encode_token(&seed);
    let output = run(
        &["serve", "--network", "-", "--show-address"],
        &format!("{id}\n"),
        0,
    );
    assert!(output.contains(".onion"));
    assert!(!output.contains(&id) && !output.contains("psk="));
    let output = run(&["serve", "--rotate", "--show-address"], "", 0);
    assert!(output.contains("[hidden]") && !output.contains("mtn1"));
    let output = run(
        &["serve", "--rotate", "--show-address", "--show-secrets"],
        "",
        0,
    );
    assert!(output.contains("mtn1") && !output.contains("psk="));
}

#[cfg(feature = "tor")]
#[test]
fn room_listing_is_private_by_default_and_refuses_rotating_ids_before_bootstrap() {
    let output = run(&["room", "--print-config"], "", 0);
    assert!(output
        .lines()
        .any(|l| l.contains("listed-password") && l.contains("= off")));
    let output = run(&["room", "--rotate", "--publish", "example"], "", 2);
    assert!(output.contains("seed") && !output.contains("mtn1"));
}
