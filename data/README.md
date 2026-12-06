# Benchmark data

`test_queries.json` contains 20 scored questions with stable IDs, five each in `easy`, `multi_step`, `retrieval`, and `hard_or_ambiguous`. Each entry has an `id`, `category`, `question`, and an `accepted_answers` list. Short answers match any accepted form after Unicode normalization, case folding, whitespace normalization, and trimming trailing sentence punctuation. An absent or empty list marks an unscored question in a custom set.

`retrieval_corpus.json` contains six excerpts from the fictional Marlow handbook. Excerpts have stable IDs, text, and keywords. The retriever ranks matching excerpts by the number of distinct matching keywords, breaks ties by ID, and returns up to two. Model calls receive question text and the evidence allowed by their mode. Accepted answers and evaluation categories are used outside model prompts.

[Evidence policy and recorded metrics](../benchmarks/README.md)
