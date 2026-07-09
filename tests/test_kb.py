from src import kb


def test_knowledge_base_loads_with_unique_public_chunks():
    data = kb.load_knowledge_base()
    ids = [chunk.id for chunk in data.chunks]

    assert data.version == "meridian-kb-v1"
    assert len(ids) == len(set(ids))
    assert "KB-ATM-FEES-001" in ids
    assert all(chunk.visibility == "public" for chunk in data.chunks)
    assert all(chunk.public_title for chunk in data.chunks)


def test_search_returns_stable_best_match_for_atm_fee():
    results = kb.search("out of network atm fee", top_k=2)

    assert results[0]["id"] == "KB-ATM-FEES-001"
    assert results[0]["public_title"] == "ATM withdrawal fees"


def test_retrieve_ignores_unknown_source_ids():
    chunks = kb.retrieve(["KB-ATM-FEES-001", "KB-NOT-REAL-999"])

    assert [chunk["id"] for chunk in chunks] == ["KB-ATM-FEES-001"]
    assert chunks[0]["answer_guidance"] == chunks[0]["summary"]
    assert chunks[0]["public_title"] == "ATM withdrawal fees"


def test_search_returns_no_source_for_unsupported_policy_overlap():
    assert kb.search("safe deposit box policy", top_k=3) == []
    assert kb.search("notary policy", top_k=3) == []
