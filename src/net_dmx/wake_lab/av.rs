//! Ignored test only. No CLI command, address, file, user show, device,
//! session or administrative queue can enter either measured loop.
use super::*;
use crate::{
    bridge::{self, loop_lab::Video},
    cadence::mach_lab::thread_cpu_ns,
};
use std::io::{Read as _, Write as _};

#[path = "av/checks.rs"]
mod checks;
#[path = "av/ports.rs"]
mod ports;
#[path = "av/report.rs"]
mod report;

const TEST: &str = "net_dmx::worker::wake_lab::av::realtime";
const CID_AV: Cid = [
    0xf4, 0xff, 0xea, 0x6f, 0x4e, 0xec, 0x46, 0xe6, 0x93, 0x9d, 0x56, 0xea, 0x72, 0xd4, 0x39, 0xde,
];
const MARK: u16 = 0x8000;
const LEAD: u32 = 300;

#[derive(Clone, Copy, Debug)]
struct Show {
    plan: Plan,
    relay: bool,
    cues: u32,
    period: u32,
    count: usize,
}

impl Show {
    fn parse(args: &[&str], vars: &BTreeMap<String, String>) -> Result<Self> {
        if args
            != [
                "--ignored",
                "--exact",
                "--nocapture",
                "--test-threads=1",
                TEST,
            ]
            || vars.len() != 6
            || vars.get("LANTERNE_AV_LAB").map(String::as_str) != Some("loopback")
        {
            return Err("commande de laboratoire isolée requise".into());
        }
        let field = |name| {
            vars.get(&format!("LANTERNE_AV_LAB_{name}"))
                .map(String::as_str)
                .ok_or("réglage manquant")
        };
        let number = |k| {
            let text = field(k)?;
            text.parse::<u32>()
                .ok()
                .filter(|v| v.to_string() == text)
                .ok_or("entier canonique requis")
        };
        let cues = number("COUNT")?;
        let period = number("PERIOD")?;
        if !(2..=3601).contains(&cues)
            || !matches!(period, 100 | 250 | 500 | 1000)
            || (cues - 1) * period > 1_800_000
        {
            return Err("spectacle hors limites".into());
        }
        let duration = LEAD + (cues - 1) * period + 500;
        let protocol = match field("PROTOCOL")? {
            "ARTNET" => Protocol::Art,
            "SACN" => Protocol::Sacn,
            _ => return Err("protocole hors banc".into()),
        };
        let paired = match field("MACH")? {
            "plain" => false,
            "paired" => true,
            _ => return Err("garde partielle interdite".into()),
        };
        let (split, relay) = match field("WAIT")? {
            "native" => (false, false),
            "render-native" => (true, false),
            "native-relay" => (false, true),
            _ => return Err("attente hors banc".into()),
        };
        Ok(Self {
            cues,
            relay,
            period,
            count: duration as usize / 25,
            plan: Plan {
                protocol,
                seconds: duration.div_ceil(1000),
                render: paired,
                driver: paired,
                semaphore: split,
                split,
            },
        })
    }

    fn duration(self) -> Duration {
        GRID * self.count as u32
    }

    fn prepare(self) -> Result<Engine> {
        // Same generated content as ui/av_sync.py. Deliberately keep the
        // product's tracking cost, bounded by one key and 3,601 cues.
        let mut engine = Engine::default();
        engine.apply("PATCH 1 1 1 DIM16", 0)?;
        engine.apply("SELECT 1", 0)?;
        for n in 1..=self.cues {
            let at = LEAD + (n - 1) * self.period;
            engine.apply(&format!("SET DIM {}", u32::from(MARK) + n), 0)?;
            engine.apply(&format!("STORE 1:{n} 0"), 0)?;
            engine.apply(&format!("LINK 1:{n} MM {n}"), 0)?;
            engine.apply(&format!("TC ADD {at} 1:{n}"), 0)?;
        }
        engine.apply("CLEAR", 0)?;
        engine.apply("TC PLAY", 0)?;
        Ok(engine)
    }
}

#[derive(Default, Debug)]
struct Cost {
    total: u64,
    peak: u64,
    samples: u64,
    proof: (u64, u64, u32, bool),
}
struct Scope<'a> {
    cost: &'a mut Cost,
    guard: Option<Guard>,
    begin: Instant,
    start: u64,
    slice: u64,
}

