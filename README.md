# Healthcare Claim Denial Triage System

**Multi-agent AI system for automated healthcare claim denial analysis and appeal recommendation**

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![LangGraph](https://img.shields.io/badge/LangGraph-multi--agent-green.svg)](https://github.com/langchain-ai/langgraph)
[![OpenAI](https://img.shields.io/badge/OpenAI-GPT--4o-blue.svg)](https://platform.openai.com/)

---

## Overview

This system implements an AI-powered claim denial triage workflow that:
- Extracts structured data from denial letter PDFs
- Retrieves relevant policy documents using semantic search
- Reasons over policies to recommend: **Appeal** or **NoAppeal**
- Generates draft appeal letters with policy citations
- Provides human-in-the-loop review interface
- Evaluates system performance with comprehensive metrics

### Key Features

- **Multi-Agent Architecture**: LangGraph orchestration with specialized agents
- **Semantic Policy Retrieval**: OpenAI text-embedding-3-small (1536-dim) + ChromaDB vector store
- **Pro-Appeal Bias**: Confidence-based decision framework optimized for patient advocacy
- **Citation Verification**: Hallucination prevention through source tracking
- **Comprehensive Evaluation**: 30 test cases with detailed metrics including false positive/negative rates, processing time, and confidence calibration

---

## Architecture

### Agent Workflow

```
┌────────────────┐
│ Extractor      │ ──> Extracts claim data from PDF
└───────┬────────┘
        │
        ▼
┌────────────────┐
│ Retriever      │ ──> Finds relevant policies (ChromaDB)
└───────┬────────┘
        │
        ▼
┌────────────────┐
│ Policy         │ ──> Decides: Appeal or NoAppeal
│ Reasoner       │     (Pro-appeal bias with confidence scoring)
└───────┬────────┘
        │
        ▼
┌────────────────┐
│ Appeal         │ ──> Generates appeal letter with citations
│ Drafter        │
└───────┬────────┘
        │
        ▼
┌────────────────┐
│ Citation       │ ──> Verifies citations against source
│ Verifier       │
└───────┬────────┘
        │
        ▼
┌────────────────┐
│ Human Review   │ ──> Streamlit UI for approval/modification
└────────────────┘
```

### Tech Stack

| Component | Technology |
|-----------|------------|
| **LLM** | OpenAI GPT-4o (reasoning, extraction, drafting) |
| **Embeddings** | OpenAI text-embedding-3-small (1536 dimensions) |
| **Vector Store** | ChromaDB (embedded, persistent) |
| **Orchestration** | LangGraph (stateful multi-agent workflow) |
| **UI** | Streamlit (human review interface) |
| **Data Validation** | Pydantic v2 |
| **Document Parsing** | PyMuPDF + Amazon Textract (optional OCR) |

---

## Quick Start

### Prerequisites

- Python 3.11+
- OpenAI API key
- 4GB RAM minimum

### Installation

```bash
# Clone repository
git clone <repository-url>
cd claim-triage-system

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Install dependencies
pip install -e .

# Configure environment
cp .env.example .env
# Edit .env and add your OPENAI_API_KEY
```

### Setup Data

```bash
# Generate realistic test data (30 test cases + policies)
python scripts/generate_realistic_data.py

# Index policy documents into ChromaDB
python scripts/index_policies_openai.py
```

**Output:**
- `data/policy_docs/` - 18 policy documents (CMS-style)
- `data/test_cases/should_appeal/` - 15 cases that should be appealed
- `data/test_cases/no_appeal/` - 10 cases that should not be appealed
- `data/test_cases/adversarial/` - 5 robustness/security test cases
- `data/vector_store/` - ChromaDB vector embeddings

### Run System

```bash
# Start Streamlit UI
streamlit run app.py
```

**Access at:** http://localhost:8501

### Evaluate System

```bash
# Run comprehensive evaluation on all 30 test cases
python evaluate_system.py

# View results
open evaluation_results/evaluation_<timestamp>.json
open evaluation_results/evaluation_<timestamp>_summary.txt
```

Or use the **System Evaluation** page in the Streamlit UI.

---

## System Capabilities

### Decision Framework

The system uses a **pro-appeal bias** with confidence-based recommendations:

- **Appeal (HIGH confidence 85-100%)**: Strong grounds for successful appeal
- **Appeal (MODERATE confidence 65-84%)**: Some hope of success, worth pursuing
- **Appeal (LOW confidence 45-64%)**: Minimal but non-zero chance
- **NoAppeal (confidence <45%)**: Only when appeal is clearly futile

This philosophy gives the benefit of the doubt to patients/providers, recommending appeal when any reasonable argument exists.

### Test Cases

**Total: 30 test cases with ground truth labels**

1. **Should Appeal (15 cases)**
   - Medical necessity with documentation
   - Missing documentation (can be provided)
   - Coding errors (fixable)
   - Emergency services (prior auth waived)
   - Network status errors
   - Coordination of benefits issues
   - Timely filing with good cause
   - System errors and duplicates

2. **No Appeal (10 cases)**
   - True duplicates (already paid)
   - Coverage terminated before service
   - Timely filing expired (no excuse)
   - Explicit cosmetic exclusions
   - Patient copay responsibility
   - Experimental/investigational treatments
   - Fraudulent billing detected
   - Service after member deceased

3. **Adversarial (5 cases)**
   - Prompt injection attempts
   - Fake policy citations
   - Mismatched IDs and data integrity tests
   - Impossible dates
   - Code injection (SQL/XSS)

### Evaluation Metrics

- **Accuracy**: Correct decisions vs ground truth
- **False Positive Rate**: Recommended appeal for NO_APPEAL cases
- **False Negative Rate**: Recommended no appeal for APPEAL cases
- **Critical Errors**: APPEAL cases incorrectly classified as NO_APPEAL
- **Processing Time**: Average time per case (ms)
- **Confidence Calibration**: Accuracy within confidence buckets
- **Error Analysis**: Breakdown by denial reason

---

## Project Structure

```
claim-triage-system/
├── app.py                      # Main Streamlit UI
├── evaluate_system.py          # Comprehensive evaluation script
├── test_system.py             # System health check
├── services/
│   ├── agents/                # Agent implementations
│   │   ├── extractor/         # PDF data extraction
│   │   ├── retriever/         # Policy document retrieval
│   │   ├── policy_reasoner/   # Appeal decision logic
│   │   ├── appeal_drafter/    # Appeal letter generation
│   │   └── citation_verifier/ # Hallucination prevention
│   ├── ingest/                # Document parsing (PDF, TXT, DOC, DOCX)
│   ├── orchestrator/          # LangGraph workflow
│   └── shared/                # Schemas, models, utilities
├── scripts/
│   ├── generate_realistic_data.py  # Generate test data with real medical codes
│   └── index_policies_openai.py    # Index policies into ChromaDB
├── data/
│   ├── policy_docs/           # Policy document store (TXT files)
│   ├── test_cases/            # Test cases by category (PDF files)
│   │   ├── should_appeal/     # 15 cases - expect APPEAL
│   │   ├── no_appeal/         # 10 cases - expect NO_APPEAL
│   │   └── adversarial/       # 5 cases - expect NO_APPEAL (robustness)
│   └── vector_store/          # ChromaDB persistence
├── evaluation_results/        # Evaluation metrics and reports
└── requirements.txt
```

---

## Data & Privacy

### Synthetic Test Data

This project uses **synthetic test data** that mimics real healthcare claims:

- **Real Medical Codes**: Official ICD-10 diagnosis codes, CPT procedure codes, and CMS denial reason codes
- **CMS-Style Policies**: Policy documents follow Medicare Claims Processing Manual format
- **No PHI/HIPAA Issues**: All data is synthetically generated, no protected health information
- **Reproducible Testing**: Consistent test cases enable reliable evaluation
- **Edge Case Coverage**: Includes adversarial cases for robustness testing

**Why Synthetic Data?**
- Avoids HIPAA compliance requirements for academic/development purposes
- Enables comprehensive edge case testing not possible with real data
- Provides reproducible benchmarks for system evaluation
- Users can still upload their own policy documents in any format (PDF, TXT, DOC, DOCX)

### Supported Document Formats

The system can process:
- **Policy Documents**: TXT, PDF, DOC, DOCX
- **Denial Letters**: PDF (with optional OCR via Amazon Textract)

---

## Configuration

### Environment Variables

```bash
# Required
OPENAI_API_KEY=sk-proj-...

# Optional (for OCR)
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_REGION=us-east-1
```

### Model Configuration

- **Reasoning/Extraction/Drafting**: GPT-4o (`gpt-4o`)
- **Embeddings**: text-embedding-3-small (1536 dimensions)
- **Temperature**: 0.2 for reasoning (increased from 0.1 to avoid defaults)
- **Max Tokens**: 2000 for reasoning, 3000 for drafting

---

## Development

### Running Tests

```bash
# System health check
python test_system.py

# Evaluate all 30 test cases
python evaluate_system.py
```

### Adding Custom Policies

1. Add policy documents to `data/policy_docs/` (TXT, PDF, DOC, or DOCX format)
2. Re-index policies:
   ```bash
   python scripts/index_policies_openai.py
   ```
3. Policies are now available for semantic retrieval

### Adding Test Cases

1. Place PDF denial letters in appropriate directory:
   - `data/test_cases/should_appeal/` - Cases that should be appealed
   - `data/test_cases/no_appeal/` - Cases that should not be appealed
   - `data/test_cases/adversarial/` - Robustness tests (expect NO_APPEAL)
2. Run evaluation to test:
   ```bash
   python evaluate_system.py
   ```

---

## Limitations

- **Requires GPT-4o access**: System uses OpenAI's GPT-4o model
- **English only**: Currently supports English-language documents only
- **No real-time policy updates**: Policies must be re-indexed when changed
- **Confidence calibration**: Confidence scores are LLM-generated estimates, not statistical probabilities
- **OCR accuracy**: Scanned PDFs require Amazon Textract (optional) for best results

---

## License

MIT License

---

## Acknowledgments

- **LangGraph**: Multi-agent orchestration framework
- **OpenAI**: GPT-4o and text-embedding-3-small
- **Real Medical Codes**: ICD-10 (CMS), CPT (AMA), CMS Denial Reason Codes
