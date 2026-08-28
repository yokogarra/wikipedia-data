# Reproducibility Information

This repository contains the code used for an exploratory analysis of identically written two-character kanji terms in Japanese and Chinese Wikipedia.

## 1. Data and Preprocessing

The analysis uses:

* Japanese Wikipedia (`jawiki`) XML dump, dated 2025-10-20
* Chinese Wikipedia (`zhwiki`) XML dump, dated 2025-10-20

The Wikipedia dumps themselves are not redistributed in this repository.

The Japanese and Chinese Wikipedia XML dumps were preprocessed into text corpora for frequency counting, candidate filtering, and context extraction.

## 2. Candidate Extraction and Filtering

Target terms were restricted to exactly two characters in the Unicode range `U+4E00–U+9FFF`.

The Japanese corpus was tokenized using SudachiPy with the following settings:

* Split mode: `C`
* Dictionary: `SudachiDict-core==20250129`
* Minimum Japanese frequency: 1,000 occurrences
* Proper nouns (`固有名詞`) and numerals (`数詞`) were excluded

The Chinese corpus was tokenized using jieba with:

* `cut_all=False`

OpenCC with the `t2s` configuration was used for orthographic conversion.

Candidates were ranked first by aggregated Japanese converted-form frequency (`JC Freq`) in descending order, followed by Chinese frequency (`CHN Freq`) in descending order.

The first 1,000 retained terms were used as the final lexical set.

## 3. Context Extraction

For each target term, up to 30 contexts were collected from each language (`K = 30`).

Contexts were defined as sentences segmented using the following regular expression:

`[。！？\n]+`

Contexts were retained in corpus traversal order, without random sampling during context collection.

A minimum of three available contexts per language was required for the embedding analysis.

## 4. Embeddings and Cross-Linguistic Distance

Sentence representations were generated using:

`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`

The input format was:

`query: {sentence}`

Sentence embeddings were generated with `normalize_embeddings=True`.

For each target term, the available sentence embeddings were averaged separately for Japanese and Chinese to construct language-specific lexical representations.

Cross-linguistic distances between the Japanese and Chinese lexical representations were then calculated and used to rank the target terms.

**[To be added before release: the final distance calculation used in the reported analysis.]**

## 5. UMAP Visualization

UMAP (`umap-learn`) was used to obtain a two-dimensional visualization of the lexical representations.

The main parameters were:

* `n_components = 2`
* `n_neighbors = 20`
* `min_dist = 0.1`
* `metric = cosine`
* `random_state = 42`

UMAP was used only for exploratory visualization.

The rankings of the nearest and farthest terms were based on distances in the original high-dimensional representation space rather than distances in the two-dimensional UMAP projection.

## 6. GPT-4o Classification

Extreme cases were further analyzed using GPT-4o for categorical classification.

The main configuration was:

* Model: `gpt-4o-2024-08-06`
* `temperature = 0.2`
* `max_tokens = 800`
* Structured output mode: `json_schema`

Up to 30 contexts per language were used. Duplicate contexts were removed, the target form was required to occur in each retained context, and contexts longer than 300 characters were excluded.

No cosine-distance values, distance rankings, or embedding-based group labels were included in the GPT input.

The complete system prompt, user prompt, and output schema can be provided separately as:

* `prompts/system_prompt.txt`
* `prompts/user_prompt.txt`
* `prompts/output_schema.json`
