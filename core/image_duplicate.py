from PIL import Image, ImageOps


def find(files, run):
    import imagehash
    images = []
    for i, f in enumerate(files, 1):
        run.check()
        try:
            with Image.open(f.path) as src:
                img = ImageOps.exif_transpose(src)
                w, h = img.size
                key = int(str(imagehash.phash(img, hash_size=8)), 16)
            f.verify()
            f.detail = f'{w}×{h}'
            images.append((w*h, f, key))
        except Exception as exc:
            run.skip(f.path, exc)
        run.progress(i, len(files), '提取 pHash')
    images.sort(key=lambda item: -item[0])
    for i, (_, f, key) in enumerate(images):
        run.check()
        for j in range(i):
            _, other, prev = images[j]
            run.add(other, f, 1 - (prev ^ key).bit_count()/64)
        run.progress(i+1, len(images), '计算汉明距离')
