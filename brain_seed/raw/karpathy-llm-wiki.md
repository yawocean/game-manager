Source: Andrej Karpathy, "LLM Wiki" gist
https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f

This file is a paraphrased summary, not the gist text. To keep the original as a source, save it
here under another name and run /ingest on it.

A model incrementally builds a persistent, interlinked markdown wiki that sits between the human
and immutable raw sources, so knowledge accumulates instead of being re-derived per question.
Layers: raw sources, wiki, schema. Operations: ingest, query, lint. index.md catalogs pages;
log.md is an append-only timeline. The human curates and asks; the model does the bookkeeping.
