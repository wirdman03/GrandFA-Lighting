use super::{
    worker::{Chunk, Driver},
    Device, State,
};
use std::{io, sync::Arc};
pub(super) struct Input;
fn unavailable() -> io::Error {
    io::Error::new(
        io::ErrorKind::Unsupported,
        "capture audio indisponible sur ce système",
    )
}
pub(super) fn list() -> io::Result<Vec<Device>> {
    Err(unavailable())
}
pub(super) fn open(_: &str, _: u8, _: Arc<State>) -> io::Result<Input> {
    Err(unavailable())
}
impl Driver for Input {
    fn read(&mut self, _: &mut [i16]) -> io::Result<Option<Chunk>> {
        Err(unavailable())
    }
    fn health(&mut self) -> io::Result<()> {
        Err(unavailable())
    }
    fn close(self) -> io::Result<()> {
        Ok(())
    }
}
