//! Passive second process. Only framed canonical snapshots enter its stdin.
//! The helper never starts a witness, a command dispatcher or a playback clock.
use lanterne::{
    session::{save, Session},
    storage,
};
use std::{
    io::{self, Read, Write},
    path::Path,
    process::{Child, Command, Stdio},
    sync::mpsc,
    thread,
    time::Duration,
};

const LIMIT: usize = 32 * 1024 * 1024;
pub const FILE: &str = "standby.journal";
const MAGIC: &[u8; 8] = b"LANTSB01";
fn read_u64(r: &mut impl Read) -> io::Result<u64> {
    let mut bytes = [0; 8];
    r.read_exact(&mut bytes)?;
    Ok(u64::from_be_bytes(bytes))
}

fn receive(mut input: impl Read) -> Result<(u64, String), String> {
    let mut magic = [0u8; 8];
    input.read_exact(&mut magic).map_err(|e| e.to_string())?;
    if &magic != MAGIC {
        return Err("signature absente".into());
    }
    let rev = read_u64(&mut input).map_err(|e| e.to_string())?;
    let len = read_u64(&mut input).map_err(|e| e.to_string())?;
    if len > LIMIT as u64 {
        return Err("instantané supérieur à 32 Mio".into());
    }
    let mut body = String::new();
    input
        .take(len + 1)
        .read_to_string(&mut body)
        .map_err(|e| e.to_string())?;
    if body.len() as u64 != len || !body.starts_with("LANTERNE 2 CRC32 ") {
        return Err("taille ou enveloppe de secours invalide".into());
    }
    let plain = storage::unpack(&body)?;
    if Session::decode(&plain)?.encode() != plain {
        return Err("journal non canonique".into());
    }
    Ok((rev, plain))
}

pub fn helper() -> io::Result<()> {
    let result = receive(io::stdin().lock()).and_then(|(rev, plain)| {
        let path = Path::new(FILE);
        save(path, &plain)?;
        if Session::read(path)?.encode() != plain {
            return Err("écart après sauvegarde".into());
        }
        Ok(rev)
    });
    match result {
        Ok(rev) => writeln!(io::stdout(), "SAVED {rev}"),
        Err(e) => writeln!(io::stdout(), "ERR {e}"),
    }
}

fn transfer(child: &mut Child, revision: u64, body: String) -> Result<(), String> {
    let mut stdin = child.stdin.take().ok_or("entrée absente")?;
    let mut stdout = child.stdout.take().ok_or("sortie absente")?;
    let (tx, rx) = mpsc::channel();
    thread::spawn(move || {
        let result = (|| -> io::Result<String> {
            stdin.write_all(MAGIC)?;
            stdin.write_all(&revision.to_be_bytes())?;
            stdin.write_all(&(body.len() as u64).to_be_bytes())?;
            stdin.write_all(body.as_bytes())?;
            drop(stdin);
            let mut reply = String::new();
            stdout.by_ref().take(4096).read_to_string(&mut reply)?;
            Ok(reply)
        })();
        let _ = tx.send(result);
    });
    let reply = rx
        .recv_timeout(Duration::from_secs(8))
        .map_err(|_| "réplique sans réponse")?
        .map_err(|e| e.to_string())?;
    if reply != format!("SAVED {revision}\n") {
        return Err(format!("réplique refusée {}", reply.trim()));
    }
    Ok(())
}

pub fn push(revision: u64, text: &str) -> Result<String, String> {
    let body = storage::pack(text)?;
    if body.len() > LIMIT {
        return Err("instantané supérieur à 32 Mio".into());
    }
    let mut child = Command::new(std::env::current_exe().map_err(|e| e.to_string())?)
        .arg("--passive-snapshot")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .map_err(|e| e.to_string())?;
    let pid = child.id();
    let result = transfer(&mut child, revision, body);
    if result.is_err() {
        let _ = child.kill();
    }
    let status = child.wait().map_err(|e| e.to_string())?;
    result?;
    if !status.success() || Session::read(Path::new(FILE))?.encode() != text {
        return Err("copie de secours non vérifiée".into());
    }
    Ok(format!(
        "REPLICA PUSH revision={revision} worker={pid} verified=true emitter=false"
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn refuse_truncation_trailing_data_and_corruption() {
        let body = storage::pack(&Session::default().encode()).unwrap();
        let mut wire = MAGIC.to_vec();
        wire.extend(18u64.to_be_bytes());
        wire.extend((body.len() as u64).to_be_bytes());
        wire.extend(body.as_bytes());
        assert_eq!(receive(&wire[..]).unwrap().0, 18);
        for i in 0..wire.len() {
            assert!(receive(&wire[..i]).is_err());
        }
        wire.push(0);
        assert!(receive(&wire[..]).is_err());
        wire.pop();
        wire[26] ^= 1;
        assert!(receive(&wire[..]).is_err());
    }
}
