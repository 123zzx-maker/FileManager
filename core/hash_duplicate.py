import hashlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from core.duplicate_cache import Cache


def digest(f, check):
    h = hashlib.sha256()
    with f.path.open('rb') as stream:
        while True:
            check()
            block = stream.read(1024 * 1024)
            if not block:
                break
            h.update(block)
    f.verify()
    return h.hexdigest()


def find(files, run):
    sizes = defaultdict(list)
    for f in files:
        sizes[f.size].append(f)
    candidates = [f for group in sizes.values() if len(group) > 1 for f in group]
    groups = defaultdict(list)
    cache = Cache(run.db)
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for i in range(0, len(candidates), 32):
                run.check()
                jobs = []
                for f in candidates[i:i+32]:
                    key = cache.lookup(f)
                    jobs.append((f, key, None if key else pool.submit(digest, f, run.check)))
                for f, key, job in jobs:
                    run.check()
                    try:
                        if job:
                            key = job.result()
                            cache.save(f, key)
                        else:
                            f.verify()
                            run.hits += 1
                        f.detail = key
                        groups[key].append(f)
                    except OSError as exc:
                        run.skip(f.path, exc)
                run.progress(min(i+32, len(candidates)), len(candidates), '计算 SHA-256')
    finally:
        cache.close()
    number = 0
    for group in groups.values():
        if len(group) > 1:
            number += 1
            for f in group[1:]:
                run.add(group[0], f, 1., number)
