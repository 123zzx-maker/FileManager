import hashlib
from PIL import Image, ImageOps


def find(files, run):
    import imagehash
    import numpy as np
    images = []
    for i, f in enumerate(files, 1):
        run.check()
        try:
            with Image.open(f.path) as src:
                img = ImageOps.exif_transpose(src)
                w, h = img.size
                rgba = img.convert('RGBA')
                pixels = hashlib.sha256(rgba.tobytes()).digest()
                # Premultiply alpha so hidden RGB does not dominate the comparison.
                thumb = rgba.convert('RGBa').resize((8, 8), Image.Resampling.BOX)
                colors = np.asarray(thumb, dtype=np.float32).reshape(64, 4)
                visible = Image.new('RGB', img.size, 'white')
                visible.paste(rgba, mask=rgba.getchannel('A'))
                key = int(str(imagehash.phash(visible, hash_size=8)), 16)
            f.verify()
            f.detail = f'{w}×{h}'
            images.append((w*h, f, key, colors, (w, h, pixels)))
        except Exception as exc:
            run.skip(f.path, exc)
        run.progress(i, len(files), '提取结构与颜色')
    images.sort(key=lambda item: -item[0])
    if not images:
        return
    palette = np.stack([item[3] for item in images])
    for i, (_, f, key, colors, identity) in enumerate(images):
        for start in range(0, i, 256):
            run.check()
            # Compare corresponding cells. Use the largest channel RMS error.
            delta = palette[start:min(i, start+256)] - colors
            errors = np.sqrt(np.mean(delta**2, axis=1)).max(axis=1)
            for j, error in enumerate(errors, start):
                _, other, prev, _, other_identity = images[j]
                structure = 1 - (prev ^ key).bit_count() / 64
                score = min(structure, 1 - float(error) / 255)
                if identity != other_identity:
                    score = min(score, 0.9999)
                run.add(other, f, score)
        run.progress(i+1, len(images), '核对结构与颜色')
