//! Use only two already-owned 127.0.0.1 sockets. Never rebind a discovered
//! port or invoke the production opener. No standard port is requested.
use super::*;

fn ephemeral() -> (UdpSocket, SocketAddrV4) {
    let socket = UdpSocket::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
    socket.set_broadcast(false).unwrap();
    socket.set_nonblocking(true).unwrap();
    let SocketAddr::V4(addr) = socket.local_addr().unwrap() else {
        panic!("not IPv4")
    };
    assert_eq!(*addr.ip(), Ipv4Addr::LOCALHOST);
    assert!(addr.port() > 1024 && !matches!(addr.port(), 5568 | 6454));
    assert!(!socket.broadcast().unwrap());
    (socket, addr)
}

fn packet(socket: &UdpSocket, expected: SocketAddrV4) -> Vec<u8> {
    let mut bytes = [0; 1024];
    let mut size = 0;
    until(|| match socket.recv_from(&mut bytes) {
        Ok((n, addr)) => {
            assert_eq!(addr, SocketAddr::V4(expected));
            size = n;
            true
        }
        Err(e) if e.kind() == io::ErrorKind::WouldBlock => false,
        Err(e) => panic!("loopback receive: {e}"),
    });
    bytes[..size].to_vec()
}

fn empty(socket: &UdpSocket) {
    assert_eq!(
        socket.recv_from(&mut [0; 1024]).unwrap_err().kind(),
        io::ErrorKind::WouldBlock
    );
}

fn exchange(protocol: Protocol) {
    let (local, addr) = ephemeral();
    let (peer, remote) = ephemeral();
    assert_ne!(addr, remote);
    let mut reserved = Some(local);
    let (mut c, mut view) = pair(Box::new(move |requested| {
        assert_eq!(requested, addr);
        Ok(Box::new(
            reserved.take().expect("one socket for both directions"),
        ))
    }));
    let pair = format!("{}/8:{} {remote}", addr.ip(), addr.port());
    let (name, identity, priority, universe, input, expected) = match protocol {
        Protocol::Art => {
            let mut data = wire::art_dmx(32768, 1, &[0xCD; 512]).to_vec();
            data[12] = 0;
            data[13] = 13;
            data[16..18].copy_from_slice(&4u16.to_be_bytes());
            data.truncate(22);
            (
                "ARTNET",
                "7:13",
                "-",
                32768,
                data,
                wire::art_dmx(1, 1, &[44; 512]).to_vec(),
            )
        }
        Protocol::Sacn => {
            apply(&mut c, &format!("NET CID 0 {CID}"));
            (
                "SACN",
                IN_CID,
                "120",
                63999,
                sacn(63999, 0, 4),
                wire::sacn_data(1, 1, 120, OWN, &[44; 512])
                    .unwrap()
                    .to_vec(),
            )
        }
    };
    let rev = c.revision;
    apply(
        &mut c,
        &format!("NET CONFIG {rev} 1 IN {name} {pair} {universe} {universe} {identity} -"),
    );
    apply(
        &mut c,
        &format!(
            "NET CONFIG {} 2 OUT {name} {pair} 1 2 - {priority}",
            rev + 1
        ),
    );
    apply(&mut c, &format!("NET ARM {} 1", rev + 2));
    apply(&mut c, &format!("NET ARM {} 2", rev + 3));
    assert_eq!(c.workers.len(), 1);
    empty(&peer);
    let mut wrong = input.clone();
    match protocol {
        Protocol::Art => wrong[13] = 14,
        Protocol::Sacn => wrong[22..38].copy_from_slice(&OWN),
    }
    for bytes in [&wrong, &input] {
        assert_eq!(peer.send_to(bytes, addr).unwrap(), bytes.len());
    }
    let mut received = 0;
    until(|| {
        view.capture(Instant::now(), |frame| {
            assert_eq!(frame.universe, universe);
            assert_eq!(frame.values(), &[0xCD; 4]);
            assert_eq!(frame.sequence, 0);
            assert_eq!(frame.ordered(), protocol == Protocol::Sacn);
            assert_eq!(frame.source, config(protocol, true).source.unwrap());
            received += 1;
            1
        });
        received == 1
    });
    // No bridge or echo from successful ingress.
    empty(&peer);
    let row = parts(&mut c, 1);
    assert_eq!(row[12], "1");
    assert_eq!(row[14], "1");
    assert_eq!(row[17], "1");
    let frames = Frames::from([(1, [44; 512]), (3, [222; 512])]);
    view.submit(Instant::now(), &frames);
    assert_eq!(packet(&peer, addr), expected);
    // An input companion still owns the socket after targeted OFF.
    apply(&mut c, &format!("NET OFF {} 2", rev + 4));
    assert_eq!(c.workers.len(), 1);
    if protocol == Protocol::Sacn {
        for sequence in 2..=4 {
            let mut end = wire::sacn_data(1, sequence, 120, OWN, &[0; 512]).unwrap();
            end[112] = 0x40;
            assert_eq!(packet(&peer, addr), end);
        }
    }
    let row = parts(&mut c, 2);
    assert_eq!(row[10], "READY");
    assert_eq!(row[13], "1");
    assert_eq!(row[22], if protocol == Protocol::Sacn { "3" } else { "0" });
    empty(&peer);
    view.submit(Instant::now(), &frames);
    apply(&mut c, &format!("NET ARM {} 2", rev + 5));
    let row = parts(&mut c, 2);
    assert_eq!(row[10], "ARMED");
    assert_eq!(row[13], "0");
    empty(&peer);
    c.off();
    assert!(c.workers.is_empty());
    view.submit(Instant::now(), &frames);
    empty(&peer);
    assert!(c.slots.iter().all(Option::is_none));
}

#[test]
fn ephemeral_artdmx_bidirectional_and_cut() {
    exchange(Protocol::Art);
}

#[test]
fn ephemeral_sacn_bidirectional_and_redundant_zero_end() {
    exchange(Protocol::Sacn);
}
