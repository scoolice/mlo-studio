"""Start MLO Studio. Usage: python run.py [project.mlo.json]"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mlo_studio.app import main  # noqa: E402

if __name__ == "__main__":
    main()
