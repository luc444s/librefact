use rand::Rng;

pub const BASE_RETRY_SECONDS: u64 = 5;
pub const MAX_RETRY_SECONDS: u64 = 600;
pub const JITTER_RATIO: f64 = 0.2;

pub fn exponential_delay(attempt: i32, cap_seconds: u64) -> u64 {
    let exponent = (attempt.max(1) as u32 - 1).min(16);
    let delay = BASE_RETRY_SECONDS.saturating_mul(1u64 << exponent);
    delay.min(cap_seconds.max(1))
}

pub fn with_jitter<R: Rng + ?Sized>(delay: u64, rng: &mut R, ratio: f64) -> u64 {
    let ratio = ratio.clamp(0.0, 1.0);
    let delay = delay.max(1) as f64;
    let low = (delay * (1.0 - ratio)).max(1.0);
    let high = (delay * (1.0 + ratio)).max(low);
    rng.gen_range(low..=high).round() as u64
}

pub fn retry_delay_seconds(attempt: i32) -> u64 {
    let base = exponential_delay(attempt, MAX_RETRY_SECONDS);
    let mut rng = rand::thread_rng();
    with_jitter(base, &mut rng, JITTER_RATIO).max(1)
}

#[cfg(test)]
mod tests {
    use super::*;
    use rand::rngs::StdRng;
    use rand::SeedableRng;

    #[test]
    fn exponential_backoff_grows_and_caps() {
        assert_eq!(exponential_delay(1, 600), 5);
        assert_eq!(exponential_delay(2, 600), 10);
        assert_eq!(exponential_delay(3, 600), 20);
        assert_eq!(exponential_delay(20, 60), 60);
    }

    #[test]
    fn jitter_stays_inside_band() {
        let mut rng = StdRng::seed_from_u64(92);
        for _ in 0..100 {
            let value = with_jitter(100, &mut rng, 0.2);
            assert!((80..=120).contains(&value), "unexpected jitter {value}");
        }
        assert_eq!(with_jitter(10, &mut rng, 0.0), 10);
    }

    #[test]
    fn retry_delay_is_bounded_for_high_attempts() {
        for attempt in 1..=12 {
            let delay = retry_delay_seconds(attempt);
            assert!(delay >= 1);
            let base = exponential_delay(attempt, MAX_RETRY_SECONDS);
            let low = (base as f64 * (1.0 - JITTER_RATIO)).floor() as u64;
            let high = (base as f64 * (1.0 + JITTER_RATIO)).ceil() as u64;
            assert!(delay >= low.saturating_sub(1) && delay <= high + 1);
        }
    }
}
