# AOR (Automated Ontology Resource)

AOR is an end-to-end pipeline that ingests heterogeneous data, extracts concepts, hierarchies and relations, and produces a reusable ontology resource in a standardized format (RDF/OWL). It combines NLP, machine learning and LLMs, and includes a human validation step to ensure the quality and consistency of the result.

## Features

- **Multi-format ingestion**: PDF, web pages, CSV, JSON, XML, databases
- **Concept extraction**: term candidates, synonym grouping, clustering
- **Hierarchy detection**: "is-a" (taxonomy) relations
- **Relation extraction**: domain-specific relations using NLP and LLMs
- **Ontology export**: RDF/OWL (Turtle, RDF/XML)
- **Visualization**: interactive concept graph
- **Human validation**: web interface to accept or reject proposed relations
- **Evaluation**: precision/recall against a reference ontology

## Status

🚧 Work in progress. The project is under active development and no feature
has been fully validated yet.

| Feature | Status |
|---|---|
| Local LLM client (Ollama) |  In progress |
| Base agent class (LangChain) |  In progress |
| Concept and relation extraction |  Planned |
| OWL export (Turtle, RDF/XML) | Planned |
| RAG on the ontology |  Planned |
| MCP server |  Planned |
| Human validation interface |  Planned |
| Evaluation (precision/recall) |  Planned |

## Architecture

```
Source (PDF, web, CSV, JSON, XML, DB)
        │
        ▼
   File type detection  →  Splitting
        │
        ▼
   Extraction agents (LLM)  ←──  RAG (reference ontologies)
        │
        ▼
   OWL builder (owlready2 / rdflib)
        │
        ▼
   Reasoner validation  →  Human validation (Streamlit)
        │
        ▼
   Ontology export (Turtle, RDF/XML)
```

## Tech stack

Python · Ollama · LangChain · owlready2 / rdflib · Streamlit · MCP

## LLM

## LLM

AOR calls its LLM through a single function, `generate()`. The provider is set
with `LLM_PROVIDER` in `.env`:

- `groq` (cloud): no local LLM in RAM. Prompts and images are sent to Groq,
  so only synthetic data is used for now.
- `ollama` (local, `qwen2.5:3b`): data sent to the model stays on the machine.
## Installation

```bash
git clone https://github.com/Thibhan/A_O_R.git
cd A_O_R
conda create -n A_O_R python=3.11
conda activate A_O_R
pip install -r requirements.txt

ollama pull qwen2.5:3b
```

## Usage

Coming soon.

## Project structure

```
Agent/            base agent class and specialized agents
LLM/              local LLM client (Ollama)
RAG/              retrieval over the ontology
MCP/              MCP server exposing the tools
Streamlit/        web interface for human validation
Data_Ressource/   data sources and ontology resources
```

## Roadmap

- [ ] Extraction agents with a strict JSON schema
- [ ] OWL generation and reasoner validation loop
- [ ] RAG on reference vocabularies (schema.org, FOAF)
- [ ] MCP server
- [ ] Evaluation against a reference ontology