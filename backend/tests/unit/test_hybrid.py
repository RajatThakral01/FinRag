"""RRF fusion and noise filtering — pure logic, no indexes."""

from app.retrieval.hybrid import RRF_K, Chunk, _is_noise, rrf_fuse


def chunk(cid: str, section: str = "Item 7") -> Chunk:
    return Chunk(cid, "text", "Apple Inc.", "AAPL", section, "7", "prose", "", 2024)


def ids(chunks: list[Chunk]) -> list[str]:
    return [c.chunk_id for c in chunks]


def test_overlap_outranks_single_method():
    fused = rrf_fuse([[chunk("a"), chunk("b")], [chunk("a")]])
    assert ids(fused) == ["a", "b"]


def test_unique_chunks_from_each_list_kept_and_deduped():
    fused = rrf_fuse([[chunk("a"), chunk("v")], [chunk("a"), chunk("bm")]])
    assert sorted(ids(fused)) == ["a", "bm", "v"]


def test_score_formula():
    fused = rrf_fuse([[chunk("a")], [chunk("x"), chunk("a")]])
    a = next(c for c in fused if c.chunk_id == "a")
    assert abs(a.rrf_score - (1 / (RRF_K + 1) + 1 / (RRF_K + 2))) < 1e-12


def test_many_lists_accumulate():
    lists = [[chunk("q")] for _ in range(3)] + [[chunk("z")]]
    assert ids(rrf_fuse(lists))[0] == "q"


def test_empty():
    assert rrf_fuse([]) == []
    assert rrf_fuse([[], []]) == []


def test_noise_sections():
    assert _is_noise(chunk("a", "Item 3. Legal Proceedings"))
    assert not _is_noise(chunk("a", "Item 7. Management's Discussion"))
