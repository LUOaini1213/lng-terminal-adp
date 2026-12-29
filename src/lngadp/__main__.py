import sys

from . import billing, study

if __name__ == "__main__":
    billing.main() if sys.argv[1:] == ["bills"] else study.main()
