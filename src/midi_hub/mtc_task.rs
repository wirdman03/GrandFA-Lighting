//! Optional observation of this test process only. A sample brackets each
//! task_info call, not the instant of any one fault or context switch.
use std::{env, time::Instant};

const TASK_EVENTS_INFO: u32 = 2;
const WORDS: u32 = 8;

unsafe extern "C" {
    // mach/mach_init.h, mach/task.h and mach/task_info.h, macOS LP64.
    static mach_task_self_: u32;
    fn task_info(task: u32, flavor: u32, data: *mut i32, count: *mut u32) -> i32;
}

#[derive(Clone, Copy, Debug)]
struct Sample {
    begin_ns: u64,
    end_ns: u64,
    code: i32,
    count: u32,
    values: [i32; 4],
}

impl Sample {
    fn read(epoch: Instant) -> Self {
        let mut words = [0i32; WORDS as usize];
        let mut count = WORDS;
        let begin_ns = epoch.elapsed().as_nanos() as u64;
        // SAFETY: the process owns its task name. The native call takes
        // integer_t[8] and an in/out natural_t word count, synchronously.
        let code = unsafe {
            task_info(
                mach_task_self_,
                TASK_EVENTS_INFO,
                words.as_mut_ptr(),
                &mut count,
            )
        };
        let end_ns = epoch.elapsed().as_nanos() as u64;
        Self {
            begin_ns,
            end_ns,
            code,
            count,
            // faults, actual page-ins, copy-on-write faults, switches.
            values: [words[0], words[1], words[2], words[7]],
        }
    }

    fn check(self) -> Result<(), &'static str> {
        if self.code != 0 || self.count != WORDS {
            Err("task_info")
        } else if self.begin_ns > self.end_ns {
            Err("clock")
        } else if self.values.iter().any(|&n| n < 0) {
            Err("counter_range")
        } else {
            Ok(())
        }
    }
}

// Resolve the optional observer and check its ABI before the port exists.
// Do not exercise any OFF, phase records or thread-local MTC state here.
pub(super) fn requested() -> bool {
    let Some(option) = env::var_os("LANTERNE_MTC_TASK") else {
        return false;
    };
    assert_eq!(option, "1", "LANTERNE_MTC_TASK=1 or unset");
    let preflight = Sample::read(Instant::now());
    assert!(
        preflight.check().is_ok(),
        "task_info unavailable: {preflight:?}"
    );
    true
}

#[derive(Debug, Default)]
pub(super) struct Window {
    before: Option<Sample>,
    after: Option<Sample>,
}

impl Window {
    pub(super) fn before(&mut self, epoch: Instant) {
        self.before = Some(Sample::read(epoch));
    }

    pub(super) fn after(&mut self, epoch: Instant) {
        self.after = Some(Sample::read(epoch));
    }

    fn delta(&self, target_us: u64, end_us: u64) -> Result<[i32; 4], &'static str> {
        let (a, b) = self.before.zip(self.after).ok_or("incomplete")?;
        a.check()?;
        b.check()?;
        if a.end_ns / 1000 >= target_us || end_us < target_us || b.begin_ns / 1000 < end_us {
            return Err("window");
        }
        let values: [i32; 4] = std::array::from_fn(|i| b.values[i] - a.values[i]);
        if values.iter().any(|&n| n < 0) {
            return Err("counter_reset");
        }
        Ok(values)
    }

    // A missing or unusable sample is never treated as a zero delta.
    // Called after the trial, or after a cut that already failed.
    pub(super) fn report(&self, generation: u64, target_us: u64, end_us: u64, stage: &str) -> bool {
        let delta = match self.delta(target_us, end_us) {
            Ok(delta) => delta,
            Err(error) => {
                eprintln!(
                    "REARM TASK generation={generation} stage={stage} error={error} raw={self:?}"
                );
                return false;
            }
        };
        let (a, b) = self.before.zip(self.after).unwrap();
        eprintln!(
            concat!(
                "REARM TASK generation={} stage={} target_us={} end_us={}",
                " before_ns={} before_done_ns={} after_ns={} after_done_ns={}",
                " faults0={} faults1={} faults={} pageins0={} pageins1={} pageins={}",
                " cow0={} cow1={} cow={} csw0={} csw1={} csw={}"
            ),
            generation,
            stage,
            target_us,
            end_us,
            a.begin_ns,
            a.end_ns,
            b.begin_ns,
            b.end_ns,
            a.values[0],
            b.values[0],
            delta[0],
            a.values[1],
            b.values[1],
            delta[1],
            a.values[2],
            b.values[2],
            delta[2],
            a.values[3],
            b.values[3],
            delta[3]
        );
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn refuses_partial_crossing_or_rewound_process_counts() {
        let a = Sample {
            begin_ns: 1000,
            end_ns: 1999,
            code: 0,
            count: WORDS,
            values: [98, 4, 6, 12],
        };
        let b = Sample {
            begin_ns: 3000,
            end_ns: 3100,
            values: [103, 6, 7, 12],
            ..a
        };
        let check = |p, q| {
            Window {
                before: p,
                after: q,
            }
            .delta(2, 3)
        };
        assert_eq!(check(Some(a), Some(b)), Ok([5, 2, 1, 0]));
        assert_eq!(check(None, Some(b)), Err("incomplete"));
        assert_eq!(check(Some(a), None), Err("incomplete"));
        for bad in [
            Sample { end_ns: 2000, ..a },
            Sample { code: 4, ..a },
            Sample { count: 7, ..a },
            Sample { end_ns: 999, ..a },
        ] {
            assert!(check(Some(bad), Some(b)).is_err());
        }
        assert!(check(
            Some(a),
            Some(Sample {
                begin_ns: 2999,
                ..b
            })
        )
        .is_err());
        for i in 0..4 {
            let mut bad = b;
            bad.values[i] = a.values[i] - 1;
            assert_eq!(check(Some(a), Some(bad)), Err("counter_reset"));
            bad.values[i] = -1;
            assert_eq!(check(Some(a), Some(bad)), Err("counter_range"));
        }
    }
}
