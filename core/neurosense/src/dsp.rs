//! Signal processing the v2 model features need, each matching the SciPy call in backend/app/sense/features.py:
//! Butterworth design (`butter(..., output="sos")`), zero-phase filtering (`sosfiltfilt`, odd padding and
//! steady-state initial conditions), the analytic-signal envelope (`hilbert`) and the main axis (`svd`).
use rustfft::{FftPlanner, num_complex::Complex};
use std::f64::consts::PI;

type C = Complex<f64>;

/// One biquad: [b0, b1, b2, a0, a1, a2] with a0 = 1, as a SciPy sos row.
pub(crate) type Section = [f64; 6];

/// Analog Butterworth prototype poles, as scipy.signal.buttap.
fn prototype(order: usize) -> Vec<C> {
    (0..order)
        .map(|i| {
            let m = -(order as f64) + 1.0 + 2.0 * i as f64;
            -C::from_polar(1.0, PI * m / (2.0 * order as f64))
        })
        .collect()
}

/// Pre-warped analog frequency for a cutoff in Hz, as scipy's iirfilter with fs (internal fs = 2).
fn warp(hz: f64, fs: f64) -> f64 {
    4.0 * (PI * (2.0 * hz / fs) / 2.0).tan()
}

/// Digital poles and gain from analog ones by the bilinear transform (internal fs = 2), as bilinear_zpk.
fn bilinear(poles: &[C], zeros: &[C], gain: f64) -> (Vec<C>, f64) {
    let fs2 = C::new(4.0, 0.0);
    let num: C = zeros.iter().map(|z| fs2 - z).product();
    let den: C = poles.iter().map(|p| fs2 - p).product();
    (
        poles.iter().map(|p| (fs2 + p) / (fs2 - p)).collect(),
        gain * (num / den).re,
    )
}

/// Pairs complex-conjugate poles into biquads; `zeros` gives each section's numerator before the gain.
fn sections(poles: &[C], numerator: [f64; 3], gain: f64) -> Vec<Section> {
    let mut out: Vec<Section> = poles
        .iter()
        .filter(|p| p.im > 0.0)
        .map(|p| {
            [
                numerator[0],
                numerator[1],
                numerator[2],
                1.0,
                -2.0 * p.re,
                p.norm_sqr(),
            ]
        })
        .collect();
    assert_eq!(
        out.len() * 2,
        poles.len(),
        "Butterworth poles come in conjugate pairs"
    );
    for v in &mut out[0][..3] {
        *v *= gain;
    }
    out
}

/// `butter(order, hz, btype="low", fs=fs, output="sos")` for an even order.
pub(crate) fn butter_lowpass(order: usize, hz: f64, fs: f64) -> Vec<Section> {
    let wo = warp(hz, fs);
    let poles: Vec<C> = prototype(order).iter().map(|p| p * wo).collect();
    let (digital, gain) = bilinear(&poles, &[], wo.powi(order as i32));
    // Every zero sits at z = -1: (1 + z^-1)^2 per section.
    sections(&digital, [1.0, 2.0, 1.0], gain)
}

/// `butter(order, [low, high], btype="band", fs=fs, output="sos")`.
pub(crate) fn butter_bandpass(order: usize, low: f64, high: f64, fs: f64) -> Vec<Section> {
    let (w1, w2) = (warp(low, fs), warp(high, fs));
    let (wo, bw) = ((w1 * w2).sqrt(), w2 - w1);
    let mut poles = Vec::with_capacity(2 * order);
    for p in prototype(order) {
        let p = p * bw / 2.0;
        let root = (p * p - wo * wo).sqrt();
        poles.push(p + root);
        poles.push(p - root);
    }
    let zeros = vec![C::new(0.0, 0.0); order];
    let (digital, gain) = bilinear(&poles, &zeros, bw.powi(order as i32));
    // Zeros at z = +1 and z = -1, one of each per section: (1 - z^-2).
    sections(&digital, [1.0, 0.0, -1.0], gain)
}

