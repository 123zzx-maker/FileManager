import sqlite3


class Cache:
    def __init__(self, path):
        path.parent.mkdir(exist_ok=True, parents=True)
        self.db = sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS hashes
            (path TEXT PRIMARY KEY, stamp TEXT, digest TEXT)""")

    def lookup(self, f):
        row = self.db.execute("SELECT digest FROM hashes WHERE path=? AND stamp=?",
                              (str(f.path), repr(f.stamp))).fetchone()
        return row[0] if row else None

    def save(self, f, digest):
        self.db.execute("INSERT OR REPLACE INTO hashes VALUES (?,?,?)",
                        (str(f.path), repr(f.stamp), digest))

    def close(self):
        self.db.commit()
        self.db.close()
