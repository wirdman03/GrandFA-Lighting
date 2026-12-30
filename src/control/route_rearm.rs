use super::{Live, Reply, Request};

fn send(live: &mut Live, text: &str, t: u64) -> Reply {
    live.apply(Request::Line(text.to_string()), t)
}

#[test]
fn rise_checks_revision_and_receipt_before_clearing_a_route() {
    let mut live = Live::default();
    send(&mut live, "PATCH 1 1 511 PAN=1+2", 0).unwrap();
    let declare = "ROUTE 1 PAN USB 5 2 511 80 HOLD 25 FADE 0";
    let cmd = "REARM 1 PAN USB 5 RISE 100 IF 10 1 65535";
    let new = &format!("ROUTEREARM 3 {cmd}");
    for rev in 2..=3 {
        send(&mut live, declare, 10).unwrap();
        assert_eq!(live.engine.receive_usb(5, 2, &[255; 512], 10), 1);
        let page = send(&mut live, "ROUTES 0 9", 35).unwrap();
        assert!(page.contains("@LOST@0@25@1@10@65535@TIMEOUT"), "{page}");
        assert!(page.ends_with(&format!("revision={rev}")));
    }
    for bad in [
        cmd.to_owned(),
        format!("ROUTEREARM 2 {cmd}"),
        new.replace("USB 5", "USB 6"),
        new.replace("PAN", "DIM"),
        new.replace("1 PAN", "2 PAN"),
        new.replace("10 1", "11 1"),
        new.replace("10 1", "10 2"),
        new.replace("65535", "65534"),
        new.replace("100 IF", "0 IF"),
        new.replace("100 IF", "010 IF"),
        new.replace("100 IF", "10001 IF"),
        new.replace(" IF", ""),
        format!("{new} GO 1"),
    ] {
        assert!(send(&mut live, &bad, 35).is_err(), "{bad}");
        assert!(send(&mut live, "ROUTES 0 9", 35)
            .unwrap()
            .contains("@LOST@"));
    }
    assert_eq!(send(&mut live, new, 35).unwrap(), cmd);
    assert!(send(&mut live, new, 35).is_err());
    assert_eq!(live.engine.receive_usb(5, 2, &[255; 512], 40), 1);
    assert_eq!(live.engine.frames(40)[&1][510..], [0, 0]);
    assert_eq!(live.engine.frames(60)[&1][510..], [51, 51]);
    send(&mut live, "ROUTEREARM 3 REARM 1 PAN USB 5", 61).unwrap();
    assert_eq!(live.engine.receive_usb(5, 2, &[255; 512], 61), 1);
    assert_eq!(live.engine.frames(61)[&1][510..], [255, 255]);
    assert_eq!(live.revision, 3);
}