/// Steady-state initial conditions for a step of height 1, as scipy.signal.sosfilt_zi.
fn sos_zi(sos: &[Section]) -> Vec<[f64; 2]> {
    let mut scale = 1.0;
    sos.iter()
        .map(|s| {
            let (b, a) = (&s[..3], &s[3..]);
            // lfilter_zi for a biquad: solve (I - companion(a)^T) zi = b[1:] - a[1:] * b[0].
            let (r0, r1) = (b[1] - a[1] * b[0], b[2] - a[2] * b[0]);
            let (m00, m01, m10, m11) = (1.0 + a[1], -1.0, a[2], 1.0);
            let det = m00 * m11 - m01 * m10;
            let zi = [(r0 * m11 - m01 * r1) / det, (m00 * r1 - m10 * r0) / det];
            let out = [scale * zi[0], scale * zi[1]];
            scale *= b.iter().sum::<f64>() / a.iter().sum::<f64>();
            out
        })
        .collect()
}

/// Transposed direct form II through every section, starting from `zi * x0`.
fn sosfilt(sos: &[Section], x: &[f64], zi: &[[f64; 2]], x0: f64) -> Vec<f64> {
    let mut y = x.to_vec();
    for (s, z) in sos.iter().zip(zi) {
        let (mut z0, mut z1) = (z[0] * x0, z[1] * x0);
        for v in &mut y {
            let input = *v;
            let out = s[0] * input + z0;
            z0 = s[1] * input - s[4] * out + z1;
            z1 = s[2] * input - s[5] * out;
            *v = out;
        }
    }
    y
}

/// The padding scipy's sosfiltfilt uses by default: 3 * (2 * sections + 1), less shared zero tails.
pub(crate) fn padlen(sos: &[Section]) -> usize {
    let zero_b2 = sos.iter().filter(|s| s[2] == 0.0).count();
    let zero_a2 = sos.iter().filter(|s| s[5] == 0.0).count();
    3 * (2 * sos.len() + 1 - zero_b2.min(zero_a2))
}

/// scipy.signal.sosfiltfilt(sos, x) with its defaults (padtype="odd"). None when x is too short to pad.
pub(crate) fn sosfiltfilt(sos: &[Section], x: &[f64]) -> Option<Vec<f64>> {
    let edge = padlen(sos);
    let n = x.len();
    if n <= edge {
        return None;
    }
    let mut ext = Vec::with_capacity(n + 2 * edge);
    ext.extend((1..=edge).rev().map(|i| 2.0 * x[0] - x[i]));
    ext.extend_from_slice(x);
    ext.extend((1..=edge).map(|i| 2.0 * x[n - 1] - x[n - 1 - i]));
    let zi = sos_zi(sos);
    let forward = sosfilt(sos, &ext, &zi, ext[0]);
    let mut back: Vec<f64> = forward.iter().rev().copied().collect();
    let y0 = back[0];
    back = sosfilt(sos, &back, &zi, y0);
    back.reverse();
    Some(back[edge..edge + n].to_vec())
}

/// |scipy.signal.hilbert(x)|: the envelope from the FFT analytic signal, no padding.
pub(crate) fn envelope(x: &[f64], planner: &mut FftPlanner<f64>) -> Vec<f64> {
    let n = x.len();
    let mut buf: Vec<C> = x.iter().map(|&v| C::new(v, 0.0)).collect();
    planner.plan_fft_forward(n).process(&mut buf);
    for (k, v) in buf.iter_mut().enumerate() {
        let h = if k == 0 || (n.is_multiple_of(2) && k == n / 2) {
            1.0
        } else if k < n.div_ceil(2) {
            2.0
        } else {
            0.0
        };
        *v *= h;
    }
    planner.plan_fft_inverse(n).process(&mut buf);
    buf.iter().map(|v| v.norm() / n as f64).collect()
}

