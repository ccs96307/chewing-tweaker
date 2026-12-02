"""Qt interface entry point. Qt remains an optional dependency."""

import argparse
from pathlib import Path
import sys

from ..i18n import language, translate


def main(argv=None):
    parser = argparse.ArgumentParser(prog="chewing-tweaker-gui")
    parser.add_argument("--lang", choices=("en", "zh-TW"), default=language())
    parser.add_argument("--user-dict", type=Path)
    arguments = parser.parse_args(argv)
    try:
        from .window import launch
    except ImportError:
        print(translate(
            arguments.lang,
            "Install chewing-tweaker[gui] to use the graphical interface.",
            "請安裝 chewing-tweaker[gui] 以使用圖形介面。",
        ), file=sys.stderr)
        return 1
    return launch(arguments.lang, arguments.user_dict)
