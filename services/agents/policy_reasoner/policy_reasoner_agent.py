"""
Policy Reasoner Agent implementation.
Uses LLM to reason over claim denials and retrieved policies to make decisions.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID

import instructor
from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from services.agents.retriever.retriever_agent import RetrievalResult
from services.shared.schemas.audit import AuditEvent, AuditEventType
from services.shared.schemas.claim import ClaimDenial
from services.shared.schemas.decision import Decision, DecisionRationale, DecisionType
from services.shared.utils import get_logger, get_settings

logger = get_logger(__name__)


class ReasoningOutput(BaseModel):
    """Structured output from LLM reasoning."""

    decision: str = Field(..., description="Decision: Appeal, NoAppeal, or Escalate")
    summary: str = Field(..., description="Brief summary of reasoning")
    detailed_explanation: str = Field(..., description="Detailed explanation")
    supporting_evidence: list[str] = Field(..., description="Key evidence points")
    confidence_score: float = Field(..., ge=0.0, le=1.0, description="Confidence in decision")
    risk_factors: list[str] = Field(default_factory=list, description="Identified risks")
    alternative_interpretations: Optional[str] = Field(
        None, description="Alternative interpretations considered"
    )
    requires_escalation: bool = Field(default=False, description="Whether to escalate")
    escalation_reason: Optional[str] = Field(None, description="Reason for escalation")


class ReasoningResult(BaseModel):
    """Result from policy reasoner agent."""

    decision: Decision
    audit_events: list[AuditEvent]
    processing_time_ms: float


class PolicyReasonerAgent:
    """
    Policy Reasoner Agent that evaluates claim denials against policies.
    Decides: Appeal | NoAppeal | Escalate
    """

    def __init__(self) -> None:
        self.settings = get_settings()
        self.logger = logger.bind(agent="policy_reasoner")

        # Initialize OpenAI client with Instructor
        self.client = instructor.from_openai(
            AsyncOpenAI(api_key=self.settings.openai_api_key)
        )

    async def reason_about_denial(
        self,
        claim_denial: ClaimDenial,
        retrieval_result: RetrievalResult,
        claim_id: Optional[UUID] = None,
    ) -> ReasoningResult:
        """
        Reason about whether to appeal a claim denial.

        Args:
            claim_denial: The claim denial to evaluate
            retrieval_result: Retrieved policy documents
            claim_id: Optional claim ID for audit

        Returns:
            ReasoningResult with decision and audit trail
        """
        start_time = datetime.utcnow()
        audit_events = []

        self.logger.info(
            "starting_reasoning",
            denial_id=str(claim_denial.denial_id),
            denial_reason=claim_denial.denial_reason.value,
        )

        # Audit event for reasoning start
        audit_events.append(
            AuditEvent(
                event_type=AuditEventType.POLICY_EVALUATED,
                claim_id=claim_id or claim_denial.claim_id,
                denial_id=claim_denial.denial_id,
                agent_name="policy_reasoner_agent",
                description="Starting policy-based reasoning",
                metadata={
                    "denial_reason": claim_denial.denial_reason.value,
                    "policies_consulted": len(retrieval_result.retrieved_documents),
                },
            )
        )

        try:
            # Perform LLM-based reasoning
            reasoning_output = await self._llm_reason(claim_denial, retrieval_result)

            # Map decision string to enum
            decision_type = self._map_decision_type(reasoning_output.decision)

            # If requires escalation, override decision
            if reasoning_output.requires_escalation:
                decision_type = DecisionType.ESCALATE

            # Build decision rationale
            rationale = DecisionRationale(
                summary=reasoning_output.summary,
                detailed_explanation=reasoning_output.detailed_explanation,
                supporting_policy_references=[
                    doc.document_id for doc in retrieval_result.retrieved_documents[:5]
                ],
                supporting_evidence=reasoning_output.supporting_evidence,
                confidence_score=reasoning_output.confidence_score,
                risk_factors=reasoning_output.risk_factors,
                alternative_interpretations=reasoning_output.alternative_interpretations,
            )

            # Create decision object
            decision = Decision(
                claim_id=claim_id or claim_denial.claim_id,
                denial_id=claim_denial.denial_id,
                decision_type=decision_type,
                rationale=rationale,
                policy_version="v1.0",
                model_version=self.settings.openai_model,
                escalation_reason=reasoning_output.escalation_reason,
                requires_specialist=(
                    "medical_director" if reasoning_output.requires_escalation else None
                ),
                num_policies_consulted=len(retrieval_result.retrieved_documents),
                num_evidence_pieces=len(reasoning_output.supporting_evidence),
            )

            # Success audit event
            audit_events.append(
                AuditEvent(
                    event_type=AuditEventType.DECISION_MADE,
                    claim_id=claim_id or claim_denial.claim_id,
                    denial_id=claim_denial.denial_id,
                    agent_name="policy_reasoner_agent",
                    description=f"Decision made: {decision_type.value}",
                    success=True,
                    metadata={
                        "decision": decision_type.value,
                        "confidence": reasoning_output.confidence_score,
                        "policies_consulted": len(retrieval_result.retrieved_documents),
                    },
                )
            )

            end_time = datetime.utcnow()
            processing_time_ms = (end_time - start_time).total_seconds() * 1000

            # Update decision with processing time
            object.__setattr__(decision, "processing_time_ms", processing_time_ms)

            self.logger.info(
                "reasoning_complete",
                denial_id=str(claim_denial.denial_id),
                decision=decision_type.value,
                confidence=reasoning_output.confidence_score,
                processing_time_ms=processing_time_ms,
            )

            return ReasoningResult(
                decision=decision,
                audit_events=audit_events,
                processing_time_ms=processing_time_ms,
            )

        except Exception as e:
            self.logger.error(
                "reasoning_failed", denial_id=str(claim_denial.denial_id), error=str(e)
            )

            # Error audit event
            audit_events.append(
                AuditEvent(
                    event_type=AuditEventType.SYSTEM_ERROR,
                    claim_id=claim_id or claim_denial.claim_id,
                    denial_id=claim_denial.denial_id,
                    agent_name="policy_reasoner_agent",
                    description="Policy reasoning failed",
                    success=False,
                    error_message=str(e),
                )
            )

            raise

    async def _llm_reason(
        self, claim_denial: ClaimDenial, retrieval_result: RetrievalResult
    ) -> ReasoningOutput:
        """
        Use LLM to reason about the denial and policies.

        Args:
            claim_denial: Claim denial
            retrieval_result: Retrieved policies

        Returns:
            Structured reasoning output
        """
        # Build context from retrieved policies
        policy_context = self._build_policy_context(retrieval_result)

        reasoning_prompt = f"""You are an objective medical billing analyst with expertise in insurance policies, healthcare regulations, and claims adjudication. Your goal is to provide FAIR, UNBIASED analysis of whether a claim denial should be appealed.