/// The direction of greatest variance (the first right-singular vector of the centred data), by Jacobi.
/// Its sign is arbitrary, as in numpy; the features that use it do not depend on the sign.
pub(crate) fn main_axis(points: &[[f64; 3]]) -> [f64; 3] {
    let n = points.len() as f64;
    let mean: [f64; 3] = std::array::from_fn(|i| points.iter().map(|p| p[i]).sum::<f64>() / n);
    let mut m = [[0.0; 3]; 3];
    for p in points {
        for i in 0..3 {
            for j in 0..3 {
                m[i][j] += (p[i] - mean[i]) * (p[j] - mean[j]);
            }
        }
    }
    let mut v = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]];
    for _ in 0..50 {
        let off = m[0][1].abs() + m[0][2].abs() + m[1][2].abs();
        if off <= 1e-15 * (m[0][0].abs() + m[1][1].abs() + m[2][2].abs()).max(f64::MIN_POSITIVE) {
            break;
        }
        for (p, q) in [(0, 1), (0, 2), (1, 2)] {
            if m[p][q] == 0.0 {
                continue;
            }
            let theta = (m[q][q] - m[p][p]) / (2.0 * m[p][q]);
            let t = theta.signum() / (theta.abs() + (theta * theta + 1.0).sqrt());
            let t = if theta == 0.0 { 1.0 } else { t };
            let (c, s) = (1.0 / (t * t + 1.0).sqrt(), t / (t * t + 1.0).sqrt());
            for row in &mut m {
                let (mkp, mkq) = (row[p], row[q]);
                row[p] = c * mkp - s * mkq;
                row[q] = s * mkp + c * mkq;
            }
            for k in 0..3 {
                let (mpk, mqk) = (m[p][k], m[q][k]);
                m[p][k] = c * mpk - s * mqk;
                m[q][k] = s * mpk + c * mqk;
            }
            for row in &mut v {
                let (vp, vq) = (row[p], row[q]);
                row[p] = c * vp - s * vq;
                row[q] = s * vp + c * vq;
            }
        }
    }
    let best = (0..3).max_by(|&a, &b| m[a][a].total_cmp(&m[b][b])).unwrap();
    [v[0][best], v[1][best], v[2][best]]
}

#[cfg(test)]
mod tests {
    use super::*;

    // Coefficients printed by scipy 1.x: butter(4, [3, 12], btype="band", fs=50, output="sos") gives an overall
    // gain whose product of b0s is 0.0345; the sections' a-polynomials must hold the same poles in some order.
    #[test]
    fn bandpass_has_unit_gain_at_its_centre_and_blocks_dc() {
        let sos = butter_bandpass(4, 3.0, 12.0, 50.0);
        assert_eq!(sos.len(), 4);
        assert_eq!(padlen(&sos), 27);
        let gain = |hz: f64| {
            let z = C::from_polar(1.0, -2.0 * PI * hz / 50.0);
            sos.iter()
                .map(|s| {
                    (C::new(s[0], 0.0) + z * s[1] + z * z * s[2])
                        / (C::new(1.0, 0.0) + z * s[4] + z * z * s[5])
                })
                .product::<C>()
                .norm()
        };
        assert!(gain(0.0) < 1e-12);
        let centre = (50.0 / PI) * ((warp(3.0, 50.0) * warp(12.0, 50.0)).sqrt() / 4.0).atan();
        assert!(
            (gain(centre) - 1.0).abs() < 1e-9,
            "centre gain {}",
            gain(centre)
        );
    }

    #[test]
    fn lowpass_passes_dc() {
        let sos = butter_lowpass(2, 0.5, 50.0);
        assert_eq!(padlen(&sos), 9);
        let dc: f64 = sos
            .iter()
            .map(|s| (s[0] + s[1] + s[2]) / (1.0 + s[4] + s[5]))
            .product();
        assert!((dc - 1.0).abs() < 1e-12);
        let y = sosfiltfilt(&sos, &[2.0; 40]).unwrap();
        assert!(y.iter().all(|v| (v - 2.0).abs() < 1e-9));
    }

    #[test]
    fn envelope_of_a_steady_sine_is_flat() {
        let x: Vec<f64> = (0..500)
            .map(|i| 0.3 * (2.0 * PI * 5.0 * i as f64 / 50.0).sin())
            .collect();
        let e = envelope(&x, &mut FftPlanner::new());
        assert!(e[50..450].iter().all(|v| (v - 0.3).abs() < 1e-6));
    }
}
