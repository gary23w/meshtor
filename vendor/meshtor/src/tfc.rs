//! Mandatory fixed-rate records for all MeshTor peer transports.
//! The authenticated handshake selects a single wire version.

use crate::crypto::{Session, MAX_PLAINTEXT, TAG_LEN};
use std::io::{self, ErrorKind};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;
use zeroize::Zeroizing;

pub const CELL: usize = 1992;
pub const PERIOD: Duration = Duration::from_millis(80);
// Leave room for private peers and short directory handoffs even when
// Global is at its eight-neighbor limit. Both transports share this budget.
pub const MAX_LINKS: usize = 16;
pub(crate) const BODY: usize = CELL - TAG_LEN;
pub(crate) const DATA: usize = BODY - 2;
pub(crate) type Shared = Arc<Mutex<Session>>;
static LINKS: AtomicUsize = AtomicUsize::new(0);

pub(crate) struct Permit(());

pub(crate) fn reserve() -> io::Result<Permit> {
    LINKS
        .fetch_update(Ordering::Relaxed, Ordering::Relaxed, |n| {
            (n < MAX_LINKS).then_some(n + 1)
        })
        .map_err(|_| io::Error::other("mesh link budget reached"))?;
    Ok(Permit(()))
}

impl Drop for Permit {
    fn drop(&mut self) {
        LINKS.fetch_sub(1, Ordering::Relaxed);
    }
}

fn check(valid: bool, reason: &'static str) -> io::Result<()> {
    if valid {
        Ok(())
    } else {
        Err(io::Error::new(ErrorKind::InvalidData, reason))
    }
}

// Remaining length *including* this fragment, followed by data and zeroes.
// A zero length is cover. Noise authenticates the entire fixed-size record.
pub(crate) fn cell(remaining: &[u8]) -> Zeroizing<[u8; BODY]> {
    let mut body = Zeroizing::new([0; BODY]);
    let n = DATA.min(remaining.len());
    body[..2].copy_from_slice(&(remaining.len() as u16).to_be_bytes());
    body[2..2 + n].copy_from_slice(&remaining[..n]);
    body
}

#[derive(Default)]
pub(crate) struct Assembly {
    remaining: usize,
    pub(crate) bytes: Zeroizing<Vec<u8>>,
}

impl Assembly {
    pub(crate) fn push(&mut self, body: &[u8]) -> io::Result<bool> {
        check(body.len() == BODY, "bad cell size")?;
        let left = u16::from_be_bytes([body[0], body[1]]) as usize;
        check(left <= MAX_PLAINTEXT, "oversized TFC frame")?;
        check(
            self.remaining == 0 || left == self.remaining,
            "bad continuation",
        )?;
        let n = left.min(DATA);
        check(body[2 + n..].iter().all(|&b| b == 0), "bad padding")?;
        self.bytes.extend_from_slice(&body[2..2 + n]);
        self.remaining = left - n;
        Ok(left != 0 && self.remaining == 0)
    }
}

#[cfg(feature = "tor")]
pub(crate) use paced::{Receiver, Sender};

#[cfg(feature = "tor")]
mod paced {
    use super::*;
    use anyhow::{ensure, Context, Result};
    use futures::io::{AsyncReadExt, AsyncWriteExt};
    use tokio::sync::{mpsc, oneshot};

    struct Pending {
        frame: Zeroizing<Vec<u8>>,
        sent: oneshot::Sender<()>,
    }

    /// Only this task can write to the authenticated stream. Applications supply
    /// frames, never timing signals. Drop cancels even a stalled underlying write.
    pub(crate) struct Sender {
        tx: mpsc::Sender<Pending>,
        task: tokio::task::JoinHandle<()>,
    }

    impl Drop for Sender {
        fn drop(&mut self) {
            self.task.abort();
        }
    }

    impl Sender {
        pub(crate) fn start<W: AsyncWriteExt + Unpin + Send + 'static>(
            stream: W,
            session: Shared,
            permit: Permit,
        ) -> Self {
            let (tx, rx) = mpsc::channel(1);
            let task = tokio::spawn(async move {
                let _permit = permit;
                let _ = pump(stream, session, rx).await;
            });
            Self { tx, task }
        }