## Claim Denial Information:
- Denial Reason: {claim_denial.denial_reason.value}
- Denial Explanation: {claim_denial.denial_reason_text}
- Claim ID: {claim_denial.claim_id}
- Confidence in Extraction: {claim_denial.confidence_score or 'N/A'}

## Relevant Policy Context:
{policy_context}

## OBJECTIVE Decision Guidelines by Denial Type:

### For DUPLICATE_SUBMISSION denials:
- **NO_APPEAL** if: Identical claim was already paid/processed (same patient, date, CPT, provider, amount)
- **APPEAL** if: Claims are for different dates of service, different procedures, or system error is evident
- Analysis: Check for original claim references, payment history, date discrepancies

### For CODING_ERROR/CPT_MISMATCH denials:
- **APPEAL** if: Correct code can be identified with supporting documentation OR corrected claim submission is viable
- **NO_APPEAL** if: The billed code is fundamentally inappropriate for the service rendered
- Analysis: Review documentation quality, procedure description, diagnosis support

### For INSUFFICIENT_DOCUMENTATION denials:
- **APPEAL** if: Required documentation exists and can be submitted (e.g., medical records, therapy notes, clinical rationale)
- **NO_APPEAL** if: Required documentation does not exist or cannot reasonably be obtained
- Analysis: Identify what's missing, assess likelihood of obtaining it

### For ELIGIBILITY_TERMINATED denials:
- **NO_APPEAL** if: Coverage definitively ended BEFORE service date with no exceptions or errors
- **APPEAL** if: Service date is within active coverage OR coverage termination date is disputed OR retroactive coverage applies
- Analysis: Compare service date vs coverage dates carefully

