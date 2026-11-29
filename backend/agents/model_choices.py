"""The models that can be suggested: scikit-learn's own list, read from the installed version, never written by hand.

The LLM names a model by its scikit-learn class (RandomForestClassifier); Python checks the name against this list
for the problem type, so a model that doesn't exist, or doesn't fit (a regressor for a yes/no target), is refused.
Every name on the list can be imported and run by the notebook, because it comes from the installed package.
"""
import inspect
import re
from functools import lru_cache
from typing import Dict, Optional

from sklearn.utils import all_estimators

from ..models import AnalysisPlan

# What scikit-learn calls each kind of model, by our problem type. No target means finding groups
KIND_BY_PROBLEM = {"classification": "classifier", "regression": "regressor", "clustering": "cluster"}
# One simple, standard starting point per kind, used when the AI suggestions are unavailable
BASELINE = {"classifier": "LogisticRegression", "regressor": "LinearRegression", "cluster": "KMeans"}
# The end of a class name that only says which kind it is ("RandomForestClassifier" -> "Random forest")
KIND_SUFFIX = re.compile(r"(Classifier|Regressor)$")
WORD = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def _runs_on_its_own(estimator: type) -> bool:
    """False for models that need another model passed in (voting, stacking, one-vs-rest): they have a setting
    without a default. Found by looking at the class itself, so no list of names is kept."""
    try:
        parameters = inspect.signature(estimator.__init__).parameters.values()
    except (TypeError, ValueError):
        return False
    return all(
        p.default is not inspect.Parameter.empty or p.name == "self" or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD)
        for p in parameters
    )


@lru_cache(maxsize=None)
def available_models(kind: str) -> Dict[str, type]:
    """Every scikit-learn model of this kind ("classifier", "regressor" or "cluster") that runs on its own."""
    return {name: cls for name, cls in all_estimators(type_filter=kind) if _runs_on_its_own(cls)}


def model_kind(plan: AnalysisPlan) -> Optional[str]:
    """The kind of model this plan needs, or None when it can't be told (a target whose kind is unclear)."""
    if plan.target_column is None:
        return "cluster"
    return KIND_BY_PROBLEM.get(plan.problem_type)


def display_name(class_name: str) -> str:
    """A reader-friendly name made from the class name: "HistGradientBoostingClassifier" -> "Hist gradient boosting".

    Acronyms stay as written (SVC, MLP). Both the classifier and the regressor of one family get the same name.
    """
    words = WORD.findall(KIND_SUFFIX.sub("", class_name)) or [class_name]
    shown = [w if (len(w) > 1 and w.isupper()) else w.lower() for w in words]
    first = shown[0]
    shown[0] = first if first.isupper() else first.capitalize()
    return " ".join(shown)
