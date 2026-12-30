//! Local operator on Unix. The engine itself holds the inherited show lock.
//! The render thread never reads or writes this socket.
use crate::control::Editor;
use std::{
    fs,
    io::{self, BufRead, BufReader, Read, Write},
    net::Shutdown,
    os::unix::{
        fs::MetadataExt,
        net::{UnixListener, UnixStream},
    },
    path::PathBuf,
    sync::{mpsc::Receiver, Arc, Mutex},
    thread,
    time::Duration,
};

pub struct Endpoint(PathBuf, u64);
impl Drop for Endpoint {
    fn drop(&mut self) {
        if fs::symlink_metadata(&self.0).is_ok_and(|m| m.ino() == self.1) {
            let _ = fs::remove_file(&self.0);
        }
    }
}

type Client = Arc<Mutex<Option<UnixStream>>>;

fn commands(reader: UnixStream, output: Client, editor: Arc<Mutex<Editor>>) {
    let mut reader = BufReader::new(reader);
    let mut line = String::new();
    loop {
        line.clear();
        if reader.by_ref().take(65537).read_line(&mut line).is_err()
            || line.len() > 65536
            || !line.ends_with('\n')
        {
            break;
        }
        // Match stdin.lines(): framing is not part of the command. Leave
        // every other byte intact for the editor's canonical form checks.
        let payload = line.strip_suffix('\n').unwrap();
        let payload = payload.strip_suffix('\r').unwrap_or(payload);
        let Some(answer) = editor.lock().unwrap().line(payload) else {
            return;
        };
        let mut guard = output.lock().unwrap();
        let Some(writer) = guard.as_mut() else { break };
        if writeln!(writer, "{answer}").is_err() {
            break;
        }
    }
    // End momentary overrides even when the client disappears between press and release.
    editor.lock().unwrap().disconnect();
    if let Some(old) = output.lock().unwrap().take() {
        let _ = old.shutdown(Shutdown::Both);
    }
}

pub fn start(uid: &str, editor: Editor, frames: Receiver<String>) -> io::Result<Endpoint> {
    let uid = uid
        .parse::<u32>()
        .map_err(|_| io::Error::other("utilisateur invalide"))?;
    let dir = PathBuf::from(format!("/tmp/lanterne-{uid}"));
    let meta = fs::symlink_metadata(&dir)?;
    if !meta.is_dir() || meta.uid() != uid || meta.mode() & 0o777 != 0o700 {
        return Err(io::Error::other("répertoire de session non privé"));
    }
    let show = fs::metadata(".")?;
    let path = dir.join(format!("{:x}-{:x}.sock", show.dev(), show.ino()));
    let socket = UnixListener::bind(&path)?;
    let endpoint = Endpoint(path.clone(), fs::symlink_metadata(path)?.ino());
    let peer: Client = Arc::default();
    let output = peer.clone();
    thread::spawn(move || {
        for frame in frames {
            // Skip display updates if a command is writing its response.
            if let Ok(mut client) = output.try_lock() {
                if let Some(writer) = client.as_mut() {
                    if writeln!(writer, "{frame}").is_err() {
                        let _ = writer.shutdown(Shutdown::Both);
                    }
                }
            }
        }
    });
    let editor = Arc::new(Mutex::new(editor));
    thread::spawn(move || {
        for accepted in socket.incoming() {
            let Ok(mut writer) = accepted else {
                thread::sleep(Duration::from_millis(25));
                continue;
            };
            if writer
                .set_write_timeout(Some(Duration::from_millis(250)))
                .is_err()
            {
                continue;
            }
            let mut client = peer.lock().unwrap();
            if client.is_some() {
                let _ = writeln!(writer, "Ce spectacle est déjà piloté ou en cours d’arrêt.");
                continue;
            }
            let Ok(reader) = writer.try_clone() else {
                continue;
            };
            if writeln!(writer, "LANTERNE/1 {}", std::process::id()).is_err() {
                continue;
            }
            *client = Some(writer);
            let (target, shared) = (peer.clone(), editor.clone());
            thread::spawn(move || commands(reader, target, shared));
        }
    });
    Ok(endpoint)
}

#[cfg(test)]
#[test]
fn ports_read_only_forwards_the_two_legacy_queries_in_a_shared_session() {
    use crate::control::{Ports, Request};
    use std::sync::mpsc;

    let (send, requests) = mpsc::sync_channel(8);
    let clock = crate::cadence::Pacer::new();
    let (bridge, _outlet) = crate::bridge::start();
    let (midi, _listener) = crate::midi_hub::start();
    let (network, _ports) = crate::net_dmx::start();
    let (sockets, _channels) = crate::telemetry::start();
    let editor = Editor::new(
        send,
        clock.wake(),
        Default::default(),
        Default::default(),
        Ports {
            bridge,
            midi,
            network,
            sockets,
        },
    );
    // No endpoint file or hardware. Feed the same reader and writer as
    // --local-session, simulating only the other end of the render queue.
    let (mut client, server) = UnixStream::pair().unwrap();
    client
        .set_read_timeout(Some(Duration::from_secs(4)))
        .unwrap();
    let output = Arc::new(Mutex::new(Some(server.try_clone().unwrap())));
    let task = thread::spawn(move || commands(server, output, Arc::new(Mutex::new(editor))));
    client
        .write_all(
            concat!(
                "OUTPUT STATUS 7300000000000000001\nUSB STATUS 7 OFF\nUSB STATUS 8\n",
                "PATCHEDIT 99 53 FIXDELETE 1\nPATCHEDIT 99 54 LIBMODE 1\r\n",
                "PATCHEDIT 99 55 FIXDELETE 1 \nQUIT\n"
            )
            .as_bytes(),
        )
        .unwrap();
    for (query, result) in [
        ("OUTPUT", "OUTPUT artnet=local sacn=OFF"),
        ("USB STATUS", "USB STATUS mode=NONE armed=false"),
        ("QUIT", "QUIT"),
    ] {
        let (request, response) = requests.recv_timeout(Duration::from_secs(4)).unwrap();
        match request {
            Request::Line(text) => assert_eq!(text, query),
            Request::Quit => assert_eq!(query, "QUIT"),
            _ => panic!("unexpected render request"),
        }
        response.send((Ok(result.to_owned()), None)).unwrap();
    }
    let mut replies = String::new();
    client.read_to_string(&mut replies).unwrap();
    task.join().unwrap();
    assert_eq!(
        replies,
        concat!(
            "OK OUTPUT STATUS #7300000000000000001 artnet=local sacn=OFF\n",
            "ERR USB STATUS #7 argument inattendu\n",
            "OK USB STATUS #8 mode=NONE armed=false\n",
            "ERR PATCHEDIT #53 requête incorrecte ou révision périmée, relire le patch\n",
            "ERR PATCHEDIT #54 requête incorrecte ou révision périmée, relire le patch\n",
            "ERR PATCHEDIT #55 requête non canonique\n"
        )
    );
}
