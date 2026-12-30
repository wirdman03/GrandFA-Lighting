//! In-process routing from already decoded MIDI signals to the live show.
//! Never interpret text from a MIDI device as an operator command.
use crate::midi_hub::{Listener, Signal};
use lanterne::engine::Engine;
use std::time::Instant;

#[derive(Default)]
pub struct Router {
    applied: u64,
    refused: u64,
    released: u64,
    clocks: u64,
    last_clock: u16,
    max_us: u128,
}
impl Router {
    pub fn stats(&self) -> String {
        format!("midi_applied={} midi_refused={} midi_released={} midi_clock={} midi_clock_source={} max_midi_us={}",
            self.applied,self.refused,self.released,self.clocks,self.last_clock,self.max_us)
    }
    pub fn poll(
        &mut self,
        listener: &mut Listener,
        engine: &mut Engine,
        now: Instant,
        ms: u64,
        mut launch: impl FnMut(&Engine, u16, u16, Option<u32>),
    ) {
        let start = Instant::now();
        let mut batch = listener.poll(now);
        while let Some((signal, stamp)) = batch.next_stamped() {
            match signal {
                Signal::Remote(source, bytes) => {
                    if engine.midi_captured(source, &bytes, ms, stamp).is_ok() {
                        self.applied += 1;
                        if let Some((sid, u)) = engine.take_launch() {
                            let cue = engine.take_mapper_cue();
                            launch(engine, sid, u, cue);
                        }
                    } else {
                        self.refused += 1;
                    }
                }
                Signal::Mtc(source, bytes) => {
                    if engine.midi_mtc(source, &bytes, ms).is_ok() {
                        self.clocks += 1;
                        self.last_clock = source;
                    } else {
                        self.refused += 1;
                    }
                }
                Signal::Clock(source, state, change) => {
                    engine.midi_clock(source, state, change, ms);
                    self.last_clock = source;
                    self.clocks += 1;
                }
                Signal::Release(source) => {
                    engine.midi_release(source);
                    self.released += 1;
                }
                Signal::ResetTime => {
                    self.last_clock = 0;
                    engine.midi_time_off(ms);
                }
            }
        }
        drop(batch);
        self.max_us = self.max_us.max(start.elapsed().as_micros());
    }
}