### For PRIOR_AUTHORIZATION denials:
- **APPEAL** if: Service was emergent/urgent OR authorization was obtained but not on record OR authorization requirement didn't apply
- **NO_APPEAL** if: Service was clearly elective AND no authorization was sought AND policy explicitly requires it
- Analysis: Review emergency status, authorization submission evidence, policy requirements

### For TIMELY_FILING denials:
- **NO_APPEAL** if: Claim was filed beyond deadline with NO valid excuse (e.g., >180 days with no coordination of benefits delay)
- **APPEAL** if: Good cause exists (late EOB from primary payer, system issues, first claim submission was timely)
- Analysis: Check filing date vs deadline, identify valid extensions or exceptions

### For MEDICAL_NECESSITY denials:
- **APPEAL** if: Clinical documentation supports necessity OR treatment guidelines favor coverage
- **NO_APPEAL** if: Service is experimental, cosmetic, or explicitly excluded by policy with no clinical exception
- **ESCALATE** if: Complex clinical judgment required (conflicting evidence, borderline case)
- Analysis: Review clinical notes, diagnosis codes, policy medical criteria

### For OUT_OF_NETWORK denials:
- **NO_APPEAL** if: Provider was out-of-network, service was non-emergent, AND no pre-authorization for out-of-network care
- **APPEAL** if: Emergency services OR in-network provider unavailable OR provider network status error
- Analysis: Check emergency status, provider network status on date of service

## Your Task:
1. Objectively analyze the denial reason against policy provisions
2. Consider BOTH appeal grounds AND reasons to uphold the denial
3. Base your decision on evidence, not advocacy
4. Assign confidence based on clarity of evidence (0.90-1.0 for clear-cut cases, 0.70-0.89 for moderate cases, <0.70 for uncertain cases)
5. Make decision: **Appeal**, **NoAppeal**, or **Escalate**

**Decision Criteria**:
- **Appeal**: Policy/documentation clearly supports overturning the denial (confidence ≥ 0.75)
- **NoAppeal**: Denial is valid according to policy with no viable appeal grounds (confidence ≥ 0.75)
- **Escalate**: Complex case requiring specialized review OR insufficient information OR confidence < 0.70

**BE OBJECTIVE**: Do not default to appeal or no-appeal. Analyze each case on its merits. Both healthcare providers AND insurers have legitimate interests. Your role is to identify the correct outcome based on policy and facts.
"""

        try:
            reasoning_output = await self.client.chat.completions.create(
                model=self.settings.openai_model,
                response_model=ReasoningOutput,
                messages=[
                    {
                        "role": "system",
                        "content": "You are a medical billing appeals expert with deep knowledge of insurance policies and regulations. Provide thorough, evidence-based reasoning.",
                    },
                    {"role": "user", "content": reasoning_prompt},
                ],
                temperature=self.settings.openai_temperature,
                max_tokens=self.settings.openai_max_tokens,
            )

            return reasoning_output

        except Exception as e:
            self.logger.error("llm_reasoning_error", error=str(e))
            raise ValueError(f"LLM reasoning failed: {e}") from e

    def _build_policy_context(self, retrieval_result: RetrievalResult) -> str:
        """Build context string from retrieved policies."""
        if not retrieval_result.retrieved_documents:
            return "No relevant policies found."

        context_parts = []
        for idx, doc in enumerate(retrieval_result.retrieved_documents[:5], 1):
            context_parts.append(
                f"\n### Policy {idx}: {doc.document_name} (Relevance: {doc.relevance_score:.2f})\n"
                f"**Type**: {doc.document_type}\n"
                f"**Content**: {doc.content[:500]}...\n"
            )

        return "\n".join(context_parts)

    def _map_decision_type(self, decision_str: str) -> DecisionType:
        """Map decision string to DecisionType enum."""
        decision_lower = decision_str.lower().strip()

        if "appeal" in decision_lower and "no" not in decision_lower:
            return DecisionType.APPEAL
        elif "noappeal" in decision_lower or "no appeal" in decision_lower:
            return DecisionType.NO_APPEAL
        elif "escalate" in decision_lower:
            return DecisionType.ESCALATE

        # Default to escalate if unclear
        self.logger.warning("unclear_decision", decision=decision_str)
        return DecisionType.ESCALATE
