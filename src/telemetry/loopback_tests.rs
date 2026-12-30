//! Isolated 127.0.0.1 only. Both sockets stay reserved for the whole
//! exchange. The production socket factory is disabled in all unit tests.
use super::*;
use lanterne::session::Session;
use std::net::Ipv4Addr;

fn ephemeral() -> (UdpSocket, SocketAddrV4) {
    let socket = UdpSocket::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
    socket.set_nonblocking(true).unwrap();
    socket.set_broadcast(false).unwrap();
    let SocketAddr::V4(address) = socket.local_addr().unwrap() else {
        panic!("IPv4 expected")
    };
    assert_eq!(*address.ip(), Ipv4Addr::LOCALHOST);
    assert!(address.port() > 1024 && !matches!(address.port(), 6454 | 5568));
    assert!(!socket.broadcast().unwrap());
    (socket, address)
}

fn armed(protocol: &str, tail: &str) -> (Control, Link, UdpSocket, SocketAddrV4) {
    let (socket, local) = ephemeral();
    let (peer, remote) = ephemeral();
    assert_ne!(local, remote);
    let mut owned = Some(socket);
    let (mut c, link) = pair(Box::new(move |request| {
        assert_eq!(request, local);
        Ok(Box::new(owned.take().expect("reserved local socket")))
    }));
    apply(
        &mut c,
        &format!(
            "SOCKET CONFIG 0 1 {protocol} 42 {}/8:{} {remote}{tail}",
            local.ip(),
            local.port()
        ),
    );
    apply(&mut c, "SOCKET ARM 1 1");
    (c, link, peer, local)
}

fn empty(peer: &UdpSocket) {
    assert_eq!(
        peer.recv_from(&mut [0; 256]).unwrap_err().kind(),
        io::ErrorKind::WouldBlock
    )
}

#[test]
fn ephemeral_osc_controls_real_engine_without_autonomous_feedback_or_journaling() {
    let mut show = Session::default();
    for cmd in [
        "PATCH 1 1 1 DIM",
        "SELECT 1",
        "SET DIM 65535",
        "STORE 1 0",
        "CLEAR",
        "REMOTE BIND 1 42 OSC 2F476F B GO 1:1",
    ] {
        show.execute(cmd, 0).unwrap();
    }
    let saved = show.encode();
    let (mut c, mut link, peer, local) = armed("OSC", "");
    let (wrong, _) = ephemeral();
    empty(&peer);
    let stats = c.slots[0].as_ref().unwrap().stats.clone();
    wrong.send_to(PRESS, local).unwrap();
    until(|| read(&stats.foreign) == 1);
    peer.send_to(b"STOP ALL", local).unwrap();
    peer.send_to(PRESS, local).unwrap();
    let mut got = 0;
    until(|| {
        link.capture(Instant::now(), |s| {
            let Signal::Osc(source, data) = s else {
                panic!("OSC expected")
            };
            show.engine.osc_input(source, data, 50).unwrap();
            got += 1;
            true
        });
        got == 1
    });
    assert_eq!(read(&stats.invalid), 1);
    assert_eq!(show.engine.take_launch(), Some((1, 1)));
    assert_eq!(show.engine.frames(50)[&1][0], 255);
    assert!(show
        .execute("REMOTE STATE 1", 51)
        .unwrap()
        .contains("held=1"));
    empty(&peer);
    let feedback = show.execute("REMOTE FEEDBACK 1", 51).unwrap();
    let hex = feedback.strip_prefix("REMOTE RETURN 42 OSC ").unwrap();
    assert_eq!(hex, PRESS_HEX);
    assert_eq!(c.feedback(2, 42, hex).unwrap(), "SOCKET SEND 42 revision=2");
    let mut data = [0; 128];
    until(|| match peer.recv_from(&mut data) {
        Ok((n, from)) => {
            assert_eq!(from, SocketAddr::V4(local));
            assert_eq!(&data[..n], PRESS);
            true
        }
        Err(e) if e.kind() == io::ErrorKind::WouldBlock => false,
        Err(e) => panic!("receive failed: {e}"),
    });
    peer.send_to(PRESS, local).unwrap();
    until(|| read(&stats.echo) == 1);
    link.capture(Instant::now(), |_| panic!("echoed feedback"));
    c.off();
    link.capture(Instant::now(), |s| {
        let Signal::Release(source) = s else {
            panic!("expected OSC release")
        };
        show.engine.osc_release(source);
        true
    });
    assert!(show
        .execute("REMOTE STATE 1", 52)
        .unwrap()
        .contains("held=0"));
    assert_eq!(show.encode(), saved);
    assert!(show.engine.take_launch().is_none());
    empty(&peer);
    empty(&wrong);
}

#[test]
fn ephemeral_art_timecode_accepts_only_selected_stream_never_transmits_and_resets_on_off() {
    let (mut c, mut link, peer, local) = armed("ART", " 42");
    let mut wrong = *ART;
    wrong[13] = 1;
    peer.send_to(&wrong, local).unwrap();
    peer.send_to(PRESS, local).unwrap();
    peer.send_to(ART, local).unwrap();
    let mut got = 0;
    until(|| {
        let now = Instant::now();
        link.capture(now, |s| {
            let Signal::Art {
                source: 42,
                stream: 42,
                position_ms: 500,
                at,
            } = s
            else {
                panic!("unexpected {s:?}")
            };
            assert!(at <= now);
            got += 1;
            true
        });
        got == 1
    });
    let fields = row(&mut c, 1);
    assert_eq!(&fields[9..16], &["500", "1", "0", "1", "0", "1", "1"]);
    assert!(c.feedback(2, 42, PRESS_HEX).is_err());
    apply(&mut c, "SOCKET OFF 2 1");
    link.capture(Instant::now(), |s| {
        assert_eq!(s, Signal::ResetTime(42));
        got += 1;
        true
    });
    assert_eq!(got, 2);
    assert_eq!(c.master(), None);
    empty(&peer);
}
