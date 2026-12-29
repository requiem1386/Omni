
from __future__ import annotations

from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer
from sklearn.svm import LinearSVC
from sklearn.model_selection import StratifiedKFold

from ai_engine.ml.classification.text_normalizer import normalize_texts


RANDOM_STATE = 42
CALIBRATION_FOLDS = 3


def build_classifier() -> Pipeline:
    """
    Build the bilingual OMNI AI agent classification pipeline.

    Features:
        - Persian and English text normalization
        - Word-level TF-IDF
        - Character-level TF-IDF
        - Combined feature extraction
        - LinearSVC classification
        - Probability calibration

    Supported classes:
        - general
        - research
        - coding
        - content
        - social_media
        - data_analysis
        - file_management
        - automation
        - browser
        - communication
    """

    # ---------------------------------------------------------
    # 1. Word-level feature extraction
    # ---------------------------------------------------------

    word_vectorizer = TfidfVectorizer(
        analyzer="word",
        ngram_range=(1, 2),
        min_df=1,
        max_df=1.0,
        sublinear_tf=True,
        strip_accents=None,
        lowercase=False,
        token_pattern=r"(?u)\b\w+\b",
    )

    # ---------------------------------------------------------
    # 2. Character-level feature extraction
    # ---------------------------------------------------------

    character_vectorizer = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(2, 5),
        min_df=1,
        max_df=1.0,
        sublinear_tf=True,
        lowercase=False,
    )

    # ---------------------------------------------------------
    # 3. Combine word and character features
    # ---------------------------------------------------------

    feature_extractor = FeatureUnion(
        transformer_list=[
            ("word_features", word_vectorizer),
            ("character_features", character_vectorizer),
        ],
        transformer_weights={
            "word_features": 1.0,
            "character_features": 1.0,
        },
        n_jobs=None,
    )

    # ---------------------------------------------------------
    # 4. Cross-validation for probability calibration
    # ---------------------------------------------------------

    cross_validation = StratifiedKFold(
        n_splits=CALIBRATION_FOLDS,
        shuffle=True,
        random_state=RANDOM_STATE,
    )

    # ---------------------------------------------------------
    # 5. Base classification model
    # ---------------------------------------------------------

    base_classifier = LinearSVC(
        C=1.0,
        class_weight="balanced",
        random_state=RANDOM_STATE,
        max_iter=10000,
        dual="auto",
    )

    # ---------------------------------------------------------
    # 6. Probability calibration
    # ---------------------------------------------------------

    calibrated_classifier = CalibratedClassifierCV(
        estimator=base_classifier,
        method="sigmoid",
        cv=cross_validation,
    )

    # ---------------------------------------------------------
    # 7. Complete ML pipeline
    # ---------------------------------------------------------

    pipeline = Pipeline(
        steps=[
            (
                "normalizer",
                FunctionTransformer(
                    normalize_texts,
                    validate=False,
                ),
            ),
            (
                "features",
                feature_extractor,
            ),
            (
                "classifier",
                calibrated_classifier,
            ),
        ]
    )

    return pipeline
