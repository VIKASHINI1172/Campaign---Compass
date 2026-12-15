"""Open static kickoff databases without journals or write access."""
import sqlite3
from contextlib import closing, contextmanager, ExitStack

if __package__:
    from .data_loader import DATA
else:
    from data_loader import DATA


@contextmanager
def databases():
    with ExitStack() as stack:
        result = {}
        for path in sorted(DATA.glob("*.sqlite")):
            db = stack.enter_context(closing(sqlite3.connect(
                path.as_uri() + "?mode=ro&immutable=1", uri=True)))
            db.row_factory = sqlite3.Row
            result[path.stem] = db
        yield result
