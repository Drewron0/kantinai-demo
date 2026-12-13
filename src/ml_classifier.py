"""Klasifikasi teks nota multi-output (Kategori, Masa Simpan, Profil Gizi) murni dengan NumPy.

Model diimplementasikan secara transparan (TF-IDF + Multinomial Naive Bayes +
One-vs-Rest Linear SVM + Keyword Baseline) agar mudah dijelaskan baris per baris
saat presentasi demo maupun dievaluasi lewat 5-Fold Cross-Validation.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

import numpy as np


TARGETS = ("category", "shelf_life", "nutrition")


def tokenize_with_ngrams(text: str) -> List[str]:
    """Ekstrak kata unigram, bigram, dan character n-grams (3-4 huruf) untuk menangani singkatan."""
    clean = re.sub(r"@.*$", "", text.lower())
    clean = re.sub(r"\d+(?:kg|g|gr|l|ml|pcs)?", " <NUM> ", clean)
    words = re.findall(r"[a-z]+|<NUM>", clean)
    tokens: List[str] = list(words)

    for i in range(len(words) - 1):
        tokens.append(f"bi:{words[i]}_{words[i + 1]}")

    # Character n-grams membantu membaca singkatan seperti "brs", "tlr", "mnyk", "chtz".
    joined = " ".join(w for w in words if w != "<NUM>")
    for word in joined.split():
        if len(word) >= 3:
            for n in (3, 4):
                if len(word) >= n:
                    for j in range(len(word) - n + 1):
                        tokens.append(f"c{n}:{word[j:j + n]}")
    return tokens


class TfidfVectorizerNumpy:
    """Pembangun matriks TF-IDF (sublinear TF + smoothed IDF + L2 normalization)."""

    def __init__(self) -> None:
        self.vocab: Dict[str, int] = {}
        self.idf: Optional[np.ndarray] = None

    def fit(self, texts: List[str]) -> "TfidfVectorizerNumpy":
        df: Counter[str] = Counter()
        tokenized = [tokenize_with_ngrams(t) for t in texts]
        for doc_tokens in tokenized:
            for tok in set(doc_tokens):
                df[tok] += 1

        # Pertahankan urutan deterministik agar hasil CV stabil.
        sorted_terms = sorted(df.keys())
        self.vocab = {term: idx for idx, term in enumerate(sorted_terms)}
        n_docs = len(texts)
        self.idf = np.array(
            [math.log((n_docs + 1.0) / (df[term] + 1.0)) + 1.0 for term in sorted_terms],
            dtype=np.float64,
        )
        return self

    def transform(self, texts: List[str]) -> np.ndarray:
        if self.idf is None:
            raise RuntimeError("Vectorizer belum dilatih dengan .fit().")
        mat = np.zeros((len(texts), len(self.vocab)), dtype=np.float64)
        for row_idx, text in enumerate(texts):
            counts = Counter(tokenize_with_ngrams(text))
            for term, cnt in counts.items():
                col_idx = self.vocab.get(term)
                if col_idx is not None:
                    tf = 1.0 + math.log(cnt)
                    mat[row_idx, col_idx] = tf * self.idf[col_idx]
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        norms[norms == 0.0] = 1.0
        return mat / norms


class MultinomialNaiveBayesNumpy:
    """Klasifikator Multinomial Naive Bayes dengan Laplace smoothing (alpha = 0.5)."""

    def __init__(self, alpha: float = 0.5) -> None:
        self.alpha = alpha
        self.classes: List[str] = []
        self.class_log_prior: Optional[np.ndarray] = None
        self.feature_log_prob: Optional[np.ndarray] = None

    def fit(self, X: np.ndarray, y: List[str]) -> "MultinomialNaiveBayesNumpy":
        self.classes = sorted(set(y))
        n_samples, n_features = X.shape
        n_classes = len(self.classes)
        class_counts = np.zeros(n_classes, dtype=np.float64)
        feature_counts = np.zeros((n_classes, n_features), dtype=np.float64)

        class_to_idx = {c: idx for idx, c in enumerate(self.classes)}
        for i, label in enumerate(y):
            c_idx = class_to_idx[label]
            class_counts[c_idx] += 1.0
            feature_counts[c_idx] += X[i]

        self.class_log_prior = np.log(class_counts / max(n_samples, 1))
        smoothed = feature_counts + self.alpha
        denom = smoothed.sum(axis=1, keepdims=True)
        self.feature_log_prob = np.log(smoothed / denom)
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        if self.class_log_prior is None or self.feature_log_prob is None:
            raise RuntimeError("Naive Bayes belum dilatih.")
        joint_log = X @ self.feature_log_prob.T + self.class_log_prior
        # Stabilkan softmax dengan mengurangi nilai maksimum per baris.
        shifted = joint_log - np.max(joint_log, axis=1, keepdims=True)
        probs = np.exp(shifted)
        return probs / np.sum(probs, axis=1, keepdims=True)

    def predict(self, X: np.ndarray) -> List[str]:
        probs = self.predict_proba(X)
        indices = np.argmax(probs, axis=1)
        return [self.classes[i] for i in indices]


class LinearSVMNumpy:
    """One-vs-Rest Soft-Margin Linear SVM via subgradient descent murni di NumPy."""

    def __init__(self, reg_lambda: float = 0.004, lr: float = 0.45, epochs: int = 160) -> None:
        self.reg_lambda = reg_lambda
        self.lr = lr
        self.epochs = epochs
        self.classes: List[str] = []
        self.weights: Optional[np.ndarray] = None
        self.bias: Optional[np.ndarray] = None

    def fit(self, X: np.ndarray, y: List[str]) -> "LinearSVMNumpy":
        self.classes = sorted(set(y))
        n_samples, n_features = X.shape
        n_classes = len(self.classes)
        self.weights = np.zeros((n_classes, n_features), dtype=np.float64)
        self.bias = np.zeros(n_classes, dtype=np.float64)
        y_arr = np.array(y)

        for c_idx, cls_name in enumerate(self.classes):
            y_bin = np.where(y_arr == cls_name, 1.0, -1.0)
            w = np.zeros(n_features, dtype=np.float64)
            b = 0.0
            for epoch in range(1, self.epochs + 1):
                step_lr = self.lr / (1.0 + 0.03 * epoch)
                margins = y_bin * (X @ w + b)
                active = margins < 1.0
                if np.any(active):
                    grad_w = self.reg_lambda * w - np.mean(y_bin[active, None] * X[active], axis=0)
                    grad_b = -float(np.mean(y_bin[active]))
                else:
                    grad_w = self.reg_lambda * w
                    grad_b = 0.0
                w -= step_lr * grad_w
                b -= step_lr * grad_b
            self.weights[c_idx] = w
            self.bias[c_idx] = b
        return self

    def decision_function(self, X: np.ndarray) -> np.ndarray:
        if self.weights is None or self.bias is None:
            raise RuntimeError("Linear SVM belum dilatih.")
        return X @ self.weights.T + self.bias

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        scores = self.decision_function(X)
        shifted = scores - np.max(scores, axis=1, keepdims=True)
        probs = np.exp(shifted * 2.0)
        return probs / np.sum(probs, axis=1, keepdims=True)

    def predict(self, X: np.ndarray) -> List[str]:
        scores = self.decision_function(X)
        indices = np.argmax(scores, axis=1)
        return [self.classes[i] for i in indices]


class KeywordRuleBaseline:
    """Baseline rule-based sederhana hanya mengandalkan kata baku (lemah terhadap singkatan POS)."""

    @staticmethod
    def predict_single(raw_text: str) -> Dict[str, str]:
        t = raw_text.lower()
        # Hanya memeriksa kata baku umum tanpa membaca singkatan nota seperti "brs", "tlr", "mnyk", "ssu", "ygrt".
        if any(k in t for k in ("beras", "telur", "minyak", "tepung", "gula", "sayur", "roti", "ayam", "tempe", "tahu")):
            cat = "Bahan Mentah"
        elif any(k in t for k in ("air mineral", "susu", "teh", "kopi", "yogurt", "soda")):
            cat = "Minuman"
        else:
            cat = "Jajanan Pabrik"

        if any(k in t for k in ("sayur", "roti", "tahu", "tempe", "telur")):
            shelf = "Rendah"
        elif any(k in t for k in ("beras", "tepung", "susu")):
            shelf = "Sedang"
        else:
            shelf = "Tinggi"

        if cat == "Bahan Mentah" or any(k in t for k in ("air mineral", "susu", "yogurt")):
            nut = "Pangan Pokok Bergizi"
        else:
            nut = "Jajanan Ultra-Proses"

        return {"category": cat, "shelf_life": shelf, "nutrition": nut}

    def predict_batch(self, texts: List[str], target: str) -> List[str]:
        return [self.predict_single(t)[target] for t in texts]


class MultiOutputCanteenClassifier:
    """Pembungkus lengkap klasifikasi multi-output (Kategori, Masa Simpan, Profil Gizi)."""

    def __init__(self, dataset: List[Dict[str, str]], model_type: str = "svm") -> None:
        self.dataset = dataset
        self.model_type = model_type
        self.vectorizer = TfidfVectorizerNumpy()
        self.heads: Dict[str, Any] = {}
        self._fit_from_dataset()

    def _fit_from_dataset(self) -> None:
        texts = [row["raw_text"] for row in self.dataset]
        X = self.vectorizer.fit(texts).transform(texts)
        for target in TARGETS:
            y = [row[target] for row in self.dataset]
            clf = LinearSVMNumpy() if self.model_type == "svm" else MultinomialNaiveBayesNumpy()
            clf.fit(X, y)
            self.heads[target] = clf

    def classify_item(self, text_for_model: str) -> Dict[str, Any]:
        X = self.vectorizer.transform([text_for_model])
        out: Dict[str, Any] = {}
        confidences: List[float] = []
        for target in TARGETS:
            clf = self.heads[target]
            probs = clf.predict_proba(X)[0]
            best_idx = int(np.argmax(probs))
            out[target] = clf.classes[best_idx]
            confidences.append(float(probs[best_idx]))
        out["ml_confidence"] = round(float(np.mean(confidences)), 3)
        return out

    def classify_items(self, normalized_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        enriched: List[Dict[str, Any]] = []
        for item in normalized_items:
            # Gabungkan teks mentah dan nama yang sudah dinormalisasi agar singkatan dan kata baku saling memperkuat.
            combined = f"{item['raw_text']} {item['expanded_name']}"
            preds = self.classify_item(combined)
            merged = dict(item)
            merged.update(preds)
            enriched.append(merged)
        return enriched


def compute_classification_metrics(y_true: List[str], y_pred: List[str]) -> Dict[str, Any]:
    """Hitung Accuracy, Macro-Precision, Macro-Recall, Macro-F1, dan Confusion Matrix."""
    labels = sorted(set(y_true) | set(y_pred))
    label_idx = {lbl: idx for idx, lbl in enumerate(labels)}
    cm = np.zeros((len(labels), len(labels)), dtype=int)
    for t, p in zip(y_true, y_pred):
        cm[label_idx[t], label_idx[p]] += 1

    total = max(len(y_true), 1)
    acc = float(np.trace(cm)) / total
    precisions: List[float] = []
    recalls: List[float] = []
    f1s: List[float] = []

    for i in range(len(labels)):
        tp = float(cm[i, i])
        fp = float(cm[:, i].sum() - tp)
        fn = float(cm[i, :].sum() - tp)
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        precisions.append(prec)
        recalls.append(rec)
        f1s.append(f1)

    return {
        "labels": labels,
        "accuracy": round(acc * 100.0, 2),
        "macro_precision": round(float(np.mean(precisions)) * 100.0, 2),
        "macro_recall": round(float(np.mean(recalls)) * 100.0, 2),
        "macro_f1": round(float(np.mean(f1s)) * 100.0, 2),
        "confusion_matrix": cm.tolist(),
    }


def evaluate_5fold_cv(dataset: List[Dict[str, str]]) -> Dict[str, Any]:
    """Jalankan 5-Fold Stratified Cross-Validation nyata untuk membandingkan Keyword vs NB vs Linear SVM."""
    n = len(dataset)
    # Stratified assignment menggunakan target gabungan agar semua fold punya distribusi kelas seimbang.
    buckets: Dict[str, List[int]] = defaultdict(list)
    for idx, row in enumerate(dataset):
        key = f"{row['category']}|{row['nutrition']}"
        buckets[key].append(idx)

    folds: List[List[int]] = [[] for _ in range(5)]
    ptr = 0
    for key in sorted(buckets.keys()):
        for idx in buckets[key]:
            folds[ptr % 5].append(idx)
            ptr += 1

    models = ("Keyword Baseline", "TF-IDF + Naive Bayes", "TF-IDF + Linear SVM")
    summary: Dict[str, Any] = {"dataset_size": n, "folds": 5, "per_target": {}}
    baseline_kw = KeywordRuleBaseline()

    for target in TARGETS:
        preds_store: Dict[str, List[str]] = {m: [""] * n for m in models}
        y_all = [row[target] for row in dataset]

        for val_indices in folds:
            val_set = set(val_indices)
            train_rows = [dataset[i] for i in range(n) if i not in val_set]
            val_rows = [dataset[i] for i in val_indices]

            vec = TfidfVectorizerNumpy().fit([r["raw_text"] for r in train_rows])
            X_tr = vec.transform([r["raw_text"] for r in train_rows])
            X_va = vec.transform([r["raw_text"] for r in val_rows])
            y_tr = [r[target] for r in train_rows]

            nb = MultinomialNaiveBayesNumpy().fit(X_tr, y_tr)
            svm = LinearSVMNumpy().fit(X_tr, y_tr)

            kw_preds = baseline_kw.predict_batch([r["raw_text"] for r in val_rows], target)
            nb_preds = nb.predict(X_va)
            svm_preds = svm.predict(X_va)

            for local_i, orig_i in enumerate(val_indices):
                preds_store["Keyword Baseline"][orig_i] = kw_preds[local_i]
                preds_store["TF-IDF + Naive Bayes"][orig_i] = nb_preds[local_i]
                preds_store["TF-IDF + Linear SVM"][orig_i] = svm_preds[local_i]

        summary["per_target"][target] = {
            m: compute_classification_metrics(y_all, preds_store[m]) for m in models
        }

    # Hitung rata-rata Macro-F1 lintas ketiga output sebagai ringkasan skor akhir model.
    overall: Dict[str, Dict[str, float]] = {}
    for m in models:
        overall[m] = {
            "avg_accuracy": round(float(np.mean([summary["per_target"][t][m]["accuracy"] for t in TARGETS])), 2),
            "avg_macro_f1": round(float(np.mean([summary["per_target"][t][m]["macro_f1"] for t in TARGETS])), 2),
        }
    summary["overall"] = overall
    return summary


def compute_kantin_sehat_index(classified_items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Hitung Indeks Kantin Sehat (SDG 3) berdasarkan proporsi belanja pangan bergizi vs ultra-proses."""
    total_spend = sum(float(item.get("line_total_rp", 0.0)) for item in classified_items)
    healthy_spend = sum(
        float(item.get("line_total_rp", 0.0))
        for item in classified_items
        if item.get("nutrition") == "Pangan Pokok Bergizi"
    )
    healthy_items = sum(1 for item in classified_items if item.get("nutrition") == "Pangan Pokok Bergizi")
    total_items = max(len(classified_items), 1)
    spend_score = round((healthy_spend / total_spend * 100.0) if total_spend > 0 else 0.0, 1)
    item_score = round(healthy_items / total_items * 100.0, 1)

    if spend_score >= 60.0:
        status = "Sehat & Seimbang"
    elif spend_score >= 40.0:
        status = "Cukup - Perlu Tambah Opsi Bergizi"
    else:
        status = "Waspada - Dominasi Ultra-Proses"

    return {
        "spend_based_score": spend_score,
        "item_based_score": item_score,
        "healthy_spend_rp": round(healthy_spend, 0),
        "ultra_processed_spend_rp": round(max(total_spend - healthy_spend, 0.0), 0),
        "status": status,
    }
