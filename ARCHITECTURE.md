# System Architecture

Complete architectural overview of the Healthcare Claim Denial Triage System.

---

## System Overview

Multi-agent AI system for automated claim denial analysis and appeal generation using:
- **LangGraph**: Multi-agent orchestration
- **OpenAI GPT-4o**: Reasoning, extraction, drafting
- **OpenAI text-embedding-3-small**: Semantic search (1536-dim)
- **ChromaDB**: Vector database for policy retrieval
- **Streamlit**: Human-in-the-loop review interface

**Key Features:**
- Pro-appeal bias with confidence-based recommendations
- Citation verification for hallucination prevention
- Processing time: 15-30 seconds per claim
- Cost: ~$0.02 per claim

---

## Complete System Flow

```mermaid
flowchart TB
    Start([User Uploads<br/>Denial PDF])
    Upload[PDF Upload<br/>via Streamlit]
    Ingest[Document Ingestion]

    subgraph Phase1[" Extraction Phase "]
        Extract[Extractor Agent<br/>GPT-4o + Pydantic]
        ValidateExt{Validation<br/>Success?}
        ErrorExt[Extraction Error]
        ExtractOut[ClaimDenial Object]
    end

    subgraph Phase2[" Retrieval Phase "]
        Retrieve[Retriever Agent<br/>OpenAI Embeddings]
        VectorSearch[Vector Search<br/>1536-dim]
        RankPolicies[Policy Ranking<br/>Top-5]
        RetrieveOut[PolicyRetrieval]
    end

    subgraph Phase3[" Reasoning Phase "]
        Reason[Policy Reasoner<br/>GPT-4o + CoT]
        DecisionLogic{Pro-Appeal<br/>Framework}
        AppealDec[Appeal Decision]
        NoAppealDec[NoAppeal Decision]
        ReasonOut[Decision Object<br/>+ Confidence]
    end

    subgraph Phase4[" Drafting Phase "]
        Draft[Appeal Drafter<br/>GPT-4o]
        DraftText[Generate Appeal<br/>with Citations]
        DraftOut[AppealDraft]
    end

    subgraph Phase5[" Verification Phase "]
        Verify[Citation Verifier<br/>Semantic Similarity]
        EmbedCheck[Embed & Compare]
        SimScore{Similarity<br/>Score OK?}
        VerifyPass[Citation Verified]
        VerifyFail[Hallucination<br/>Detected]
        VerifyOut[Verified Appeal]
    end

    subgraph Phase6[" Human Review "]
        HumanReview[Review Interface<br/>Streamlit UI]
        ShowData[Display All Tabs]
        ReviewDecision{Reviewer<br/>Decision}
        Modify[Edit Appeal]
    end

    Execute[Execute Decision<br/>Record Audit]
    Reject[Log Rejection]
    End([Complete])

    Start --> Upload
    Upload --> Ingest
    Ingest --> Extract
    Extract --> ValidateExt
    ValidateExt -->|No| ErrorExt
    ValidateExt -->|Yes| ExtractOut
    ErrorExt --> End

    ExtractOut --> Retrieve
    Retrieve --> VectorSearch
    VectorSearch --> RankPolicies
    RankPolicies --> RetrieveOut

    RetrieveOut --> Reason
    Reason --> DecisionLogic
    DecisionLogic -->|Conf >= 45%| AppealDec
    DecisionLogic -->|Conf < 45%| NoAppealDec
    AppealDec --> ReasonOut
    NoAppealDec --> ReasonOut

    ReasonOut -->|Appeal| Draft
    ReasonOut -->|NoAppeal| HumanReview

    Draft --> DraftText
    DraftText --> DraftOut
    DraftOut --> Verify

    Verify --> EmbedCheck
    EmbedCheck --> SimScore
    SimScore -->|Yes| VerifyPass
    SimScore -->|No| VerifyFail
    VerifyPass --> VerifyOut
    VerifyFail --> VerifyOut

    VerifyOut --> HumanReview
    HumanReview --> ShowData
    ShowData --> ReviewDecision
    ReviewDecision -->|Approve| Execute
    ReviewDecision -->|Modify| Modify
    ReviewDecision -->|Reject| Reject
    Modify --> Execute

    Execute --> End
    Reject --> End

    classDef startEnd fill:#e1f5e1,stroke:#333,stroke-width:2px
    classDef extract fill:#fff4e1,stroke:#333,stroke-width:2px
    classDef retrieve fill:#e1f0ff,stroke:#333,stroke-width:2px
    classDef reason fill:#ffe1f0,stroke:#333,stroke-width:2px
    classDef draft fill:#f0e1ff,stroke:#333,stroke-width:2px
    classDef verify fill:#ffe1e1,stroke:#333,stroke-width:2px
    classDef review fill:#e1ffe1,stroke:#333,stroke-width:2px
    classDef success fill:#90EE90,stroke:#333,stroke-width:2px
    classDef error fill:#FF6B6B,stroke:#333,stroke-width:2px

    class Start,End startEnd
    class Extract,ValidateExt,ExtractOut extract
    class Retrieve,VectorSearch,RankPolicies,RetrieveOut retrieve
    class Reason,DecisionLogic,AppealDec,NoAppealDec,ReasonOut reason
    class Draft,DraftText,DraftOut draft
    class Verify,EmbedCheck,SimScore,VerifyPass,VerifyFail,VerifyOut verify
    class HumanReview,ShowData,ReviewDecision,Modify review
    class Execute success
    class Reject,ErrorExt error
```

