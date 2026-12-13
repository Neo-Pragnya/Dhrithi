//! The one data-parallelism policy of the core.
//!
//! Batch entry points (digest, validate, coverage and import of many records) prepare independent
//! records in parallel through [`map_ordered`]; results always come back in input order, and the
//! answer never depends on the thread count.
//!
//! - A batch smaller than [`PARALLEL_MIN`] records runs on the calling thread.
//! - Larger batches run on a pool owned by Dhrithi (never rayon's global pool, so an embedding
//!   application's own rayon configuration is left alone). The pool is built on first use.
//! - The environment variable [`THREADS_ENV`] (`DHRITHI_THREADS`) sets the pool size: a positive
//!   integer. `1` turns parallelism off entirely. Unset, empty or not a positive integer means the
//!   number of CPUs the operating system reports. It is read once per process.

use rayon::prelude::*;
use std::sync::OnceLock;

/// The environment variable that sets the worker thread count.
pub const THREADS_ENV: &str = "DHRITHI_THREADS";

/// Below this many records a batch runs on the calling thread.
pub const PARALLEL_MIN: usize = 64;

/// Records handed to one worker at a time.
const CHUNK_MIN: usize = 16;

/// The configured thread count, from [`THREADS_ENV`] or the CPU count.
pub fn threads() -> usize {
    static THREADS: OnceLock<usize> = OnceLock::new();
    *THREADS.get_or_init(|| {
        parse_threads(std::env::var(THREADS_ENV).ok().as_deref()).unwrap_or_else(|| {
            std::thread::available_parallelism().map_or(1, std::num::NonZeroUsize::get)
        })
    })
}

/// A positive integer thread count, or None for "use the default".
fn parse_threads(value: Option<&str>) -> Option<usize> {
    value
        .map(str::trim)
        .and_then(|v| v.parse::<usize>().ok())
        .filter(|n| *n > 0)
}

fn pool() -> Option<&'static rayon::ThreadPool> {
    static POOL: OnceLock<Option<rayon::ThreadPool>> = OnceLock::new();
    POOL.get_or_init(|| {
        let n = threads();
        if n <= 1 {
            return None;
        }
        rayon::ThreadPoolBuilder::new()
            .num_threads(n)
            .thread_name(|i| format!("dhrithi-{i}"))
            .build()
            .ok()
    })
    .as_ref()
}

/// Run `f` over `items` and return the results in input order: on the calling thread for a small
/// batch or when parallelism is off, otherwise on Dhrithi's pool.
pub fn map_ordered<T: Sync, R: Send>(items: &[T], f: impl Fn(&T) -> R + Sync + Send) -> Vec<R> {
    match pool() {
        Some(p) if items.len() >= PARALLEL_MIN => {
            p.install(|| items.par_iter().with_min_len(CHUNK_MIN).map(f).collect())
        }
        _ => items.iter().map(f).collect(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn thread_count_parses_positive_integers_only() {
        assert_eq!(parse_threads(Some("4")), Some(4));
        assert_eq!(parse_threads(Some(" 2 ")), Some(2));
        assert_eq!(parse_threads(Some("1")), Some(1));
        assert_eq!(parse_threads(Some("0")), None);
        assert_eq!(parse_threads(Some("-3")), None);
        assert_eq!(parse_threads(Some("many")), None);
        assert_eq!(parse_threads(Some("")), None);
        assert_eq!(parse_threads(None), None);
    }

    #[test]
    fn order_is_kept_for_small_and_large_batches() {
        for n in [0_usize, 5, PARALLEL_MIN - 1, PARALLEL_MIN, 1000] {
            let items: Vec<usize> = (0..n).collect();
            let out = map_ordered(&items, |i| i * 3);
            assert_eq!(out, items.iter().map(|i| i * 3).collect::<Vec<_>>());
        }
        assert!(threads() >= 1);
    }
}
