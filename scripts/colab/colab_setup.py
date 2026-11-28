"""Imports Flotilla on Colab and checks the grader before anything is graded.

    python scripts/colab/colab_setup.py        # from the repo root; exits non-zero if the grader is not sane

F31 (bge_lr) was pickled before the 2026-11-26 package split, when the module was flotilla.strategy_router; alias()
maps that old name to flotilla.routers.strategy_router so pickle.load finds LRRouter.
"""
import sys


def alias() -> None:
    from flotilla.routers import strategy_router
    sys.modules.setdefault("flotilla.strategy_router", strategy_router)


def main() -> None:
    alias()
    from flotilla.routers.label_loop import assert_grader_sane
    print("grader sanity cases passed:", assert_grader_sane())


if __name__ == "__main__":
    main()