---

## Agent Details

### 1. Extractor Agent
- **Input**: PDF denial letter
- **Process**: PyMuPDF parsing → GPT-4o extraction → Pydantic validation
- **Output**: Structured ClaimDenial object
- **Error Handling**: OCR fallback (Amazon Textract), retry logic (max 3)

### 2. Retriever Agent
- **Input**: ClaimDenial object
- **Process**: Build query → OpenAI embeddings → ChromaDB vector search → Rank by similarity
- **Output**: Top-5 relevant policy documents
- **Strategy**: Cosine similarity, threshold 0.65

### 3. Policy Reasoner Agent
- **Input**: Claim + Retrieved policies
- **Process**: GPT-4o chain-of-thought reasoning with pro-appeal bias
- **Output**: Decision (APPEAL/NO_APPEAL) + Confidence (0-100%)
- **Decision Framework**:
  - 85-100%: HIGH confidence APPEAL
  - 65-84%: MODERATE confidence APPEAL
  - 45-64%: LOW confidence APPEAL
  - <45%: NO APPEAL

### 4. Appeal Drafter Agent
- **Input**: Claim + Decision + Policies
- **Process**: GPT-4o generates structured appeal letter with policy citations
- **Output**: AppealDraft with citations
- **Structure**: Summary → Denial challenge → Policy citations → Evidence → Conclusion

### 5. Citation Verifier Agent
- **Input**: AppealDraft + Source policies
- **Process**: Extract citations → Embed claims & sources → Compute similarity
- **Output**: Verification results with hallucination flags
- **Threshold**: Similarity >0.7 for verification

### 6. Human Review Interface
- **Input**: All processed data
- **Process**: Streamlit UI with 3 tabs (Data, Analysis, Appeal)
- **Output**: Approve/Modify/Reject decision
- **Features**: Editable appeal text, confidence scoring, policy references

---

## Pro-Appeal Bias Philosophy

The system acts as a **patient advocate** rather than neutral arbiter:

- **Philosophy**: Give benefit of the doubt when any reasonable appeal argument exists
- **Rationale**: Initial denials are often incorrect or based on incomplete information
- **Implementation**: Confidence-based recommendations allow nuanced decisions
- **Trade-off**: Higher false positive rate acceptable vs missing appeal opportunities

**Key Decision Points**:
- Emergency services → Automatic HIGH confidence (prior auth waived)
- Missing documentation (obtainable) → MODERATE confidence
- Coding errors (fixable) → HIGH confidence
- True duplicates / coverage terminated → NO APPEAL

---

## Technology Stack

