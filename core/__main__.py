"""``python -m core`` 等价于 ``python -m core.cli``。"""

import sys

from core.cli import main

if __name__ == "__main__":
    sys.exit(main())
