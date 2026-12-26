"""
errors.py: one kind of error for problems the USER can fix (a missing client, a bad date in
settings.json, a model not run yet...). Library code raises UserError with a plain-English
message; it never stops the whole program itself.

  - On the command line, the message is printed plainly (no wall of Python error text).
  - In the app, app.py catches it and shows it as a red message box on the page.

Any other error is a bug and still shows the full Python details, so it can be fixed.
"""

import sys


class UserError(Exception):
    """A problem the user can fix; the message says how."""


def _print_user_errors_plainly(kind, error, details):
    if issubclass(kind, UserError):
        print(f"\n{error}\n", file=sys.stderr)
    else:
        _default_hook(kind, error, details)


# Installed when this file is first imported (every TrueMix command imports it through src.core).
_default_hook = sys.excepthook
sys.excepthook = _print_user_errors_plainly