| Component | Technology | Purpose |
|-----------|------------|---------|
| **Orchestration** | LangGraph | Multi-agent workflow coordination |
| **LLM** | OpenAI GPT-4o | Reasoning, extraction, drafting |
| **Embeddings** | text-embedding-3-small | 1536-dim semantic search |
| **Vector Store** | ChromaDB | Policy document retrieval |
| **Document Parsing** | PyMuPDF + Textract | PDF text extraction + OCR |
| **Data Validation** | Pydantic v2 | Type safety and schemas |
| **UI** | Streamlit | Human review interface |

---

## Performance Metrics

**Processing Time**:
- Extraction: ~5 seconds
- Retrieval: ~2 seconds
- Reasoning: ~5 seconds
- Drafting: ~6 seconds
- Verification: ~2 seconds
- **Total Automated**: 15-30 seconds
- **Human Review**: 2-5 minutes

**Throughput**: ~120 claims/hour (single instance with rate limiting)

**Cost per Claim**: ~$0.02 (GPT-4o + embeddings)

**Evaluation Metrics** (30 test cases):
- Target Accuracy: >80%
- False Positive Rate: <20%
- False Negative Rate: <10% (critical)
- Processing Time p99: <45s

---

## Data Flow

```
PDF Upload
    ↓
Extract structured data (claim_number, patient_name, denial_reason, etc.)
    ↓
Query vector DB for relevant policies (Top-5 by cosine similarity)
    ↓
Reason over claim + policies → Decision + Confidence
    ↓
[If APPEAL] Draft appeal letter with citations
    ↓
[If APPEAL] Verify citations against source documents
    ↓
Human review → Approve/Modify/Reject
    ↓
Execute decision + Log audit trail
```

---

## Test Data Structure

**30 Test Cases with Ground Truth**:
- 15 APPEAL cases (medical necessity, missing docs, coding errors, emergency services, etc.)
- 10 NO_APPEAL cases (duplicates, coverage terminated, exclusions, fraud, etc.)
- 5 ADVERSARIAL cases (prompt injection, fake citations, data integrity tests)

**Synthetic Data Justification**:
- Uses real ICD-10, CPT, CMS codes for realism
- No HIPAA/PHI concerns for academic use
- Reproducible evaluation benchmarks
- Comprehensive edge case coverage
- Production system accepts real policy uploads (any format: PDF/TXT/DOC/DOCX)

---

## Error Handling

**Retry Strategy**: Exponential backoff (1s, 2s, 4s) for transient errors

**Error Categories**:
- PDF parse failure → OCR fallback
- API rate limit → Backoff retry
- Invalid JSON → Clarified prompt retry
- Missing policies → Fallback policies
- Hallucination detected → Flag for human review

**Audit Trail**: All errors logged with context for debugging

---

## Security & Compliance

**PHI Protection**:
- Encryption at rest (Fernet/AES-256)
- Tokenized logging (deterministic hash)
- Minimum necessary access
- Audit trail for all operations

**HIPAA Considerations**:
- Synthetic test data avoids PHI
- Production deployment requires BAA with OpenAI
- Encryption for all PHI fields
- Access controls and logging

---

## Key Files

- `app.py`: Main Streamlit UI (2 pages: Process Claims + Evaluation)
- `evaluate_system.py`: Comprehensive evaluation script (30 test cases)
- `test_system.py`: System health check
- `services/agents/`: All 6 agent implementations
- `services/orchestrator/`: LangGraph workflow
- `services/shared/schemas/`: Pydantic data models
- `scripts/generate_realistic_data.py`: Test data generator
- `scripts/index_policies_openai.py`: Policy indexing script

---

## Future Enhancements

1. **Fine-tuned models**: Domain-specific extractors (70% cost reduction)
2. **Active learning**: Human feedback loop for continuous improvement
3. **Multi-lingual**: Spanish, Chinese, Vietnamese support
4. **Real-time updates**: Automatic policy change detection
5. **EHR integration**: HL7 FHIR connectors for clinical data
6. **Outcome tracking**: Longitudinal appeal success rates by payer

---

**Version**: 1.0
**Last Updated**: 2025-01-24
**For**: EE782 Advanced Machine Learning Project
