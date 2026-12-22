"""Only pinned fictional captions and PNGs can reach the evaluation provider."""

import json
from dataclasses import dataclass
from hashlib import sha256

from app.benchmark import FIXTURES, fingerprint
from app.contracts import Post, PrivateDevelopmentInput
from app.extraction.__main__ import fingerprint as batch_hash
from app.extraction.images import MAX_BYTES, preprocess
from app.extraction.ocr import OcrError, OcrResult, recognize

MEDIA = FIXTURES / "eval-media"
# Review changed content before replacing either digest, even for a partial run.
MANIFEST = "a1402b64419f9a5971b24ad3bb72b1a1448ebd4a842d6644475707d7a5ecccbe"
APPROVED = "79c4b7c973adbca4e492036c19706e659f25d88e6287ecf6d6856bc38e2ce724"
Prepared = tuple[Post, bytes, OcrResult]


@dataclass(frozen=True)
class Case:
    batch: PrivateDevelopmentInput
    images: dict[str, bytes]

    def prepare(self) -> list[Prepared]:
        items = []
        for post in self.batch.posts:
            image = preprocess(self.images[post.image_ref], post.image_ref)
            ocr = recognize(image)
            if ocr.status == "low_quality":
                raise OcrError("ocr_low_quality")
            items.append((post, image.png, ocr))
        return items


def source_hash(post: Post, png: bytes, ocr: OcrResult) -> str:
    return fingerprint(
        [
            post.model_dump(),
            sha256(png).hexdigest(),
            ocr.status,
            [[w.text, w.box.model_dump(), w.line] for w in ocr.words],
        ]
    )


def load_cases(*, confirmed: bool) -> dict[str, Case]:
    meta = MEDIA / "posts.json"
    if meta.is_symlink() or MEDIA.is_symlink():
        raise ValueError("unapproved_fixture")
    manifest = json.loads(meta.read_text(encoding="utf-8"))
    if fingerprint(manifest) != MANIFEST:
        raise ValueError("unapproved_fixture")
    cases, digests = {}, {}
    for cid, posts in manifest.items():
        batch = PrivateDevelopmentInput(posts=posts, fictional_authorized=confirmed)
        images = {}
        for post in batch.posts:
            path = MEDIA / post.image_ref
            if path.is_symlink() or not path.is_file():
                raise ValueError("unapproved_fixture")
            with path.open("rb") as stream:
                images[post.image_ref] = stream.read(MAX_BYTES + 1)
        digests[cid] = batch_hash(batch, images)
        cases[cid] = Case(batch, images)
    if fingerprint(digests) != APPROVED:
        raise ValueError("unapproved_fixture")
    return cases
