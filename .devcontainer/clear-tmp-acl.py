"""Remove /tmp's default access-control list when the container starts.

A Codespace's /tmp carries one, every folder made there inherits it, and the account store
refuses a folder with an access-control list, so the tests that make one fail.
"""

import os
import sys

DEFAULT_ACL = "system.posix_acl_default"


def main(folder: str = "/tmp") -> None:  # nosec B108
    # Folders already there keep the list they inherited and pass it on, so they are cleared too.
    with os.scandir(folder) as entries:
        folders = [folder, *(e.path for e in entries if e.is_dir(follow_symlinks=False))]
    for path in folders:
        if DEFAULT_ACL in os.listxattr(path):
            os.removexattr(path, DEFAULT_ACL)


if __name__ == "__main__":
    main(*sys.argv[1:])
