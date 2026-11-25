import logging
import threading
import unicodedata
from typing import Dict, List, Any, Optional

from app.core.config import settings
from app.services.crisis_patterns import check_historical_plausibility
from app.services.linguistic_markers import analyze_linguistic_markers

logger = logging.getLogger(__name__)

# Model configurations
SEMANTIC_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
CLASSIFIER_MODEL = "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli"

class CrisisVerificationEngine:
    def __init__(self):
        self.classifier = None
        self.tokenizer = None
        self.similarity_model = None
        self.device = "cpu"
        self._load_lock = threading.Lock() # Thread lock for safety
        self.models_loaded = False

    def _load_models(self):
        """Lazy load models only when needed with thread safety."""
        if not settings.ENABLE_ML_MODELS or self.models_loaded:
            return

        with self._load_lock:
            # Check again once lock is acquired to prevent double loading
            if self.classifier is not None and self.similarity_model is not None:
                self.models_loaded = True
                return

            try:
                import torch
                from transformers import pipeline, AutoTokenizer, AutoModel
                self.device = "cuda" if torch.cuda.is_available() else "cpu"
                logger.info("Verification model state changed")

                if self.classifier is None:
                    self.classifier = pipeline(
                        "zero-shot-classification",
                        model=CLASSIFIER_MODEL,
                        device=0 if self.device == "cuda" else -1
                    )
                    logger.info("Verification model state changed")

                if self.tokenizer is None:
                    self.tokenizer = AutoTokenizer.from_pretrained(SEMANTIC_MODEL)
                    self.similarity_model = AutoModel.from_pretrained(SEMANTIC_MODEL).to(self.device)
                    self.similarity_model.eval()
                    logger.info("Verification model state changed")

                self.models_loaded = True
                logger.info("Verification model state changed")

            except Exception as e:
                logger.info("Verification model state changed")
                # Reset state so we can try again later
                self.classifier = None
                self.tokenizer = None
                self.similarity_model = None
                self.models_loaded = False

    def _fallback_nlp_classify(self, text: str) -> Dict[str, Any]:
        """Advisory keyword heuristic. Not a validated factuality classifier."""
        text_lower = text.lower()

        # Heuristics for categories
        crisis_score = 0.3 # Base probability

        # Check crisis indicators
        crisis_keywords = [
            "flood", "earthquake", "quake", "protest", "dharna", "roadblock",
            "blocked", "block", "fire", "accident", "blast", "emergency",
            "injured", "rescue", "help", "water", "river", "salab", "dharna",
            "تباہی", "قیامت", "ہلاکتیں", "احتجاج", "دھنا", "سیلاب", "آگ", "حادثہ"
        ]
        for kw in crisis_keywords:
            if kw in text_lower:
                crisis_score += 0.15

        # Check hyperbole markers (reduces factuality score)
        hyperbole_keywords = [
            "apocalyptic", "wipeout", "carnage", "lying", "won't tell you",
            "emergency!!!", "never seen before", "unprecedented",
            "خون کی ندیاں", "حکومت چھپا رہی ہے", "میڈیا خاموش ہے", "فوری شئیر کریں"
        ]
        hyperbole_hits = 0
        for kw in hyperbole_keywords:
            if kw in text_lower:
                hyperbole_hits += 1
                crisis_score -= 0.12

        # Length bonus (more details usually mean more factual)
        if len(text) > 100:
            crisis_score += 0.1

        # Bound score between 0.1 and 0.95
        crisis_score = max(0.1, min(0.95, crisis_score))

        # Determine main class
        if crisis_score > 0.6:
            labels = ["factual crisis report", "opinion", "spam", "sensationalist misinformation", "fake news"]
            scores = [crisis_score, (1-crisis_score)*0.4, (1-crisis_score)*0.3, (1-crisis_score)*0.2, (1-crisis_score)*0.1]
        elif hyperbole_hits > 1:
            labels = ["sensationalist misinformation", "fake news", "factual crisis report", "opinion", "spam"]
            mis_score = 0.5 + (hyperbole_hits * 0.1)
            mis_score = min(0.85, mis_score)
            scores = [mis_score, (1-mis_score)*0.5, (1-mis_score)*0.3, (1-mis_score)*0.1, (1-mis_score)*0.1]
        else:
            labels = ["opinion", "spam", "factual crisis report", "sensationalist misinformation", "fake news"]
            opinion_score = 0.4
            scores = [opinion_score, 0.25, crisis_score, 0.1, 0.05]

        # Normalize scores to sum to 1.0
        total = sum(scores)
        scores = [s / total for s in scores]

        return {
            "labels": labels,
            "scores": scores
        }

    def _fallback_bilingual_consistency(self, text_en: str, text_ur: str) -> Dict[str, Any]:
        """A smart rule-based bilingual consistency checker when semantic models are offline/loading."""
        if not text_en or not text_ur:
            return {"score": 100.0, "risk_level": "Low", "contradiction_flag": False}

        # Extract digits/numbers
        import re
        def numbers(text: str) -> set[str]:
            normalized = "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in text)
            return set(re.findall(r"\d+(?:\.\d+)?", normalized))
        nums_en = numbers(text_en)
        nums_ur = numbers(text_ur)

        contradiction_flag = False
        similarity = 0.85 # Default base similarity

        # If both contain numbers, but they don't match, that is a severe contradiction!
        if nums_en and nums_ur:
            if nums_en != nums_ur:
                similarity -= 0.40
                contradiction_flag = True
            else:
                similarity += 0.10 # Numbers match, higher trust

        # Length correlation fallback
        ratio = min(len(text_en), len(text_ur)) / max(len(text_en), len(text_ur))
        if ratio < 0.2: # One is extremely short, the other is long
            similarity -= 0.15

        similarity = max(0.1, min(1.0, similarity))

        risk_level = "Low"
        if similarity < 0.5:
            risk_level = "High"
        elif similarity < 0.7:
            risk_level = "Medium"

        return {
            "score": round(similarity * 100, 2),
            "risk_level": risk_level,
            "contradiction_flag": contradiction_flag
        }

    def _get_embedding(self, text: str):
        import torch
        self._load_models()
        if not self.models_loaded or self.similarity_model is None or self.tokenizer is None:
            raise RuntimeError("Embeddings requested but semantic model is not loaded.")
        inputs = self.tokenizer(text, return_tensors="pt", padding=True, truncation=True, max_length=512).to(self.device)
        with torch.no_grad():
            outputs = self.similarity_model(**inputs)
        # Exclude padding from mean pooling.
        mask = inputs["attention_mask"].unsqueeze(-1).expand(outputs.last_hidden_state.size()).float()
        pooled = (outputs.last_hidden_state * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9)
        return pooled.cpu().numpy()[0]

    def check_bilingual_consistency(self, text_en: str, text_ur: str) -> Dict[str, Any]:
        """Check if English and Urdu descriptions are semantically similar."""
        if not text_en or not text_ur:
            return {"score": 50, "assessed": False, "risk_level": "Unknown", "note": "Only one language provided", "contradiction_flag": False}

        if not self.models_loaded:
            logger.info("Verification model state changed")
            return self._fallback_bilingual_consistency(text_en, text_ur)

        try:
            emb_en = self._get_embedding(text_en)
            emb_ur = self._get_embedding(text_ur)

            import numpy as np
            from scipy.spatial.distance import cosine
            # Calculate cosine similarity (1.0 is identical, 0.0 is completely different)
            similarity = 1 - cosine(emb_en, emb_ur)

            if np.isnan(similarity):
                raise ValueError("Cosine similarity calculated as NaN")

            risk_level = "Low"
            if similarity < 0.5:
                risk_level = "High"
            elif similarity < 0.7:
                risk_level = "Medium"

            return {
                "score": round(max(0.0, min(1.0, float(similarity))) * 100, 2),
                "risk_level": risk_level,
                "contradiction_flag": similarity < 0.5
            }
        except Exception as e:
            logger.info("Verification model state changed")
            return self._fallback_bilingual_consistency(text_en, text_ur)

    def verify_report(
        self,
        title: str,
        description: str,
        category: str,
        location: str,
        reporter_trust_score: int,
        title_ur: Optional[str] = None,
        description_ur: Optional[str] = None,
        has_image: bool = False,
        has_voice: bool = False,
        duplicates: Optional[Dict[str, Any]] = None,
        suspicious_threshold: int = 40
    ) -> Dict[str, Any]:
        # Models are loaded by the application lifecycle, never by a request.

        # 1. Linguistic Marker Analysis
        linguistic_res = analyze_linguistic_markers(description, description_ur or "")

        # 2. NLP Anomaly Detection
        text_to_classify = f"{title}. {description}"
        if description_ur:
            text_to_classify += f" {description_ur}"
        # Roman Urdu / Urdu crisis vocabulary normalized to canonical English terms.
        from app.services.text_normalize import canonical_terms
        hints = canonical_terms(text_to_classify)
        if hints:
            text_to_classify += " " + " ".join(hints)

        candidate_labels = ["factual crisis report", "fake news", "sensationalist misinformation", "spam", "opinion"]
        used_model = False

        if self.models_loaded and self.classifier is not None:
            try:
                nlp_output = self.classifier(text_to_classify, candidate_labels, multi_label=False)
                used_model = True
                factual_idx = nlp_output['labels'].index("factual crisis report")
                nlp_score = nlp_output['scores'][factual_idx] * 100
                nlp_class = nlp_output['labels'][0]
                nlp_confidence = nlp_output['scores'][0]
            except Exception as e:
                logger.info("Verification model state changed")
                nlp_output = self._fallback_nlp_classify(text_to_classify)
                factual_idx = nlp_output['labels'].index("factual crisis report")
                nlp_score = nlp_output['scores'][factual_idx] * 100
                nlp_class = nlp_output['labels'][0]
                nlp_confidence = nlp_output['scores'][0]
        else:
            logger.info("Verification model state changed")
            nlp_output = self._fallback_nlp_classify(text_to_classify)
            factual_idx = nlp_output['labels'].index("factual crisis report")
            nlp_score = nlp_output['scores'][factual_idx] * 100
            nlp_class = nlp_output['labels'][0]
            nlp_confidence = nlp_output['scores'][0]

        # 3. Historical Pattern Cross-Reference
        historical_res = check_historical_plausibility(category, location)

        # 4. Bilingual Consistency
        consistency_res = self.check_bilingual_consistency(description, description_ur or "")

        # Calculate Final AI Trust Rating (Weighted)
        final_rating = (
            linguistic_res["score"] * 0.25 +
            nlp_score * 0.30 +
            historical_res["score"] * 0.20 +
            consistency_res["score"] * 0.15 +
            reporter_trust_score * 0.10
        )

        # Bonus for providing multimedia evidence
        media_bonus = 0
        if has_image:
            media_bonus += 3
        if has_voice:
            media_bonus += 2

        final_rating = min(100, final_rating + media_bonus)
        # Repeat submissions lower, independent nearby corroboration raises, the advisory score.
        if duplicates:
            final_rating = max(0, min(100, final_rating + duplicates["adjustment"]))

        # Text analysis cannot independently verify factual accuracy.
        tier = "Flagged" if final_rating < suspicious_threshold else "Needs Review"

        # Collect Flags
        all_flags = linguistic_res["flags"]
        if nlp_class != "factual crisis report":
            all_flags.append(f"AI Model suspected: {nlp_class} ({round(nlp_confidence*100,1)}%)")
        if consistency_res["contradiction_flag"]:
            all_flags.append("High semantic contradiction between English and Urdu reports")
        if historical_res["plausibility"] == "Low":
            all_flags.append("Low historical plausibility for this region/season")
        if duplicates:
            all_flags.extend(duplicates["flags"])

        recommendation = "Awaiting independent volunteer review. Automated analysis does not establish factual accuracy."

        return {
            "mode": "ml" if used_model else "heuristic",
            "ai_trust_rating": round(final_rating),
            "tier": tier,
            "should_broadcast": False,
            "analysis": {
                "linguistic": linguistic_res,
                "nlp": {
                    "score": round(nlp_score, 2),
                    "classification": nlp_class,
                    "confidence": round(nlp_confidence, 4)
                },
                "historical": historical_res,
                "consistency": consistency_res,
                **({"duplicates": duplicates} if duplicates else {})
            },
            "flags": all_flags,
            "recommendation": recommendation
        }



verification_engine = CrisisVerificationEngine()
