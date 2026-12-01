//! The trained tremor model on the device: XGBoost trees exported from the backend's ONNX file by
//! scripts/export_neurosense_model.py and embedded at build time (model/tremor_model.json). It mirrors
//! backend/app/sense/model_gate.py: the same features, the same float32 comparisons, the same cutoffs.
use std::sync::OnceLock;

use serde::Deserialize;

use crate::features::{MODEL_FEATURE_NAMES, MODEL_FEATURE_VERSION};

#[derive(Deserialize)]
struct Node {
    leaf: bool,
    #[serde(default)]
    feature: usize,
    #[serde(default)]
    threshold: f32,
    #[serde(default)]
    yes: usize,
    #[serde(default)]
    no: usize,
    #[serde(default)]
    missing_yes: bool,
    #[serde(default)]
    value: f64,
}

#[derive(Deserialize)]
pub struct TreeModel {
    pub model_version: String,
    pub feature_version: u32,
    pub features: Vec<String>,
    pub not_tremor_at_or_below: f64,
    pub tremor_at_or_above: f64,
    base_score: f64,
    trees: Vec<Vec<Node>>,
}

impl TreeModel {
    pub fn from_json(json: &str) -> Result<Self, String> {
        let model: TreeModel = serde_json::from_str(json).map_err(|e| e.to_string())?;
        if model.feature_version != MODEL_FEATURE_VERSION || model.features != MODEL_FEATURE_NAMES {
            return Err(format!(
                "model trained on feature version {}, this scorer computes {MODEL_FEATURE_VERSION}",
                model.feature_version
            ));
        }
        if !(0.0..1.0).contains(&model.not_tremor_at_or_below)
            || model.not_tremor_at_or_below >= model.tremor_at_or_above
            || model.tremor_at_or_above > 1.0
        {
            return Err("cutoffs must satisfy 0 <= low < high <= 1".into());
        }
        for tree in &model.trees {
            for node in tree.iter().filter(|n| !n.leaf) {
                if node.feature >= MODEL_FEATURE_NAMES.len()
                    || node.yes >= tree.len()
                    || node.no >= tree.len()
                {
                    return Err("tree refers to a missing node or feature".into());
                }
            }
        }
        Ok(model)
    }

    /// The embedded model, parsed once. None only if the embedded file is broken (then the rules decide).
    pub fn embedded() -> Option<&'static TreeModel> {
        static MODEL: OnceLock<Option<TreeModel>> = OnceLock::new();
        MODEL
            .get_or_init(|| TreeModel::from_json(include_str!("../model/tremor_model.json")).ok())
            .as_ref()
    }

    /// Probability of tremor. Features are compared as float32, as onnxruntime does; NaN follows `missing_yes`.
    pub fn probability(&self, features: &[f64; 15]) -> f64 {
        let x = features.map(|v| v as f32);
        let mut margin = self.base_score;
        for tree in &self.trees {
            let mut i = 0;
            // A depth guard so a malformed tree can never loop.
            for _ in 0..tree.len() {
                let n = &tree[i];
                if n.leaf {
                    break;
                }
                let v = x[n.feature];
                let yes = if v.is_nan() {
                    n.missing_yes
                } else {
                    v < n.threshold
                };
                i = if yes { n.yes } else { n.no };
            }
            margin += tree[i].value;
        }
        1.0 / (1.0 + (-margin).exp())
    }
}
