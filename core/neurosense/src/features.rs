//! The model's input features, version 2: a line-by-line port of backend/app/sense/features.py `extract`.
//! Accel in g with gravity, optional gyro in rad/s. Gyro features are NaN without a usable gyro, which the trees
//! treat as missing, exactly like XGBoost. The parity test (tests/model_reference.rs) holds both to the same numbers.
use rustfft::FftPlanner;

use crate::dsp::{butter_bandpass, butter_lowpass, envelope, main_axis, sosfiltfilt};
use crate::spectral::{Spectrum, detrend};

pub const MODEL_FEATURE_VERSION: u32 = 2;
pub const MODEL_FEATURE_NAMES: [&str; 15] = [
    "low_rms_g",
    "tremor_rms_g",
    "hf_rms_g",
    "dominant_hz",
    "peak_concentration",
    "frequency_drift_hz",
    "spectral_entropy",
    "harmonic_ratio",
    "envelope_cv",
    "zero_crossing_cv",
    "low_to_tremor_ratio",
    "axis_dominance",
    "gravity_angle_drift_deg",
    "gyro_tremor_rms",
    "gyro_to_accel_ratio",
];
const MIN_SAMPLES: usize = 16;
const GRAVITY_LOWPASS_HZ: f64 = 0.5;
const EPS: f64 = 1e-9;
const TREMOR: (f64, f64) = (3.0, 12.0);
const LOW: (f64, f64) = (0.3, 3.0);
const HF: (f64, f64) = (12.0, 24.0);
const PEAK_HALF_WIDTH_HZ: f64 = 1.0;

const LOW_RMS: usize = 0;
const TREMOR_RMS: usize = 1;
const HF_RMS: usize = 2;
const DOMINANT: usize = 3;
const CONCENTRATION: usize = 4;
const DRIFT: usize = 5;
const ENTROPY: usize = 6;
const HARMONIC: usize = 7;
const ENVELOPE_CV: usize = 8;
const ZERO_CROSSING_CV: usize = 9;
const LOW_TO_TREMOR: usize = 10;
const AXIS_DOMINANCE: usize = 11;
const GRAVITY_DRIFT: usize = 12;
const GYRO_RMS: usize = 13;
const GYRO_RATIO: usize = 14;

fn in_band(hz: f64, (low, high): (f64, f64)) -> bool {
    hz >= low && hz < high
}

/// features.py `_dominant`: the strongest 3-12 Hz bin, or 0 when the band is empty or silent.
fn dominant(s: &Spectrum) -> f64 {
    let mut best: Option<(f64, f64)> = None;
    for (hz, p) in s.bins() {
        if in_band(hz, TREMOR) && best.is_none_or(|(_, peak)| p > peak) {
            best = Some((hz, p));
        }
    }
    match best {
        Some((hz, p)) if p > 0.0 => hz,
        _ => 0.0,
    }
}

fn mean(x: &[f64]) -> f64 {
    x.iter().sum::<f64>() / x.len() as f64
}

fn std(x: &[f64]) -> f64 {
    let m = mean(x);
    (x.iter().map(|v| (v - m).powi(2)).sum::<f64>() / x.len() as f64).sqrt()
}

/// features.py `_cv`: coefficient of variation, 0 for one value or a near-zero mean.
fn cv(x: &[f64]) -> f64 {
    let m = mean(x);
    if x.len() > 1 && m > EPS {
        std(x) / m
    } else {
        0.0
    }
}

fn axis_only(points: &[[f64; 3]], axis: usize) -> Vec<[f64; 3]> {
    points
        .iter()
        .map(|p| std::array::from_fn(|i| if i == axis { p[axis] } else { 0.0 }))
        .collect()
}

/// numpy.array_split into three: the first remainder parts get one extra sample.
fn thirds<T>(x: &[T]) -> [&[T]; 3] {
    let mut start = 0;
    std::array::from_fn(|i| {
        let len = x.len() / 3 + usize::from(i < x.len() % 3);
        let part = &x[start..start + len];
        start += len;
        part
    })
}

