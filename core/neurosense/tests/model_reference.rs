//! The on-device model against the backend: the same 15 features, probability and gated decision as
//! backend/app/sense/model_gate.py on the windows in fixtures/python_model.jsonl (scripts/freeze_neurosense_model.py).
use neurosense::{
    ClassifierRequest, ClassifierStatus, MODEL_FEATURE_NAMES, MotionWindow, Reason, Status,
    TreeModel, model_features, score_window, score_with_model,
};
use serde::Deserialize;
use serde_json::Value;

#[derive(Deserialize)]
struct Fixture {
    name: String,
    sample_rate_hz: f64,
    accel_micro_g: Vec<[i64; 3]>,
    gyro_micro_rad_s: Option<Vec<[i64; 3]>>,
    features: Vec<Option<f64>>,
    probability: f64,
    expected: Value,
}

fn micro(v: &[[i64; 3]]) -> Vec<[f64; 3]> {
    v.iter().map(|s| s.map(|x| x as f64 / 1e6)).collect()
}

fn fixtures() -> Vec<Fixture> {
    include_str!("fixtures/python_model.jsonl")
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect()
}

fn window(f: &Fixture) -> MotionWindow {
    MotionWindow {
        sample_rate_hz: f.sample_rate_hz,
        accel: micro(&f.accel_micro_g),
        timestamps_s: None,
        gyro: f.gyro_micro_rad_s.as_deref().map(micro),
        classifier: ClassifierRequest::Model,
    }
}

#[test]
fn features_match_python() {
    for f in fixtures() {
        // A perfectly flat window has only round-off left after detrending (about 1e-17 g), so numpy and Rust pick
        // different "dominant" bins from noise. It is refused for quality before any model runs.
        if f.name == "flat" {
            continue;
        }
        let w = window(&f);
        let actual = model_features(&w.accel, w.sample_rate_hz, w.gyro.as_deref());
        for (i, name) in MODEL_FEATURE_NAMES.iter().enumerate() {
            match f.features[i] {
                None => assert!(
                    actual[i].is_nan(),
                    "{}: {name} should be missing, got {}",
                    f.name,
                    actual[i]
                ),
                Some(e) => assert!(
                    (actual[i] - e).abs() <= 1e-7 + 1e-6 * e.abs(),
                    "{}: {name} expected {e} got {}",
                    f.name,
                    actual[i]
                ),
            }
        }
    }
}

#[test]
fn probability_and_decision_match_the_backend_gate() {
    let model = TreeModel::embedded().expect("embedded model parses");
    for f in fixtures() {
        let w = window(&f);
        let actual = score_window(&w);
        let quality = f.expected["status"] == "insufficient_data"
            && !matches!(
                f.expected["reason"].as_str(),
                Some("voluntary_movement" | "uncertain_activity")
            );
        if !quality {
            let p = actual.probability.expect("model ran");
            assert!(
                (p - f.probability).abs() < 1e-5,
                "{}: p expected {} got {p}",
                f.name,
                f.probability
            );
            assert_eq!(
                actual.model_version.as_deref(),
                Some(model.model_version.as_str())
            );
        } else {
            assert_eq!(
                actual.classifier_status,
                ClassifierStatus::QualityRefused,
                "{}",
                f.name
            );
        }
        let json = serde_json::to_value(&actual).unwrap();
        for key in ["status", "reason", "activity"] {
            assert_eq!(json[key], f.expected[key], "{}: {key}", f.name);
        }
        for key in ["tremor_score", "band_low", "band_high", "dominant_hz"] {
            match (json[key].as_f64(), f.expected[key].as_f64()) {
                (Some(a), Some(e)) => assert!(
                    (a - e).abs() <= 0.100_001,
                    "{}: {key} expected {e} got {a}",
                    f.name
                ),
                (None, None) => {}
                _ => panic!("{}: {key} present on one side only", f.name),
            }
        }
    }
}

/// One leaf with a fixed margin, so the probability is exactly `p`.
fn constant_model(p: f64) -> TreeModel {
    let names: Vec<_> = MODEL_FEATURE_NAMES
        .iter()
        .map(|n| format!("\"{n}\""))
        .collect();
    TreeModel::from_json(&format!(
        r#"{{"model_version":"test","feature_version":2,"features":[{}],"not_tremor_at_or_below":0.99,
            "tremor_at_or_above":0.994,"base_score":0.0,"trees":[[{{"leaf":true,"value":{}}}]]}}"#,
        names.join(","),
        (p / (1.0 - p)).ln()
    ))
    .unwrap()
}

#[test]
fn between_the_cutoffs_is_not_sure_and_never_scored() {
    let f = &fixtures()[0];
    let w = window(f);
    let rules = score_window(&MotionWindow {
        classifier: ClassifierRequest::RulesOnly,
        ..window(f)
    });
    let r = score_with_model(&w, rules, &constant_model(0.992));
    assert_eq!(
        (r.status, r.reason),
        (Status::InsufficientData, Some(Reason::UncertainActivity))
    );
    assert_eq!(r.classifier_status, ClassifierStatus::NotSure);
    assert!(r.tremor_score.is_none());
}

#[test]
fn a_confident_model_scores_what_the_rule_withheld() {
    let f = fixtures()
        .into_iter()
        .find(|f| f.name == "brushing")
        .unwrap();
    let w = window(&f);
    let rules = score_window(&MotionWindow {
        classifier: ClassifierRequest::RulesOnly,
        ..window(&f)
    });
    assert_eq!(rules.reason, Some(Reason::VoluntaryMovement));
    let r = score_with_model(&w, rules, &constant_model(0.999));
    assert_eq!(r.status, Status::Ok);
    assert!(r.tremor_score.is_some());
}

#[test]
fn a_model_for_other_features_is_refused() {
    assert!(TreeModel::from_json(r#"{"model_version":"x","feature_version":1,"features":[],"not_tremor_at_or_below":0.1,"tremor_at_or_above":0.9,"base_score":0,"trees":[]}"#).is_err());
}
