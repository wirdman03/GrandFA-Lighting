//! A guarded encoder change on the absolute programmer. The journal records
//! the reference and the requested endpoint, never a sampled DMX output.
use super::{attr, Engine, Result, Value};

#[derive(Clone, Copy)]
enum Shape {
    Fan,
    Rising,
    Falling,
    Centre,
    Ends,
}

impl Shape {
    fn parse(mode: &str) -> Result<Self> {
        match mode {
            "1" => Ok(Self::Fan),
            "2" => Ok(Self::Rising),
            "3" => Ok(Self::Falling),
            "4" => Ok(Self::Centre),
            "5" => Ok(Self::Ends),
            _ => Err("Align attend un mode de 1 à 5".into()),
        }
    }

    fn divisor(self, span: i64) -> i64 {
        // Two middle ranks share the extreme on an even-sized line.
        match self {
            Self::Centre | Self::Ends => span / 2,
            _ => span,
        }
    }

    fn weight(self, j: i64, d: i64) -> i64 {
        match self {
            Self::Fan => 2 * j - d,
            Self::Rising => j,
            Self::Falling => d - j,
            Self::Centre => j.min(d - j),
            Self::Ends => d / 2 - j.min(d - j),
        }
    }
}

#[derive(Clone, Copy)]
enum Transition {
    Linear,
    Sinus,
    Slow,
    Fast,
}

// Use integer coefficients for repeatable journal playback across architectures.
// Approximate (1-cos(pi*x))/2 on the first half only, then reflect. Ten terms
// keep rounding noise below the precision of any 16-bit DMX level.
fn sinus(n: i64, d: i64) -> (i64, i64) {
    const ONE: i128 = 1_000_000_000_000;
    const PI: i128 = 3_141_592_653_590;
    if 2 * n == d {
        return (1, 2);
    }
    let x = PI * i128::from(n.min(d - n)) / i128::from(d);
    let xx = x * x / ONE;
    let mut term = ONE;
    let mut sum = 0;
    for k in 1..=10i128 {
        term = -term * xx / (ONE * (2 * k - 1) * (2 * k));
        sum -= term;
    }
    let y = if 2 * n <= d { sum } else { 2 * ONE - sum };
    (y as i64, (2 * ONE) as i64)
}

impl Transition {
    fn parse(text: &str) -> Result<Self> {
        match text {
            "LINEAR" => Ok(Self::Linear),
            "SINUS" => Ok(Self::Sinus),
            "SLOW" => Ok(Self::Slow),
            "FAST" => Ok(Self::Fast),
            _ => Err("Transition Align inconnue".into()),
        }
    }
    fn scale(self, w: i64, d: i64) -> (i64, i64) {
        let n = w.abs();
        let (num, den) = match self {
            Self::Linear => (n, d),
            Self::Sinus => sinus(n, d),
            Self::Slow => (n * n, d * d),
            Self::Fast => (d * d - (d - n) * (d - n), d * d),
        };
        (w.signum() * num, den)
    }
}

fn level(s: &str) -> Result<u16> {
    s.parse::<u16>()
        .ok()
        .filter(|n| s == n.to_string())
        .ok_or_else(|| "Align attend deux niveaux entiers de 0 à 65535".into())
}

#[cfg(test)]
#[test]
fn all_fractional_sinus_weights_are_monotone_and_fit_16_bit_bounds() {
    for d in [2i64, 3, 4, 7, 32767, 65535] {
        let mut last = -1;
        for w in -d..=d {
            let (num, den) = Transition::Sinus.scale(w, d);
            let rank = (num * 65535 + den / 2) / den;
            if w != -d {
                assert!(rank >= last);
            }
            last = rank;
            // cos(π/2) is mathematically zero. Libm can return a tiny
            // positive residue, tipping this exact half-code down by one.
            let reference = if 2 * w.abs() == d {
                32768
            } else {
                ((1.0 - (std::f64::consts::PI * w as f64 / d as f64).cos()) * 0.5 * 65535.0).round()
                    as i64
            };
            assert_eq!((num.abs() * 65535 + den / 2) / den, reference, "{w}/{d}");
        }
    }
}

impl Engine {
    pub(super) fn align(
        &mut self,
        a: &str,
        mode: &str,
        from: &str,
        to: &str,
        curve: &str,
        now: u64,
    ) -> Result<()> {
        let transition = Transition::parse(curve)?;
        let a = attr(a)?;
        let shape = Shape::parse(mode)?;
        let (origin, target) = (level(from)?, level(to)?);
        self.check_selection(a)?;
        let (rows, span) = self.grid.iter_ranks(&self.selection);
        let d = span as i64; // The grid span is always in 1..=65535.
        let divisor = shape.divisor(d);
        if divisor == 0 || self.selection.len() < 2 {
            return Err("Align requiert plusieurs rangs et un centre pour >< ou <>".into());
        }

        let delta = i64::from(target) - i64::from(origin);
        let mut staged = Vec::with_capacity(self.selection.len());
        let mut first_weight = None;
        let mut distinct = false;
        let mut changed = false;
        for (id, rank) in rows {
            let Some(&Value::Level(start)) = self.programmer.get(&(id, a)) else {
                return Err(format!(
                    "Align · ID {id} · saisir d’abord un {a} absolu fixe"
                ));
            };
            if staged.is_empty() && start != origin {
                return Err("Align · valeur de départ modifiée".into());
            }
            let weight = shape.weight(rank as i64, d);
            distinct |= *first_weight.get_or_insert(weight) != weight;
            // Round the final value, including descending half steps, as SET
            // THRU does. No clipping before interpolation or intermediate u16.
            let (weight, divisor) = transition.scale(weight, divisor);
            let numerator = i64::from(start) * divisor + delta * weight;
            let next = ((numerator + divisor / 2) / divisor).clamp(0, 65535) as u16;
            changed |= next != start;
            staged.push((id, next));
        }
        if !distinct {
            return Err("Align · la grille ne donne qu’un seul coefficient".into());
        }
        if !changed {
            return Err("Align · niveaux inchangés".into());
        }
        for (id, next) in staged {
            self.write_absolute((id, a), Value::Level(next), now);
        }
        Ok(())
    }
}