impl<'a> Scope<'a> {
    fn open(
        cost: &'a mut Cost,
        paired: bool,
        driver: bool,
    ) -> std::result::Result<Self, &'static str> {
        let begin = Instant::now();
        let start = thread_cpu_ns();
        if start == 0 {
            return Err("horloge CPU absente");
        }
        let guard = if paired {
            Some(Guard::loopback_av(driver)?)
        } else {
            None
        };
        Ok(Self {
            cost,
            guard,
            begin,
            start,
            slice: start,
        })
    }
    fn sample(&mut self, now: Instant, cpu: u64) -> bool {
        let Some(total) = cpu.checked_sub(self.start) else {
            return false;
        };
        if total < self.cost.total || cpu == 0 {
            return false;
        }
        self.cost.total = total;
        self.cost.samples += 1;
        self.cost.peak = self.cost.peak.max(cpu - self.slice);
        if now.saturating_duration_since(self.begin) >= Duration::from_millis(100) {
            self.begin = now;
            self.slice = cpu;
        }
        self.cost.peak <= 2_000_000
    }
}
impl Policy for Scope<'_> {
    fn check(&mut self) -> bool {
        self.sample(Instant::now(), thread_cpu_ns()) && self.guard.as_mut().is_none_or(Guard::check)
    }
    fn restore(&mut self) -> Verdict {
        if let Some(g) = self.guard.as_mut() {
            let result = g.restore_dmx();
            self.cost.proof = g.av_report();
            result?;
        }
        if !self.sample(Instant::now(), thread_cpu_ns()) || self.cost.total == 0 {
            return Err("budget CPU dépassé");
        }
        Ok(())
    }
}

#[derive(Debug)]
struct Value {
    cue: u16,
    level: u16,
    video: u32,
}

fn frame(
    engine: &mut Engine,
    ms: u64,
    mut launch: impl FnMut(&Engine, u16, Option<u32>),
) -> std::result::Result<(Frames, Value), &'static str> {
    let mut video = 0;
    let mut invalid = false;
    engine.drive_with(ms, |e, sid, u, number| {
        if sid != 1 || u != 1 || video != 0 || number.is_none() {
            invalid = true;
            return;
        }
        video = number.unwrap_or(0);
        launch(e, sid, number);
    });
    if invalid {
        return Err("départ non synthétique");
    }
    let cue = engine.sheet_state(1).1.unwrap_or(0);
    let frames = engine.frames(ms);
    let values = frames.get(&1).ok_or("univers manquant")?;
    let level = u16::from_be_bytes([values[0], values[1]]);
    Ok((frames, Value { cue, level, video }))
}

struct Record {
    render: Cost,
    driver: Cost,
    takes: Vec<Take>,
    values: Vec<Value>,
    relay: Option<relay::Trial>,
    epoch: Instant,
}

fn run(
    show: Show,
    lane: &Arc<Lane>,
    mut driver: Driver,
    source: &mut Producer,
    outlet: &mut bridge::Outlet,
    gate: Option<&Gate>,
    record: &mut Record,
) -> (Verdict, Verdict) {
    let (ready, rx) = mpsc::sync_channel(1);
    let (_open, input) = mpsc::sync_channel::<()>(1);
    let (publisher, observer) = record.relay.as_mut().map_or((None, None), |trial| {
        let (publisher, observer) = trial.split();
        (Some(publisher), Some(observer))
    });
    let window = Window {
        count: show.count,
        relay: publisher,
        gate,
        input: &input,
    };
    let until = Instant::now() + show.duration() + ACK + STALL;
    let worker_cost = &mut record.driver;
    let takes = &mut record.takes;
    thread::scope(|s| {
        let handle = s.spawn(move || {
            let signal = idle::Trigger::default().bind(thread::current());
            lane.wake.set(signal).map_err(|_| "pilote déjà raccordé")?;
            scoped(
                lane,
                until,
                Instant::now,
                true,
                || Scope::open(worker_cost, show.plan.driver, true),
                |healthy| {
                    observe(
                        &mut driver,
                        lane,
                        takes,
                        show.count,
                        ready,
                        healthy,
                        observer,
                    )
                },
            )
        });
        let render = {
            let _retire = Retire(lane);
            rx.recv_timeout(ACK)
                .map_err(|_| "pilote indisponible")
                .and_then(|()| {
                    scoped(
                        lane,
                        until,
                        Instant::now,
                        true,
                        || Scope::open(&mut record.render, show.plan.render, false),
                        |healthy| {
                            source.play(lane, show.plan, window, healthy, |engine, _, ms| {
                                let (frames, value) = frame(engine, ms, |e, sid, cue| {
                                    outlet.launch(sid, cue, e.active_edition(sid))
                                })?;
                                outlet.retire(engine);
                                record.values.push(value);
                                Ok(frames)
                            })
                        },
                    )
                })
        };
        (render, handle.join().unwrap_or(Err("pilote interrompu")))
    })
}

