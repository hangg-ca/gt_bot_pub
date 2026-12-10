"""
10_wiki_search.py: hybrid search over the markdown wiki.           PSEUDOCODE.

Once the wiki outgrew Grep (hundreds of bilingual pages, plus a large feed of
research digests), the chief needed sub-second ranked recall, including for
paraphrases ("that GPU price thing we talked about") and cross-lingual queries.

    keyword side   SQLite FTS5 / BM25          (stdlib, always available)
    meaning side   bge-m3 dense embeddings     (local GPU, warm server, optional)
    fusion         reciprocal-rank fusion (RRF)

    wiki_search.py search "<query>" [--limit 8] [--type topic]  -> JSON hits + snippets
"""

RRF_K = 60

# ---------------------------------------------------------------- keyword index

def refresh_index():
    # Self-maintaining: every search first re-indexes new/changed/deleted files by
    # mtime. No separate reindex cron to forget about. The index DB lives OUTSIDE
    # the wiki, so git, backup and lint never see it. Safe to delete, it rebuilds.
    for page in changed_pages_since_last_index():
        fts.upsert(path=page.path, name=page.name, type=page.type,
                   body=page.text,
                   body_cjk=cjk_bigrams(page.text))   # see below

def cjk_bigrams(text):
    # FTS5's unicode61 tokenizer treats a run of Chinese characters as ONE token,
    # so "消费电子" would only match itself. Index overlapping bigrams instead:
    # "消费电子" -> "消费 费电 电子". Bigram the query the same way.
    return expand_cjk_runs_to_bigrams(text)


# ---------------------------------------------------------------- semantic side

def semantic_candidates(query, k=30):
    # A local server keeps bge-m3 + the vector matrix warm on 127.0.0.1. It starts
    # on demand and exits after 30 min idle. First query after a cold start: ~15 s.
    # Chunks are heading-anchored and keyed by content hash, so editing one section
    # re-embeds only that section.
    server = ensure_embed_server_running()
    return server.query(query, k=k)                   # [(page, best_chunk_score), ...]


# ---------------------------------------------------------------- fusion

def search(query, limit=8, type_filter=None):
    refresh_index()
    kw = fts.match(query_terms(query) + cjk_bigrams(query), limit=30)   # BM25 ranked
    try:
        sem = semantic_candidates(query)
        mode = "hybrid"
    except Exception as e:                            # env missing, GPU error, timeout
        sem, mode = [], "fts"                         # degrade silently, report it

    scores = defaultdict(float)
    for rank, hit in enumerate(kw, 1):
        scores[hit.path] += weight(hit.path) / (RRF_K + rank)
    for rank, hit in enumerate(sem, 1):
        scores[hit.path] += weight(hit.path) / (RRF_K + rank)
    # weight(): verbatim source dumps (e.g. raw podcast transcripts) count half.
    # Their sheer volume otherwise floods conversational queries.

    ranked = sorted(scores, key=scores.get, reverse=True)
    return {"mode": mode,
            "hits": [hit_json(p, snippet=best_snippet(p, query)) for p in ranked
                     if not type_filter or page_type(p) == type_filter][:limit]}