/// The 15 features in MODEL_FEATURE_NAMES order.
pub fn extract(accel: &[[f64; 3]], fs: f64, gyro: Option<&[[f64; 3]]>) -> [f64; 15] {
    let mut out = [0.0; 15];
    out[GYRO_RMS] = f64::NAN;
    out[GYRO_RATIO] = f64::NAN;
    if accel.len() < MIN_SAMPLES
        || fs.is_nan()
        || fs <= 0.0
        || accel.iter().flatten().any(|v| !v.is_finite())
    {
        return out;
    }
    let mut planner = FftPlanner::new();
    let a = detrend(accel);
    let s = Spectrum::welch(&a, fs, &mut planner);
    let band_any = s.bins().any(|(hz, _)| in_band(hz, TREMOR));
    let band_p = s.band_power(TREMOR.0, TREMOR.1);
    let low_rms = s.band_power(LOW.0, LOW.1).sqrt();
    let tremor_rms = band_p.sqrt();
    let dom = dominant(&s);
    out[LOW_RMS] = low_rms;
    out[TREMOR_RMS] = tremor_rms;
    out[HF_RMS] = s.band_power(HF.0, HF.1).sqrt();
    out[DOMINANT] = dom;
    out[LOW_TO_TREMOR] = if tremor_rms > EPS {
        low_rms / (tremor_rms + EPS)
    } else {
        0.0
    };
    if band_p <= EPS || !band_any {
        return with_gyro(out, gyro, fs, tremor_rms, &mut planner);
    }

    out[CONCENTRATION] =
        s.power_where(|hz| in_band(hz, TREMOR) && (hz - dom).abs() <= PEAK_HALF_WIDTH_HZ) / band_p;
    out[DRIFT] = std(&thirds(&a).map(|part| dominant(&Spectrum::welch(part, fs, &mut planner))));

    let band: Vec<f64> = s
        .bins()
        .filter(|&(hz, _)| in_band(hz, TREMOR))
        .map(|(_, p)| p)
        .collect();
    let total: f64 = band.iter().sum();
    let entropy: f64 = band
        .iter()
        .map(|p| p / total)
        .filter(|&q| q > 0.0)
        .map(|q| -q * q.ln())
        .sum();
    out[ENTROPY] = if band.len() > 1 {
        entropy / (band.len() as f64).ln()
    } else {
        0.0
    };

    let near = |centre: f64| {
        let picked: Vec<f64> = s
            .bins()
            .filter(|&(hz, _)| (hz - centre).abs() <= PEAK_HALF_WIDTH_HZ / 2.0)
            .map(|(_, p)| p)
            .collect();
        picked
    };
    let (harm, fund) = (near(2.0 * dom), near(dom));
    let fund_sum: f64 = fund.iter().sum();
    out[HARMONIC] = if !harm.is_empty() && fund_sum > 0.0 {
        harm.iter().sum::<f64>() / fund_sum
    } else {
        0.0
    };

    let per_axis: [f64; 3] = std::array::from_fn(|i| {
        Spectrum::welch(&axis_only(&a, i), fs, &mut planner).band_power(TREMOR.0, TREMOR.1)
    });
    let axis_sum: f64 = per_axis.iter().sum();
    out[AXIS_DOMINANCE] = if axis_sum > 0.0 {
        per_axis.iter().copied().fold(f64::MIN, f64::max) / axis_sum
    } else {
        0.0
    };

    if a.len() > 27 {
        rhythm_and_tilt(&mut out, accel, &a, fs, &mut planner);
    }
    with_gyro(out, gyro, fs, tremor_rms, &mut planner)
}

/// Envelope and zero-crossing steadiness on the band-passed main axis, and how far gravity tilts.
fn rhythm_and_tilt(
    out: &mut [f64; 15],
    raw: &[[f64; 3]],
    a: &[[f64; 3]],
    fs: f64,
    planner: &mut FftPlanner<f64>,
) {
    let bandpass = butter_bandpass(4, TREMOR.0, TREMOR.1.min(0.45 * fs), fs);
    let filtered: Option<Vec<Vec<f64>>> = (0..3)
        .map(|i| sosfiltfilt(&bandpass, &a.iter().map(|p| p[i]).collect::<Vec<_>>()))
        .collect();
    let Some(filtered) = filtered else { return };
    let points: Vec<[f64; 3]> = (0..a.len())
        .map(|k| [filtered[0][k], filtered[1][k], filtered[2][k]])
        .collect();
    let axis = main_axis(&points);
    let x: Vec<f64> = points
        .iter()
        .map(|p| p[0] * axis[0] + p[1] * axis[1] + p[2] * axis[2])
        .collect();
    out[ENVELOPE_CV] = cv(&envelope(&x, planner));
    let crossings: Vec<usize> = (0..x.len() - 1)
        .filter(|&k| x[k].is_sign_negative() != x[k + 1].is_sign_negative())
        .collect();
    out[ZERO_CROSSING_CV] = if crossings.len() > 2 {
        cv(&crossings
            .windows(2)
            .map(|w| (w[1] - w[0]) as f64)
            .collect::<Vec<_>>())
    } else {
        0.0
    };

    let lowpass = butter_lowpass(2, GRAVITY_LOWPASS_HZ.min(0.45 * fs), fs);
    let g: Option<Vec<Vec<f64>>> = (0..3)
        .map(|i| sosfiltfilt(&lowpass, &raw.iter().map(|p| p[i]).collect::<Vec<_>>()))
        .collect();
    let Some(g) = g else { return };
    let norms: Vec<f64> = (0..raw.len())
        .map(|k| (g[0][k].powi(2) + g[1][k].powi(2) + g[2][k].powi(2)).sqrt())
        .collect();
    if norms.iter().any(|&n| n <= EPS) {
        return;
    }
    let u: Vec<[f64; 3]> = (0..raw.len())
        .map(|k| std::array::from_fn(|i| g[i][k] / norms[k]))
        .collect();
    let mut m: [f64; 3] =
        std::array::from_fn(|i| u.iter().map(|v| v[i]).sum::<f64>() / u.len() as f64);
    let len = (m[0] * m[0] + m[1] * m[1] + m[2] * m[2]).sqrt() + EPS;
    m = m.map(|v| v / len);
    let angles: Vec<f64> = u
        .iter()
        .map(|v| {
            (v[0] * m[0] + v[1] * m[1] + v[2] * m[2])
                .clamp(-1.0, 1.0)
                .acos()
        })
        .collect();
    out[GRAVITY_DRIFT] = std(&angles).to_degrees();
}

fn with_gyro(
    mut out: [f64; 15],
    gyro: Option<&[[f64; 3]]>,
    fs: f64,
    accel_tremor_rms: f64,
    planner: &mut FftPlanner<f64>,
) -> [f64; 15] {
    let Some(g) = gyro else { return out };
    if g.len() < MIN_SAMPLES || g.iter().flatten().any(|v| !v.is_finite()) {
        return out;
    }
    let rms = Spectrum::welch(&detrend(g), fs, planner)
        .band_power(TREMOR.0, TREMOR.1)
        .sqrt();
    out[GYRO_RMS] = rms;
    out[GYRO_RATIO] = if accel_tremor_rms > EPS {
        rms / accel_tremor_rms
    } else {
        0.0
    };
    out
}