fn measure_loop(show: Show) -> Result<()> {
    // Verify the private notification before any policy or transport exists.
    let clock = show.relay.then(relay::tested_clock).transpose()?;
    let engine = show.prepare()?;
    let pair = ports::Pair::new()?;
    let video_pair = ports::Pair::new()?;
    let video_port = video_pair.source.port();
    let data_port = pair.source.port();
    let (video, mut outlet) =
        Video::start(video_pair.sender, &video_pair.reader, show.cues as usize)?;
    let wake = if show.plan.semaphore {
        Some(Gate::open().ok_or("sémaphore absent")?)
    } else {
        None
    };
    let ledger = Arc::new(Mutex::new(Vec::with_capacity(show.count + 3)));
    let (lane, link, driver) = ports::output(show, pair.sender, &pair.reader, ledger.clone())?;
    let now = Instant::now();
    let mut record = Record {
        render: Cost::default(),
        driver: Cost::default(),
        takes: Vec::with_capacity(show.count),
        values: Vec::with_capacity(show.count),
        relay: clock
            .as_ref()
            .map(|(c, probe)| relay::Trial::new(c.wake(), *probe, now, show.count)),
        epoch: now,
    };
    let mut source = Producer {
        clock: clock.map_or_else(Pacer::new, |(c, _)| c),
        meter: Meter::default(),
        engine,
        link,
        epoch: now,
        end: now,
        rows: Vec::with_capacity(show.count),
    };
    let listeners = ports::Listeners::start(
        &lane,
        show,
        &pair.reader,
        &video_pair.reader,
        video.cancel(),
    )?;
    let result = run(
        show,
        &lane,
        driver,
        &mut source,
        &mut outlet,
        wake.as_deref(),
        &mut record,
    );
    // The two workers have now returned. On premature exit this bounds
    // their samples but can never stand in for a normal closing stamp.
    let joined = Instant::now();
    if show.relay {
        for error in [result.0.as_ref().err(), result.1.as_ref().err()]
            .into_iter()
            .flatten()
        {
            eprintln!("AV RELAY {error}");
        }
    }
    drop(outlet);
    let (calls, status) = video.finish()?;
    let received = listeners.finish()?;
    let counts = wake.as_ref().map(|g| g.counts());
    drop(wake);
    let writes = ledger.lock().map_err(|_| "trace UDP indisponible")?;
    let stats = source.meter.stats(&source.clock);
    let waited = if show.plan.split {
        audit::split_waited(&stats, counts)
    } else {
        audit::waited(&stats, None)
    };
    let ok = report::dump(report::Run {
        show,
        joined,
        source: &source,
        lane: &lane,
        record: &record,
        writes: &writes,
        received: &received,
        calls: &calls,
        ports: [data_port, video_port],
        status: &status,
        stats: &stats,
        waited,
        result,
    })
    .map_err(|_| "trace incomplète")?;
    drop(source); // Link writes its unaltered DMXTRACE v1 on stderr.
    if !ok {
        return Err("mesure AV non validée".into());
    }
    Ok(())
}

#[test]
#[ignore = "isolated local AV laboratory only"]
fn realtime() {
    let args: Vec<_> = env::args().skip(1).collect();
    let args: Vec<_> = args.iter().map(String::as_str).collect();
    let vars = env::vars_os()
        .filter_map(|(k, v)| {
            let k = k.to_string_lossy();
            k.starts_with("LANTERNE_")
                .then(|| (k.into_owned(), v.to_string_lossy().into_owned()))
        })
        .collect();
    let show = Show::parse(&args, &vars).expect("autorisation AV absente");
    let mut permit = [0; 8];
    std::io::stdin()
        .read_exact(&mut permit)
        .expect("superviseur absent");
    assert_eq!(&permit, b"AV97 GO\n");
    measure_loop(show).unwrap()
}
