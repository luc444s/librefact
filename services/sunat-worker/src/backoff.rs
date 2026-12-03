use rand::Rng;

/// SUNAT has not finished processing the GRE ticket (code 98).
pub const GRE_PROCESSING_DELAYS: [u64; 6] = [15, 30, 60, 120, 300, 600];

pub const TRANSIENT_BASE_SECONDS: u64 = 5;

/// Delay for a GRE ticket still in SUNAT processing.
pub fn gre_processing_delay(attempt: i32, cap_seconds: u64) -> u64 {
    let index = (attempt.max(1) as usize - 1).min(GRE_PROCESSING_DELAYS.len() - 1);
    GRE_PROCESSING_DELAYS[index].min(cap_seconds.max(1))
}

/// Exponential delay for transient failures with a hard cap.
pub fn exponential_delay(attempt: i32, cap_seconds: u64) -> u64 {
    let exponent = (attempt.max(1) as u32 - 1).min(16);
    let delay = TRANSIENT_BASE_SECONDS.saturating_mul(1u64 << exponent);
    delay.min(cap_seconds.max(1))
}

/// Apply symmetric jitter while keeping at least one second.
pub fn with_jitter<R: Rng + ?Sized>(delay: u64, rng: &mut R, ratio: f64) -> u64 {
    let ratio = ratio.clamp(0.0, 1.0);
    let delay = delay.max(1) as f64;
    let low = (delay * (1.0 - ratio)).max(1.0);
    let high = (delay * (1.0 + ratio)).max(low);
    rng.gen_range(low..=high).round() as u64
}

#[cfg(test)]
mod tests {
    use super::*;
    use rand::rngs::StdRng;
    use rand::SeedableRng;

    #[test]
    fn gre_delays_follow_the_ordered_sequence() {
        let expected = [15, 30, 60, 120, 300, 600, 600, 600];
        for (index, expected_delay) in expected.iter().enumerate() {
            assert_eq!(gre_processing_delay(index as i32 + 1, 900), *expected_delay);
        }
    }

    #[test]
    fn gre_delay_respects_the_configured_cap() {
        assert_eq!(gre_processing_delay(5, 60), 60);
        assert_eq!(gre_processing_delay(1, 10), 10);
    }

    #[test]
    fn exponential_delay_grows_and_is_capped() {
        assert_eq!(exponential_delay(1, 900), 5);
        assert_eq!(exponential_delay(2, 900), 10);
        assert_eq!(exponential_delay(3, 900), 20);
        assert_eq!(exponential_delay(20, 120), 120);
    }

    #[test]
    fn jitter_stays_inside_the_configured_band() {
        let mut rng = StdRng::seed_from_u64(66);
        for _ in 0..100 {
            let value = with_jitter(100, &mut rng, 0.2);
            assert!((80..=120).contains(&value), "unexpected jitter: {value}");
        }
        assert_eq!(with_jitter(10, &mut rng, 0.0), 10);
    }
}
