"""Remove /tmp's default access-control list when the container starts.

A Codespace's /tmp carries one, every folder made there inherits it, and the account store
refuses a folder with an access-control list, so the tests that make one fail.
"""

import os
import sys

DEFAULT_ACL = "system.posix_acl_default"


def main(folder: str = "/tmp") -> None:  # nosec B108
    if DEFAULT_ACL in os.listxattr(folder):
        os.removexattr(folder, DEFAULT_ACL)


if __name__ == "__main__":
    main(*sys.argv[1:])