        pub(crate) async fn send(&self, frame: Vec<u8>) -> Result<()> {
            ensure!(
                !frame.is_empty() && frame.len() <= MAX_PLAINTEXT,
                "invalid frame size"
            );
            let (sent, done) = oneshot::channel();
            self.tx
                .send(Pending {
                    frame: Zeroizing::new(frame),
                    sent,
                })
                .await
                .map_err(|_| anyhow::anyhow!("TFC link closed"))?;
            done.await.context("TFC write failed")
        }
    }

    async fn pump<W: AsyncWriteExt + Unpin>(
        mut stream: W,
        session: Shared,
        mut rx: mpsc::Receiver<Pending>,
    ) -> Result<()> {
        let mut pending: Option<Pending> = None;
        let mut offset = 0;
        loop {
            // Sleep afresh. Never issue catch-up bursts after backpressure or resume.
            tokio::time::sleep(PERIOD).await;
            if pending.is_none() {
                match rx.try_recv() {
                    Ok(p) => pending = Some(p),
                    Err(mpsc::error::TryRecvError::Empty) => (),
                    Err(mpsc::error::TryRecvError::Disconnected) => return Ok(()),
                }
            }
            let remaining = pending.as_ref().map_or(&[][..], |p| &p.frame[offset..]);
            let body = cell(remaining);
            let sealed = session.lock().unwrap().seal_cell(&body[..])?;
            tokio::time::timeout(Duration::from_secs(30), async {
                stream.write_all(&sealed).await?;
                stream.flush().await
            })
            .await
            .context("stalled TFC writer")??;
            if remaining.len() > DATA {
                offset += DATA;
            } else if let Some(p) = pending.take() {
                offset = 0;
                let _ = p.sent.send(());
            }
        }
    }

    /// Limit incoming work even if a member sends valid cover as fast as it can.
    /// Allow a short burst after Tor congestion. Keep the budget across frames.
    pub(crate) struct Receiver {
        next: tokio::time::Instant,
    }

    impl Receiver {
        pub(crate) fn new() -> Self {
            Self {
                next: tokio::time::Instant::now(),
            }
        }

        pub(crate) async fn receive<R: AsyncReadExt + Unpin>(
            &mut self,
            stream: &mut R,
            session: &Shared,
        ) -> Result<Zeroizing<Vec<u8>>> {
            let mut wire = [0; CELL];
            let mut frame = Assembly::default();
            loop {
                let now = tokio::time::Instant::now();
                if self.next > now + PERIOD * 16 {
                    tokio::time::sleep_until(self.next - PERIOD * 16).await;
                }
                tokio::time::timeout(Duration::from_secs(45), stream.read_exact(&mut wire))
                    .await
                    .context("stalled TFC reader")??;
                self.next = self.next.max(tokio::time::Instant::now()) + PERIOD;
                let plain = Zeroizing::new(session.lock().unwrap().open_cell(&wire)?);
                if frame.push(&plain)? {
                    return Ok(frame.bytes);
                }
            }
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_canonical_bounded_fragments_reassemble() {
        for n in [1, DATA - 1, DATA, DATA + 1, MAX_PLAINTEXT] {
            let bytes: Vec<u8> = (0..n).map(|v| v as u8).collect();
            let mut state = Assembly::default();
            assert!(!state.push(&cell(&[])[..]).unwrap());
            for pos in (0..n).step_by(DATA) {
                assert_eq!(
                    state.push(&cell(&bytes[pos..])[..]).unwrap(),
                    pos + DATA >= n
                );
            }
            assert_eq!(*state.bytes, bytes);
        }
        let mut state = Assembly::default();
        assert!(state.push(&[0; 10]).is_err());
        let mut bad = cell(&[]);
        bad[BODY - 1] = 7;
        assert!(state.push(&bad[..]).is_err());
        assert!(state.push(&cell(&vec![0; MAX_PLAINTEXT + 1])[..]).is_err());
        assert!(!state.push(&cell(&[0; DATA + 1])[..]).unwrap());
        assert!(state.push(&cell(&[])[..]).is_err());
        assert!(state.push(&cell(&[7; 2])[..]).is_err());
    }
}
